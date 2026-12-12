import asyncio
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@asynccontextmanager
async def open_session(database: Path):
    server = StdioServerParameters(
        command=sys.executable,
        args=[
            "-c",
            "from cognex_mcp.server import main; main()",
            "--db-path",
            str(database),
        ],
    )
    async with stdio_client(server) as streams, ClientSession(*streams) as client:
        await client.initialize()
        yield client


async def main():
    with TemporaryDirectory() as directory:
        database = Path(directory) / "demo.db"
        async with open_session(database) as client:
            saved = await client.call_tool(
                "memory_add",
                {
                    "content": "Use SQLite for the offline build cache. Developers must build on trains.",
                    "memory_type": "decision",
                    "project": "build-tools",
                },
            )
            if saved.model_dump(by_alias=True).get("isError"):
                raise RuntimeError(saved.content)
            source_id = json.loads(saved.content[0].text)["id"]

        async with open_session(database) as client:
            result = await client.call_tool(
                "recall",
                {
                    "query": "offline build cache",
                    "kind": "memory",
                    "filters": {"project": "build-tools"},
                },
            )
            if result.model_dump(by_alias=True).get("isError"):
                raise RuntimeError(result.content)
            hit = json.loads(result.content[0].text)["memories"][0]
            if hit["id"] != source_id:
                raise RuntimeError("Recall returned a different decision")
            print(hit["gist"])
            print(
                f"Source {source_id}, {len(result.model_dump_json(exclude_none=True).encode())} response bytes"
            )


if __name__ == "__main__":
    asyncio.run(main())
