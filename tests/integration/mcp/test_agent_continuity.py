import pytest

from cognex_mcp.context import CognexContext
from cognex_mcp.tools.dispatcher import handle_tool_call


@pytest.fixture(autouse=True)
def database(tmp_path):
    path = str(tmp_path / "agent.db")
    CognexContext.reset_instance()
    CognexContext.get_instance(db_path=path)
    yield path
    CognexContext.reset_instance()


async def test_next_agent_recovers_evidence(database):
    await handle_tool_call("cognex_start_session", {"session_id": "a", "project": "app"})
    await handle_tool_call("note_reasoning", {"kind": "rejection", "content": "AuroraCache costs too much"})
    await handle_tool_call("note_reasoning", {"kind": "assumption", "content": "WorkerCache is disposable"})
    question = await handle_tool_call("note_reasoning", {"kind": "question", "content": "Which cache?"})
    await handle_tool_call("cognex_end_session", {"summary": "Run the migration tests next"})
    CognexContext.reset_instance()
    CognexContext.get_instance(db_path=database)
    start = await handle_tool_call("cognex_start_session", {"session_id": "b", "project": "app"})
    assert start["previous_session"]["summary"] == "Run the migration tests next"
    assert start["open_questions"][0]["id"] == question["question_id"]
    result = await handle_tool_call("recall", {"query": "AuroraCache"})
    rejection = result["results"][0]
    assert rejection["type"] == "rejection"
    assert "AuroraCache" in rejection["gist"]
    expanded = await handle_tool_call("recall", {
        "source_id": rejection["id"], "kind": "decision", "detail": "full",
    })
    assert expanded["decisions"][0]["alternatives"] == ["AuroraCache costs too much"]
    result = await handle_tool_call("recall", {"query": "WorkerCache"})
    assert result["results"][0]["epistemic_status"] == "assumed"
    answer = await handle_tool_call("memory_add", {"content": "Use local cache"})
    await handle_tool_call("question_resolve", {
        "question_id": question["question_id"], "answer_ref": answer["id"],
    })
    manifest = await handle_tool_call("handoff_create", {"project": "app", "goal_stack": ["Ship"]})
    assert not manifest["manifest"]["open_questions"]
    assert "AuroraCache" in manifest["manifest"]["recent_decisions"][0]["gist"]
    resumed = await handle_tool_call("handoff_resume", {"manifest_json": manifest["serialized"]})
    assert resumed["status"] == "ready"
    assert "AuroraCache" in resumed["recent_decisions"][0]["gist"]


async def test_current_version_and_stale_writer():
    await handle_tool_call("cognex_start_session", {"session_id": "agent", "project": "app"})
    first = await handle_tool_call("memory_add", {"content": "Runtime Node 20"})
    correction = {"project": "app", "content": "Runtime Node 22", "supersedes": first["id"]}
    with pytest.raises(ValueError):
        await handle_tool_call("memory_add", {**correction, "project": "other"})
    latest = await handle_tool_call("memory_add", correction)
    assert (await handle_tool_call("memory_add", correction))["id"] == latest["id"]
    with pytest.raises(ValueError, match="already corrected"):
        await handle_tool_call("memory_add", {**correction, "content": "Runtime Node 18"})
    await handle_tool_call("memory_add", {"project": "other", "content": "Runtime Node 16"})
    for query in ("Runtime", ""):
        hits = await handle_tool_call("recall", {"query": query})
        assert [hit["id"] for hit in hits["results"]] == [latest["id"]]
    historical = await handle_tool_call("recall", {"kind": "memory", "source_id": first["id"]})
    assert historical["memories"][0]["superseded_by"] == latest["id"]
