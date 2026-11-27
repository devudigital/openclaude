from typing import Literal

from pydantic import BaseModel, Field


class AttachmentIn(BaseModel):
    media_type: Literal["image/png", "image/jpeg", "image/webp", "image/gif"]
    data: str = Field(min_length=1, max_length=7_000_000)


class ChatIn(BaseModel):
    conversation_id: str | None = None
    content: str = Field(default="", max_length=200_000)
    provider_id: str
    model: str = Field(min_length=1)
    attachments: list[AttachmentIn] = Field(default_factory=list, max_length=4)


class RegenerateIn(BaseModel):
    provider_id: str | None = None
    model: str | None = None


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ProviderIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: Literal["anthropic", "openai"]
    base_url: str = Field(min_length=1, max_length=500)
    api_key: str = ""


class ProviderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    kind: Literal["anthropic", "openai"] | None = None
    base_url: str | None = Field(default=None, min_length=1, max_length=500)
    api_key: str | None = None


class ProviderTestIn(BaseModel):
    kind: Literal["anthropic", "openai"]
    base_url: str = Field(min_length=1, max_length=500)
    api_key: str = ""
    provider_id: str | None = None


class SettingsUpdate(BaseModel):
    system_prompt: str = Field(default="", max_length=20_000)
