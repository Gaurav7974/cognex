"""Summarize complete runs. A hit identifies a source, not an answer."""
import argparse
import json
import math
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

HERE = Path(__file__).resolve().parent
SNAPSHOT = HERE.parent / "results" / "evidence_lab"
RUNS = HERE / "runs"


def read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]


def stats(rows):
    scores = []
    for row in rows:
        gold = set(row["gold"])
        hits = row["hits"]
        assert gold and len(hits) <= 5
        n = len(gold.intersection(hits))
        scores.append((bool(gold.intersection(hits[:1])), bool(n),
                       n == len(gold), n / len(gold)))
    return dict(n=len(rows), **{k: round(100 * mean(x), 2) for k, x in
                zip(("hit1", "hit5", "all5", "fraction5"), zip(*scores))})


def interval(rows, a, b):
    """Paired difference in all@5, resampling whole conversation groups."""
    groups = defaultdict(list)
    for r in rows:
        gold = set(r["gold"])
        groups[r["group"]].append(
            int(gold.issubset(r["hits"][a])) - int(gold.issubset(r["hits"][b])))
    blocks = [(sum(v), len(v)) for v in groups.values()]
    rng = random.Random(1206)
    samples = []
    for _ in range(5000):
        changes, counts = zip(*rng.choices(blocks, k=len(blocks)))
        samples.append(100 * sum(changes) / sum(counts))
    samples.sort()
    return dict(delta=round(100 * sum(x for x, _ in blocks) / len(rows), 2),
                low=round(samples[124], 2), high=round(samples[4874], 2),
                wins=sum(v.count(1) for v in groups.values()),
                losses=sum(v.count(-1) for v in groups.values()),
                positive_groups=sum(x > 0 for x, _ in blocks))


def compare(source=SNAPSHOT):
    reports = {}
    runs = {}
    for path in sorted(source.glob("mcp-*.jsonl")):
        rows = read(path)
        name = path.stem[4:]
        if len(rows) != 1986:
            print("Incomplete", name, len(rows))
            continue
        assert len({(r["group"], r["case"]) for r in rows}) == 1986
        groups = {r["group"]: r for r in rows}
        assert len(groups) == 10
        labeled = [r for r in rows if r["gold"] and not r["negative"]]
        assert len(labeled) == 1536
        runs[name] = labeled
        times = sorted(r["ms"] for r in rows)
        report = dict(**stats(labeled),
                      stored=sum(g["stored"] for g in groups.values()),
                      expected=sum(g["expected"] for g in groups.values()),
                      ingest_s=round(sum(g["ingest_s"] for g in groups.values()), 1),
                      median_ms=round(median(times), 2),
                      p95_ms=round(times[math.ceil(.95 * len(times)) - 1], 2),
                      mean_bytes=round(mean(r["size"] for r in rows)),
                      empty=sum(not r["hits"] for r in labeled),
                      adversarial_nonempty=sum(bool(r["hits"]) and r["negative"] for r in rows))
        print(name, report)
        report["categories"] = {c: stats([r for r in labeled if r["category"] == c])
                                for c in "1234"}
        reports[name] = report
    for dataset in ("loco", "long"):
        dev = read(source / f"{dataset}-dev.jsonl")
        test = read(source / f"{dataset}-test.jsonl")
        assert len(dev + test) == (1536 if dataset == "loco" else 470)
        assert not {r["group"] for r in dev}.intersection(r["group"] for r in test)
        for split, rows in (("held", test), ("full", dev + test)):
            reports[dataset + split] = {
                name: stats([dict(r, hits=r["hits"][name]) for r in rows])
                for name in rows[0]["hits"]}
        pairs = ([("bridge", "directed"), ("bridge", "hybrid"), ("voice_bridge", "bge_voice")]
                 if dataset == "loco" else [("dual", "bm25"), ("voice", "bm25")])
        for a, b in pairs:
            reports[a + "-" + b] = interval(test, a, b)
            print(a, b, reports[a + "-" + b])
        if dataset == "loco" and "unscoped" in runs:
            index = {(r["group"], r["case"]): r for r in runs["unscoped"]}
            for r in test:
                baseline = index[r["group"], r["case"]]
                assert baseline["gold"] == r["gold"]
                r["hits"]["mcp"] = baseline["hits"]
            reports["bridge-mcp"] = interval(test, "bridge", "mcp")
            reports["held-mcp"] = stats([dict(r, hits=r["hits"]["mcp"]) for r in test])
    if "unscoped" in runs:
        for name, rows in runs.items():
            paired = []
            for a, b in zip(rows, runs["unscoped"], strict=True):
                assert (a["group"], a["case"], a["gold"]) == (b["group"], b["case"], b["gold"])
                paired.append(dict(a, hits=dict(other=a["hits"], baseline=b["hits"])))
            reports[name + "-unscoped"] = interval(paired, "other", "baseline")
    RUNS.mkdir(exist_ok=True)
    (RUNS / "results.json").write_text(json.dumps(reports, indent=2), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=SNAPSHOT, help="Folder of completed runs")
    compare(parser.parse_args().input)
