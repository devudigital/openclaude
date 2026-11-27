from typing import Literal

from pydantic import BaseModel, Field


ATTACHMENT_MEDIA_TYPES = Literal[
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
    "text/plain",
    "text/markdown",
    "text/csv",
    "application/json",
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
]


class AttachmentIn(BaseModel):
    media_type: ATTACHMENT_MEDIA_TYPES
    data: str = Field(min_length=1, max_length=14_000_000)
    name: str = Field(default="", max_length=200)


class ChatIn(BaseModel):
    conversation_id: str | None = None
    content: str = Field(default="", max_length=200_000)
    provider_id: str
    model: str = Field(min_length=1)
    attachments: list[AttachmentIn] = Field(default_factory=list, max_length=7)


class RegenerateIn(BaseModel):
    provider_id: str | None = None
    model: str | None = None


class ImageIn(BaseModel):
    conversation_id: str | None = None
    prompt: str = Field(min_length=1, max_length=2000)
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


class LoginIn(BaseModel):
    password: str = Field(min_length=1, max_length=500)
