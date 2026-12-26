import asyncio
import json
import logging
from collections import defaultdict

from fastapi import WebSocket

from app.core.config import settings

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages local WebSocket connections keyed by Redis pub/sub channel."""

    def __init__(self) -> None:
        self._channels: dict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, channel: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._channels[channel].add(websocket)

    async def disconnect(self, channel: str, websocket: WebSocket) -> None:
        async with self._lock:
            conns = self._channels.get(channel)
            if conns:
                conns.discard(websocket)
                if not conns:
                    self._channels.pop(channel, None)

    async def broadcast_local(self, channel: str, message: str) -> None:
        async with self._lock:
            targets = list(self._channels.get(channel, ()))
        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                conns = self._channels.get(channel)
                if conns:
                    for ws in dead:
                        conns.discard(ws)


ws_manager = ConnectionManager()


async def redis_pubsub_listener() -> None:
    """Background task bridging Redis pub/sub events to connected WebSockets across workers."""
    import redis.asyncio as aioredis

    while True:
        client = None
        pubsub = None
        try:
            client = aioredis.from_url(settings.redis_url, decode_responses=True)
            pubsub = client.pubsub()
            await pubsub.psubscribe("org:*", "display:*")
            async for message in pubsub.listen():
                if message.get("type") != "pmessage":
                    continue
                channel = message.get("channel")
                data = message.get("data")
                if isinstance(channel, str) and isinstance(data, str):
                    await ws_manager.broadcast_local(channel, data)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.debug("WebSocket Redis listener retrying: %s", exc)
            await asyncio.sleep(3)
        finally:
            if pubsub:
                try:
                    await pubsub.close()
                except Exception:
                    pass
            if client:
                try:
                    await client.aclose()
                except Exception:
                    pass


def format_ws_event(event_type: str, data: dict) -> str:
    return json.dumps({"type": event_type, "data": data}, default=str)
