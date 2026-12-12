
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sqlite3
import struct
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ._pool import ConnectionPool, execute_with_retry
from .embeddings import EmbeddingEngine
from .migrations import run_migrations
from .review import Approval
from .models import MemoryEntry, MemoryScope, MemoryType, SessionSnapshot

logger = logging.getLogger(__name__)



_FILLER = frozenset(
    "a an and are as at be by can do does did for from how i in is it of on or our should "
    "the this to was were what when where which who why with would you".split()
)


def _terms(query: str) -> list[str]:
    words = list(dict.fromkeys(re.findall(r"[^\W_]+(?:[./_-][^\W_]+)*", query.casefold())))
    return [w for w in words if w not in _FILLER] or words


def timestamp(value: str) -> str:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds")


def dated(memory: MemoryEntry) -> MemoryEntry:
    recorded = timestamp(memory.created_at.isoformat())
    start = timestamp(memory.valid_from) if memory.valid_from else recorded
    end = timestamp(memory.valid_to) if memory.valid_to else ""
    if not 0 <= memory.trust <= 1:
        raise ValueError("Trust must be between zero and one")
    if end and (end < start or (end == start and not memory.superseded_by)):
        raise ValueError("valid_to must be later than valid_from")
    return replace(memory, valid_from=start, valid_to=end, recorded_at=recorded)


