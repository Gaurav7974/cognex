"""Replay the original LoCoMo10 text turns over MCP stdio with isolated conversation stores."""

import argparse
import asyncio
import hashlib
import json
import math
import re
import statistics
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def server(name, executable, directory):
    env = {key: directory for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA")}
    folder = Path(directory)
    if name == "cognex":
        command = [executable or sys.executable, "-c", "from cognex_mcp.server import main;main()",
                   "--db-path", str(folder / "memory.db")]
    elif name == "context":
        command = ["node", executable, "--agent", "codex"]
    elif name == "official":
        env["MEMORY_FILE_PATH"] = str(folder / "graph.jsonl")
        command = ["node", executable]
    else:
        env["ENGRAM_DATA_DIR"] = str(folder / "engram")
        command = [executable, "mcp", "--project", "trial"]
    return StdioServerParameters(command=str(command[0]), args=list(map(str, command[1:])),
                                 env=env, cwd=directory)


async def call(client, tool, arguments):
    result = await asyncio.wait_for(client.call_tool(tool, arguments), timeout=60)
    wire = result.model_dump(by_alias=True, exclude_none=True)
    if wire.get("isError"):
        raise RuntimeError(str(wire)[:400])
    return wire


def body(wire):
    return "\n".join(block["text"] for block in wire["content"] if block["type"] == "text")


async def ingest(client, name, turns):
    mapping = {}
    for key, text in turns.items():
        label = "doc" + hashlib.sha256(key.encode()).hexdigest()[:12]
        if name == "cognex":
            reply = await call(client, "memory_add", {"content": text})
            data = json.loads(body(reply))
            if data.get("status") == "quarantined":
                continue
            label = data["id"]
        elif name == "context":
            reply = await call(client, "ctx_index", {"content": text, "source": label})
            if label not in body(reply):
                raise ValueError(body(reply)[:240])
        elif name == "official":
            entity = {"name": label, "entityType": "turn", "observations": [text]}
            reply = await call(client, "create_entities", {"entities": [entity]})
            if not reply["structuredContent"]["entities"]:
                raise ValueError(body(reply)[:240])
        else:
            await call(client, "mem_save", {"title": label, "content": text})
        mapping.setdefault(label, key)
    return mapping


async def search(client, name, query):
    if name == "cognex":
        result = await call(client, "recall", {"kind": "memory", "query": query, "limit": 5})
        labels = [row["id"] for row in json.loads(body(result))["memories"]]
    elif name == "context":
        result = await call(client, "ctx_search", {"queries": [query]})
        text = body(result)
        labels = re.findall(r"^(doc[0-9a-f]{12}) #\d+:", text, re.MULTILINE)
        if not labels and not text.startswith("No hits in scope "):
            raise ValueError(text[:400])
    elif name == "official":
        result = await call(client, "search_nodes", {"query": query, "limit": 5})
        labels = [row["name"] for row in result["structuredContent"]["entities"]]
    else:
        result = await call(client, "mem_search", {"query": query, "limit": 5})
        text = body(result)
        labels = re.findall(r"\bdoc[0-9a-f]{12}\b", text)
        if not labels and "No memories" not in text and "No results" not in text:
            raise ValueError(text[:400])
    return list(dict.fromkeys(labels))[:5], result


def summarize(rows):
    positive = [r for r in rows if r["category"] != 5 and r["gold"]]
    if not positive:
        raise ValueError("No scorable evidence")
    times = sorted(r["ms"] for r in rows)
    return {
        "questions": len(rows), "labeled": len(positive),
        "recall5": statistics.mean(r["found"] / r["gold"] for r in positive),
        "hit5": statistics.mean(r["found"] > 0 for r in positive),
        "hit1": statistics.mean(r["first"] for r in positive),
        "empty": sum(not r["hits"] for r in rows), "errors": sum(r["error"] for r in rows),
        "p50_ms": statistics.median(times), "p95_ms": times[math.ceil(len(times) * .95) - 1],
        "mean_bytes": round(statistics.mean(r["bytes"] for r in rows)),
    }


async def run(args):
    data = json.loads(args.dataset.read_text(encoding="utf-8"))
    rows = []
    with args.output.open("x", encoding="utf-8") as out:
        for i, sample in enumerate(data):
            conversation = sample["conversation"]
            turns = {t["dia_id"]: f"{conversation[key + '_date_time']} {t['speaker']}: {t['text']}"
                     for key, items in conversation.items() if re.fullmatch(r"session_\d+", key)
                     for t in items}
            with TemporaryDirectory() as tmp:
                params = server(args.name, args.executable, tmp)
                async with stdio_client(params) as streams, ClientSession(*streams) as client:
                    await client.initialize()
                    await client.list_tools()
                    start = perf_counter()
                    labels = await ingest(client, args.name, turns)
                    ingest_s = round(perf_counter() - start, 2)
                    for n, case in enumerate(sample["qa"]):
                        query = case["question"]
                        if args.keyword:
                            query = max(re.findall(r"\w+", query), key=len)
                        start = perf_counter()
                        failed = False
                        try:
                            hits, wire = await search(client, args.name, query)
                        except (RuntimeError, TimeoutError) as exc:
                            print(i, n, str(exc)[:120], file=sys.stderr)
                            hits, wire, failed = [], {}, True
                        elapsed = (perf_counter() - start) * 1000
                        ids = [labels[key] for key in hits]
                        gold = set(case["evidence"])
                        size = len(json.dumps(wire, separators=(",", ":"), ensure_ascii=False).encode())
                        row = {"group": i, "case": n, "category": case["category"],
                               "gold": len(gold), "found": len(gold.intersection(ids)),
                               "first": bool(ids and ids[0] in gold), "hits": ids, "error": failed,
                               "ms": round(elapsed, 3), "bytes": size, "stored_labels": len(labels),
                               "ingest_s": ingest_s}
                        rows.append(row)
                        out.write(json.dumps(row) + "\n")
                    out.flush()
                    print(args.name, i, len(labels), ingest_s, summarize(rows), flush=True)
    if len(rows) != 1986:
        raise ValueError("Incomplete LoCoMo run")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("name", choices=["cognex", "context", "official", "engram"])
    parser.add_argument("dataset", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--executable", type=Path)
    parser.add_argument("--keyword", action="store_true")
    asyncio.run(run(parser.parse_args()))
