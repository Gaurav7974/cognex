"""LongMemEval turn packing under a strict UTF-8 budget, holding sessions fixed."""

import json
import pickle
import sys
from pathlib import Path
from statistics import mean

from corpus import dataset
from retrieve import lexical, rank


def pack(turns, selected, scores, limit):
    # Charge each turn's role, source pointer, date and line breaks.
    parts = {}
    for i in selected:
        for j, t in enumerate(turns[i]):
            parts[i, j] = len(t.encode())
    full = sum(parts.values())
    methods = {"full": (list(parts), full)}
    cost = lambda pos: parts[pos]
    value = lambda pos: scores[pos[0]][pos[1]]
    for strategy in ("prefix", "peak", "density", "reply"):
        if strategy == "prefix":
            # Equal share of the packet per session, in original order.
            chosen = []
            for i in selected:
                left = limit // len(selected)
                for j in range(len(turns[i])):
                    if parts[i, j] > left:
                        break
                    chosen.append((i, j))
                    left -= parts[i, j]
        else:
            def priority(pos):
                i, j = pos
                v = value(pos)
                if strategy == "peak":
                    return v
                if strategy == "reply":
                    # Borrow some evidence from the reply to a short question.
                    v += 0.35 * max(scores[i][j + 1:j + 2], default=0)
                return v / (1 + cost(pos) / 300) ** 0.65

            left, chosen = limit, []
            for pos in sorted(parts, key=priority, reverse=True):
                if cost(pos) <= left:
                    chosen.append(pos)
                    left -= cost(pos)
        used = sum(map(cost, chosen))
        assert used <= limit
        methods[strategy] = (chosen, used)
    return methods


def main(root, out):
    data = dataset(root, "long")
    count = 0
    records = []
    with (out / "long.pkl").open("rb") as f:
        for i, q in enumerate(data):
            count += 1
            ix, keys, cases, (rows, weights, queries) = pickle.load(f)
            assert ix == i and keys == q["haystack_session_ids"]
            sessions = q["haystack_sessions"]
            texts = [[f"[{a}/{j}] {q['haystack_dates'][a]} {t['role']}: {t['content']}\n"
                      for j, t in enumerate(session)] for a, session in enumerate(sessions)]
            doc, _, _, _, scores = lexical(rows, weights, queries[0], True)
            selected = rank(doc)
            for limit in (2048, 4096, 8192):
                methods = pack(texts, selected, scores, limit)
                gold = {(a, j) for a, session in enumerate(sessions)
                        for j, t in enumerate(session) if t.get("has_answer")}
                if cases[0][2] or not gold:
                    continue
                for name, (positions, used) in methods.items():
                    records.append(dict(case=i, method=name, budget=limit, size=used,
                                        gold=len(gold), found=len(gold.intersection(positions))))
    if count != 500:
        raise ValueError("Expected 500 LongMemEval records")
    for limit in (2048, 4096, 8192):
        for name in methods:
            subset = [r for r in records if r["budget"] == limit and r["method"] == name]
            print(limit, name, len(subset), round(mean(r["size"] for r in subset)),
                  round(100 * mean(r["found"] == r["gold"] for r in subset), 2),
                  round(100 * mean(r["found"] / r["gold"] for r in subset), 2))
    runs = Path(__file__).with_name("runs")
    runs.mkdir(exist_ok=True)
    (runs / "packing.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in records), encoding="utf8")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
