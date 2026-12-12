"""Estimate returned text tokens from one small local MCP session."""

import asyncio
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cognex_mcp.commands import probe


async def measure(db):
    sizes = {}
    async with probe(db) as client:

        async def call(name, **args):
            result = await client.call_tool(name, args)
            text = result.content[0].text
            if result.model_dump(by_alias=True).get("isError"):
                raise RuntimeError(text)
            sizes.setdefault(name, []).append(len(text.encode("utf-8")))
            return json.loads(text)

        project = "payments"
        session = await call("cognex_start_session", project=project, session_id="cost")
        ctx = (
            {"session_handle": session["session_handle"]}
            if "session_handle" in session
            else {}
        )
        question = await call(
            "note_reasoning",
            **ctx,
            project=project,
            kind="question",
            content="Who owns invoice retries?",
        )
        saved = await call(
            "memory_add",
            **ctx,
            project=project,
            content="The queue owns invoice retries to prevent duplicate charges.",
        )
        await call(
            "question_resolve",
            question_id=question["question_id"],
            answer_ref=saved["id"],
        )
        for detail in ("ids", "snippets", "full"):
            await call(
                "recall",
                **ctx,
                filters={"project": project},
                kind="memory",
                detail=detail,
                query="invoice retries",
                limit=1,
            )
        handoff = await call(
            "handoff_create", project=project, goal_stack=["Test duplicate deliveries"]
        )
        result = await call("handoff_resume", manifest_json=handoff["serialized"])
        if result["status"] != "ready":
            raise RuntimeError("Handoff verification failed")
        await call("cognex_end_session", **ctx, summary="Test duplicate deliveries.")
    return {
        name: {"bytes": values, "estimated_tokens": [(v + 3) // 4 for v in values]}
        for name, values in sizes.items()
    }


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        patch.dict(os.environ, HOME=folder, USERPROFILE=folder),
    ):
        print(json.dumps(asyncio.run(measure(Path(folder) / "cost.db")), indent=2))
