"""Retrieve by matching a question to testimony, then its surrounding context."""

import json
import pickle
import sys
from collections import Counter
from pathlib import Path
from statistics import mean


def lexical(rows, weights, query, long):
    avg = mean(sum(n for _, n, _, _ in row) for row in rows)
    doc, peak, voice, spread, parts = [], [], [], [], []
    for row in rows:
        counts = Counter()
        length = 0
        scores, owned, anchors = [], [], {}
        for speaker, n, terms, size in row:
            length += n
            counts.update(terms)
            matches = query.intersection(terms)
            # A short first-person claim should beat a long reply echoing it.
            strength = (1.0 if speaker == "user" else 0.55) if long else (
                1.0 if speaker.lower() in query else 0.65)
            local = sum(weights[w] for w in matches) / (1 + n / 120) ** 0.35
            scores.append(local)
            owned.append(local * strength)
            for w in matches:
                anchors[w] = max(anchors.get(w, 0), strength * weights[w])
        k = 1.2 * (0.25 + 0.75 * length / avg)
        doc.append(sum(weights[w] * 2.2 * counts[w] / (counts[w] + k)
                       for w in query.intersection(counts)))
        peak.append(max(scores))
        voice.append(max(owned))
        spread.append(sum(anchors.values()))
        parts.append(owned)
    return doc, peak, voice, spread, parts


def scale(values):
    lo, hi = min(values), max(values)
    return [(v - lo) / (hi - lo or 1) for v in values]


def rank(values):
    return sorted(range(len(values)), key=values.__getitem__, reverse=True)[:5]


def systems(rows, weights, query, dense, boundaries):
    doc, peak, voice, spread, parts = lexical(rows, weights, query, dense is None)
    yield "bm25", rank(doc)
    yield "peak", rank(peak)
    yield "voice", rank(voice)
    if dense is None:
        dual = [0.60 * a + 0.40 * b for a, b in zip(voice, spread)]
        yield "dual", rank(dual)
        yield "blend", rank([a + b for a, b in zip(scale(doc), scale(dual))])
        return
    yield "bge", rank(dense)
    hybrid = [a + 0.45 * b for a, b in zip(scale(dense), scale(doc))]
    yield "hybrid", rank(hybrid)
    names = {r[0][0].lower() for r in rows}.intersection(query)
    def owner(i):
        return len(names) == 1 and rows[i][0][0].lower() in names
    lexical_owner = [a + 0.6 * b for a, b in zip(scale(dense), scale(voice))]
    yield "bge_voice", rank(lexical_owner)
    directed = [score + 0.20 * owner(i) for i, score in enumerate(hybrid)]
    yield "directed", rank(directed)
    # Transfer relevance from the other speaker only to a named speaker.
    bridge = []
    lexical_bridge = []
    for i, score in enumerate(directed):
        neighbors = [hybrid[j] for j in (i - 1, i + 1)
                     if 0 <= j < len(rows) and not owner(j)
                     and max(i, j) not in boundaries]
        bridge.append(score + 0.30 * max(neighbors, default=0) * owner(i))
        lexical_bridge.append(lexical_owner[i] + owner(i) * (
            0.15 + 0.40 * max(neighbors, default=0)))
    yield "bridge", rank(bridge)
    yield "voice_bridge", rank(lexical_bridge)


def evaluate(root, name, dev):
    baseline = (root / f"{name}.jsonl").read_text().splitlines()
    assert len(baseline) == (500 if name == "long" else 10)
    with (root / f"{name}.pkl").open("rb") as f:
        for ix, line in enumerate(baseline):
            i, keys, cases, (rows, weights, queries) = pickle.load(f)
            assert ix == i
            if (i % 5 == 0) != dev:
                continue
            if name == "loco":
                import numpy as np
                scores = np.load(root / f"bge{i}.npy")
            boundaries = {t for t in range(1, len(keys))
                          if keys[t].split(":")[0] != keys[t-1].split(":")[0]}
            base = json.loads(line)
            for j, (_, evidence, negative, category) in enumerate(cases):
                if negative or not evidence:
                    continue
                dense = scores[j] if name == "loco" else None
                results = dict(systems(rows, weights, queries[j], dense, boundaries))
                results["cognex"] = base[j]
                yield dict(group=i, case=j, category=category, gold=sorted(set(evidence)),
                           hits={k: [keys[t] for t in v] for k, v in results.items()})


def summarize(records):
    print("system n any1 any5 all5 fraction5")
    for name in records[0]["hits"]:
        stats = []
        for row in records:
            gold = set(row["gold"])
            ids = row["hits"][name]
            found = len(gold.intersection(ids))
            stats.append((bool(gold.intersection(ids[:1])), found > 0,
                          found == len(gold), found / len(gold)))
        print(name, len(stats), *(round(100 * mean(v), 2) for v in zip(*stats)))


if __name__ == "__main__":
    out, dataset, split = sys.argv[1:]
    results = list(evaluate(Path(out), dataset, split == "dev"))
    summarize(results)
    runs = Path(__file__).with_name("runs")
    runs.mkdir(exist_ok=True)
    path = runs / f"{dataset}-{split}.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in results), encoding="utf8")
