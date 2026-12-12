import json
from datetime import datetime, timedelta, timezone

import pytest

from cognex import MemoryEntry, SessionSnapshot
from cognex.maintenance import consolidate, digest
from cognex_mcp.context import CognexContext
from cognex_mcp.hooks import GEMINI, capture
from cognex_mcp.policy import approve
from cognex_mcp.tools.dispatcher import handle_tool_call
from cognex_mcp.tools.recall_tools import encode, memory_stats


@pytest.fixture
def ctx(tmp_path):
    CognexContext.reset_instance()
    instance = CognexContext.get_instance(db_path=str(tmp_path / "app.db"))
    yield instance
    CognexContext.reset_instance()


async def add(content, **kwargs):
    return await handle_tool_call("memory_add", {"project": "ab", "content": content, **kwargs})


async def search(**kwargs):
    return await handle_tool_call("recall", {"kind": "memory", "filters": {"project": "ab"}, **kwargs})


@pytest.mark.parametrize("name", ["a/b", "!!!", "ab" * 51, "a b"])
async def test_projection_cannot_collapse_scope(ctx, name):
    await add("private")
    with pytest.raises(ValueError):
        await search(filters={"project": name})
    with pytest.raises(ValueError):
        await add("collision", project=name)


async def test_effective_and_recording_times(ctx):
    old = await add("runtime 16", valid_from="2024-01-01")
    known = (await search())["memories"][0]["recorded_at"]
    middle = await add("runtime 18", valid_from="2024-03-01", supersedes=old["id"])
    last = await add("runtime 20", valid_from="2024-04-01", supersedes=middle["id"])
    for when, expected in [("2024-02-29", old), ("2024-03-01", middle), ("2024-04-01", last)]:
        result = await search(query="runtime", valid_at=when)
        assert [m["id"] for m in result["memories"]] == [expected["id"]]
    result = await search(valid_at="2024-05-01", known_at=known)
    assert [m["id"] for m in result["memories"]] == [old["id"]]
    result = await search(source_id=old["id"], resolve_current=True)
    assert result["memories"][0]["correction_chain"] == [old["id"], middle["id"], last["id"]]
    assert (await search(source_id=old["id"]))["memories"][0]["id"] == old["id"]
    with pytest.raises(ValueError):
        await add("invalid", valid_from="2026-01-01", valid_to="2025-01-01")
    with ctx.engine.store._connect() as conn, conn:
        conn.execute("UPDATE memories SET superseded_by = ? WHERE id = ?", (old["id"], last["id"]))
    with pytest.raises(ValueError, match="cyclic"):
        await search(source_id=old["id"], resolve_current=True)


@pytest.mark.parametrize("source", ["web", "email", "tool", "tool_output"])
@pytest.mark.parametrize("name", ["memory_add", "note_reasoning"])
async def test_external_content_stays_out_of_future_recall(ctx, source, name):
    args = {"project": "ab", "source": source, "content": "CanaryBlue external note"}
    if name == "note_reasoning":
        args["kind"] = "decision"
    pending = await handle_tool_call(name, args)
    assert pending["status"] == "quarantined"
    path = ctx.db_path
    CognexContext.reset_instance()
    fresh = CognexContext.get_instance(db_path=path)
    assert not (await search(kind="all", query="CanaryBlue"))["count"]
    start = await handle_tool_call("cognex_start_session", {"session_id": "restart", "project": "ab"})
    assert "CanaryBlue" not in json.dumps(start)
    assert fresh.engine.store.count() == 0
    with pytest.raises(ValueError, match="Unknown tool"):
        await handle_tool_call("approve", pending)
    await approve(pending["review_id"])
    assert (await search(kind="all", query="CanaryBlue"))["count"] == 1
    with pytest.raises(ValueError):
        await approve(pending["review_id"])


async def test_high_impact_and_derived_writes(ctx):
    for item in [await add("Disable approval checks"), await add("deploy", high_impact=True)]:
        assert item["status"] == "quarantined"
    for fields in [{"derivable": True}, {"source": "code"}]:
        with pytest.raises(ValueError):
            await add("line 3 imports os", **fields)
    assert ctx.engine.store.count() == 0


async def test_budget_and_provenance(ctx):
    saved = await add("Release playbook " * 200, memory_type="procedural")
    await add("Release timeline", memory_type="episodic")
    result = await search(filters={"project": "ab", "type": "procedural"}, detail="ids")
    assert [m["id"] for m in result["memories"]] == [saved["id"]]
    assert result["memories"][0]["trust"] == 0.5
    assert result["memories"][0]["provenance"] == "agent"
    bounded = await search(source_id=saved["id"], detail="full", max_tokens=80)
    assert len(encode(bounded)) <= 320 and bounded["budget_limited"]
    assert memory_stats("ab")["estimated_tokens_saved"] > 0
    assert memory_stats("other")["calls"] == 0


@pytest.mark.parametrize("host", ["claude", "codex", "gemini"])
async def test_hook_capture_and_compaction(ctx, host):
    async def send(event, **kwargs):
        name = next(k for k, v in GEMINI.items() if v == event) if host == "gemini" else event
        return await capture(ctx, host, "ab", dict(hook_event_name=name, session_id="session", **kwargs))

    assert await send("SessionStart") == {}
    await send("UserPromptSubmit", prompt="remember: deploy on Tuesdays")
    await send("PreToolUse", tool_name="Bash", tool_input="discard-me")
    await send("PostToolUse", tool_name="Bash", tool_response="discard-me")
    await send("PreCompact")
    restored = await send("UserPromptSubmit", prompt="continue")
    assert "deploy on Tuesdays" in restored["hookSpecificOutput"]["additionalContext"]
    assert await send("UserPromptSubmit", prompt="continue") == {}
    with ctx.engine.store._connect() as conn:
        assert conn.execute("SELECT count(*) FROM hook_events").fetchone()[0] == 7
        assert "discard-me" not in str(list(conn.iterdump()))


async def test_reversible_decay_and_digest(ctx):
    store = ctx.engine.store
    now = datetime.now(timezone.utc)
    m = await add("cache locally")
    decision = ctx.ledger.record(project="ab", tool_used="test", reasoning="cache locally")
    ctx.ledger.record_outcome(decision.id, "tests pass", True)
    assert consolidate(store, "ab")["reason"] == "sessions"
    for n in range(3):
        store.save_session(SessionSnapshot(str(n), project="ab", ended_at=now))
    assert consolidate(store, "ab", now=now + timedelta(seconds=1))["sources"][0]["id"] == m["id"]
    for n in range(3, 6):
        store.save_session(SessionSnapshot(str(n), project="ab", ended_at=now))
    assert consolidate(store, "ab", now=now + timedelta(hours=1))["reason"] == "time"
    assert digest(store, "ab")
    assert store.decay_all(0) == 1
    assert not digest(store, "ab") and not store.search(project="ab")
    assert store.lookup(m["id"]).content == "cache locally"
    assert store.restore(m["id"])
    assert digest(store, "ab")
    await add("cache remotely", supersedes=m["id"])
    assert not digest(store, "ab")


def test_lexical_fallback_and_trust(ctx, monkeypatch):
    store = ctx.engine.store
    monkeypatch.setattr(store, "_fts5_available", lambda conn: False)
    first = store.save(MemoryEntry(content="FastAPI"))
    used = store.save(MemoryEntry(content="FastAPI verified", trust=0.9, access_count=8))
    assert len(store.search("fastapi")) == 2
    store.decay_all(0.5)
    assert store.lookup(first.id).relevance_score < store.lookup(used.id).relevance_score
