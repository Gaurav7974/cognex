import json
from datetime import datetime, timedelta, timezone


def reindex(store):
    with store._connect() as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        for table in ("memories_fts", "memory_chunks_fts"):
            conn.execute(f"INSERT INTO {table}({table}) VALUES ('rebuild')")
    return {"status": "rebuilt"}


def consolidate(store, project: str, *, force=False, now=None):
    if not project:
        raise ValueError("Specify the project to consolidate")
    now = now or datetime.now(timezone.utc)
    with store._connect() as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        previous = conn.execute(
            "SELECT * FROM memory_digests WHERE project = ?", (project,)
        ).fetchone()
        sessions = conn.execute(
            "SELECT count(*) FROM sessions WHERE project = ? AND ended_at IS NOT NULL", (project,)
        ).fetchone()[0]
        if not force:
            last = datetime.fromisoformat(previous["generated_at"]) if previous else None
            if sessions - (previous["sessions"] if previous else 0) < 3:
                return {"status": "waiting", "reason": "sessions"}
            if last and now - last < timedelta(hours=24):
                return {"status": "waiting", "reason": "time"}

        decisions = conn.execute(
            """SELECT id, reasoning, outcome_success FROM decisions
               WHERE project = ? ORDER BY timestamp DESC""", (project,)
        )
        evidence = {}
        for row in decisions:
            evidence.setdefault(row["reasoning"].strip(), (row["id"], row["outcome_success"]))
        units = conn.execute(
            """SELECT u.unit_id, u.content, u.epistemic_status, d.new_value
               FROM cognitive_units u JOIN cognitive_unit_deltas d ON u.unit_id = d.unit_id
               WHERE u.project = ? AND d.changed_field = 'content'
               ORDER BY d.changed_at DESC""", (project,)
        )
        checked = set()
        for row in units:
            if row["unit_id"] in checked:
                continue
            checked.add(row["unit_id"])
            verified = row["epistemic_status"] == "verified" and row["new_value"] == row["content"]
            evidence.setdefault(row["content"].strip(), (row["unit_id"], int(verified)))

        candidates = conn.execute(
            """SELECT id, content, trust FROM memories WHERE project = ? AND prior_score IS NULL
               AND superseded_by IS NULL AND valid_from <= ? AND (valid_to IS NULL OR valid_to > ?)
               ORDER BY trust DESC, access_count DESC, created_at DESC""",
            (project, now.isoformat(), now.isoformat()),
        )
        groups = {}
        for row in candidates:
            key = row["content"].strip()
            ref, success = evidence.get(key, (None, None))
            if success == 0 or (success is None and row["trust"] < 0.9):
                continue
            entry = groups.setdefault(key, {"id": row["id"], "evidence": ref, "duplicates": []})
            if entry["id"] != row["id"]:
                entry["duplicates"].append(row["id"])
        sources = list(groups.values())[:5]
        conn.execute(
            "INSERT OR REPLACE INTO memory_digests VALUES (?, ?, ?, ?)",
            (project, now.isoformat(), sessions, json.dumps(sources)),
        )
    return {"status": "updated", "sources": sources}


def digest(store, project):
    with store._connect() as conn:
        row = conn.execute("SELECT sources FROM memory_digests WHERE project = ?", (project,)).fetchone()
    if not row:
        return []
    result = []
    now = datetime.now(timezone.utc).isoformat()
    with store._connect() as conn:
        for source in json.loads(row[0]):
            hit = conn.execute(
                """SELECT id, gist, trust, origin FROM memories WHERE project = ? AND id = ?
                   AND superseded_by IS NULL AND prior_score IS NULL AND valid_from <= ?
                   AND (valid_to IS NULL OR valid_to > ?)""",
                (project, source["id"], now, now),
            ).fetchone()
            if hit:
                result.append({**dict(hit), "evidence": source["evidence"]})
    return result
