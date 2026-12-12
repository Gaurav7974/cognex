from __future__ import annotations
import json
import re
from collections import deque
from datetime import datetime, timezone
from itertools import zip_longest
from typing import Any
from cognex.evidence import search_evidence, term_coverage
from cognex_mcp.context import CognexContext
from cognex_mcp.sanitizer import sanitize_project, sanitize_query, sanitize_tags
from cognex_mcp.tools.dispatcher import run_in_thread

MAX_RECALL_LIMIT = 50
DEFAULT_RECALL_LIMIT = 8
RESULT_KEYS = {"all": "results", "memory": "memories", "unit": "units", "decision": "decisions"}


async def recall(
    query: str = "",
    kind: str = "all",
    detail: str = "snippets",
    filters: dict[str, Any] | None = None,
    limit: int = DEFAULT_RECALL_LIMIT,
    source_id: str = "",
    resolve_current: bool = False,
    valid_at: str = "",
    known_at: str = "",
    max_tokens: int | None = None,
    evidence: bool = False,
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
    project = project or ctx.engine.active_project or ctx.default_scope
    if evidence and (not project or kind != "memory" or not query or source_id):
        raise ValueError("Evidence search requires a project, kind=memory and a query without source_id")
    if resolve_current and (not source_id or kind != "memory"):
        raise ValueError("Resolving a citation requires kind=memory and source_id")
    if (valid_at or known_at) and (kind != "memory" or source_id):
        raise ValueError("Time filters require kind=memory search")
    if max_tokens is not None and max_tokens < 64:
        raise ValueError("Minimum budget is 64 estimated tokens")
    records = {"memory": [], "unit": [], "decision": []}
    chain = []
    if source_id:
        if kind not in records or query or type_filter or tags:
            raise ValueError("Use an exact kind and only a project filter for source_id")
        if resolve_current:
            entry, chain = await run_in_thread(ctx.engine.store.resolve, source_id, project)
        elif kind == "memory":
            entry = await run_in_thread(ctx.engine.store.lookup, source_id, project)
        elif kind == "unit":
            entry = await run_in_thread(ctx.unit_store.get, source_id)
        else:
            entry = await run_in_thread(ctx.ledger.get, source_id)
        if entry and (not project or entry.project == project):
            records[kind].append(entry)
    else:
        from cognex import MemoryType

        if kind in ("memory", "all"):
            if not type_filter or type_filter.lower() in {t.value for t in MemoryType}:
                options = dict(
                    query=query, project=project, tags=tuple(tags),
                    memory_type=MemoryType(type_filter.lower()) if type_filter else None,
                    limit=limit, valid_at=valid_at, known_at=known_at,
                )
                if evidence:
                    records["memory"] = await run_in_thread(search_evidence, ctx.engine.store, **options)
                else:
                    records["memory"] = await run_in_thread(ctx.engine.store.search, **options)
        if kind in ("unit", "all") and not tags:
            records["unit"] = await run_in_thread(
                ctx.unit_store.search, query=query, project=project,
                unit_type=type_filter or None, limit=limit,
            )
        if kind in ("decision", "all") and not tags and type_filter in ("", "decision"):
            records["decision"] = await run_in_thread(
                ctx.ledger.find_similar, context_query=query, project=project, limit=limit,
            )

    def render(level):
        results = {
            "memory": _format_memories(records["memory"], level, query),
            "unit": _format_units(records["unit"], level, query),
            "decision": _format_decisions(records["decision"], level, query),
        }
        if chain:
            results["memory"][0]["correction_chain"] = chain
        return _format_recall(results, kind, level, limit)

    response = render(detail)
    full_bytes = len(encode(response if detail == "full" else render("full")))
    hits = response[RESULT_KEYS[kind]]
    if evidence:
        # Reserve the longest coverage label before packing.
        response["term_coverage"] = "ids_only" if detail == "ids" else "partial"
    if max_tokens is not None:
        _fit_budget(response, RESULT_KEYS[kind], query, 4 * max_tokens)
    if evidence:
        response["term_coverage"] = term_coverage(query, hits)
    ids = [hit["id"] for hit in hits if hit["kind"] == "memory"]
    await run_in_thread(_record_usage, ctx, project, full_bytes, len(encode(response)), ids)
    return response


def encode(value: dict) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str).encode()


