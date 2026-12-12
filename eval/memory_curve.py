"""Local retrieval curves on the public datasets. One database per history."""

import argparse
import gzip
import json
import math
from contextlib import contextmanager
from pathlib import Path
from statistics import mean, median
from tempfile import TemporaryDirectory
from time import perf_counter

from cognex import MemoryEntry, MemoryStore


@contextmanager
def cognex_store(folder, docs):
    store = MemoryStore(folder / "trial.db")
    try:
        saved = store.save_many([MemoryEntry(id=k, content=v) for k, v in docs.items()])
        if saved != len(docs):
            raise ValueError("Incomplete ingestion")
        yield lambda q: [m.id for m in store.search(query=q, limit=200)]
    finally:
        store.close()


def metrics(rows):
    positive = [r for r in rows if r["gold"] and not r["negative"]]
    times = sorted(r["ms"] for r in rows)
    result = {
        "n": len(rows),
        "eligible": len(positive),
        "empty": sum(not r["sizes"] for r in rows),
        "p50": median(times),
        "p95": times[math.ceil(0.95 * len(times)) - 1],
        "mrr": mean(1 / r["ranks"][0] if r["ranks"] else 0 for r in positive),
        "under100": mean(t <= 100 for t in times),
    }
    for k in (5, 10, 20, 50, 200):
        result[f"top{k}"] = {
            "recall": mean(
                sum(i <= k for i in r["ranks"]) / r["gold"] for r in positive
            ),
            "hit": mean(any(i <= k for i in r["ranks"]) for r in positive),
            "tokens": mean(sum(r["sizes"][:k]) for r in rows),
            "returned": mean(min(k, len(r["sizes"])) for r in rows),
        }
    for budget in (512, 2000, 7000):
        fractions = []
        for r in positive:
            used = found = 0
            for rank, size in enumerate(r["sizes"], 1):
                if used + size > budget:
                    break
                used += size
                found += rank in r["ranks"]
            fractions.append(found / r["gold"])
        result[f"prefix{budget}"] = mean(fractions)
    return result


def run(root, dataset, output, model=None):
    from tokenizers import Tokenizer

    from .public_memory import groups

    tokenizer = Tokenizer.from_file(
        str(root / "distilbert-base-cased-distilled-squad/tokenizer.json")
    )
    tokenizer.no_truncation()
    tokenizer.no_padding()
    backend = cognex_store
    if model:
        from .mem0_local import local_backend

        backend = local_backend(model)
    rows = []
    count = total_bytes = 0
    seconds = 0
    with gzip.open(output, "xt", encoding="utf8") as stream:
        for index, (docs, cases) in enumerate(groups(root, dataset)):
            sizes = {
                k: len(tokenizer.encode(v, add_special_tokens=False).ids)
                for k, v in docs.items()
            }
            with TemporaryDirectory() as tmp:
                folder = Path(tmp)
                start = perf_counter()
                with backend(folder, docs) as search:
                    seconds += perf_counter() - start
                    count += len(docs)
                    for n, (query, _, gold, negative) in enumerate(cases):
                        start = perf_counter()
                        hits = search(query)
                        ms = (perf_counter() - start) * 1000
                        if len(set(hits)) != len(hits) or len(hits) > 200:
                            raise ValueError("Invalid ranking")
                        row = {
                            "group": index,
                            "case": n,
                            "negative": negative,
                            "gold": len(gold),
                            "ranks": [i for i, k in enumerate(hits, 1) if k in gold],
                            "sizes": [sizes[k] for k in hits],
                            "ms": round(ms, 3),
                        }
                        stream.write(json.dumps(row, separators=(",", ":")) + "\n")
                        rows.append(row)
                total_bytes += sum(
                    f.stat().st_size for f in folder.rglob("*") if f.is_file()
                )
            if (index + 1) % (1 if dataset == "locomo" else 25) == 0:
                print(index + 1, count, round(seconds, 2), flush=True)
    if len(rows) != {"long": 500, "locomo": 1986}[dataset]:
        raise ValueError("Incomplete run")
    print(
        json.dumps(dict(metrics(rows), docs=count, ingest_s=seconds, bytes=total_bytes))
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("dataset", choices=("long", "locomo"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--mem0-model", type=Path)
    args = parser.parse_args()
    run(args.root, args.dataset, args.output, args.mem0_model)
