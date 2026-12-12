import asyncio
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from cognex import MemoryEntry
from cognex._pool import ConnectionPool
from cognex.evidence import search_evidence
from cognex.teleport import StateTransfer
from cognex_mcp import installer
from cognex_mcp.context import CognexContext
from cognex_mcp.policy import approve
from cognex_mcp.server import main
from cognex_mcp.tools.memory_tools import memory_add
from cognex_mcp.tools.state_tools import note_reasoning


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    for key in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(key, str(tmp_path))
    CognexContext.reset_instance()
    yield CognexContext.get_instance(str(tmp_path / "audit.db"))
    CognexContext.reset_instance()


def test_bundle_and_sessions_are_scoped(ctx):
    engine = ctx.engine
    transfer = StateTransfer()
    with pytest.raises(ValueError, match="project"):
        transfer.create_bundle(engine)
    engine.start_session("id1", "alpha")
    for project in ("alpha", "beta"):
        engine.add_memory(project, project=project)
        ctx.ledger.record(project, project=project)
    bundle = transfer.create_bundle(engine, decision_ledger=ctx.ledger, trust_engine=ctx.trust)
    assert [m["project"] for m in bundle.memories] == ["alpha"]
    assert [d["project"] for d in bundle.decisions] == ["alpha"]
    assert bundle.verify()
    engine.end_session(summary="first")
    with pytest.raises(ValueError, match="already used"):
        engine.start_session("id1", "beta")
    assert engine.store.get_session("id1").summary == "first"


def test_scoped_decay_cli(ctx, monkeypatch, capsys):
    for project in ("alpha", "beta"):
        ctx.engine.add_memory(project, project=project)
    path = str(ctx.engine.store.db_path)
    for op in ("--preview-decay", "--apply-decay"):
        monkeypatch.setattr(sys, "argv", ["cognex", "--db-path", path, "--project", "alpha", op, "0"])
        main()
        output = json.loads(capsys.readouterr().out)
        if op == "--preview-decay":
            assert [row["project"] for row in output] == ["alpha"]
        else:
            assert output == {"demoted": 1}
    store = CognexContext.get_instance(path).engine.store
    assert [r.project for r in store.search()] == ["beta"]


@pytest.mark.parametrize("bulk", [True, False])
def test_hidden_duplicate_does_not_mask_current_fact(store, bulk):
    store.save(MemoryEntry(content="hidden"))
    store.decay_all(0)
    store.save(MemoryEntry(content="scheduled", valid_from="2099-01-01"))
    entries = [MemoryEntry(content=text) for text in ("hidden", "scheduled")]
    if bulk:
        assert store.save_many(entries) == 2
    else:
        for entry in entries:
            assert store.save(entry).id == entry.id
    assert {m.id for m in store.search()} == {m.id for m in entries}


def test_replies_do_not_displace_evidence(store):
    for term in ("retries", "timeout"):
        parent = store.save(MemoryEntry(content="billing " + term, project="app"))
        store.save(MemoryEntry(content="Thanks " + parent.id, project="app",
                               tags=("reply-" + parent.id,)))
    result = search_evidence(store, "billing retries timeout", 2, project="app")
    assert {m.content for m in result} == {"billing retries", "billing timeout"}


def test_integrity_checks_prior_root_and_excludes_other_projects(ctx):
    assert not ctx.integrity.verify("alpha")["verified"]
    first = ctx.engine.add_memory("before", project="alpha")
    original = ctx.integrity.compute_root("alpha")
    ctx.engine.store.get(first.id)
    ctx.engine.add_memory("unrelated", project="beta")
    assert ctx.integrity.verify("alpha")["verified"]
    ctx.engine.add_memory("changed", project="alpha")
    result = ctx.integrity.verify("alpha")
    assert result["signature_valid"] and result["changed"] and not result["verified"]
    assert ctx.integrity.latest_root("alpha") == original


def test_interleaved_project_audit(ctx):
    for project in ("alpha", "beta", "alpha"):
        ctx.audit.append("save", project=project)
    assert ctx.audit.verify_chain("alpha")["valid"]
    with ctx.engine.store._connect() as conn, conn:
        conn.execute("UPDATE audit_log SET payload='{}' || 'broken' WHERE project='beta'")
    assert not ctx.audit.verify_chain("alpha")["valid"]


def test_pool_releases_worker_lease_and_closes(tmp_path):
    pool = ConnectionPool(tmp_path / "pool.db", pool_size=1)

    def use():
        with pool.get_connection() as conn, pool.get_connection() as nested:
            assert nested is conn
            return id(conn)

    with ThreadPoolExecutor(max_workers=1) as worker:
        assert worker.submit(use).result(timeout=3) == use()
        pool.close_all()
        with pytest.raises(RuntimeError, match="closed"):
            worker.submit(use).result(timeout=3)


