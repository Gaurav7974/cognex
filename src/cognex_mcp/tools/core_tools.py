
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from cognex.maintenance import digest
from cognex.models import SessionSnapshot

from cognex_mcp.context import CognexContext
from cognex_mcp.tools.dispatcher import run_in_thread
from cognex_mcp.sanitizer import sanitize_project
from cognex_mcp.policy import SENSITIVE


async def cognex_start_session(
    session_id: str,
    project: str = "",
    _explicit: bool = False,
) -> dict[str, Any]:
    if not session_id:
        raise ValueError("session_id is required")

    ctx = CognexContext.get_instance()
    project = sanitize_project(project or ctx.configured_project)
    if _explicit:
        if not project:
            raise ValueError("Stateless sessions require a project")
        handle = uuid4().hex
        memories = await run_in_thread(ctx.engine.retriever.get_session_context, project=project)
        with ctx.engine.store._connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            if ctx.engine.store.get_session(session_id):
                raise ValueError("Session ID already used")
            inserted = conn.execute(
                "INSERT OR IGNORE INTO agent_sessions VALUES (?, ?, ?, ?)",
                (handle, session_id, project, datetime.now(timezone.utc).isoformat()),
            )
            if not inserted.rowcount:
                raise ValueError("Session ID already active")
    else:
        memories = await run_in_thread(
            ctx.engine.start_session, session_id=session_id, project=project
        )

    # Audit log (direct call - AuditLog is thread-safe)
    ctx.audit.append(
        event_type="session_start",
        session_id=session_id,
        project=project,
        agent_id=None,
        payload={"project": project, "session_id": session_id},
    )

    # Session arc integration (P3.2)
    from cognex.arcs import SessionArcManager
    arc_info = await run_in_thread(
        SessionArcManager.get_active_arc, project=project, store=ctx.engine.store
    )

    result = {
        "session_id": session_id,
        "project": project,
        "context_memories": [
            {"id": m.id, "content": m.content[:240], "truncated": len(m.content) > 240,
             "type": m.type.value, "tags": list(m.tags), "trust": m.trust, "provenance": m.origin}
            for m in memories
        ],
    }
    if _explicit:
        result["session_handle"] = handle
    if project:
        result["digest"] = digest(ctx.engine.store, project)
        recent = await run_in_thread(ctx.engine.store.get_sessions, project, 1)
        if recent:
            last = recent[0]
            result["previous_session"] = {
                "session_id": last.session_id,
                "summary": last.summary[:1500],
                "key_decisions": list(last.key_decisions[:10]),
                "started_at": last.started_at.isoformat(),
            }
        with ctx.engine.store._connect() as conn:
            questions = conn.execute(
                "SELECT question_id, content FROM open_questions WHERE project = ? "
                "AND status = 'open' ORDER BY created_at DESC LIMIT 10", (project,)
            ).fetchall()
        result["open_questions"] = [
            {"id": row["question_id"], "content": row["content"][:240]} for row in questions
        ]
    if arc_info:
        result["active_arc"] = arc_info
    return result


async def cognex_end_session(
    summary: str = "",
    key_decisions: list[str] | None = None,
    tools_used: list[str] | None = None,
    errors: list[str] | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    session_handle: str = "",
) -> dict[str, Any]:
    ctx = CognexContext.get_instance()
    if SENSITIVE.search(" ".join([summary, *(key_decisions or []), *(errors or [])])):
        raise ValueError("Submit sensitive instructions as a high-impact memory for local review")
    fields = dict(
        summary=summary,
        key_decisions=tuple(key_decisions or []),
        tools_used=tuple(tools_used or []),
        errors=tuple(errors or []),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )

    if session_handle:
        store = ctx.engine.store
        with store._connect() as conn, conn:
            row = conn.execute(
                "DELETE FROM agent_sessions WHERE handle = ? RETURNING *", (session_handle,)
            ).fetchone()
            if not row:
                raise ValueError("Unknown or closed session handle")
            fields["errors_encountered"] = fields.pop("errors")
            snapshot = SessionSnapshot(
                session_id=row["session_id"], project=row["project"],
                started_at=datetime.fromisoformat(row["started_at"]),
                ended_at=datetime.now(timezone.utc), **fields,
            )
            store.save_session(snapshot)
    else:
        snapshot = ctx.engine.end_session(**fields)

    ctx.audit.append(
        event_type="session_end",
        session_id=snapshot.session_id,
        project=snapshot.project,
        agent_id=None,
        payload={"session_id": snapshot.session_id, "summary": summary},
    )

    return {
        "session_id": snapshot.session_id,
        "summary": snapshot.summary,
        "key_decisions": list(snapshot.key_decisions),
        "tools_used": list(snapshot.tools_used),
        "input_tokens": snapshot.input_tokens,
        "output_tokens": snapshot.output_tokens,
        "started_at": snapshot.started_at.isoformat(),
        "ended_at": snapshot.ended_at.isoformat() if snapshot.ended_at else None,
    }


async def cognex_process_transcript(
    transcript: str,
    session_id: str | None = None,
    project: str | None = None,
    context: str = "",
) -> dict[str, Any]:
    ctx = CognexContext.get_instance()

    result = await run_in_thread(
        ctx.engine.process_transcript,
        transcript=transcript,
        session_id=session_id,
        project=project,
        context=context,
    )

    return {
        "extracted_count": result.count,
        "memories": [
            {"id": m.id, "content": m.content[:240], "truncated": len(m.content) > 240, "type": m.type.value}
            for m in result.memories
        ],
    }


async def cognex_report() -> dict[str, Any]:
    ctx = CognexContext.get_instance()
    report = ctx.engine.report()

    return {
        "total_memories": report.total_memories,
        "total_sessions": report.total_sessions,
        "memories_by_type": report.memories_by_type,
        "top_projects": report.top_projects,
        "oldest_memory_age_days": report.oldest_memory_age_days,
        "newest_memory_age_days": report.newest_memory_age_days,
        "text": report.as_text(),
    }
