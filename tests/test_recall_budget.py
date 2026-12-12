from cognex_mcp.tools.recall_tools import _fit_budget, _passage, encode


def test_passage_preserves_qualifier_and_prefers_distinct_terms():
    text = "cache " * 40 + "Do not enable cache for uploads. " + "other " * 30
    result = _passage(text, "cache uploads", 120)
    assert "Do not enable cache for uploads." in result
    assert len(result) <= 120


def test_budget_keeps_two_short_passages_and_complete_citations():
    gist = "界" * 75 + ' do not deploy "alpha" ' + "x" * 20
    rows = [{"id": str(i), "rank": i, "recorded_at": "2026-04-01", "gist": gist}
            for i in (1, 2)]
    result = {"memories": rows, "count": 2, "total_found": 2, "detail": "snippets"}
    _fit_budget(result, "memories", "deploy", 420)
    assert result["budget_limited"]
    assert len(encode(result)) <= 420
    assert result["count"] == 2
    assert [hit["id"] for hit in rows] == ["1", "2"]
    assert all('do not deploy "alpha"' in hit["gist"] for hit in rows)
    assert all(hit["recorded_at"] == "2026-04-01" for hit in rows)


def test_budget_accounts_for_count_digits_and_preserves_full_hits():
    rows = [{"id": str(i), "content": "line\n" * 8} for i in range(12)]
    expected = {"count": 10, "total_found": 12, "results": rows[:10], "budget_limited": True}
    result = {"count": 12, "total_found": 12, "results": rows}
    _fit_budget(result, "results", "", len(encode(expected)))
    assert result == expected
