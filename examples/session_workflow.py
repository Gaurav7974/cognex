"""Recover a decision and unfinished work across two independent MCP processes."""

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fresh_session import open_session


async def call(client, tool, arguments):
    result = await client.call_tool(tool, arguments)
    if result.model_dump(by_alias=True).get("isError"):
        raise RuntimeError(result.content)
    return json.loads(result.content[0].text)


async def start(client, session_id):
    session = await call(
        client,
        "cognex_start_session",
        {"project": "payments", "session_id": session_id},
    )
    context = {}
    if "session_handle" in session:
        context["session_handle"] = session["session_handle"]
    return session, context


async def main():
    with TemporaryDirectory() as directory:
        database = Path(directory) / "sessions.db"
        async with open_session(database) as client:
            _, context = await start(client, "first")
            saved = await call(
                client,
                "memory_add",
                {
                    **context,
                    "project": "payments",
                    "content": "The queue owns invoice retries.",
                    "context": "A second retry in the worker could duplicate a charge.",
                    "memory_type": "decision",
                },
            )
            print("Saved", saved["id"])
            await call(
                client,
                "cognex_end_session",
                {**context, "summary": "Test duplicate deliveries."},
            )

        async with open_session(database) as client:
            session, context = await start(client, "second")
            result = await call(
                client,
                "recall",
                {
                    **context,
                    "kind": "memory",
                    "query": "invoice retries",
                    "filters": {"project": "payments"},
                    "detail": "full",
                },
            )
            hit = result["memories"][0]
            if hit["id"] != saved["id"]:
                raise RuntimeError("Unexpected source after restart")
            print("Recovered", hit["id"], "in", hit["project"])
            print("Decision:", hit["content"])
            print("Reason:", hit["context"])
            print("Next:", session["previous_session"]["summary"])
            await call(
                client,
                "cognex_end_session",
                {**context, "summary": "Confirmed the retry decision."},
            )


if __name__ == "__main__":
    asyncio.run(main())
