"""End-to-end one-shot LoCoMo evidence retrieval over isolated stdio servers."""

import asyncio
import hashlib
import json
import re
import sys
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

if __package__:
    from .corpus import DATASETS, file_digest, groups
else:
    from corpus import DATASETS, file_digest, groups


def server(name, entry, tmp):
    env = {k: tmp for k in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA")}
    env.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
    env["MEMORY_FILE_PATH"] = str(Path(tmp) / "memory.jsonl")
    if name in ("cognex", "unscoped", "join"):
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2] / "src")
        if name == "join" or (name == "cognex" and entry.name == "frozen"):
            env["PYTHONPATH"] = str(entry.resolve())
        return StdioServerParameters(command=sys.executable, cwd=tmp, env=env, args=[
            "-c", "from cognex_mcp.server import main; main()", "--db-path",
            str(Path(tmp) / "memory.db")])
    if name == "chroma":
        import shutil
        model = Path(".cache/chroma/onnx_models/all-MiniLM-L6-v2/onnx")
        shutil.copytree(Path.home() / model, Path(tmp) / model)
        env["ANONYMIZED_TELEMETRY"] = "False"
        return StdioServerParameters(command=str(entry.resolve() / ".chroma/Scripts/python.exe"),
                                     cwd=tmp, env=env, args=["-m", "chroma_mcp.server",
                                     "--client-type", "persistent", "--data-dir", tmp])
    if name == "vault":
        env["PYTHONPATH"] = str(entry.resolve())
        env["MEMORY_VAULT_DB"] = str(Path(tmp) / "vault.db")
        return StdioServerParameters(command=sys.executable, cwd=tmp, env=env,
                                     args=["-m", "mcp_memory_vault.server"])
    if name == "semantic":
        base = entry.resolve()
        env["MEMORY_MODEL_DIR"] = str(base / "e5")
        env["MEMORY_DB_PATH"] = str(Path(tmp) / "semantic.db")
        env["HF_HUB_OFFLINE"] = "1"
        return StdioServerParameters(command=str(base / ".sem/Scripts/python.exe"),
                                     cwd=tmp, env=env,
                                     args=[str(base / "semantic/memory_server.py")])
    args = [str(entry.resolve())]
    if name == "context":
        args.extend(["--agent", "codex"])
    return StdioServerParameters(command="node", cwd=tmp, env=env, args=args)


async def call(client, tool, args):
    result = await asyncio.wait_for(client.call_tool(tool, args), timeout=90)
    if result.model_dump(by_alias=True).get("isError"):
        raise RuntimeError(str(result.content)[:300])
    return result.content[0].text, len(result.model_dump_json(exclude_none=True).encode())


async def ingest(client, name, docs):
    ids = {}
    for j, doc in enumerate(docs):
        label = f"doc{j:06d}"
        if name == "context":
            body, _ = await call(client, "ctx_index", {"content": doc, "source": label})
            if label not in body:
                raise ValueError(body[:300])
            key = label
        elif name in ("vault", "semantic"):
            tool = "remember" if name == "vault" else "memory_store"
            body, _ = await call(client, tool, {"content": doc})
            key = json.loads(body)["id"]
        elif name == "chroma":
            if j == 0:
                await call(client, "chroma_create_collection", {"collection_name": "trial"})
            if j % 50:
                continue
            labels = [f"doc{k:06d}" for k in range(j, min(j + 50, len(docs)))]
            await call(client, "chroma_add_documents", dict(
                collection_name="trial", documents=docs[j:j + 50], ids=labels))
            ids.update({k: j + n for n, k in enumerate(labels)})
            continue
        elif name in ("reference", "keyword"):
            if j % 50:
                continue
            entities = [dict(name=f"doc{k:06d}", entityType="turn", observations=[docs[k]])
                        for k in range(j, min(j + 50, len(docs)))]
            await call(client, "create_entities", {"entities": entities})
            ids.update({e["name"]: j + n for n, e in enumerate(entities)})
            continue
        else:
            body, _ = await call(client, "memory_add", {"content": doc, "project": "trial"})
            key = json.loads(body).get("id")
            if not key:
                print("unconfirmed", j, body[:100], flush=True)
                continue
        ids.setdefault(key, j)
    return ids


