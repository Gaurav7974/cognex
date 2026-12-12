"""Audit LongMemEval session credit using held-out answer turn labels."""

import argparse
import gzip
import json
from pathlib import Path
from unittest.mock import patch

from .evidence_lab.corpus import dataset
from .memory_curve import metrics


def read_rows(path):
    with gzip.open(path) as stream:
        return [json.loads(line) for line in stream]


def answer_pairs(sessions, pair_turns, gold):
    keys = []
    labeled = set()
    for key, _, turns in sessions:
        for j, pair in enumerate(pair_turns(turns)):
            original = turns[2 * j : 2 * j + 2]
            hit = key in gold and any(t.get("has_answer") is True for t in original)
            if hit:
                labeled.add(key)
            if all(m["content"].strip() for m in pair):
                keys.append(key if hit else None)
    return keys, labeled


def compare(root, folder, pairs, whole, output):
    with patch("dotenv.load_dotenv", return_value=False):
        from benchmarks.longmemeval.run import pair_turns, sort_sessions_chronologically

    strict = []
    controls = []
    inputs = zip(dataset(root, "long"), read_rows(pairs), read_rows(whole), strict=True)
    for i, (case, row, control) in enumerate(inputs):
        gold = set(case["answer_session_ids"])
        if row["group"] != i or control["group"] != i or row["gold"] != len(gold):
            raise ValueError("Mismatched dataset order")
        keys, labeled = answer_pairs(
            sort_sessions_chronologically(case), pair_turns, gold
        )
        if not gold or labeled != gold or case["question_id"].endswith("_abs"):
            continue
        path = folder / "predicted_local" / (case["question_id"] + ".json")
        data = json.loads(path.read_bytes())
        hits = data["retrieval"]["search_results"]
        if data["question_id"] != case["question_id"] or len(hits) != len(row["sizes"]):
            raise ValueError("Wrong prediction folder")
        ranks = {}
        for rank, item in enumerate(hits, 1):
            source = keys[int(item["id"])]
            if source is not None:
                ranks.setdefault(source, rank)
        strict.append(dict(row, ranks=list(ranks.values())))
        controls.append(control)
    with gzip.open(output, "xt", encoding="utf8") as stream:
        for row in strict:
            stream.write(
                json.dumps({"group": row["group"], "ranks": row["ranks"]}) + "\n"
            )
    for label, rows in (("whole", controls), ("pairs", strict)):
        result = metrics(rows)
        print(
            label,
            len(rows),
            result["top5"]["recall"],
            result["prefix2000"],
            result["prefix7000"],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "folder", "pairs", "whole", "output"):
        parser.add_argument(name, type=Path)
    compare(**vars(parser.parse_args()))
