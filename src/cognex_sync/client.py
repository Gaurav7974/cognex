
from __future__ import annotations

import asyncio
import base64
from contextlib import asynccontextmanager
from typing import Any

from cognex.teleport import (
    get_or_create_keys,
    sign_bundle,
)
from cognex_mcp.context import CognexContext

from .delta import DeltaComputer
from .protocol import recv_msg, send_msg


class SyncClient:

    def __init__(self, host: str, port: int = 7474, *, context: CognexContext | None = None) -> None:
        self.host = host
        self.port = port
        self.context = context

    @asynccontextmanager
    async def _connection(self):
        reader, writer = await asyncio.open_connection(self.host, self.port)

        try:
            challenge_msg = await recv_msg(reader)
            if not challenge_msg or challenge_msg.get("type") != "challenge":
                raise RuntimeError("Invalid handshake: challenge missing")

            challenge = challenge_msg["challenge"]

            private_bytes, public_pem = get_or_create_keys()
            signature = sign_bundle(challenge, private_bytes)

            auth_msg = {
                "type": "auth",
                "sync_version": 2,
                "public_key": base64.b64encode(public_pem).decode("utf-8"),
                "signature": base64.b64encode(signature).decode("utf-8"),
            }
            await send_msg(writer, auth_msg)

            status_msg = await recv_msg(reader)
            if not status_msg or not status_msg.get("success"):
                err = (
                    status_msg.get("error")
                    if status_msg
                    else "Authentication failed"
                )
                raise PermissionError(f"Sync connection rejected: {err}")

            if status_msg.get("sync_version") != 2:
                raise RuntimeError("Upgrade both Cognex sync peers to protocol 2")
            yield reader, writer, status_msg["vector_clock"]
        finally:
            writer.close()
            await writer.wait_closed()

    async def pull_and_merge(self) -> dict[str, Any]:
        ctx = self.context or CognexContext.get_instance()
        async with self._connection() as (reader, writer, _):
            clocks = DeltaComputer.compute_vector_clock(ctx.engine.store, ctx.ledger, ctx.unit_store)
            await send_msg(writer, {"type": "get_delta", "since": clocks})
            response = await recv_msg(reader)
            if not response or response.get("type") != "delta":
                raise RuntimeError("Invalid delta response from peer")

            delta = response["delta"]
            peer_clocks = response["vector_clock"]

            stats = DeltaComputer.apply_delta(
                ctx.engine.store, ctx.ledger, ctx.unit_store, ctx.audit, delta
            )
            return {
                "status": "success",
                "stats": stats,
                "peer_clock": peer_clocks,
            }

    async def push(self) -> dict[str, Any]:
        ctx = self.context or CognexContext.get_instance()
        async with self._connection() as (reader, writer, peer_clocks):
            local_delta = DeltaComputer.compute_delta(
                ctx.engine.store, ctx.ledger, ctx.unit_store, peer_clocks
            )

            await send_msg(writer, {"type": "post_delta", "delta": local_delta})

            response = await recv_msg(reader)
            if not response or response.get("type") != "status" or not response.get("success"):
                err = response.get("error") if response else "Unknown error"
                raise RuntimeError(f"Sync push rejected by peer: {err}")

            return {
                "status": "success",
                "stats": response.get("stats", {}),
                "peer_clock": response.get("vector_clock"),
            }
