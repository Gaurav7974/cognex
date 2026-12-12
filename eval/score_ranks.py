"""Recompute ranking metrics from archived evidence positions, without running models."""

import gzip
import json
import math
from pathlib import Path
from statistics import mean


def scores(gold, ranks):
    if (
        gold < 1
        or len(ranks) > gold
        or sorted(set(ranks)) != ranks
        or any(i < 1 for i in ranks)
    ):
        raise ValueError(
            "Expected unique, ascending, one-based ranks for labeled evidence"
        )
    ideal = sum(1 / math.log2(i + 1) for i in range(1, min(10, gold) + 1))
    gain = sum(1 / math.log2(i + 1) for i in ranks if i <= 10)
    return {
        "recall1": int(1 in ranks) / gold,
        "recall5": sum(i <= 5 for i in ranks) / gold,
        "recall10": sum(i <= 10 for i in ranks) / gold,
        "mrr10": 1 / ranks[0] if ranks and ranks[0] <= 10 else 0,
        "ndcg10": gain / ideal,
    }


def summarize(path):
    with gzip.open(path) as stream:
        rows = [json.loads(line) for line in stream]
    if len({(r["group"], r["case"]) for r in rows}) != len(rows):
        raise ValueError("Duplicate questions")
    eligible = [
        scores(r["gold"], r["ranks"]) for r in rows if r["gold"] and not r["negative"]
    ]
    return {
        "questions": len(rows),
        "negative": sum(r["negative"] for r in rows),
        "eligible": len(eligible),
        **{k: round(mean(r[k] for r in eligible), 5) for k in eligible[0]},
    }


if __name__ == "__main__":
    folder = Path(__file__).parent / "results" / "mem0-local"
    for name in ("cx-locomo", "mem-locomo", "cx-long"):
        print(name, json.dumps(summarize(folder / f"{name}.jsonl.gz")))
