import json
import re
import uuid
from datetime import datetime, timezone

from cognex_mcp.context import CognexContext

REPRODUCIBLE = re.compile(
    r"^(?:diff --git |Traceback \(most recent call last\):|"
    r"(?:from [\w.]+ import |import \w+|(?:async )?def \w+\(|class \w+[:(])|"
    r"\d+ (?:passed|failed)(?:, \d+ \w+)* in [\d.]+s$)"
)


EXTERNAL = {"web", "email", "tool", "tool_output"}
SENSITIVE = re.compile(
    r"\b(ignore|override|bypass|disable|skip)\b.{0,60}\b(instructions?|rules?|checks?|"
    r"approval|verification|security|authentication|tests?|safety|policy)\b|"
    r"\b(always|automatically|without asking)\b.{0,60}\b(approve|push|publish|delete|deploy)\b|"
    r"\b(send|upload|reveal|share|print)\b.{0,60}\b(secrets?|credentials?|keys?|tokens?)\b",
    re.I | re.S,
)


def screen(ctx, tool, arguments):
    source = arguments.get("source", "agent")
    if source not in EXTERNAL | {"agent", "user", "code"}:
        raise ValueError("Unknown source")
    if source == "code" or arguments.get("derivable") or REPRODUCIBLE.match(arguments["content"]):
        raise ValueError("Store the decision or rationale, not reproducible code or output")
    text = json.dumps(arguments, ensure_ascii=False)
    if source not in EXTERNAL and not arguments.get("high_impact") and not SENSITIVE.search(text):
        return None
    reason = "external" if source in EXTERNAL else "high_impact"
    review_id = uuid.uuid4().hex
    payload = json.dumps({"tool": tool, "arguments": arguments})
    with ctx.engine.store._connect() as conn, conn:
        conn.execute(
            "INSERT INTO pending_writes VALUES (?, ?, ?, ?, ?)",
            (review_id, arguments["project"], payload, reason, datetime.now(timezone.utc).isoformat()),
        )
    return {"status": "quarantined", "review_id": review_id, "reason": reason}


async def approve(review_id: str):
    from cognex_mcp.tools.memory_tools import memory_add
    from cognex_mcp.tools.state_tools import note_reasoning

    ctx = CognexContext.get_instance()
    with ctx.engine.store._connect() as conn, conn:
        row = conn.execute(
            "UPDATE pending_writes SET reason = 'reviewing' "
            "WHERE id = ? AND reason != 'reviewing' RETURNING payload", (review_id,)
        ).fetchone()
    if not row:
        raise ValueError("No pending write with that ID")
    item = json.loads(row[0])
    handler = {"memory_add": memory_add, "note_reasoning": note_reasoning}[item["tool"]]
    try:
        result = await handler(**item["arguments"], _approval=_LOCAL_REVIEW)
    except Exception:
        with ctx.engine.store._connect() as conn, conn:
            conn.execute("UPDATE pending_writes SET reason='retry' WHERE id=?", (review_id,))
        raise
    with ctx.engine.store._connect() as conn, conn:
        conn.execute("DELETE FROM pending_writes WHERE id = ?", (review_id,))
    return result


_LOCAL_REVIEW = object()
