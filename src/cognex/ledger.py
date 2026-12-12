
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from heapq import nlargest
from pathlib import Path

from ._pool import ConnectionPool, execute_with_retry
from .migrations import DECISIONS_SCHEMA
from .review import Approval
from .store import _FILLER, _terms


@dataclass(frozen=True)
class DecisionEntry:
    id:              str                  = field(default_factory=lambda: uuid.uuid4().hex[:12])
    tool_used:       str                  = ""
    alternatives:    tuple[str, ...]      = ()
    reasoning:       str                  = ""
    context:         str                  = ""
    project:         str                  = ""
    outcome:         str                  = ""
    outcome_success: bool | None          = None
    timestamp:       datetime             = field(default_factory=lambda: datetime.now(timezone.utc))
    session_id:      str                  = ""
    tags:            tuple[str, ...]      = ()

    def as_dict(self) -> dict:
        return {
            "id": self.id, "tool_used": self.tool_used,
            "alternatives": list(self.alternatives), "reasoning": self.reasoning,
            "context": self.context, "project": self.project,
            "outcome": self.outcome, "outcome_success": self.outcome_success,
            "timestamp": self.timestamp.isoformat(),
            "session_id": self.session_id, "tags": list(self.tags),
        }

    @classmethod
    def from_dict(cls, d: dict) -> DecisionEntry:
        return cls(
            id=d["id"], tool_used=d.get("tool_used", ""),
            alternatives=tuple(d.get("alternatives", [])),
            reasoning=d.get("reasoning", ""), context=d.get("context", ""),
            project=d.get("project", ""), outcome=d.get("outcome", ""),
            outcome_success=d.get("outcome_success"),
            timestamp=datetime.fromisoformat(d["timestamp"]),
            session_id=d.get("session_id", ""),
            tags=tuple(d.get("tags", [])),
        )

    def as_narrative(self) -> str:
        parts = [f"I chose to use {self.tool_used}"]
        if self.alternatives:
            parts.append(f"instead of {', '.join(self.alternatives)}")
        if self.reasoning:
            parts.append(f"because {self.reasoning}")
        if self.outcome:
            parts.append(f"Result: {self.outcome}")
        if self.outcome_success is True:
            parts.append("(Success)")
        elif self.outcome_success is False:
            parts.append("(Failed)")
        return " ".join(parts) + "."


