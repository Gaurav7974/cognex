import pytest

from cognex_mcp.context import CognexContext
from cognex_mcp.tools.dispatcher import handle_tool_call
from cognex_mcp.tools.recall_tools import encode


@pytest.fixture(autouse=True)
def isolated_context(tmp_path):
    CognexContext.reset_instance()
    CognexContext.get_instance(db_path=str(tmp_path / "evidence.db"))
    yield
    CognexContext.reset_instance()


async def add(content, project="app", **options):
    return await handle_tool_call("memory_add", dict(content=content, project=project, **options))


async def search(query, **options):
    args = {"evidence": True, "kind": "memory", "filters": {"project": "app"}}
    return await handle_tool_call("recall", {**args, "query": query, **options})


async def test_follow_only_explicit_current_replies_in_scope():
    parent = await add("Where is the billing service deployed?", tags=["ops"])
    tags = ["ops", "reply-" + parent["id"]]
    await add("Unrelated recent entry")
    await add("Wrong project", project="other", tags=tags)
    await add("Missing the filter tag", tags=tags[1:])
    old = await add("London", tags=tags)
    current = await add("Lisbon", tags=tags, supersedes=old["id"])
    filters = {"project": "app", "tags": ["ops"]}
    result = await search("billing deployed", filters=filters)
    assert [m["id"] for m in result["memories"]] == [parent["id"], current["id"]]
    assert result["term_coverage"] == "all"
    ordinary = await search("billing deployed", filters=filters, evidence=False)
    assert [m["id"] for m in ordinary["memories"]] == [parent["id"]]
    assert "term_coverage" not in ordinary


async def test_historical_and_budgeted_evidence():
    parent = await add("Billing targets", valid_from="2024-01-01")
    tags = ["reply-" + parent["id"]]
    old = await add("London", tags=tags, valid_from="2024-01-01")
    await add("Lisbon", tags=tags, valid_from="2025-01-01", supersedes=old["id"])
    result = await search("billing", valid_at="2024-04-01")
    assert [m["id"] for m in result["memories"]] == [parent["id"], old["id"]]
    small = await search("billing", max_tokens=64)
    assert len(encode(small)) <= 256
    assert small["term_coverage"] == "none" and small["budget_limited"]
    assert (await search("billing", detail="ids"))["term_coverage"] == "ids_only"


async def test_no_evidence_from_prefix_collision_or_filler():
    await add("api-70 port 9090")
    for query in ["api-7 port", "what is the"]:
        result = await search(query)
        assert result["count"] == 0 and result["term_coverage"] == "none"
    assert (await search("port timeout"))["term_coverage"] == "partial"
    with pytest.raises(ValueError, match="Evidence search"):
        await search("port", kind="unit")
    with pytest.raises(ValueError, match="Evidence search"):
        await search("", source_id="abc")
