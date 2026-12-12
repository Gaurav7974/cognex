"""Stream one project as Markdown without initializing or migrating its database."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import TextIO

from cognex_mcp.sanitizer import sanitize_project


def export_project(db_path: str | None, project: str, output: TextIO) -> None:
    if not sanitize_project(project):
        raise ValueError("Supply an explicit --project slug")
    path = Path(db_path) if db_path else Path.home() / ".cognex.db" / "cognex.db"
    uri = path.expanduser().resolve(strict=True).as_uri() + "?mode=ro"
    now = datetime.now(timezone.utc).isoformat(timespec="microseconds")

    def block(*values: str) -> None:
        # Indent all stored text, including IDs, so Markdown treats it as data.
        for value in values:
            output.writelines(
                "    " + "".join(c for c in line if c.isprintable()) + "\n"
                for line in (value or "").splitlines()
            )
        output.write("\n")

    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.execute("PRAGMA query_only = ON")
        conn.execute("BEGIN")
        memories = conn.execute(
            """SELECT id, type, content, context FROM memories
               WHERE project = ? AND prior_score IS NULL
                 AND COALESCE(valid_from, created_at) <= ?
                 AND (valid_to > ? OR (valid_to IS NULL AND superseded_by IS NULL))
               ORDER BY created_at, id""",
            (project, now, now),
        )
        decisions = conn.execute(
            """SELECT id, context, reasoning, alternatives, outcome FROM decisions
               WHERE project = ? ORDER BY timestamp, id""",
            (project,),
        )
        output.write(f"# Cognex — {project}\n\n## Current memories\n\n")
        for key, kind, content, context in memories:
            block(f"{key} [{kind}]", content, context)
        output.write("## Decisions and alternatives\n\n")
        for key, context, reasoning, alternatives, outcome in decisions:
            block(key, context, reasoning, *json.loads(alternatives or "[]"), outcome)
