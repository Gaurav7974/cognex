from cognex import MemoryEntry
from cognex.evidence import rank_evidence


def test_selects_complementary_evidence_with_a_shared_query_term():
    first = MemoryEntry(content="Billing retries are enabled.")
    duplicate = MemoryEntry(content="Retries for billing are enabled by default.")
    unrelated = MemoryEntry(content="The archive timeout is 60 seconds.")
    second = MemoryEntry(content="Billing timeout is 30 seconds.")
    pool = [first, duplicate, unrelated, second]
    ranked = rank_evidence("Billing retries and timeout", pool, 2)
    assert ranked == [first, second]
    assert pool == [first, duplicate, unrelated, second]


def test_anchoring_preserves_whole_identifiers_and_exact_queries():
    wrong = MemoryEntry(content="api-70 port")
    exact = MemoryEntry(content="API-7", context="Port 8080")
    partial = MemoryEntry(content="api-7 health check")
    assert rank_evidence("api-7 port", [wrong, partial, exact], 1) == [exact]
    assert rank_evidence("api-7 port", [wrong, partial], 1) == [partial]


def test_coverage_ties_and_fallback_keep_input_order():
    pool = [
        MemoryEntry(content="cache"),
        MemoryEntry(content="server"),
        MemoryEntry(content="server"),
    ]
    assert rank_evidence("cache and server", pool, 5) == pool
    assert rank_evidence("cache", pool, 2) == pool[:2]
    assert rank_evidence("", pool, 1) == pool[:1]
    assert rank_evidence("cache server", pool, 0) == []
    assert rank_evidence("cache server", [], 5) == []