async def search(client, name, query):
    if name == "context":
        text, size = await call(client, "ctx_search", {"queries": [query]})
        keys = re.findall(r"^(doc[0-9]+) #\d+:", text, re.M)
        if not keys and not text.startswith("No hits in scope "):
            raise ValueError(text[:400])
    elif name == "vault":
        text, size = await call(client, "recall", {"query": query, "limit": 5})
        keys = [e["id"] for e in json.loads(text)["hits"]]
    elif name == "semantic":
        result = await client.call_tool("memory_search", {"query": query, "k": 5})
        raw = result.model_dump(by_alias=True, exclude_none=True)
        if raw.get("isError"):
            raise ValueError(str(raw)[:500])
        size = len(result.model_dump_json(exclude_none=True).encode())
        entries = raw.get("structuredContent", {}).get("result")
        if entries is None:
            entries = [json.loads(t.text) for t in result.content]
        keys = [e["id"] for e in entries]
    elif name == "chroma":
        text, size = await call(client, "chroma_query_documents", dict(
            collection_name="trial", query_texts=[query], n_results=5))
        keys = json.loads(text)["ids"][0]
    elif name in ("reference", "keyword"):
        text, size = await call(client, "search_nodes", {"query": query})
        keys = [e["name"] for e in json.loads(text)["entities"]]
    else:
        text, size = await call(client, "recall", dict(
            query=query, kind="memory", limit=5, filters={} if name == "unscoped" else {"project": "trial"}))
        keys = [m["id"] for m in json.loads(text)["memories"]]
    return list(dict.fromkeys(keys))[:5], size


def run_identity(name, entry):
    # Include the working sources (also uncommitted changes), not just Git HEAD.
    here = Path(__file__).resolve()
    base = entry.resolve()
    if name == "unscoped" or (name == "cognex" and entry.name != "frozen"):
        base = here.parents[2] / "src"
    if not base.exists():
        raise FileNotFoundError(base)
    paths = [here, here.with_name("corpus.py")]
    if base.is_file():
        paths.append(base)
        package = next((p for p in base.parents if (p / "package.json").exists()), base.parent)
        paths.extend(p for p in package.glob("*.json") if "package" in p.name)
        paths.extend(p for p in base.parent.rglob("*.js") if "node_modules" not in p.parts)
        paths.extend(p for p in base.parent.rglob("*.mjs") if "node_modules" not in p.parts)
    else:
        paths.extend(base.rglob("*.py"))
        paths.extend(base.rglob("*.onnx"))
        paths.extend(base.rglob("METADATA"))
    build = hashlib.sha256()
    for path in sorted(set(paths)):
        build.update(str(path).encode())
        build.update(file_digest(path).encode())
    return dict(server=name, entry=str(base), build=build.hexdigest(),
                dataset=DATASETS["loco"][1], sdk=version("mcp"), python=sys.version,
                limit=5, project="trial", scoped=name != "unscoped")


def validated_prefix(path, identity, case_ids):
    if not path.exists():
        return 0
    count = 0
    with path.open(encoding="utf8") as previous:
        for line in previous:
            row = json.loads(line)
            key = next(case_ids, None)
            if (row.get("run") != identity or key != (row["group"], row["case"])
                    or not line.endswith("\n")):
                raise ValueError("Incompatible or incomplete result file. Start a fresh run.")
            count += 1
    return count


async def run(root, name, entry):
    """Process one conversation at a time. Resume only at a verified boundary."""
    runs = Path(__file__).with_name("runs")
    runs.mkdir(exist_ok=True)
    path = runs / f"mcp-{name}.jsonl"
    identity = run_identity(name, entry)
    cases_in_order = ((i, j) for i, _, _, _, cases in groups(root, "loco")
                      for j in range(len(cases)))
    try:
        completed = validated_prefix(path, identity, cases_in_order)
    finally:
        cases_in_order.close()
    with path.open("a", encoding="utf8") as out:
        for i, keys, _, docs, cases in groups(root, "loco"):
            if completed >= len(cases):
                completed -= len(cases)
                continue
            skip, completed = completed, 0
            if name in ("cognex", "unscoped", "join") and run_identity(name, entry) != identity:
                raise ValueError("Cognex source changed during the run. Use a frozen source copy.")
            with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                spec = server(name, entry, tmp)
                async with stdio_client(spec) as streams, ClientSession(*streams) as client:
                    await client.initialize()
                    start = perf_counter()
                    ids = await ingest(client, name, docs)
                    elapsed = round(perf_counter() - start, 3)
                    print(i, len(ids), len(docs), elapsed, flush=True)
                    if name == "keyword":
                        df = Counter(w for doc in docs
                                     for w in set(re.findall(r"\w+", doc.lower())))
                    for j, (query, gold, negative, cat) in enumerate(cases):
                        if j < skip:
                            continue
                        start = perf_counter()
                        if name == "keyword":
                            terms = [w for w in re.findall(r"\w+", query.lower()) if df[w]]
                            query = min(terms, key=df.get, default=query)
                        found, size = await search(client, name, query)
                        ms = round(1000 * (perf_counter() - start), 3)
                        hits = [keys[ids[k]] for k in found]
                        row = dict(run=identity, group=i, case=j, category=cat, negative=negative,
                                   gold=sorted(set(gold)), hits=hits, ms=ms, size=size,
                                   stored=len(ids), expected=len(docs), ingest_s=elapsed)
                        print(json.dumps(row), file=out, flush=True)


if __name__ == "__main__":
    asyncio.run(run(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])))