class MemoryStore:

    def __init__(
        self,
        db_path: str | Path | None = None,
        pool_size: int | None = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path else Path.home() / ".cognex.db" / "cognex.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        if pool_size is None:
            pool_size = int(os.getenv("COGNEX_POOL_SIZE", "3"))

        self._pool = ConnectionPool(self.db_path, pool_size=pool_size)
        self._init_db()


    def _connect(self):
        return self._pool.get_connection()

    def close(self) -> None:
        self._pool.close_all()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS memories (
                    id              TEXT PRIMARY KEY,
                    type            TEXT NOT NULL,
                    scope           TEXT NOT NULL DEFAULT 'private',
                    content         TEXT NOT NULL,
                    context         TEXT DEFAULT '',
                    relevance_score REAL DEFAULT 1.0,
                    created_at      TEXT NOT NULL,
                    last_accessed   TEXT,
                    access_count    INTEGER DEFAULT 0,
                    project         TEXT DEFAULT '',
                    tags            TEXT DEFAULT '[]',
                    content_hash    TEXT DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_mem_type      ON memories(type);
                CREATE INDEX IF NOT EXISTS idx_mem_project   ON memories(project);
                CREATE INDEX IF NOT EXISTS idx_mem_relevance ON memories(relevance_score DESC);
                CREATE INDEX IF NOT EXISTS idx_mem_created   ON memories(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_mem_hash      ON memories(content_hash);

                CREATE TABLE IF NOT EXISTS sessions (
                    session_id         TEXT PRIMARY KEY,
                    project            TEXT DEFAULT '',
                    summary            TEXT DEFAULT '',
                    key_decisions      TEXT DEFAULT '[]',
                    tools_used         TEXT DEFAULT '[]',
                    errors_encountered TEXT DEFAULT '[]',
                    started_at         TEXT NOT NULL,
                    ended_at           TEXT,
                    input_tokens       INTEGER DEFAULT 0,
                    output_tokens      INTEGER DEFAULT 0,
                    memory_ids         TEXT DEFAULT '[]'
                );

                CREATE INDEX IF NOT EXISTS idx_sessions_project ON sessions(project);
                CREATE INDEX IF NOT EXISTS idx_sessions_started  ON sessions(started_at DESC);
            """)


            run_migrations(conn)
            conn.commit()


    def _save_tags(self, conn: sqlite3.Connection, memory_id: str, tags: tuple) -> None:
        if not tags:
            return
        conn.executemany(
            "INSERT OR IGNORE INTO memory_tags (memory_id, tag) VALUES (?, ?)",
            [(memory_id, t) for t in tags],
        )

    def _delete_tags(self, conn: sqlite3.Connection, memory_id: str) -> None:
        try:
            conn.execute(
                "DELETE FROM memory_tags WHERE memory_id = ?", (memory_id,)
            )
        except sqlite3.OperationalError:
            pass

    def _save_embedding(self, conn: sqlite3.Connection, memory_id: str, content: str) -> None:
        if not EmbeddingEngine.AVAILABLE:
            return
        try:
            vec = EmbeddingEngine.embed(content)
            blob = struct.pack(f"{len(vec)}f", *vec)
            conn.execute(
                """
                INSERT OR REPLACE INTO memory_embeddings
                (memory_id, embedding, model_name, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    memory_id,
                    blob,
                    EmbeddingEngine.MODEL_NAME,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
        except Exception as e:
            logger.error("Failed to save embedding for memory %s: %s", memory_id, e)

    def _save_embeddings_bulk(self, conn: sqlite3.Connection, to_insert: list[tuple]) -> None:
        if not to_insert or not EmbeddingEngine.AVAILABLE:
            return
        try:
            contents = [item[3] for item in to_insert]
            vecs = EmbeddingEngine.embed_batch(contents)
            embedding_rows = []
            now_str = datetime.now(timezone.utc).isoformat()
            for item, vec in zip(to_insert, vecs):
                memory_id = item[0]
                blob = struct.pack(f"{len(vec)}f", *vec)
                embedding_rows.append((memory_id, blob, EmbeddingEngine.MODEL_NAME, now_str))
            if embedding_rows:
                conn.executemany(
                    """
                    INSERT OR REPLACE INTO memory_embeddings
                    (memory_id, embedding, model_name, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    embedding_rows,
                )
        except Exception as e:
            logger.error("Failed to save embeddings in bulk: %s", e)

    # ------------------------------------------------------------------
    # Large-memory support: gists + chunking
    # ------------------------------------------------------------------

    _CHUNK_THRESHOLD = 1500
    _CHUNK_MIN_WORDS = 200
    _CHUNK_MAX_WORDS = 400
    _CHUNK_OVERLAP = 0.15
    _GIST_MAX = 120

    @staticmethod
    def _make_gist(content: str) -> str:
        if not content:
            return ""
        first_sentence = re.split(r"(?<=[.!?])\s+|\n", content.strip(), maxsplit=1)[0]
        gist = first_sentence if first_sentence else content.strip()
        if len(gist) > MemoryStore._GIST_MAX:
            return gist[: MemoryStore._GIST_MAX - 1] + "\u2026"
        return gist

    @staticmethod
    def _chunk_content(content: str) -> list[tuple[int, str]]:
        if len(content) <= MemoryStore._CHUNK_THRESHOLD:
            return []
        import re as _re
        sentences = [s for s in _re.split(r"(?<=[.!?])\s+|\n+", content) if s.strip()]
        if not sentences:
            return []
        chunks: list[tuple[int, str]] = []
        idx = 0
        i = 0
        n = len(sentences)
        while i < n:
            words: list[str] = []
            j = i
            while j < n:
                sent_words = sentences[j].split()
                if len(words) + len(sent_words) > MemoryStore._CHUNK_MAX_WORDS and words:
                    break
                words.extend(sent_words)
                j += 1
                if len(words) >= MemoryStore._CHUNK_MIN_WORDS:
                    break
            chunk_text = " ".join(words)
            chunks.append((idx, chunk_text))
            idx += 1
            overlap = max(1, int(len(words) * MemoryStore._CHUNK_OVERLAP))
            carry = words[-overlap:]
            i = j
            if i < n:
                next_words: list[str] = list(carry)
                while i < n and len(next_words) < MemoryStore._CHUNK_MIN_WORDS:
                    sent_words = sentences[i].split()
                    next_words.extend(sent_words)
                    i += 1
                if len(next_words) >= MemoryStore._CHUNK_MIN_WORDS:
                    chunks.append((idx, " ".join(next_words)))
                    idx += 1
        return chunks

    def _save_chunks(self, conn: sqlite3.Connection, memory_id: str, content: str) -> None:
        conn.execute("DELETE FROM memory_chunks WHERE memory_id = ?", (memory_id,))
        rows = [(uuid.uuid4().hex[:12], memory_id, ci, text)
                for ci, text in self._chunk_content(content)]
        conn.executemany(
            "INSERT INTO memory_chunks (chunk_id, memory_id, chunk_index, text) VALUES (?, ?, ?, ?)",
            rows,
        )

    def _delete_chunks(self, conn: sqlite3.Connection, memory_id: str) -> None:
        try:
            conn.execute("DELETE FROM memory_chunks WHERE memory_id = ?", (memory_id,))
        except sqlite3.OperationalError:
            pass

    def _chunks_fts5_available(self, conn: sqlite3.Connection) -> bool:
        try:
            conn.execute("SELECT 1 FROM memory_chunks_fts LIMIT 1")
            return True
        except sqlite3.OperationalError:
            return False

    def save(self, memory: MemoryEntry, session_id: str = "", supersedes: str = "",
             *, approval: Approval | None = None) -> MemoryEntry:
        explicit_start = bool(memory.valid_from)
        memory = dated(memory)
        content_hash = hashlib.sha256(memory.content.encode()).hexdigest()[:16]

        with self._connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            if approval:
                approval.consume(conn)
            existing = execute_with_retry(
                conn,
                "SELECT * FROM memories WHERE content_hash = ? AND project = ? "
                "AND prior_score IS NULL AND superseded_by IS NULL AND type = ? AND scope = ? "
                "AND ((? = 0 AND valid_from <= ?) OR valid_from = ?) AND COALESCE(valid_to, '') = ? LIMIT 1",
                (content_hash, memory.project, memory.type.value, memory.scope.value,
                 explicit_start, memory.valid_from, memory.valid_from, memory.valid_to),
            ).fetchone()

            if supersedes:
                previous = conn.execute(
                    "SELECT superseded_by, valid_from, valid_to, created_at FROM memories WHERE id = ? AND project = ?",
                    (supersedes, memory.project),
                ).fetchone()
                if not previous:
                    raise ValueError("Original memory not found in this project")
                replacement = existing["id"] if existing else memory.id
                if previous["superseded_by"] and previous["superseded_by"] != replacement:
                    raise ValueError("Memory already corrected. Recall the current version first.")
                if previous["superseded_by"] == replacement:
                    return self._row_to_memory(existing)
                if replacement != supersedes:
                    if existing:
                        raise ValueError("Replacement already exists independently")
                    if memory.valid_from < timestamp(previous["valid_from"] or previous["created_at"]):
                        raise ValueError("Correction predates its source")
                    if memory.valid_from > memory.recorded_at:
                        raise ValueError("A correction cannot take effect in the future")
                    end = min(previous["valid_to"] or memory.valid_from, memory.valid_from)
                    conn.execute(
                        "UPDATE memories SET superseded_by = ?, original_end = valid_to, valid_to = ? WHERE id = ?",
                        (replacement, end, supersedes),
                    )

            if existing:
                return self._row_to_memory(existing)

            self._insert_memory(conn, memory, content_hash)
            if session_id:
                self._log_access(conn, session_id, memory.id)
            conn.commit()

            with conn:
                self._save_embedding(conn, memory.id, memory.content)

        return memory

    def _insert_memory(self, conn, memory: MemoryEntry, content_hash: str) -> None:
        execute_with_retry(
            conn,
            """
            INSERT INTO memories
            (id, type, scope, content, context, relevance_score,
             created_at, last_accessed, access_count, project, tags,
             content_hash, gist, valid_from, valid_to, recorded_at, origin, trust)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                memory.id,
                memory.type.value,
                memory.scope.value,
                memory.content,
                memory.context,
                memory.relevance_score,
                memory.created_at.isoformat(),
                memory.last_accessed.isoformat() if memory.last_accessed else None,
                memory.access_count,
                memory.project,
                json.dumps(list(memory.tags)),
                content_hash,
                self._make_gist(memory.content),
                memory.valid_from, memory.valid_to or None, memory.recorded_at,
                memory.origin, memory.trust,
            ),
        )
        self._save_tags(conn, memory.id, memory.tags)
        self._save_chunks(conn, memory.id, memory.content)

    def replace_from_sync(self, conn, memory: MemoryEntry, original_end, prior_score) -> None:
        """Replace within the caller's transaction, preserving IDs and temporal history."""
        checked = dated(memory)
        if memory.recorded_at:
            checked = replace(checked, recorded_at=timestamp(memory.recorded_at))
        digest = hashlib.sha256(checked.content.encode()).hexdigest()[:16]
        conn.execute("DELETE FROM memories WHERE id = ?", (checked.id,))
        self._insert_memory(conn, checked, digest)
        conn.execute(
            "UPDATE memories SET superseded_by=?, original_end=?, prior_score=? WHERE id=?",
            (checked.superseded_by or None, timestamp(original_end) if original_end else None,
             prior_score, checked.id),
        )
        self._save_embedding(conn, checked.id, checked.content)

    def save_many(self, memories: list[MemoryEntry], session_id: str = "") -> int:
        if not memories:
            return 0

        with self._connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            # Load existing hashes for the relevant projects in one query.
            projects = list({m.project for m in memories})
            placeholders = ",".join("?" * len(projects))
            rows = conn.execute(
                "SELECT project, content_hash, type, scope, valid_from, valid_to FROM memories "
                f"WHERE superseded_by IS NULL AND prior_score IS NULL AND project IN ({placeholders})",
                projects,
            )
            seen = set()
            earliest = {}
            for row in rows:
                seen.add((*row[:4], row[4], row[5]))
                key = (*row[:4], row[5])
                earliest[key] = min(earliest.get(key, row[4]), row[4])

            to_insert: list[tuple] = []
            tag_rows: list[tuple[str, str]] = []

            for m in memories:
                start = m.valid_from
                m = dated(m)
                content_hash = hashlib.sha256(m.content.encode()).hexdigest()[:16]
                key = (m.project, content_hash, m.type.value, m.scope.value)
                interval = (*key, m.valid_from, m.valid_to or None)
                group = (*key, m.valid_to or None)
                if interval in seen or (not start and group in earliest and earliest[group] <= m.valid_from):
                    continue
                earliest[group] = min(earliest.get(group, m.valid_from), m.valid_from)
                seen.add(interval)
                to_insert.append((
                    m.id,
                    m.type.value,
                    m.scope.value,
                    m.content,
                    m.context,
                    m.relevance_score,
                    m.created_at.isoformat(),
                    m.last_accessed.isoformat() if m.last_accessed else None,
                    m.access_count,
                    m.project,
                    json.dumps(list(m.tags)),
                    content_hash,
                    self._make_gist(m.content),
                    m.valid_from, m.valid_to or None, m.recorded_at, m.origin, m.trust,
                ))
                for tag in m.tags:
                    tag_rows.append((m.id, tag))

            if to_insert:
                conn.executemany(
                    """
                    INSERT INTO memories
                    (id, type, scope, content, context, relevance_score,
                     created_at, last_accessed, access_count, project, tags,
                     content_hash, gist, valid_from, valid_to, recorded_at, origin, trust)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    to_insert,
                )
                if tag_rows:
                    try:
                        conn.executemany(
                            "INSERT OR IGNORE INTO memory_tags (memory_id, tag) VALUES (?, ?)",
                            tag_rows,
                        )
                    except sqlite3.OperationalError:
                        pass  # memory_tags not yet migrated
                for item in to_insert:
                    self._save_chunks(conn, item[0], item[3])
                conn.commit()
                with conn:
                    self._save_embeddings_bulk(conn, to_insert)

        return len(to_insert)

    def save_many_bulk(self, memories: list[MemoryEntry]) -> int:
        return self.save_many(memories)

    def lookup(self, memory_id: str, project: str = "") -> MemoryEntry | None:
        with self._connect() as conn:
            sql = "SELECT * FROM memories WHERE id = ?"
            if project:
                sql += " AND project = ?"
            row = conn.execute(sql, (memory_id, project) if project else (memory_id,)).fetchone()
            return self._row_to_memory(row) if row else None

    def resolve(self, memory_id: str, project: str) -> tuple[MemoryEntry | None, list[str]]:
        if not project:
            raise ValueError("Resolving corrections requires a project")
        chain = []
        with self._connect() as conn, conn:
            conn.execute("BEGIN")
            while memory_id and len(chain) < 128 and memory_id not in chain:
                row = conn.execute(
                    "SELECT * FROM memories WHERE id = ? AND project = ?", (memory_id, project)
                ).fetchone()
                if not row:
                    if not chain:
                        return None, []
                    break
                chain.append(memory_id)
                memory_id = row["superseded_by"]
                if not memory_id:
                    entry = self._row_to_memory(row)
                    now = datetime.now(timezone.utc).isoformat(timespec="microseconds")
                    if row["prior_score"] is not None or entry.valid_from > now or (
                        entry.valid_to and entry.valid_to <= now
                    ):
                        return None, []
                    return entry, chain
        raise ValueError("Broken, cyclic or excessively long correction history")

    def get(self, memory_id: str, session_id: str = "") -> MemoryEntry | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM memories WHERE id = ?", (memory_id,)
            ).fetchone()
        if not row:
            return None

        entry = self._row_to_memory(row)
        touched = entry.touch()
        # Persist the touch (relevance boost + access_count++) without
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE memories
                SET    relevance_score = ?,
                       access_count    = ?,
                       last_accessed   = ?
                WHERE  id = ?
                """,
                (
                    touched.relevance_score,
                    touched.access_count,
                    touched.last_accessed.isoformat() if touched.last_accessed else None,
                    memory_id,
                ),
            )

            if session_id:
                self._log_access(conn, session_id, memory_id)
            conn.commit()

        return touched

    def _log_access(
        self, conn: sqlite3.Connection, session_id: str, memory_id: str
    ) -> None:
        try:
            conn.execute(
                """
                INSERT INTO memory_access_log (id, session_id, memory_id, accessed_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    uuid.uuid4().hex[:12],
                    session_id,
                    memory_id,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
        except sqlite3.OperationalError:
            pass  # Table not yet created (pre-v13 database).

    def delete(self, memory_id: str) -> bool:
        with self._connect() as conn:
            self._delete_tags(conn, memory_id)
            cur = conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            conn.commit()
        return cur.rowcount > 0

    def count(self) -> int:
        with self._connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]


    def boost_relevance(self, memory_id: str, delta: float = 0.05) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE memories
                SET    relevance_score = MIN(2.0, relevance_score + ?)
                WHERE  id = ?
                """,
                (delta, memory_id),
            )
            conn.commit()

    def penalize_relevance(self, memory_id: str, delta: float = 0.03) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE memories
                SET    relevance_score = MAX(0.01, relevance_score - ?)
                WHERE  id = ?
                """,
                (delta, memory_id),
            )
            conn.commit()


    def _fts5_available(self, conn: sqlite3.Connection) -> bool:
        try:
            conn.execute("SELECT 1 FROM memories_fts LIMIT 1")
            return True
        except sqlite3.OperationalError:
            return False

    def _tags_table_available(self, conn: sqlite3.Connection) -> bool:
        try:
            conn.execute("SELECT 1 FROM memory_tags LIMIT 1")
            return True
        except sqlite3.OperationalError:
            return False

    def search(
        self,
        query: str = "",
        memory_type: MemoryType | None = None,
        project: str = "",
        scope: MemoryScope | None = None,
        tags: tuple[str, ...] = (),
        limit: int = 20,
        min_relevance: float = 0.0,
        boost_project: str = "",
        recency_days: int = 0,
        valid_at: str = "",
        known_at: str = "",
        reply_to: tuple[str, ...] = (),
    ) -> list[MemoryEntry]:
        at = timestamp(valid_at) if valid_at else datetime.now(timezone.utc).isoformat(timespec="microseconds")
        params = {"at": at, "limit": limit, "minimum": min_relevance}
        where = ["m.relevance_score >= :minimum", "m.prior_score IS NULL",
                 "COALESCE(m.valid_from, m.created_at) <= :at"]
        if known_at:
            params["known"] = timestamp(known_at)
            where.extend([
                "COALESCE(m.recorded_at, m.created_at) <= :known",
                """(m.valid_to > :at OR (m.valid_to IS NULL AND m.superseded_by IS NULL)
                    OR EXISTS (SELECT 1 FROM memories n WHERE n.id = m.superseded_by
                    AND n.project = m.project AND n.recorded_at > :known
                    AND (m.original_end IS NULL OR m.original_end > :at)))""",
            ])
        else:
            where.append("(m.valid_to > :at OR (m.valid_to IS NULL AND m.superseded_by IS NULL))")
        for column, value in (("project", project), ("type", memory_type), ("scope", scope)):
            if value:
                where.append(f"m.{column} = :{column}")
                params[column] = value if isinstance(value, str) else value.value
        order = []
        if reply_to:
            if not project:
                raise ValueError("Reply lookup requires a project")
            placeholders = []
            for i, parent in enumerate(reply_to):
                params[f"reply{i}"] = f"reply-{parent}"
                placeholders.append(f":reply{i}")
            where.append("m.id IN (SELECT memory_id FROM memory_tags "
                         f"WHERE tag IN ({','.join(placeholders)}))")
        if boost_project:
            params["boost"] = boost_project
            order.append("(m.project = :boost) DESC")
        if recency_days:
            params["days"] = recency_days
            order.append("(julianday('now') - julianday(m.created_at) <= :days) DESC")

        with self._connect() as conn:
            if tags:
                indexed = self._tags_table_available(conn)
                for i, tag in enumerate(tags):
                    params[f"tag{i}"] = tag if indexed else json.dumps(tag)
                    where.append(
                        f"EXISTS (SELECT 1 FROM memory_tags WHERE memory_id=m.id AND tag=:tag{i})"
                        if indexed else f"INSTR(m.tags, :tag{i}) > 0"
                    )
            def entries(rows):
                hits = []
                for row in rows:
                    entry = self._row_to_memory(row)
                    if known_at and entry.superseded_by:
                        successor = conn.execute(
                            "SELECT recorded_at FROM memories WHERE id = ? AND project = ?",
                            (entry.superseded_by, entry.project),
                        ).fetchone()
                        if successor and successor[0] > params["known"]:
                            entry = replace(entry, superseded_by="", valid_to=row["original_end"] or "")
                    hits.append(entry)
                return hits

            terms = _terms(query)
            if query and not terms:
                return []
            if terms and self._fts5_available(conn):
                # SQLite can repeat MATCH for every row in the project index.
                # CROSS JOIN keeps FTS first, with all filters applied before LIMIT.
                join = "CROSS JOIN" if project else "JOIN"
                sources = [f"""SELECT m.rowid AS mid, -bm25(memories_fts) AS score
                               FROM memories_fts {join} memories m ON m.rowid = memories_fts.rowid
                               WHERE memories_fts MATCH :match"""]
                if self._chunks_fts5_available(conn):
                    sources.append(f"""SELECT m.rowid AS mid, -bm25(memory_chunks_fts) AS score
                        FROM memory_chunks_fts {join} memory_chunks c ON c.rowid = memory_chunks_fts.rowid
                        {join} memories m ON m.id = c.memory_id WHERE memory_chunks_fts MATCH :match""")
                constraints = " AND ".join(where)
                matches = " UNION ALL ".join(f"{source} AND {constraints}" for source in sources)
                # Materialize BM25 before aggregating passages by parent row.
                sql = f"""WITH hits AS MATERIALIZED ({matches})
                          SELECT m.*, MAX(h.score) AS lexical FROM hits h
                          JOIN memories m ON m.rowid = h.mid
                          GROUP BY m.rowid ORDER BY {', '.join(order + ['lexical DESC', 'm.rowid'])}
                          LIMIT :limit"""
                phrases = [w for w in terms if not w.isalnum()]
                words = " OR ".join(f'"{w}"' + ("*" if w.isalpha() and len(w) >= 4 else "")
                                    for w in terms)
                if project and len(query.split()) > 1:
                    # The project already constrains candidates. Keep the original prefix ranking.
                    words = " OR ".join(f'"{word}"*' for word in re.findall(r"\w+", query))
                elif phrases:
                    anchor = " OR ".join(f'"{w}"' for w in phrases)
                    params["match"] = f"({anchor}) AND ({words})"
                    rows = conn.execute(sql, params).fetchall()
                    if rows:
                        return entries(rows)
                params["match"] = words
            else:
                if terms:
                    tests = []
                    for i, word in enumerate(terms):
                        tests.append(f"INSTR(lower(m.content || ' ' || m.context), :word{i}) > 0")
                        params[f"word{i}"] = word.lower()
                    where.append("(" + " OR ".join(tests) + ")")
                order.extend(["m.relevance_score DESC", "m.created_at DESC"])
                sql = f"""SELECT m.* FROM memories m WHERE {' AND '.join(where)}
                          ORDER BY {', '.join(order)} LIMIT :limit"""
            return entries(conn.execute(sql, params))

    def get_search_type(self, query: str = "") -> str:
        if not query:
            return "like_fallback"
        with self._connect() as conn:
            if not self._fts5_available(conn):
                return "like_fallback"
            return "fts5_chunks" if self._chunks_fts5_available(conn) else "fts5_bm25"

    def get_recent(self, limit: int = 10) -> list[MemoryEntry]:
        return self.search(limit=limit)

    def get_by_project(self, project: str, limit: int = 50) -> list[MemoryEntry]:
        return self.search(project=project, limit=limit)

    def get_by_type(self, mtype: MemoryType, limit: int = 50) -> list[MemoryEntry]:
        return self.search(memory_type=mtype, limit=limit)


    def preview_decay(self, factor: float, modifiers: dict[str, float], project: str = "") -> list[dict]:
        with self._connect() as conn:
            return list(self._decay_changes(conn, factor, modifiers, project))

    @staticmethod
    def _decay_changes(conn, factor, modifiers, project=""):
        if not 0 <= factor <= 1:
            raise ValueError("Decay factor must be between 0 and 1")
        rows = conn.execute(
            "SELECT id, project, relevance_score, trust, access_count FROM memories "
            "WHERE prior_score IS NULL AND superseded_by IS NULL "
            "AND (? = '' OR project = ?) ORDER BY id", (project, project),
        )
        for row in rows:
            score = row["relevance_score"]
            resistance = 0.5 + row["trust"] + min(row["access_count"], 20) / 10
            multiplier = min(1.0, factor * modifiers.get(row["id"], 1.0))
            after = score * multiplier ** (1 / resistance)
            if after != score or after < 0.01:
                yield {
                    "id": row["id"], "project": row["project"], "before": score,
                    "after": after, "demote": after < 0.01, "delete": after < 0.01,
                }

    def decay_all(self, factor: float = 0.95, modifiers: dict[str, float] | None = None, project: str = "") -> int:
        with self._connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            changes = list(self._decay_changes(conn, factor, modifiers or {}, project))
            conn.executemany(
                "UPDATE memories SET relevance_score = :after, "
                "prior_score = CASE WHEN :demote THEN :before END WHERE id = :id",
                changes,
            )
            return sum(c["demote"] for c in changes)

    def restore(self, memory_id: str) -> bool:
        with self._connect() as conn, conn:
            return bool(conn.execute(
                "UPDATE memories SET relevance_score = prior_score, prior_score = NULL "
                "WHERE id = ? AND prior_score IS NOT NULL", (memory_id,)
            ).rowcount)

    def save_embedding(self, memory_id: str, embedding: list[float], model_name: str) -> None:
        blob = struct.pack(f"{len(embedding)}f", *embedding)
        with self._connect() as conn:
            try:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO memory_embeddings
                    (memory_id, embedding, model_name, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (memory_id, blob, model_name, datetime.now(timezone.utc).isoformat()),
                )
                conn.commit()
            except sqlite3.OperationalError:
                pass  # Table not yet created (pre-v12 database).

    def get_embedding(self, memory_id: str) -> list[float] | None:
        with self._connect() as conn:
            try:
                row = conn.execute(
                    "SELECT embedding FROM memory_embeddings WHERE memory_id = ?",
                    (memory_id,),
                ).fetchone()
            except sqlite3.OperationalError:
                return None
        if not row:
            return None
        blob: bytes = row["embedding"]
        n = len(blob) // 4  # 4 bytes per float32
        return list(struct.unpack(f"{n}f", blob))

    def search_semantic(
        self,
        query: str | list[float],
        limit: int = 20,
        project: str = "",
    ) -> list[tuple[float, MemoryEntry]]:
        if isinstance(query, str):
            if not EmbeddingEngine.AVAILABLE:
                return []
            try:
                query_embedding = EmbeddingEngine.embed(query)
            except Exception as e:
                logger.error("Failed to embed query for semantic search: %s", e)
                return []
        else:
            query_embedding = query

        with self._connect() as conn:
            try:
                sql = ("SELECT e.memory_id, e.embedding FROM memory_embeddings e "
                       "JOIN memories m ON m.id = e.memory_id WHERE m.prior_score IS NULL "
                       "AND COALESCE(m.valid_from, m.created_at) <= :at "
                       "AND (m.valid_to > :at OR "
                       "(m.valid_to IS NULL AND m.superseded_by IS NULL))")
                if project:
                    sql += " AND m.project = :project"
                now = datetime.now(timezone.utc).isoformat(timespec="microseconds")
                rows = conn.execute(sql, {"at": now, "project": project}).fetchall()
            except sqlite3.OperationalError:
                return []

        if not rows:
            return []

        candidates: list[tuple[float, str]] = []
        q = query_embedding
        q_len = len(q)

        for row in rows:
            blob: bytes = row["embedding"]
            n = len(blob) // 4
            if n != q_len:
                continue
            vec = struct.unpack(f"{n}f", blob)
            dot = sum(a * b for a, b in zip(q, vec))
            candidates.append((dot, row["memory_id"]))

        # Sort by similarity descending.
        candidates.sort(key=lambda x: x[0], reverse=True)
        top = candidates[:max(0, limit)]

        results: list[tuple[float, MemoryEntry]] = []
        with self._connect() as conn:
            for score, mid in top:
                row = conn.execute(
                    "SELECT * FROM memories WHERE id = ?", (mid,)
                ).fetchone()
                if row is None:
                    continue
                mem = self._row_to_memory(row)
                if project and mem.project != project:
                    continue
                results.append((score, mem))

        return results


    def reserve_session(self, session_id: str, project: str, started_at: str) -> str:
        if not session_id:
            raise ValueError("Session ID required")
        handle = uuid.uuid4().hex
        with self._connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM sessions WHERE session_id=?", (session_id,)).fetchone():
                raise ValueError("Session ID already used")
            inserted = conn.execute(
                "INSERT OR IGNORE INTO agent_sessions VALUES (?, ?, ?, ?)",
                (handle, session_id, project, started_at),
            )
            if not inserted.rowcount:
                raise ValueError("Session ID already active")
        return handle

    def save_session(self, session: SessionSnapshot, handle: str = "") -> SessionSnapshot:
        with self._connect() as conn, conn:
            if handle:
                deleted = conn.execute(
                    "DELETE FROM agent_sessions WHERE handle=? AND session_id=? AND project=?",
                    (handle, session.session_id, session.project),
                )
                if not deleted.rowcount:
                    raise ValueError("Unknown or closed session handle")
            execute_with_retry(
                conn,
                """
                INSERT INTO sessions
                (session_id, project, summary, key_decisions, tools_used,
                 errors_encountered, started_at, ended_at, input_tokens,
                 output_tokens, memory_ids)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session.session_id,
                    session.project,
                    session.summary,
                    json.dumps(list(session.key_decisions)),
                    json.dumps(list(session.tools_used)),
                    json.dumps(list(session.errors_encountered)),
                    session.started_at.isoformat(),
                    session.ended_at.isoformat() if session.ended_at else None,
                    session.input_tokens,
                    session.output_tokens,
                    json.dumps(list(session.memory_ids_extracted)),
                ),
            )
            conn.commit()
        return session

    def get_session(self, session_id: str) -> SessionSnapshot | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
        if not row:
            return None
        return self._session_row_to_snapshot(row)

    def get_sessions(self, project: str = "", limit: int = 20) -> list[SessionSnapshot]:
        with self._connect() as conn:
            if project:
                rows = conn.execute(
                    "SELECT * FROM sessions WHERE project = ? "
                    "ORDER BY started_at DESC LIMIT ?",
                    (project, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM sessions ORDER BY started_at DESC LIMIT ?", (limit,)
                ).fetchall()
        return [self._session_row_to_snapshot(r) for r in rows]


    @staticmethod
    def _session_row_to_snapshot(row: sqlite3.Row) -> SessionSnapshot:
        from datetime import datetime as _dt

        return SessionSnapshot(
            session_id=row["session_id"],
            project=row["project"],
            summary=row["summary"],
            key_decisions=tuple(json.loads(row["key_decisions"])),
            tools_used=tuple(json.loads(row["tools_used"])),
            errors_encountered=tuple(json.loads(row["errors_encountered"])),
            started_at=_dt.fromisoformat(row["started_at"]),
            ended_at=_dt.fromisoformat(row["ended_at"]) if row["ended_at"] else None,
            input_tokens=row["input_tokens"],
            output_tokens=row["output_tokens"],
            memory_ids_extracted=tuple(json.loads(row["memory_ids"])),
        )

    @staticmethod
    def _safe_get_row(row: sqlite3.Row, key: str, default: Any = None) -> Any:
        try:
            val = row[key]
            return val if val is not None else default
        except (IndexError, KeyError):
            return default

    @staticmethod
    def _row_to_memory(row: sqlite3.Row) -> MemoryEntry:
        from datetime import datetime as _dt

        return MemoryEntry(
            id=row["id"],
            type=MemoryType(row["type"]),
            scope=MemoryScope(row["scope"]),
            content=row["content"],
            context=row["context"] or "",
            relevance_score=row["relevance_score"],
            created_at=_dt.fromisoformat(row["created_at"]),
            last_accessed=(
                _dt.fromisoformat(row["last_accessed"])
                if row["last_accessed"] else None
            ),
            access_count=row["access_count"],
            project=row["project"] or "",
            tags=tuple(json.loads(row["tags"])),
            gist=MemoryStore._safe_get_row(row, "gist", ""),
            superseded_by=MemoryStore._safe_get_row(row, "superseded_by", ""),
            valid_from=row["valid_from"] or row["created_at"],
            valid_to=row["valid_to"] or "",
            recorded_at=row["recorded_at"] or row["created_at"],
            origin=row["origin"],
            trust=row["trust"],
        )
