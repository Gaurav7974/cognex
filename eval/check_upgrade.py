"""Exercise the installed 0.2.0 and 0.3.0 wheels against a disposable database."""

import argparse
import json
import os
import sqlite3
import subprocess
from contextlib import closing
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory


def seed(root):
    from cognex.models import MemoryEntry, StateUnit
    from cognex_mcp.context import CognexContext
    from cognex_mcp.tools import list_all_tools

    assert version("cognex") == "0.2.0"
    ctx = CognexContext.get_instance(str(root / "original.db"))
    try:
        for project in ("alpha", "beta"):
            ctx.engine.start_session("first-" + project, project)
            entries = [
                MemoryEntry(id=f"{project}-{n}", content=f"Invoice {n} policy for {project}",
                            project=project, tags=("billing",))
                for n in range(500)
            ]
            assert ctx.engine.store.save_many(entries) == len(entries)
            ctx.engine.add_memory("Use sapphireledger for receipts", project=project)
            ctx.ledger.record("sqlite", reasoning="offline", project=project)
            ctx.unit_store.save(StateUnit(content="Preserve receipts", project=project))
            ctx.trust.record_approval("read", project=project)
            assert ctx.audit.append("saved", project=project, payload={"project": project})
            ctx.engine.end_session(summary="Receipts ready")
        manifest = ctx.handoff.create("alpha", ["Finish invoices"], [], "Upgrade check")
        (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
        print("Old tools", len(list_all_tools()))
    finally:
        CognexContext.reset_instance()


def compare_rows(root):
    with closing(sqlite3.connect(root / "copy.db")) as conn:
        conn.execute("ATTACH DATABASE ? AS old", (str(root / "original.db"),))
        for schema, expected in (("old", 20), ("main", 25)):
            assert conn.execute(f"PRAGMA {schema}.integrity_check").fetchall() == [("ok",)]
            assert not conn.execute(f"PRAGMA {schema}.foreign_key_check").fetchall()
            assert conn.execute(f"SELECT max(version) FROM {schema}.schema_version").fetchone()[0] == expected
        for table in ("memories", "memory_tags", "sessions", "decisions", "cognitive_units",
                      "trust_records", "permission_decisions", "audit_log", "integrity_roots"):
            columns = [row[1] for row in conn.execute(f"PRAGMA old.table_info({table})")]
            fields = ", ".join(columns)
            original = conn.execute(f"SELECT {fields} FROM old.{table} ORDER BY rowid").fetchall()
            migrated = conn.execute(f"SELECT {fields} FROM main.{table} ORDER BY rowid").fetchall()
            assert original and original == migrated, table
            print(table, len(original), "unchanged")
        assert conn.execute("SELECT count(*) FROM memories").fetchone()[0] == 1002


async def verify(root):
    from cognex_mcp.commands import checked, probe

    assert version("cognex") == "0.3.0"
    path = root / "copy.db"
    with closing(sqlite3.connect(root / "original.db")) as source, closing(sqlite3.connect(path)) as copy:
        source.backup(copy)
    query = {"kind": "memory", "filters": {"project": "alpha"}}
    async with probe(path) as client:
        assert len((await client.list_tools()).tools) == 8
        compare_rows(root)
        manifest = (root / "manifest.json").read_text(encoding="utf8")
        result = await checked(client, "handoff_resume", {"manifest_json": manifest})
        assert result["signature_valid"]
        hits = await checked(client, "recall", {**query, "query": "sapphireledger"})
        assert hits["count"] == 1
        old_id = hits["memories"][0]["id"]
        new = await checked(client, "memory_add", {
            "content": "Use rubyledger for receipts", "supersedes": old_id, "project": "alpha",
        })
    async with probe(path) as client:
        current = await checked(client, "recall", {**query, "source_id": old_id, "resolve_current": True})
        assert current["memories"][0]["id"] == new["id"]
        assert current["memories"][0]["correction_chain"] == [old_id, new["id"]]
        other = await checked(client, "recall", {
            "kind": "memory", "filters": {"project": "beta"}, "query": "sapphireledger",
        })
        assert other["count"] == 1
    print("Upgrade, signed handoff, correction, restart and project isolation passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old_python", type=Path)
    parser.add_argument("new_python", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        env = dict(os.environ, HOME=tmp, USERPROFILE=tmp, APPDATA=tmp, LOCALAPPDATA=tmp)
        env.pop("PYTHONPATH", None)
        script = str(Path(__file__).resolve())
        for executable, action in ((args.old_python, "seed"), (args.new_python, "verify")):
            child = (
                "import asyncio, runpy, sys; from pathlib import Path; "
                "check = runpy.run_path(sys.argv[1])[sys.argv[2]]; "
                "result = check(Path.cwd()); "
                "asyncio.run(result) if result is not None else None"
            )
            subprocess.run(
                [str(executable.absolute()), "-I", "-B", "-c", child, script, action],
                cwd=tmp, env=env, check=True, timeout=120,
            )


if __name__ == "__main__":
    main()
