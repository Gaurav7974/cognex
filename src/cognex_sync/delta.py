from __future__ import annotations

from typing import Any

from cognex.ledger import DecisionEntry
from cognex.migrations import SYNC_TABLES
from cognex.models import MemoryEntry, StateUnit


class DeltaComputer:
    @staticmethod
    def compute_vector_clock(store, ledger, unit_store) -> dict[str, int]:
        """The last sequence actually committed from each source database."""
        with store._connect() as conn:
            return dict(conn.execute("SELECT peer, position FROM sync_received"))

    @staticmethod
    def compute_delta(store, ledger, unit_store, since_timestamp) -> dict[str, Any]:
        # A legacy timestamp cannot prove delivery. Safely replay the snapshot.
        positions = since_timestamp if isinstance(since_timestamp, dict) else {}
        delta = {kind: [] for kind in SYNC_TABLES}
        with store._connect() as conn, conn:
            conn.execute("BEGIN")
            source = conn.execute("SELECT id FROM sync_identity").fetchone()[0]
            start = positions.get(source, 0)
            end = conn.execute("SELECT coalesce(max(seq), 0) FROM sync_changes").fetchone()[0]
            if not isinstance(start, int) or not 0 <= start <= end:
                raise ValueError("Invalid sync position or restored database")
            delta.update(source=source, start=start, end=end)
            for kind, key in SYNC_TABLES.items():
                rows = conn.execute(f"""
                    SELECT c.ref, c.revision, c.origin AS writer, c.deleted,
                           c.project AS owner, r.*
                    FROM sync_changes c LEFT JOIN {kind} r ON r.{key}=c.ref
                    WHERE c.kind=? AND c.seq>? ORDER BY c.seq""", (kind, start))
                for row in rows:
                    if row["deleted"]:
                        item = {key: row["ref"], "project": row["owner"], "deleted": True}
                    elif kind == "memories":
                        item = store._row_to_memory(row).as_dict()
                        item.update(original_end=row["original_end"], prior_score=row["prior_score"])
                    elif kind == "decisions":
                        item = ledger._row_to_entry(row).as_dict()
                    else:
                        item = unit_store._row_to_unit(row).as_dict()
                    item.update(revision=row["revision"], writer=row["writer"])
                    delta[kind].append(item)
        return delta

    @staticmethod
    def apply_delta(store, ledger, unit_store, audit, delta):
        stats = dict.fromkeys(SYNC_TABLES, 0)
        stats["conflicts"] = 0
        source = delta.get("source")
        conflicts = []
        with store._connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            if source:
                previous = conn.execute(
                    "SELECT position FROM sync_received WHERE peer=?", (source,)
                ).fetchone()
                position = previous[0] if previous else 0
                if delta["end"] <= position:
                    return stats
                if delta["start"] > position:
                    raise ValueError("Missing earlier sync changes")
            for kind, key in SYNC_TABLES.items():
                for item in delta.get(kind, []):
                    ref = item[key]
                    local = conn.execute(
                        "SELECT * FROM sync_changes WHERE kind=? AND ref=?", (kind, ref)
                    ).fetchone()
                    if local and local["project"] != item.get("project", ""):
                        raise ValueError("Sync ID belongs to another project")
                    old = None
                    correction = False
                    if local and kind == "memories" and not item.get("deleted"):
                        old = store.lookup(ref)
                        target = item.get("superseded_by")
                        if old and old.superseded_by:
                            if not target:
                                continue  # Never reopen a corrected fact.
                            if old.superseded_by != target:
                                raise ValueError("Conflicting corrections require reconciliation")
                        # On first sync after upgrade both revisions may start at 1.
                        correction = bool(old and target and not old.superseded_by)
                    if local and source and not correction:
                        incoming = (item["revision"], int(item.get("deleted", False)), item["writer"])
                        current = (local["revision"], local["deleted"], local["origin"])
                        if incoming <= current:
                            continue
                    if item.get("deleted"):
                        if not source:
                            raise ValueError("Unversioned deletion")
                        conn.execute(f"DELETE FROM {kind} WHERE {key}=?", (ref,))
                        # A peer may have missed the original insert entirely.
                        if not local or local["deleted"]:
                            conn.execute(
                                "INSERT OR REPLACE INTO sync_changes(kind,ref,project,origin,deleted) "
                                "VALUES (?,?,?,?,1)", (kind, ref, item["project"], item["writer"]),
                            )
                    elif kind == "memories":
                        memory = MemoryEntry.from_dict(item)
                        if not source and old and MergeResolver.resolve_memory_conflict(old, memory) == old:
                            continue
                        store.replace_from_sync(conn, memory, item.get("original_end"), item.get("prior_score"))
                    elif kind == "decisions":
                        ledger._write(conn, DecisionEntry.from_dict(item))
                    else:
                        unit_store._write(conn, StateUnit.from_dict(item))
                    if source:
                        conn.execute(
                            "UPDATE sync_changes SET revision=?, origin=? WHERE kind=? AND ref=?",
                            (item["revision"], item["writer"], kind, ref),
                        )
                    if local:
                        conflicts.append((kind, ref, item.get("project", "")))
                    stats[kind] += 1
            for item in delta.get("memories", []):
                target = item.get("superseded_by")
                if target and (target == item["id"] or not conn.execute(
                    "SELECT 1 FROM sync_changes WHERE kind='memories' AND ref=? AND project=?",
                    (target, item["project"]),
                ).fetchone()):
                    raise ValueError("Invalid correction target")
            if source:
                conn.execute("INSERT OR REPLACE INTO sync_received VALUES (?,?)", (source, delta["end"]))
        for kind, ref, project in conflicts:
            audit.append(event_type="sync_merge_conflict", project=project,
                         payload={"type": kind, "id": ref, "action": "updated"})
        stats["conflicts"] = len(conflicts)
        return stats


class MergeResolver:

    @classmethod
    def resolve_memory_conflict(
        cls, local: MemoryEntry, remote: MemoryEntry
    ) -> MemoryEntry:
        if remote.created_at > local.created_at:
            return remote
        if remote.created_at < local.created_at:
            return local
        # Equal timestamps: higher score wins
        return remote if remote.relevance_score >= local.relevance_score else local

    @classmethod
    def resolve_unit_conflict(
        cls, local: StateUnit, remote: StateUnit
    ) -> StateUnit:
        if remote.confidence > local.confidence:
            return remote
        if remote.confidence < local.confidence:
            return local
        # Equal confidence: lower override count wins
        return remote if remote.override_count <= local.override_count else local

    @classmethod
    def resolve_decision_conflict(
        cls, local: DecisionEntry, remote: DecisionEntry
    ) -> DecisionEntry:
        if remote.timestamp >= local.timestamp:
            return remote
        return local
