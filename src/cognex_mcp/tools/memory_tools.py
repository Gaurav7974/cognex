
from typing import Any

from cognex import MemoryType, MemoryScope
from cognex_mcp.context import CognexContext
from cognex.review import Approval
from cognex_mcp.policy import screen
from cognex_mcp.sanitizer import (
    sanitize_content,
    sanitize_project,
    sanitize_tags,
    sanitize_query,
)
from cognex_mcp.tools.dispatcher import run_in_thread

# Hard limits - never exceed these
MAX_SEARCH_LIMIT = 50
MAX_CONTEXT_LIMIT = 10
MAX_DECAY_FACTOR_HIGH = 1.0
MAX_DECAY_FACTOR_LOW = 0.0


async def memory_add(
    content: str,
    memory_type: str = "fact",
    scope: str = "private",
    project: str = "",
    tags: list[str] | None = None,
    context: str = "",
    supersedes: str = "",
    valid_from: str = "",
    valid_to: str = "",
    source: str = "agent",
    high_impact: bool = False,
    derivable: bool = False,
    _approval=None,
) -> dict[str, Any]:
    # Sanitize inputs — pass memory_type for per-type length limits (P0.1)
    content = sanitize_content(content, memory_type=memory_type)
    project = sanitize_project(project)
    tags_list = sanitize_tags(tags or [])
    context = sanitize_content(context, memory_type="context")

    if not content:
        raise ValueError("content is required and cannot be empty")

    ctx = CognexContext.get_instance()

    tags_tuple = tuple(tags_list)

    try:
        mem_type = MemoryType[memory_type.upper()]
    except KeyError:
        mem_type = MemoryType.FACT

    try:
        mem_scope = MemoryScope[scope.upper()]
    except KeyError:
        mem_scope = MemoryScope.PRIVATE

    if supersedes and not project:
        raise ValueError("Corrections require an explicit project")
    project = project or ctx.engine.active_project or ctx.default_scope
    reviewed = isinstance(_approval, Approval)
    if not reviewed:
        pending = screen(ctx, "memory_add", {
            "content": content, "context": context, "project": project, "supersedes": supersedes,
            "memory_type": memory_type, "scope": scope, "tags": tags_list, "source": source,
            "valid_from": valid_from, "valid_to": valid_to, "high_impact": high_impact,
            "derivable": derivable,
        })
        if pending:
            return pending
    entry = ctx.engine.add_memory(
        content=content,
        memory_type=mem_type,
        scope=mem_scope,
        project=project,
        tags=tags_tuple,
        context=context,
        supersedes=supersedes,
        valid_from=valid_from,
        valid_to=valid_to,
        origin=f"reviewed:{source}" if reviewed else source,
        trust=0.9 if reviewed else 0.5,
        approval=_approval if reviewed else None,
    )
    node_type = "claim" if mem_type.value in {"fact", "decision", "lesson"} else "evidence"
    ctx.provenance.ensure_node(
        node_type=node_type,
        ref_table="memories",
        ref_id=entry.id,
        project=entry.project,
        session_id=ctx.engine.current_session or "",
    )

    # Establish the first signed baseline on write. Later snapshots are explicit
    # (handoff_create), and verification never advances the baseline.
    if entry.project and ctx.integrity.latest_root(entry.project) is None:
        ctx.integrity.compute_root(entry.project)

    result = {
        "id": entry.id,
        "content": entry.content,
        "type": entry.type.value,
        "scope": entry.scope.value,
        "created_at": entry.created_at.isoformat(),
        "project": entry.project,
        "provenance": entry.origin,
        "trust": entry.trust,
    }

    if not ctx.engine.current_session:
        result["warning"] = "no active session — call cognex_start_session first"

    return result


