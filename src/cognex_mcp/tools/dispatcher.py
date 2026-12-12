
from __future__ import annotations

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Any, Callable

# Thread pool for synchronous DB operations
_db_workers = max(4, int(os.getenv("COGNEX_DB_WORKERS", "8")))
_db_executor = ThreadPoolExecutor(
    max_workers=_db_workers, thread_name_prefix="cognex-db"
)

_max_queued = max(1, int(os.getenv("COGNEX_MAX_QUEUED", "12")))
_semaphore = asyncio.Semaphore(_max_queued)


async def run_in_thread(func: Callable, *args, **kwargs) -> Any:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_db_executor, partial(func, *args, **kwargs))


from cognex_mcp.tools.core_tools import cognex_start_session, cognex_end_session
from cognex_mcp.tools.memory_tools import memory_add
from cognex_mcp.tools.recall_tools import recall
from cognex_mcp.tools.state_tools import handoff_create, handoff_resume, note_reasoning, question_resolve


TOOL_HANDLERS: dict[str, Callable] = {
    "cognex_start_session": cognex_start_session,
    "cognex_end_session": cognex_end_session,
    "memory_add": memory_add,
    "recall": recall,
    "note_reasoning": note_reasoning,
    "question_resolve": question_resolve,
    "handoff_create": handoff_create,
    "handoff_resume": handoff_resume,
}


async def handle_tool_call(tool_name: str, arguments: dict[str, Any] | None) -> Any:
    arguments = arguments or {}
    if tool_name not in TOOL_HANDLERS:
        raise ValueError(f"Unknown tool: {tool_name!r}. Call list_tools to see available tools.")

    handler = TOOL_HANDLERS[tool_name]

    async with _semaphore:
        try:
            return await asyncio.wait_for(handler(**arguments), timeout=25.0)
        except asyncio.TimeoutError:
            raise ValueError(
                f"Tool {tool_name!r} timed out after 25 s. "
                "This may indicate database lock contention from concurrent access."
            )
