import asyncio
import json
import math
from collections import Counter
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import perf_counter

from cognex import MemoryEntry, MemoryScope, MemoryStore, MemoryType
from examples.fresh_session import open_session


DATASETS = Path(__file__).parent / "datasets"


async def benchmark(scale: int, database: Path, *, grouped: bool = False) -> dict:
    corpus = json.loads(
        (DATASETS / f"corpus_v1_{scale}.json").read_text(encoding="utf-8")
    )
    cases = json.loads((DATASETS / "cases_v1.json").read_text(encoding="utf-8"))
    if grouped:
        for item in corpus:
            project = item["project"]
            if project.startswith("gold-project-"):
                item["project"] = f"workspace-{(int(project.split('-')[-1]) - 1) // 10}"
    projects = {item["id"]: item["project"] for item in corpus}
    store = MemoryStore(database)
    try:
        stored = store.save_many(
            [
                MemoryEntry(
                    id=m["id"],
                    type=MemoryType(m["type"]),
                    scope=MemoryScope(m["scope"]),
                    project=m["project"],
                    content=m["content"],
                    tags=tuple(m["tags"]),
                )
                for m in corpus
            ]
        )
    finally:
        store.close()

    latencies = []
    sizes = []
    correct = first = wrong_project = 0
    misses = Counter()
    async with open_session(database) as client:
        for case in cases:
            gold = set(case["gold_ids"])
            project = projects[case["gold_ids"][0]]
            start = perf_counter()
            result = await client.call_tool(
                "recall",
                {
                    "query": case["query"],
                    "kind": "memory",
                    "limit": 5,
                    "filters": {"project": project},
                },
            )
            latencies.append((perf_counter() - start) * 1000)
            if result.model_dump(by_alias=True).get("isError"):
                raise RuntimeError(result.content)
            sizes.append(len(result.model_dump_json(exclude_none=True).encode()))
            hits = json.loads(result.content[0].text)["memories"]
            first += bool(hits and hits[0]["id"] in gold)
            if not hits:
                misses["empty"] += 1
            elif hits[0]["id"] not in gold:
                top = hits[0]["id"]
                category = next(
                    (label for label in ("near_dup", "superseded", "kw_trap") if top.endswith(label)),
                    "other",
                )
                misses[category] += 1
            correct += any(hit["id"] in gold for hit in hits)
            wrong_project += sum(projects[hit["id"]] != project for hit in hits)

    return {
        "grouped": grouped,
        "correct_source_at_1": first,
        "top_1_misses": dict(misses),
        "fixture_rows": scale,
        "stored_rows": stored,
        "cases": len(cases),
        "correct_source_at_5": correct,
        "wrong_project_hits": wrong_project,
        "p95_ms": round(sorted(latencies)[math.ceil(len(cases) * 0.95) - 1], 2),
        "mean_result_bytes": round(mean(sizes)),
        "database_bytes": database.stat().st_size,
    }


async def main():
    with TemporaryDirectory() as directory:
        for scale in (500, 2000, 5000):
            result = await benchmark(scale, Path(directory) / f"{scale}.db")
            print(json.dumps(result), flush=True)
        grouped = await benchmark(500, Path(directory) / "grouped.db", grouped=True)
        print(json.dumps(grouped), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
