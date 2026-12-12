import argparse
import asyncio
import hashlib
import json
import math
import re
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.fresh_session import open_session

DATA = Path(__file__).parent / "datasets"
TASKS = [
    ("Which port does api-7 bind?", "Bind api-7 to port 9031.", "Bind api-70 to port 7321."),
    ("What handles ERR_SYNC_42?", "Retry ERR_SYNC_42 once.", "ERR_SYNC_420 needs manual recovery."),
    ("Where is core/cache.py configured?", "Configure core/cache.py in defaults.toml.", "Configure web/cache.py with core flags."),
    ("Which queue powers mail-worker?", "Use SQS for mail-worker.", "Use mail-worker-test queue for previews."),
    ("What is the timeout for v1.2?", "v1.2 timeout is 12 seconds.", "v1.20 timeout is 25 seconds."),
    ("How do I run smoke tests?", "Run smoke tests with make smoke.", "Run unit tests using pytest."),
    ("How is the billing database backed up?", "Billing database backups run hourly.", "The database for events is backed up daily."),
    ("Which formatter does the web package use?", "Use biome as the web package formatter.", "Use prettier for the server package."),
    ("Where should I register a webhook?", "Register webhook routes in hooks.ts.", "Register cron jobs in jobs.ts."),
    ("Why was redis rejected?", "Redis was rejected due to memory overhead.", "Kafka was rejected due to cost."),
    ("What limits concurrent uploads?", "A semaphore limits concurrent uploads.", "A mutex limits concurrent downloads."),
    ("Where are migration checks logged?", "Migration checks are logged to stderr.", "Audit events are logged to stdout."),
]
MISSING = [
    "What is the timezone?", "Where is the kafkaesque proxy?", "Which profiler is enabled?",
    "How do I enable tracing?", "Does the scheduler support jitter?", "What is our license?",
]


def workload(coding):
    if coding:
        texts = [item[i] for n, item in enumerate(TASKS) for i in ((1, 2) if n % 2 else (2, 1))]
        cases = [(q, {answer}) for q, answer, _ in TASKS] + [(q, set()) for q in MISSING]
    else:
        corpus = json.loads((DATA / "corpus_v1_500.json").read_text(encoding="utf-8"))
        labels = json.loads((DATA / "cases_v1.json").read_text(encoding="utf-8"))
        by_id = {row["id"]: row["content"] for row in corpus}
        texts = list(dict.fromkeys(by_id.values()))
        cases = [(c["query"], {by_id[i] for i in c["gold_ids"]}) for c in labels]
    return texts, cases


async def measure(client, coding, context):
    texts, cases = workload(coding)
    ids = {}
    for text in texts:
        if context:
            label = "doc" + hashlib.sha256(text.encode()).hexdigest()[:12]
            result = await client.call_tool("ctx_index", {"content": text, "source": label})
            if result.model_dump(by_alias=True).get("isError") or label not in result.content[0].text:
                raise RuntimeError(result.content)
            ids[label] = text
        else:
            result = await client.call_tool("memory_add", {"content": text})
            if result.model_dump(by_alias=True).get("isError"):
                raise RuntimeError(result.content)
            ids[json.loads(result.content[0].text)["id"]] = text
    if len(ids) != len(texts):
        raise RuntimeError("Unexpected source collision")

    times, sizes, ranks = [], [], []
    empty = 0
    for query, gold in cases:
        name, args = ("ctx_search", {"queries": [query]}) if context else (
            "recall", {"query": query, "kind": "memory", "limit": 5}
        )
        start = perf_counter()
        result = await client.call_tool(name, args)
        times.append((perf_counter() - start) * 1000)
        if result.model_dump(by_alias=True).get("isError"):
            raise RuntimeError(result.content)
        sizes.append(len(result.model_dump_json(exclude_none=True).encode()))
        body = result.content[0].text
        if context:
            hits = list(dict.fromkeys(re.findall(r"^(doc[0-9a-f]{12}) #\d+:", body, re.M)))
            if not hits and not body.startswith("No hits in scope "):
                raise ValueError(body[:500])
        else:
            hits = [row["id"] for row in json.loads(body)["memories"]]
        if gold:
            ranks.append(next((r for r, key in enumerate(hits[:5], 1) if ids[key] in gold), 0))
        else:
            empty += not hits
    return dict(
        server="context-mode" if context else "cognex", rows=len(ids), questions=len(ranks),
        first=ranks.count(1), top5=sum(bool(r) for r in ranks), ranks=ranks,
        negatives=len(cases) - len(ranks), empty_on_negative=empty,
        p50_ms=round(statistics.median(times), 2),
        p95_ms=round(sorted(times)[math.ceil(len(times) * .95) - 1], 2),
        mean_bytes=round(statistics.mean(sizes)),
    )


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--context-server", type=Path, help="Context Mode 2.2.15 server.mjs")
    args = parser.parse_args()
    for coding in (True, False):
        with TemporaryDirectory() as tmp:
            if args.context_server:
                server = StdioServerParameters(
                    command="node", args=[str(args.context_server.resolve()), "--agent", "codex"],
                    cwd=tmp, env={k: tmp for k in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA")},
                )
                async with stdio_client(server) as streams, ClientSession(*streams) as client:
                    await client.initialize()
                    report = await measure(client, coding, True)
            else:
                async with open_session(Path(tmp) / "trial.db") as client:
                    report = await measure(client, coding, False)
            print(json.dumps(report), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
