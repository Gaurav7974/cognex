import sqlite3

from cognex import MemoryEntry, MemoryStore
from cognex.store import EmbeddingEngine


def test_upgrade_rebuilds_missing_index_and_tracks_edits(tmp_path):
    path = tmp_path / "legacy.db"
    store = MemoryStore(path)
    memory = store.save(MemoryEntry(content="beforemigration"))
    store.close()
    with sqlite3.connect(path) as conn:
        conn.execute("DELETE FROM schema_version WHERE version = 21")
        conn.execute("DELETE FROM migration_checkpoints WHERE version = 21")
        conn.execute("INSERT INTO memories_fts(memories_fts) VALUES('delete-all')")
    conn.close()

    store = MemoryStore(path)
    with store._connect() as conn:
        def matches(term):
            return conn.execute(
                "SELECT count(*) FROM memories_fts WHERE memories_fts MATCH ?", (term,)
            ).fetchone()[0]

        assert matches("beforemigration") == 1
        conn.execute("UPDATE memories SET content = 'afteredit' WHERE id = ?", (memory.id,))
        assert matches("beforemigration") == 0
        assert matches("afteredit") == 1
        conn.execute("DELETE FROM memories WHERE id = ?", (memory.id,))
        assert matches("afteredit") == 0
        conn.commit()
    store.close()


def test_semantic_limit_is_applied_within_project(store):
    entries = [MemoryEntry(content="same decision", project="alpha")]
    entries.extend(MemoryEntry(content=f"other {i}", project="beta") for i in range(6))
    assert store.save_many(entries) == len(entries)
    for entry in entries:
        vector = [0.1, 0.9] if entry.project == "alpha" else [1, 0]
        store.save_embedding(entry.id, vector, EmbeddingEngine.MODEL_NAME)
    hits = store.search_semantic([1, 0], limit=1, project="alpha")
    assert [memory.id for _, memory in hits] == [entries[0].id]


def test_preview_matches_deletions_and_preserves_scores(store):
    saved = store.save(MemoryEntry(content="temporary memory"))
    preview = store.preview_decay(0, {})
    assert [row["id"] for row in preview if row["delete"]] == [saved.id]
    assert store.lookup(saved.id).relevance_score == saved.relevance_score
    assert store.decay_all(0) == 1
