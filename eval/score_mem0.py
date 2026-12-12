"""Score complete prediction folders with local models and source-level evidence."""

import argparse
import gzip
import json
from functools import lru_cache
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

from tokenizers import Tokenizer

from .evidence_lab.corpus import dataset
from .memory_curve import metrics
from .public_memory import Model, answer, judge


def questions(root, name):
    with patch("dotenv.load_dotenv", return_value=False):
        runner = import_module(f"benchmarks.{name}.run")
    if name == "locomo":
        for i, item in enumerate(dataset(root, "loco")):
            conv = item["conversation"]
            keys = []
            for _, _, turns in runner.get_sorted_sessions(conv):
                for turn in turns:
                    chunks = runner.session_to_chunks(
                        [turn], conv["speaker_a"], conv["speaker_b"]
                    )
                    if chunks:
                        keys.append((turn["dia_id"], chunks[0]))
            for j, case in enumerate(item["qa"]):
                if case["category"] in (1, 2, 3, 4):
                    yield (
                        i,
                        j,
                        f"conv{i}_q{j}",
                        keys,
                        case,
                        set(case["evidence"]),
                        False,
                    )
    else:
        for i, case in enumerate(dataset(root, "long")):
            keys = []
            for key, _, turns in runner.sort_sessions_chronologically(case):
                for pair in runner.pair_turns(turns):
                    if all(m["content"].strip() for m in pair):
                        keys.append((key, pair))
            qid = case["question_id"]
            yield (
                i,
                0,
                qid,
                keys,
                case,
                set(case["answer_session_ids"]),
                qid.endswith("_abs"),
            )


def score(root, name, folder, output):
    reader = Model(root / "distilbert-base-cased-distilled-squad", 256)
    grader = Model(root / "mobilebert-uncased-mnli", 96)
    counter = Tokenizer.from_file(
        str(root / "distilbert-base-cased-distilled-squad/tokenizer.json")
    )
    counter.no_truncation()
    counter.no_padding()

    @lru_cache(maxsize=1024)
    def token_count(text):
        return len(counter.encode(text, add_special_tokens=False).ids)

    rows = []
    with gzip.open(output, "xt", encoding="utf8") as stream:
        for i, j, qid, keys, case, gold, negative in questions(root, name):
            data = json.loads((folder / "predicted_local" / f"{qid}.json").read_bytes())
            if data["question_id"] != qid or data["question"] != case["question"]:
                raise ValueError(f"Mismatched prediction {qid}")
            results = data["retrieval"]["search_results"]
            ids = [int(r["id"]) for r in results]
            if (
                len(set(ids)) != len(ids)
                or len(ids) > 200
                or any(k < 0 or k >= len(keys) for k in ids)
            ):
                raise ValueError(f"Invalid source mapping for {qid}")
            docs = [r["memory"] for r in results]
            ranks = {}
            for rank, idx in enumerate(ids, 1):
                source, messages = keys[idx]
                text = "\n".join(f"{m['role']}: {m['content']}" for m in messages)
                if docs[rank - 1].partition("\n")[2] != text:
                    raise ValueError(f"Source mismatch for {qid} at {rank}")
                if source in gold:
                    ranks.setdefault(source, rank)
            prediction = answer(reader, case["question"], docs[:5])
            ok = judge(grader, prediction, str(case["answer"]), negative)
            row = {
                "group": i,
                "case": j,
                "gold": len(gold),
                "negative": negative,
                "ranks": list(ranks.values()),
                "sizes": [token_count(t) for t in docs],
                "correct": bool(ok),
                "ms": data["retrieval"]["search_latency_ms"],
            }
            rows.append(row)
            stream.write(json.dumps(row, separators=(",", ":")) + "\n")
            if len(rows) % 100 == 0:
                print(len(rows), flush=True)
    if len(rows) != (1540 if name == "locomo" else 500):
        raise ValueError("Incomplete evaluation")
    result = metrics(rows)
    for key in ("p50", "p95", "under100"):
        del result[key]  # first lookup includes the buffered history write
    result["qa5"] = sum(r["correct"] for r in rows)
    result["abstained_correctly"] = sum(r["negative"] and r["correct"] for r in rows)
    print(json.dumps(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=("locomo", "longmemeval"))
    parser.add_argument("root", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    score(args.root, args.dataset, args.folder, args.output)
