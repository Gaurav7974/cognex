"""Scripted recovery through two MCP processes. No language model or real project data."""

import asyncio
import json
import os
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cognex import __version__
from cognex_mcp.commands import checked, probe

# Component, chosen approach, reason, rejected approach, drawback, setting, next check.
CASES = (
    (
        "invoice retries",
        "queue",
        "durable delivery",
        "worker retries",
        "duplicate charges",
        "retry count",
        "Replay a duplicate invoice.",
    ),
    (
        "schema upgrades",
        "expand and contract",
        "rolling deploys",
        "table rewrite",
        "long locks",
        "lock timeout",
        "Check a rolling downgrade.",
    ),
    (
        "session storage",
        "Redis",
        "shared state",
        "process cache",
        "stale logins",
        "session lifetime",
        "Check logout across replicas.",
    ),
    (
        "audit events",
        "append only log",
        "traceability",
        "overwriting rows",
        "lost history",
        "retention days",
        "Restore an archived event.",
    ),
    (
        "asset delivery",
        "CDN",
        "edge caching",
        "application proxy",
        "extra latency",
        "cache lifetime",
        "Verify asset invalidation.",
    ),
    (
        "image uploads",
        "object storage",
        "direct transfer",
        "database blobs",
        "backup growth",
        "size limit",
        "Upload a file over the limit.",
    ),
    (
        "report exports",
        "background jobs",
        "bounded request time",
        "inline rendering",
        "timeouts",
        "job concurrency",
        "Cancel a queued export.",
    ),
    (
        "webhook processing",
        "event ledger",
        "idempotency",
        "timestamp matching",
        "clock drift",
        "replay window",
        "Send out of order events.",
    ),
)

# Alternate queries deliberately mix terms from the notes with paraphrases.
VARIANTS = {
    "invoice retries": "queue retries",
    "schema upgrades": "database migrations",
    "session storage": "shared state",
    "audit events": "audit history",
    "asset delivery": "cache invalidation",
    "image uploads": "object storage",
    "report exports": "background exports",
    "webhook processing": "duplicate events",
}

PROJECTS = ("atlas", "birch", "cedar")


async def start(client, project, phase):
    session = await checked(
        client,
        "cognex_start_session",
        {"project": project, "session_id": f"{project}-{phase}"},
    )
    context = (
        {"session_handle": session["session_handle"]}
        if "session_handle" in session
        else {}
    )
    return session, context


async def seed(client, project, number):
    _, ctx = await start(client, project, "write")
    expected = []
    for i, (topic, choice, why, alternative, drawback, setting, _) in enumerate(CASES):

        async def note(kind, content):
            return await checked(
                client,
                "note_reasoning",
                {**ctx, "project": project, "kind": kind, "content": content},
            )

        async def save(content, **extra):
            result = await checked(
                client,
                "memory_add",
                {**ctx, "project": project, "content": content, **extra},
            )
            return result["id"]

        decision = f"Use {choice} for {topic} because we need {why}."
        rejected = f"Rejected {alternative} for {topic} because of {drawback}."
        first = await note("decision", decision)
        second = await note("rejection", rejected)
        old = await save(f"{topic} {setting} is 1.")
        update = f"{topic} {setting} is {10 * number + i + 2}."
        current = await save(update, supersedes=old)
        question = await note("question", f"Who owns {topic}?")
        answer = f"The {project} team owns {topic}."
        answer_id = await save(answer)
        resolved = await checked(
            client,
            "question_resolve",
            {"question_id": question["question_id"], "answer_ref": answer_id},
        )
        pending = await note("question", f"Which tests cover {topic}?")
        expected.append(
            {
                "topic": topic,
                "setting": setting,
                "decision": decision,
                "rejected": rejected,
                "choice": first["decision_id"],
                "alternative": second["decision_id"],
                "old": old,
                "current": current,
                "update": update,
                "answer": answer,
                "answer_id": answer_id,
                "closed": question["question_id"],
                "resolved": resolved["status"] == "answered"
                and resolved["answer_ref"] == answer_id,
                "open": pending["question_id"],
            }
        )
    summary = CASES[number][-1]
    await checked(client, "cognex_end_session", {**ctx, "summary": summary})
    return expected, summary


async def recover(client, project, expected, summary):
    session, ctx = await start(client, project, "read")
    previous = session.get("previous_session", {})
    open_ids = {q["id"] for q in session["open_questions"]}
    rows = []

    async def recall(kind, **args):
        result = await checked(
            client,
            "recall",
            {
                **ctx,
                "kind": kind,
                "filters": {"project": project},
                "limit": 5,
                "detail": "full",
                **args,
            },
        )
        hits = result["memories" if kind == "memory" else "decisions"]
        if any(h["project"] != project for h in hits):
            raise RuntimeError("Cross-project result")
        return hits

    for case in expected:
        topic = case["topic"]
        ledger = await recall("decision", query=topic)
        natural = await recall(
            "decision", query=f"Why did we choose this approach for {topic}?"
        )
        variant = await recall("decision", query=VARIANTS[topic])
        facts = await recall("memory", query=f"{topic} {case['setting']}")
        chain = await recall("memory", source_id=case["old"], resolve_current=True)
        answers = await recall("memory", query=f"owns {topic}")
        rows.append(
            {
                "project": project,
                "topic": topic,
                "decision": any(
                    h["id"] == case["choice"] and h["reasoning"] == case["decision"]
                    for h in ledger
                ),
                "alternate_terms": any(h["id"] == case["choice"] for h in variant),
                "natural_question": any(h["id"] == case["choice"] for h in natural),
                "rejection": any(
                    h["id"] == case["alternative"]
                    and h["type"] == "rejection"
                    and case["rejected"] in h["alternatives"]
                    for h in ledger
                ),
                "current_constraint": any(
                    h["id"] == case["current"] and h["content"] == case["update"]
                    for h in facts
                )
                and all(h["id"] != case["old"] for h in facts),
                "old_citation": bool(chain)
                and chain[0]["id"] == case["current"]
                and chain[0]["correction_chain"] == [case["old"], case["current"]],
                "resolved_question": case["resolved"]
                and case["closed"] not in open_ids
                and case["open"] in open_ids
                and any(
                    h["id"] == case["answer_id"] and h["content"] == case["answer"]
                    for h in answers
                ),
            }
        )
    await checked(
        client, "cognex_end_session", {**ctx, "summary": "Finished recovery checks."}
    )
    rows.append(
        {
            "project": project,
            "pending_task": previous.get("summary") == summary
            and previous.get("session_id") == f"{project}-write",
        }
    )
    return rows


async def run():
    with (
        TemporaryDirectory() as folder,
        patch.dict(os.environ, HOME=folder, USERPROFILE=folder),
    ):
        db = Path(folder) / "coding.db"
        async with probe(db) as client:
            histories = {p: await seed(client, p, i) for i, p in enumerate(PROJECTS)}
        rows = []
        async with probe(db) as client:
            for project in PROJECTS:
                rows.extend(await recover(client, project, *histories[project]))
    totals = Counter()
    passed = Counter()
    for row in rows:
        for name, value in row.items():
            if isinstance(value, bool):
                totals[name] += 1
                passed[name] += int(value)
    print(
        json.dumps(
            {"version": __version__, "total": totals, "passed": passed, "cases": rows},
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(run())