def _fit_budget(response: dict, key: str, query: str, budget: int) -> None:
    """Reserve a short passage per ranked hit, then expand in rank order."""
    if len(encode(response)) <= budget:
        return
    hits = response[key]
    response.update(count=0, budget_limited=True)
    candidates = hits.copy()
    hits.clear()
    used = len(encode(response))
    if used > budget:
        raise ValueError("Recall metadata exceeds the requested budget")
    for rank, hit in enumerate(candidates, 1):
        short = hit
        if "gist" in hit:
            short = {**hit, "gist": _passage(hit["gist"], query, 40)}
        # The empty array brackets are already counted. Charge commas and count digits.
        cost = len(encode(short)) + int(rank > 1) + len(str(rank)) - len(str(rank - 1))
        if used + cost > budget:
            break
        hits.append(short)
        used += cost
    response["count"] = len(hits)
    for i, hit in enumerate(hits):
        if hit is candidates[i]:
            continue
        extra = len(encode(candidates[i])) - len(encode(hit))
        if used + extra <= budget:
            hits[i] = candidates[i]
            used += extra


def _record_usage(ctx, project, full_bytes, returned_bytes, ids):
    now = datetime.now(timezone.utc).isoformat()
    with ctx.engine.store._connect() as conn, conn:
        conn.execute(
            """INSERT INTO memory_stats VALUES (?, 1, ?, ?)
               ON CONFLICT(project) DO UPDATE SET calls = calls + 1,
               full_bytes = full_bytes + excluded.full_bytes,
               returned_bytes = returned_bytes + excluded.returned_bytes""",
            (project, full_bytes, returned_bytes),
        )
        conn.executemany(
            "UPDATE memories SET access_count = access_count + 1, last_accessed = ? WHERE id = ?",
            [(now, mid) for mid in ids],
        )


def memory_stats(project: str = "") -> dict:
    ctx = CognexContext.get_instance()
    scope = sanitize_project(project) or ctx.engine.active_project or ctx.default_scope
    with ctx.engine.store._connect() as conn:
        row = conn.execute("SELECT * FROM memory_stats WHERE project = ?", (scope,)).fetchone()
    full = row["full_bytes"] if row else 0
    returned = row["returned_bytes"] if row else 0
    return {"project": scope, "calls": row["calls"] if row else 0, "full_bytes": full,
            "returned_bytes": returned, "estimated_tokens_saved": (full - returned) // 4}


def _format_memories(memories: list, detail: str, query: str = "") -> list[dict]:
    results: list[dict] = []
    for m in memories:
        score = m.relevance_score
        entry: dict[str, Any] = {
            "id": m.id,
            "type": m.type.value,
            "score": round(score, 4),
            "date": m.created_at.isoformat(),
            "recorded_at": m.recorded_at,
            "valid_from": m.valid_from,
            "provenance": m.origin,
            "trust": m.trust,
        }
        if m.valid_to:
            entry["valid_to"] = m.valid_to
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


def _origin(tags, fallback):
    return next((tag[7:] for tag in tags if tag.startswith("origin:")), fallback)


def _format_units(units: list, detail: str, query: str = "") -> list[dict]:
    results: list[dict] = []
    for u in units:
        entry: dict[str, Any] = {
            "id": u.unit_id,
            "type": u.unit_type,
            "score": round(getattr(u, "confidence", 1.0), 4),
            "date": u.created_at.isoformat(),
            "project": u.project,
            "provenance": _origin(u.tags, "unit:" + u.session_id),
            "trust": 0.3 if u.epistemic_status == "assumed" else 0.5,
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
            "provenance": _origin(d.tags, "ledger:" + d.tool_used),
            "trust": {True: 0.8, False: 0.2, None: 0.5}[d.outcome_success],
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
    # Prefer coverage of distinct query terms over a run of one repeated word.
    window = deque()
    start = 0
    best = (0, 0)
    counts = {}
    for match in re.finditer(r"\w+", text):
        word = match.group().casefold()
        if word not in terms:
            continue
        window.append((match.start(), word))
        counts[word] = counts.get(word, 0) + 1
        while window:
            first, term = window[0]
            span = match.end() - first
            if span <= width - 2 and counts[term] == 1:
                break
            counts[term] -= 1
            if not counts[term]:
                del counts[term]
            window.popleft()
        if not window:
            continue
        if (len(counts), -span) > best:
            best = (len(counts), -span)
            # Leave room for qualifiers such as "do not" before the match.
            spare = width - 2 - span
            start = max(0, first - min(spare, width // 3))
            start = min(start, len(text) - width + 1)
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
    key = RESULT_KEYS[kind]
    return {
        "count": min(len(ranked), limit),
        "total_found": len(ranked),
        "detail": detail,
        key: ranked[:limit],
    }
