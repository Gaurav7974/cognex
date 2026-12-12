from __future__ import annotations
import re
from itertools import zip_longest
from typing import Any
from cognex_mcp.context import CognexContext
from cognex_mcp.sanitizer import sanitize_project, sanitize_query, sanitize_tags
from cognex_mcp.tools.dispatcher import run_in_thread

MAX_RECALL_LIMIT = 50
DEFAULT_RECALL_LIMIT = 8


async def recall(
    query: str = "",
    kind: str = "all",
    detail: str = "snippets",
    filters: dict[str, Any] | None = None,
    limit: int = DEFAULT_RECALL_LIMIT,
    source_id: str = "",
) -> dict[str, Any]:
    query = sanitize_query(query) if query else ""
    filters = filters or {}
    project = sanitize_project(filters.get("project", ""))
    type_filter = filters.get("type", "")
    tags = sanitize_tags(filters.get("tags", []))
    limit = min(max(1, int(limit)), MAX_RECALL_LIMIT)
    if detail not in ("ids", "snippets", "full"):
        detail = "snippets"
    if kind not in ("all", "memory", "unit", "decision"):
        raise ValueError("Unknown recall kind")
    ctx = CognexContext.get_instance()
    project = project or ctx.engine.active_project
    results: dict[str, list[dict]] = {"memory": [], "unit": [], "decision": []}
    if source_id:
        if kind not in results:
            raise ValueError("Exact lookup requires kind memory, unit, or decision")
        if query or type_filter or tags:
            raise ValueError("Exact lookup accepts only a project filter")
        if kind == "memory":
            entry = await run_in_thread(ctx.engine.store.lookup, source_id, project)
            if entry:
                results[kind] = _format_memories([entry], detail)
        elif kind == "unit":
            unit = await run_in_thread(ctx.unit_store.get, source_id)
            if unit and (not project or unit.project == project):
                results[kind] = _format_units([unit], detail)
        else:
            decision = await run_in_thread(ctx.ledger.get, source_id)
            if decision and (not project or decision.project == project):
                results[kind] = _format_decisions([decision], detail)
        return _format_recall(results, kind, detail, limit)
    if kind in ("memory", "all"):
        results["memory"] = await _recall_memory(
            ctx, query, project, type_filter, tags, detail, limit
        )
    if kind in ("unit", "all"):
        results["unit"] = await _recall_unit(
            ctx, query, project, type_filter, detail, limit
        )
    if kind in ("decision", "all"):
        results["decision"] = await _recall_decision(ctx, query, project, detail, limit)
    return _format_recall(results, kind, detail, limit)


async def _recall_memory(
    ctx: CognexContext,
    query: str,
    project: str,
    type_filter: str,
    tags: list[str],
    detail: str,
    limit: int,
) -> list[dict]:
    from cognex import MemoryType

    mem_type = None
    if type_filter:
        try:
            mem_type = MemoryType[type_filter.upper()]
        except KeyError:
            pass
    memories = await run_in_thread(
        ctx.engine.store.search,
        query=query,
        memory_type=mem_type,
        project=project,
        tags=tuple(tags),
        limit=limit,
    )
    return _format_memories(memories, detail, query)


async def _recall_unit(
    ctx: CognexContext,
    query: str,
    project: str,
    type_filter: str,
    detail: str,
    limit: int,
) -> list[dict]:
    units = await run_in_thread(
        ctx.unit_store.search,
        query=query,
        project=project,
        unit_type=type_filter or None,
        limit=limit,
    )
    return _format_units(units, detail, query)


async def _recall_decision(
    ctx: CognexContext, query: str, project: str, detail: str, limit: int
) -> list[dict]:
    decisions = await run_in_thread(
        ctx.ledger.find_similar, context_query=query, project=project, limit=limit
    )
    return _format_decisions(decisions, detail, query)


