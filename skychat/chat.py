import asyncio
from collections import deque

from fastapi import WebSocket

from .models import ChatMessage, ServerEvent


class ChatHub:
    def __init__(self, max_messages: int = 200) -> None:
        self._messages: deque[ChatMessage] = deque(maxlen=max_messages)
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._clients.add(websocket)
            history = list(self._messages)
        await websocket.send_json(ServerEvent(type="history", messages=history).model_dump(mode="json"))

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(websocket)

    async def publish(self, message: ChatMessage) -> None:
        async with self._lock:
            self._messages.append(message)
            clients = list(self._clients)
        event = ServerEvent(type="message", message=message).model_dump(mode="json")
        for client in clients:
            try:
                await client.send_json(event)
            except Exception:
                await self.disconnect(client)

    async def status(self, text: str) -> None:
        async with self._lock:
            clients = list(self._clients)
        event = ServerEvent(type="status", status=text).model_dump(mode="json")
        for client in clients:
            try:
                await client.send_json(event)
            except Exception:
                await self.disconnect(client)

    def history(self) -> list[ChatMessage]:
        return list(self._messages)

