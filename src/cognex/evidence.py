"""Select complementary sources from a scoped, FTS-ranked candidate pool."""

from __future__ import annotations

from .models import MemoryEntry
from .store import MemoryStore, _FILLER, _terms


def search_evidence(
    store: MemoryStore, query: str, limit: int, **filters
) -> list[MemoryEntry]:
    """Expand once through explicit replies under the original read filters."""
    terms = [term for term in _terms(query) if term not in _FILLER]
    if not terms:
        return []
    pool = store.search(query=" ".join(terms), limit=min(50, 4 * limit), **filters)
    # A scoped prefix search for api-7 can also return api-70.
    identifiers = {t for t in terms if not t.isalnum()}
    if identifiers:
        pool = [
            m for m in pool
            if identifiers.intersection(_terms(" ".join((m.content, m.context, *m.tags))))
        ]
    ranked = rank_evidence(query, pool, limit)
    if len(ranked) >= limit or not ranked:
        return ranked

    # At most one reply per leading source. Row order is not a conversation.
    parents = tuple(m.id for m in ranked[:2])
    replies = store.search(reply_to=parents, limit=8, **filters)
    if not replies:
        return ranked
    # Expand only after preserving the ranked evidence within the result budget.
    chosen = list(ranked)
    for parent in parents:
        for reply in replies:
            if f"reply-{parent}" in reply.tags and reply not in chosen:
                chosen.append(reply)
                break
    return chosen[:limit]


def term_coverage(query: str, hits: list[dict]) -> str:
    """Measure only text disclosed to the caller, after packing."""
    if not hits:
        return "none"
    if "gist" not in hits[0] and "content" not in hits[0]:
        return "ids_only"
    terms = set(_terms(query)) - _FILLER
    found = set()
    for hit in hits:
        text = hit.get("gist") or " ".join((hit.get("content", ""), hit.get("context", "")))
        found.update(terms.intersection(_terms(text)))
    if not found:
        return "none"
    return "all" if found == terms else "partial"


def rank_evidence(
    query: str, candidates: list[MemoryEntry], limit: int
) -> list[MemoryEntry]:
    """Cover distinct parts of the question while retaining lexical tie order."""
    if limit <= 0:
        return []
    terms = set(_terms(query))
    if len(terms) < 2 or len(candidates) < 2:
        return candidates[:limit]

    # Match whole identifiers, so api-7 cannot borrow relevance from api-70.
    identifiers = {t for t in terms if not t.isalpha() and not t.isdecimal()}
    matches = []
    for entry in candidates:
        words = _terms(" ".join((entry.content, entry.context, *entry.tags)))
        matches.append(terms.intersection(words))

    # Anchor on the best exact match, falling back to the original FTS leader.
    pool = list(range(len(candidates)))

    def anchor(i: int) -> tuple[int, bool, bool]:
        named = any(tag.startswith("speaker-") and tag[8:].casefold() in terms
                    for tag in candidates[i].tags)
        return len(matches[i] & identifiers), matches[i] == terms, named

    first = max(pool, key=anchor)
    pool.remove(first)
    selected = [candidates[first]]
    covered = matches[first].copy()

    def priority(i: int) -> tuple[int, bool]:
        # Prefer a fact sharing a term with selected evidence when two
        # candidates contribute the same number of new terms.
        return len(matches[i] - covered), bool(matches[i] & covered)

    while pool and len(selected) < limit and covered != terms:
        best = max(pool, key=priority)
        if matches[best] <= covered:
            break
        pool.remove(best)
        selected.append(candidates[best])
        covered.update(matches[best])

    selected.extend(candidates[i] for i in pool[:limit - len(selected)])
    return selected