def _format_memories(memories: list, detail: str, query: str = "") -> list[dict]:
    results: list[dict] = []
    for m in memories:
        score = m.relevance_score
        entry: dict[str, Any] = {
            "id": m.id,
            "type": m.type.value,
            "score": round(score, 4),
            "date": m.created_at.isoformat(),
        }
        if m.superseded_by:
            entry["superseded_by"] = m.superseded_by
        if detail == "snippets":
            entry["gist"] = _passage(
                " ".join(filter(None, (m.content, m.context))), query, 120
            )
            entry["project"] = m.project
            entry["tags"] = list(m.tags)[:5]
        elif detail == "full":
            entry["content"] = m.content
            entry["context"] = m.context
            entry["scope"] = m.scope.value
            entry["project"] = m.project
            entry["tags"] = list(m.tags)
            entry["access_count"] = m.access_count
        results.append(entry)
    return results


def _format_units(units: list, detail: str, query: str = "") -> list[dict]:
    results: list[dict] = []
    for u in units:
        entry: dict[str, Any] = {
            "id": u.unit_id,
            "type": u.unit_type,
            "score": round(getattr(u, "confidence", 1.0), 4),
            "date": u.created_at.isoformat(),
            "project": u.project,
            "epistemic_status": u.epistemic_status,
            "override_count": u.override_count,
        }
        if u.last_verified:
            entry["last_verified"] = u.last_verified.isoformat()
        if u.staleness_deadline:
            entry["staleness_deadline"] = u.staleness_deadline.isoformat()
        if detail == "snippets":
            entry["gist"] = _passage(
                " ".join(filter(None, (u.content, u.rationale))), query, 120
            )
        elif detail == "full":
            entry["content"] = u.content
            entry["rationale"] = getattr(u, "rationale", "")
            entry["scope"] = getattr(u, "scope", "")
        results.append(entry)
    return results


def _format_decisions(decisions: list, detail: str, query: str = "") -> list[dict]:
    results: list[dict] = []
    for d in decisions:
        entry: dict[str, Any] = {
            "id": d.id,
            "type": "decision",
            "score": round(1.0 if d.outcome_success else 0.5, 4),
            "date": d.timestamp.isoformat(),
            "project": d.project,
            "outcome_success": d.outcome_success,
        }
        rejected = d.tool_used == "note_reasoning" and bool(d.alternatives)
        if rejected:
            entry["type"] = "rejection"
        if detail == "snippets":
            entry["gist"] = _passage(
                " ".join(filter(None, (*d.alternatives, d.reasoning, d.context, d.tool_used))),
                query,
                120,
            )
        elif detail == "full":
            entry["alternatives"] = list(d.alternatives)
            entry["tool_used"] = d.tool_used
            entry["reasoning"] = d.reasoning
            entry["context"] = d.context
            entry["outcome"] = d.outcome
            entry["outcome_success"] = d.outcome_success
        results.append(entry)
    return results


def _passage(text: str, query: str, width: int) -> str:
    if len(text) <= width:
        return text
    terms = {word.casefold() for word in re.findall(r"\w+", query)}
    matches = [
        m.start() for m in re.finditer(r"\w+", text) if m.group().casefold() in terms
    ]
    start = 0
    right = 0
    best = 0
    for left, offset in enumerate(matches):
        while right < len(matches) and matches[right] < offset + width - 2:
            right += 1
        if right - left > best:
            best = right - left
            start = min(offset, len(text) - width + 1)
    end = start + width - int(start > 0)
    if end < len(text):
        end -= 1
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


def _format_recall(results: dict, kind: str, detail: str, limit: int) -> dict[str, Any]:
    for source, hits in results.items():
        for rank, hit in enumerate(hits, start=1):
            hit["kind"] = source
            hit["rank"] = rank
    ranked = [hit for group in zip_longest(*results.values()) for hit in group if hit]
    key = {
        "all": "results",
        "memory": "memories",
        "unit": "units",
        "decision": "decisions",
    }[kind]
    return {
        "count": min(len(ranked), limit),
        "total_found": len(ranked),
        "detail": detail,
        key: ranked[:limit],
    }