class DecisionLedger:

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else Path.home() / ".cognex.db" / "cognex.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._pool = ConnectionPool(self.db_path, pool_size=3)
        self._init_db()

    def _init_db(self) -> None:
        with self._pool.get_connection() as conn:
            conn.execute(DECISIONS_SCHEMA)
            conn.executescript("""
                CREATE INDEX IF NOT EXISTS idx_decisions_project   ON decisions(project);
                CREATE INDEX IF NOT EXISTS idx_decisions_tool      ON decisions(tool_used);
                CREATE INDEX IF NOT EXISTS idx_decisions_timestamp ON decisions(timestamp DESC);
                CREATE INDEX IF NOT EXISTS idx_decisions_success   ON decisions(outcome_success);
            """)


    def record(
        self,
        tool_used: str,
        alternatives: tuple[str, ...] = (),
        reasoning: str = "",
        context: str = "",
        project: str = "",
        session_id: str = "",
        tags: tuple[str, ...] = (),
        approval: Approval | None = None,
    ) -> DecisionEntry:
        entry = DecisionEntry(
            tool_used=tool_used, alternatives=alternatives,
            reasoning=reasoning, context=context, project=project,
            session_id=session_id, tags=tags,
        )
        self._save(entry, approval)
        return entry

    def record_outcome(
        self, decision_id: str, outcome: str, success: bool | None = None
    ) -> DecisionEntry | None:
        entry = self.get(decision_id)
        if entry is None:
            return None
        updated = DecisionEntry(
            id=entry.id, tool_used=entry.tool_used,
            alternatives=entry.alternatives, reasoning=entry.reasoning,
            context=entry.context, project=entry.project,
            outcome=outcome, outcome_success=success,
            timestamp=entry.timestamp, session_id=entry.session_id,
            tags=entry.tags,
        )
        self._save(updated)
        return updated


    def get(self, decision_id: str) -> DecisionEntry | None:
        with self._pool.get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM decisions WHERE id = ?", (decision_id,)
            ).fetchone()
        return self._row_to_entry(row) if row else None

    def find_similar(
        self, context_query: str, project: str = "", limit: int = 5
    ) -> list[DecisionEntry]:
        where = " WHERE project = ?" if project else ""
        params = (project,) if project else ()
        terms = set(_terms(context_query)) - _FILLER - {"we"}
        if context_query.strip() and not terms:
            return []

        with self._pool.get_connection() as conn:
            sql = "SELECT * FROM decisions" + where
            if not terms:
                rows = conn.execute(sql + " ORDER BY timestamp DESC LIMIT ?", (*params, limit))
                return [self._row_to_entry(row) for row in rows]

            # Stream scoped rows and retain only the best hits. Match whole terms
            # so identifiers and SQL wildcard characters cannot broaden a search.
            def matches():
                for row in conn.execute(sql, params):
                    text = " ".join(row[k] or "" for k in (
                        "context", "reasoning", "tool_used", "alternatives"
                    ))
                    overlap = len(terms.intersection(_terms(text)))
                    if overlap:
                        yield overlap, row

            ranked = nlargest(limit, matches(), key=lambda hit: (
                hit[0], hit[1]["timestamp"], hit[1]["id"]
            ))
            return [self._row_to_entry(row) for _, row in ranked]

    def get_successful(
        self, tool_used: str = "", project: str = "", limit: int = 10
    ) -> list[DecisionEntry]:
        with self._pool.get_connection() as conn:
            conds = ["outcome_success = 1"]
            params: list = []
            if tool_used:
                conds.append("tool_used = ?"); params.append(tool_used)
            if project:
                conds.append("project = ?"); params.append(project)
            rows = conn.execute(
                f"SELECT * FROM decisions WHERE {' AND '.join(conds)} "
                "ORDER BY timestamp DESC LIMIT ?",
                params + [limit],
            ).fetchall()
        return [self._row_to_entry(r) for r in rows]

    def get_failed(
        self, tool_used: str = "", project: str = "", limit: int = 10
    ) -> list[DecisionEntry]:
        with self._pool.get_connection() as conn:
            conds = ["outcome_success = 0"]
            params: list = []
            if tool_used:
                conds.append("tool_used = ?"); params.append(tool_used)
            if project:
                conds.append("project = ?"); params.append(project)
            rows = conn.execute(
                f"SELECT * FROM decisions WHERE {' AND '.join(conds)} "
                "ORDER BY timestamp DESC LIMIT ?",
                params + [limit],
            ).fetchall()
        return [self._row_to_entry(r) for r in rows]

    def get_all(self, project: str = "", limit: int = 50) -> list[DecisionEntry]:
        with self._pool.get_connection() as conn:
            if project:
                rows = conn.execute(
                    "SELECT * FROM decisions WHERE project = ? "
                    "ORDER BY timestamp DESC LIMIT ?",
                    (project, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM decisions ORDER BY timestamp DESC LIMIT ?", (limit,)
                ).fetchall()
        return [self._row_to_entry(r) for r in rows]

    def count(self) -> int:
        with self._pool.get_connection() as conn:
            return conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]


    def _save(self, entry: DecisionEntry, approval: Approval | None = None) -> None:
        with self._pool.get_connection() as conn, conn:
            if approval:
                approval.consume(conn)
            self._write(conn, entry)
            conn.commit()

    @staticmethod
    def _write(conn, entry: DecisionEntry) -> None:
        execute_with_retry(
            conn,
            """
            INSERT OR REPLACE INTO decisions
            (id, tool_used, alternatives, reasoning, context, project,
             outcome, outcome_success, timestamp, session_id, tags)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry.id, entry.tool_used,
                json.dumps(list(entry.alternatives)), entry.reasoning,
                entry.context, entry.project,
                entry.outcome,
                int(entry.outcome_success) if entry.outcome_success is not None else None,
                entry.timestamp.isoformat(), entry.session_id,
                json.dumps(list(entry.tags)),
            ),
        )

    @staticmethod
    def _row_to_entry(row) -> DecisionEntry:
        return DecisionEntry(
            id=row["id"], tool_used=row["tool_used"],
            alternatives=tuple(json.loads(row["alternatives"])),
            reasoning=row["reasoning"], context=row["context"],
            project=row["project"], outcome=row["outcome"],
            outcome_success=(
                bool(row["outcome_success"])
                if row["outcome_success"] is not None else None
            ),
            timestamp=datetime.fromisoformat(row["timestamp"]),
            session_id=row["session_id"],
            tags=tuple(json.loads(row["tags"])),
        )

    def close(self) -> None:
        self._pool.close_all()
