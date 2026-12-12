"""Run the same local reader and judge on source IDs returned by MCP."""

import argparse
import json
from pathlib import Path

from eval.public_memory import Model, answer, groups, judge


def evaluate(root, paths):
    reader = Model(root / "distilbert-base-cased-distilled-squad", 256)
    grader = Model(root / "mobilebert-uncased-mnli", 96)
    samples = list(groups(root, "locomo"))
    expected = {(i, j) for i, (_, cases) in enumerate(samples) for j in range(len(cases))}
    for path in paths:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        if len(rows) != 1986 or {(r["group"], r["case"]) for r in rows} != expected:
            raise ValueError(f"Incomplete or duplicate cases in {path}")
        correct = negative_correct = 0
        with path.with_suffix(".qa").open("x", encoding="utf-8") as stream:
            for row in rows:
                docs, cases = samples[row["group"]]
                question, gold, _, negative = cases[row["case"]]
                prediction = answer(reader, question, [docs[k] for k in row["hits"]])
                ok = not row["error"] and judge(grader, prediction, gold, negative)
                correct += ok
                negative_correct += ok and negative
                stream.write(json.dumps([row["group"], row["case"], bool(ok)]) + "\n")
        print(path.name, len(rows), correct, negative_correct, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args()
    evaluate(args.root, args.paths)
