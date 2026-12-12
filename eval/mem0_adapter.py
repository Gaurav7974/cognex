"""Run the upstream Mem0 benchmark's predict-only phase with local Cognex."""

import argparse
import sys
from contextlib import ExitStack
from datetime import datetime, timezone
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from .evidence_lab.corpus import DATASETS, file_digest
from .memory_curve import cognex_store


class CognexClient:
    """Serial adapter. The upstream runners finish one history before the next."""

    def __init__(self, backend=cognex_store):
        self.backend = backend
        self.stack = ExitStack()
        self.user = None
        self.docs = {}
        self.duplicates = 0
        self.lookup = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        self.stack.close()

    async def add(self, messages, user_id, timestamp=None):
        if self.user != user_id:
            if self.docs and self.lookup is None:
                raise RuntimeError("Interleaved histories require separate clients")
            self.stack.close()
            self.docs.clear()
            self.user = user_id
            self.lookup = None
        if self.lookup is not None:
            raise RuntimeError("Cannot append after querying a history")
        date = (
            datetime.fromtimestamp(timestamp, timezone.utc).isoformat()
            if timestamp is not None
            else ""
        )
        content = "\n".join(f"{m['role']}: {m['content']}" for m in messages)
        key = str(len(self.docs))
        self.docs[key] = f"{date}\n{content}"
        return {"results": [{"id": key, "memory": self.docs[key]}]}

    async def search(self, query, user_id, top_k, score_debug=False):
        if not self.docs or self.user != user_id:
            raise ValueError("No active history for this user")
        if not 1 <= top_k <= 200:
            raise ValueError("Expected a cutoff from 1 through 200")
        if self.lookup is None:
            folder = self.stack.enter_context(TemporaryDirectory())
            first = {}
            for key, text in self.docs.items():
                first.setdefault(text, key)
            self.duplicates += len(self.docs) - len(first)
            unique = {k: self.docs[k] for k in first.values()}
            self.lookup = self.stack.enter_context(self.backend(Path(folder), unique))
        hits = self.lookup(query)[:top_k]
        return [
            {"id": k, "memory": self.docs[k], "score": 1 / rank}
            for rank, k in enumerate(hits, 1)
        ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=("locomo", "longmemeval"))
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mem0-model", type=Path)
    args = parser.parse_args()
    backend = cognex_store
    if args.mem0_model:
        from .mem0_local import local_backend

        backend = local_backend(args.mem0_model)
    name, digest = DATASETS["loco" if args.dataset == "locomo" else "long"]
    path = args.root / name
    if file_digest(path) != digest:
        parser.error("Unexpected dataset")
    args.output.mkdir(parents=True, exist_ok=False)
    with patch("dotenv.load_dotenv", return_value=False):
        runner = import_module(f"benchmarks.{args.dataset}.run")
    argv = [
        args.dataset,
        "--project-name",
        "local",
        "--max-workers",
        "1",
        "--dataset-path",
        str(path),
        "--output-dir",
        str(args.output),
        "--predict-only",
        "--top-k",
        "200",
        "--top-k-cutoffs",
        "5,10,20,50,200",
    ]
    if args.dataset == "longmemeval":
        argv.append("--all-questions")
    client = CognexClient(backend)
    with (
        patch.object(runner.IngestionCheckpoint, "save_progress", lambda *_: None),
        patch.object(runner, "Mem0Client", return_value=client),
        patch.object(runner, "LLMClient", return_value=None),
        patch.object(sys, "argv", argv),
    ):
        runner.main()
    print(f"Identical dated inputs collapsed: {client.duplicates}")


if __name__ == "__main__":
    main()
