from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    text: str = Field(min_length=1, max_length=500)
    author: Literal["player", "game"] = "player"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ClientMessage(BaseModel):
    type: Literal["send_message"]
    text: str = Field(min_length=1, max_length=500)


class ServerEvent(BaseModel):
    type: Literal["history", "message", "status", "error"]
    messages: list[ChatMessage] = Field(default_factory=list)
    message: ChatMessage | None = None
    status: str | None = None
    error: str | None = None
