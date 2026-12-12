import pytest

from cognex import MemoryEntry


def test_scoped_search_filters_before_limit_and_drives_both_indexes(store):
    if store.get_search_type("deploy") != "fts5_chunks":
        pytest.skip("Requires both SQLite FTS5 indexes")

    for project, tag, end in [
        ("other", "api", ""),
        ("app", "web", ""),
        ("app", "api", "2024-02-01"),
    ]:
        store.save(MemoryEntry(
            content=f"deploy {project} {tag} {end}", project=project, tags=(tag,),
            valid_from="2024-01-01", valid_to=end,
        ))
    target = store.save(MemoryEntry(
        content="Release notes. " * 200 + "The deploy target is Oregon.",
        project="app", tags=("api",), valid_from="2024-01-01",
    ))
    statements = []
    with store._connect() as conn:
        conn.set_trace_callback(statements.append)
        try:
            hits = store.search(query="deploy", project="app", tags=("api",),
                                valid_at="2024-03-01", limit=1)
        finally:
            conn.set_trace_callback(None)

        assert [hit.id for hit in hits] == [target.id]
        sql = next(s for s in statements if "memories_fts MATCH" in s)
        plan = [row["detail"] for row in conn.execute("EXPLAIN QUERY PLAN " + sql)]
        # A project-first nested loop repeats MATCH once per project row.
        assert not any("idx_mem_project" in step for step in plan)