async def memory_search(
    query: str | None = None,
    memory_type: str | None = None,
    project: str = "",
    scope: str | None = None,
    tags: list[str] | None = None,
    limit: int = 20,
    boost_project: str = "",
    recency_days: int = 0,
) -> dict[str, Any]:
    query = sanitize_query(query or "")
    project = sanitize_project(project)
    boost_project = sanitize_project(boost_project)
    tags_list = sanitize_tags(tags or [])

    limit = min(int(limit), MAX_SEARCH_LIMIT)
    recency_days = max(0, int(recency_days))

    ctx = CognexContext.get_instance()
    tags_tuple = tuple(tags_list)

    mem_type = None
    if memory_type:
        try:
            mem_type = MemoryType[memory_type.upper()]
        except KeyError:
            pass

    mem_scope = None
    if scope:
        try:
            mem_scope = MemoryScope[scope.upper()]
        except KeyError:
            pass

    memories = await run_in_thread(
        ctx.engine.store.search,
        query=query,
        memory_type=mem_type,
        project=project,
        scope=mem_scope,
        tags=tags_tuple,
        limit=limit,
        boost_project=boost_project,
        recency_days=recency_days,
    )

    return {
        "count": len(memories),
        "memories": [
            {
                "id": m.id,
                "content": m.content,
                "type": m.type.value,
                "scope": m.scope.value,
                "project": m.project,
                "tags": list(m.tags),
                "relevance": m.relevance_score,
                "created_at": m.created_at.isoformat(),
            }
            for m in memories
        ],
    }


async def memory_get_context(
    query: str | None = None,
    project: str = "",
    limit: int = 5,
    format: str = "medium",
) -> dict[str, Any]:
    query = sanitize_query(query or "")
    project = sanitize_project(project)

    limit = min(int(limit), MAX_CONTEXT_LIMIT)

    ctx = CognexContext.get_instance()

    memories = await run_in_thread(
        ctx.engine.get_context, query=query, project=project, limit=limit
    )

    search_type = await run_in_thread(ctx.engine.store.get_search_type, query=query)

    # Strip common filler prefixes to compress content
    FILLER_PREFIXES = [
        "User always ",
        "User prefers ",
        "User ",
        "Always ",
        "Never ",
        "All ",
        "The ",
        "Must ",
        "Should ",
    ]

    def strip_filler(text: str) -> str:
        for prefix in FILLER_PREFIXES:
            if text.startswith(prefix):
                return text[len(prefix) :]
        return text

    type_short_map = {
        "preference": "pref",
        "decision": "dec",
        "pattern": "pat",
        "fact": "fact",
        "lesson": "lesson",
    }

    if format == "minimal":
        groups: dict[str, list[str]] = {}
        for m in memories:
            ts = type_short_map.get(m.type.value or "fact", "fact")
            content = strip_filler(m.content)
            words = content.split()[:6]
            phrase = " ".join(words)
            groups.setdefault(ts, []).append(phrase)

        lines: list[str] = []
        for ts, phrases in groups.items():
            lines.append(f"[{ts}] {'; '.join(phrases)}")
        return {
            "context": "\n".join(lines),
            "count": len(memories),
            "search_type": search_type,
        }

    elif format == "medium":
        groups: dict[str, list[str]] = {}
        for m in memories:
            ts = type_short_map.get(m.type.value or "fact", "fact")
            content = strip_filler(m.content)
            groups.setdefault(ts, []).append(content)

        return {
            "memories": groups,
            "count": len(memories),
            "search_type": search_type,
        }

    else:  # full
        return {
            "memories": [
                {
                    "content": m.content,
                    "type": m.type.value,
                    "score": round(m.relevance_score, 2),
                    "tags": list(m.tags),
                    "id": m.id,
                }
                for m in memories
            ],
            "count": len(memories),
            "search_type": search_type,
        }


async def memory_decay(
    factor: float = 0.95,
) -> dict[str, Any]:
    ctx = CognexContext.get_instance()

    if not isinstance(factor, (int, float)):
        raise ValueError(
            f"factor must be a number between 0 and 1, got {type(factor).__name__}"
        )

    factor = float(factor)
    if not (MAX_DECAY_FACTOR_LOW <= factor <= MAX_DECAY_FACTOR_HIGH):
        raise ValueError(f"factor must be between 0 and 1, got {factor}")

    removed_count = ctx.engine.decay_memories(factor=factor)

    return {"decay_factor": factor, "memories_removed": 0, "memories_demoted": removed_count}