def test_install_safety(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "config.json"
    instruction = tmp_path / "AGENTS.md"
    instruction.write_text("Existing\n")
    monkeypatch.setattr(installer, "PLATFORMS", {
        "test": {"paths": [path], "format": "mcp_servers", "display": "test"},
    })
    path.write_text("// preferences\n{}")
    assert not installer.write_config("test")
    assert path.read_text() == "// preferences\n{}"
    original = '{"other":true}'
    path.write_text(original)
    monkeypatch.setattr(sys, "argv", ["cognex-install", "--dry-run", "--platform", "test"])
    installer.main()
    assert path.read_text() == original and instruction.read_text() == "Existing\n"
    assert not list(tmp_path.glob("*.bak.*"))

    def fail(*args):
        raise OSError("backup unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(installer.shutil, "copy2", fail)
        assert not installer.write_config("test")
        assert path.read_text() == original
    installer.run_install("test")
    assert json.loads(path.read_text())["other"] is True
    assert "memory_get_context" not in instruction.read_text()
    assert "8 Cognex tools" in capsys.readouterr().out


async def test_review_rollback_and_recovery(ctx, monkeypatch):
    pending = await memory_add("important", project="alpha", source="web")
    review_id = pending["review_id"]
    store = ctx.engine.store
    with store._connect() as conn, conn:
        conn.execute("UPDATE pending_writes SET reason='reviewing' WHERE id=?", (review_id,))

    def fail(*args):
        raise RuntimeError("interruption")

    with monkeypatch.context() as patch:
        patch.setattr(store, "_insert_memory", fail)
        with pytest.raises(RuntimeError, match="interruption"):
            await approve(review_id)
    assert store.count() == 0
    await approve(review_id)
    assert store.count() == 1
    with pytest.raises(ValueError):
        await approve(review_id)


@pytest.mark.parametrize("kind", ["decision", "rejection", "question", "constraint"])
async def test_review_reasoning_exactly_once(ctx, kind):
    pending = await note_reasoning(kind, "important", project="alpha", source="web")
    await approve(pending["review_id"])
    with pytest.raises(ValueError):
        await approve(pending["review_id"])


async def test_cancel_keeps_maintenance_busy(ctx, monkeypatch):
    from cognex_mcp import tasks

    server = SimpleNamespace(extensions={}, add_request_handler=lambda *args: None)
    maintenance = tasks.Maintenance(server)
    monkeypatch.setattr(tasks, "require_tasks", lambda req: None)
    request = SimpleNamespace(method="tasks/cancel")
    started = asyncio.Event()
    release = asyncio.Event()

    async def pause(*args):
        started.set()
        await release.wait()
        return {}

    monkeypatch.setattr(tasks.asyncio, "to_thread", pause)
    key = maintenance.start(request, "reindex")["taskId"]
    worker = maintenance.workers[key]
    await asyncio.wait_for(started.wait(), 3)
    try:
        with pytest.raises(tasks.MCPError):
            await maintenance.poll(request, SimpleNamespace(task_id=key))
        with pytest.raises(ValueError, match="already running"):
            maintenance.start(request, "reindex")
    finally:
        release.set()
        await worker


async def test_session_id_shared_across_legacy_and_handle_paths(ctx):
    from cognex_mcp.tools.core_tools import cognex_end_session, cognex_start_session

    ctx.engine.start_session("legacy", "alpha")
    with pytest.raises(ValueError, match="already active"):
        await cognex_start_session("legacy", "beta", _explicit=True)
    ctx.engine.end_session(summary="first")
    session = await cognex_start_session("explicit", "beta", _explicit=True)
    with pytest.raises(ValueError, match="already active"):
        ctx.engine.start_session("explicit", "alpha")
    await cognex_end_session(summary="second", session_handle=session["session_handle"])
    assert ctx.engine.store.get_session("explicit").summary == "second"

def test_legacy_installer_instructions_update_once(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "CLAUDE.md"
    path.write_text("Custom\n<!-- cognex-agents -->\n"
                    "- When starting work: call memory_get_context to load context\n"
                    "- When user asks about past decisions: call ledger_find_similar\n"
                    "Leave this alone\n")
    installer.inject_agents_md()
    updated = path.read_text()
    assert "memory_get_context" not in updated and "ledger_find_similar" not in updated
    assert updated.startswith("Custom") and updated.endswith("Leave this alone\n")
    assert updated.count("call recall") == 2
    installer.inject_agents_md()
    assert path.read_text() == updated
