import asyncio
import base64
import hashlib
import hmac
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import attachments as attachment_utils
from . import db, images, providers
from .providers import ProviderError
from .schemas import (
    ChatIn,
    ConversationUpdate,
    ImageIn,
    LoginIn,
    ProviderIn,
    ProviderTestIn,
    ProviderUpdate,
    RegenerateIn,
    SettingsUpdate,
)

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"

app = FastAPI(title="Maya", docs_url="/api/docs")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

db.init_db()

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}

AUTH_COOKIE = "maya_auth"
PUBLIC_PATHS = {"/login", "/favicon.svg", "/api/health", "/api/login"}


def _password() -> str:
    return os.environ.get("MAYA_PASSWORD") or os.environ.get("OPENCLAUDE_PASSWORD") or ""


def _auth_token(password: str) -> str:
    return hmac.new(password.encode("utf-8"), b"maya-auth-v1", hashlib.sha256).hexdigest()


def _authenticated(request: Request) -> bool:
    password = _password()
    if not password:
        return True
    token = request.cookies.get(AUTH_COOKIE) or ""
    return hmac.compare_digest(token, _auth_token(password))


def _is_https(request: Request) -> bool:
    forwarded = request.headers.get("x-forwarded-proto", "")
    return request.url.scheme == "https" or forwarded.split(",")[0].strip() == "https"


@app.middleware("http")
async def password_gate(request: Request, call_next):
    path = request.url.path
    if (
        not _password()
        or path in PUBLIC_PATHS
        or path.startswith("/static/")
        or _authenticated(request)
    ):
        return await call_next(request)
    if path.startswith("/api/"):
        return JSONResponse({"detail": "Please sign in."}, status_code=401)
    return RedirectResponse("/login", status_code=303)


def sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def provider_public(provider: dict) -> dict:
    return {
        "id": provider["id"],
        "name": provider["name"],
        "kind": provider["kind"],
        "base_url": provider["base_url"],
        "has_key": bool(provider["api_key"]),
    }


def make_title(content: str, attachments: list[dict] | None = None) -> str:
    if content:
        flat = " ".join(content.split())
        return flat if len(flat) <= 60 else flat[:57].rstrip() + "..."
    for attachment in attachments or []:
        if not attachment_utils.is_image(attachment) and attachment.get("name"):
            return attachment["name"][:60]
    return "Image"


def _image_part(attachment: dict, kind: str) -> dict:
    if kind == "anthropic":
        return {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": attachment["media_type"],
                "data": attachment["data"],
            },
        }
    return {
        "type": "image_url",
        "image_url": {"url": f"data:{attachment['media_type']};base64,{attachment['data']}"},
    }


def _user_content(content: str, attachments: list[dict], kind: str):
    parts: list[dict] = []
    for attachment in attachments:
        if attachment_utils.is_image(attachment):
            parts.append(_image_part(attachment, kind))
        else:
            parts.append({"type": "text", "text": attachment_utils.text_block(attachment)})
    if parts and content:
        parts.append({"type": "text", "text": content})
    return parts if parts else content


def _as_parts(value) -> list[dict]:
    if isinstance(value, str):
        return [{"type": "text", "text": value}] if value else []
    return list(value)


def history_payload(conv_id: str, kind: str) -> list[dict]:
    merged: list[dict] = []
    for message in db.msg_list(conv_id):
        role = message["role"]
        content = message["content"]
        value = (
            _user_content(content, message.get("attachments") or [], kind)
            if role == "user"
            else content
        )
        if merged and merged[-1]["role"] == role:
            current = value
            previous = merged[-1]["content"]
            if isinstance(current, str) and isinstance(previous, str):
                merged[-1]["content"] = previous + "\n\n" + current
            else:
                merged[-1]["content"] = _as_parts(previous) + _as_parts(current)
        else:
            merged.append({"role": role, "content": value})
    return merged


async def stream_reply(
    conv: dict,
    provider: dict,
    model: str,
    history: list[dict],
    meta: dict,
) -> "asyncio.AsyncIterator[str]":
    partial = ""
    usage = None
    stream_fn = providers.stream_anthropic if provider["kind"] == "anthropic" else providers.stream_openai
    try:
        yield sse({"type": "meta", **meta})
        system_prompt = db.setting_get("system_prompt")
        async for event in stream_fn(
            base_url=provider["base_url"],
            api_key=provider["api_key"],
            model=model,
            system=system_prompt,
            messages=history,
        ):
            if event["type"] == "text":
                partial += event["text"]
                yield sse({"type": "delta", "text": event["text"]})
            elif event["type"] == "usage":
                usage = event["usage"]

        message = db.msg_add(conv["id"], "assistant", partial, model=model, usage=usage)
        yield sse({"type": "done", "message": message})
    except (asyncio.CancelledError, GeneratorExit):
        if partial:
            db.msg_add(conv["id"], "assistant", partial, model=model, usage=usage)
        raise
    except ProviderError as exc:
        if partial:
            db.msg_add(conv["id"], "assistant", partial, model=model, usage=usage)
        yield sse({"type": "error", "message": str(exc)})
    except Exception as exc:  # noqa: BLE001 - surface unexpected failures to the client
        if partial:
            db.msg_add(conv["id"], "assistant", partial, model=model, usage=usage)
        yield sse({"type": "error", "message": f"Unexpected error: {exc}"})


def require_provider(provider_id: str | None) -> dict:
    if not provider_id:
        raise HTTPException(400, "No provider selected. Add one in Settings.")
    provider = db.provider_get(provider_id)
    if not provider:
        raise HTTPException(404, "Provider not found.")
    return provider


# --- pages -------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/favicon.svg", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(STATIC_DIR / "favicon.svg")


@app.get("/login", include_in_schema=False)
def login_page(request: Request):
    if not _password() or _authenticated(request):
        return RedirectResponse("/", status_code=303)
    return FileResponse(STATIC_DIR / "login.html")


@app.post("/api/login")
async def login(payload: LoginIn, request: Request) -> JSONResponse:
    password = _password()
    if not password:
        raise HTTPException(400, "Password login is not enabled on this server.")
    if not hmac.compare_digest(payload.password, password):
        await asyncio.sleep(0.4)
        raise HTTPException(401, "Wrong password.")
    response = JSONResponse({"ok": True})
    response.set_cookie(
        AUTH_COOKIE,
        _auth_token(password),
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
        max_age=60 * 60 * 24 * 30,
        path="/",
    )
    return response


@app.post("/api/logout")
def logout() -> JSONResponse:
    response = JSONResponse({"ok": True})
    response.delete_cookie(AUTH_COOKIE, path="/")
    return response


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


# --- settings ------------------------------------------------------------------

@app.get("/api/settings")
def get_settings() -> dict:
    return {
        "system_prompt": db.setting_get("system_prompt"),
        "password_protected": bool(_password()),
    }


@app.patch("/api/settings")
def update_settings(payload: SettingsUpdate) -> dict:
    db.setting_set("system_prompt", payload.system_prompt)
    return {"system_prompt": payload.system_prompt}


# --- providers -------------------------------------------------------------------

@app.get("/api/providers")
def list_providers() -> list[dict]:
    return [provider_public(p) for p in db.provider_list()]


@app.post("/api/providers", status_code=201)
def create_provider(payload: ProviderIn) -> dict:
    provider = db.provider_create(
        name=payload.name.strip(),
        kind=payload.kind,
        base_url=payload.base_url.strip(),
        api_key=payload.api_key.strip(),
    )
    return provider_public(provider)


@app.patch("/api/providers/{provider_id}")
def update_provider(provider_id: str, payload: ProviderUpdate) -> dict:
    if not db.provider_get(provider_id):
        raise HTTPException(404, "Provider not found.")
    provider = db.provider_update(provider_id, payload.model_dump(exclude_unset=True))
    return provider_public(provider)


@app.delete("/api/providers/{provider_id}", status_code=204)
def delete_provider(provider_id: str) -> None:
    if not db.provider_delete(provider_id):
        raise HTTPException(404, "Provider not found.")


@app.post("/api/providers/test")
async def test_provider(payload: ProviderTestIn) -> dict:
    api_key = payload.api_key.strip()
    if not api_key and payload.provider_id:
        stored = db.provider_get(payload.provider_id)
        if stored:
            api_key = stored["api_key"]
    try:
        models = await providers.list_models(
            base_url=payload.base_url.strip(), api_key=api_key, kind=payload.kind
        )
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from exc
    return {"ok": True, "count": len(models), "sample": [m["name"] for m in models[:3]]}


@app.get("/api/providers/{provider_id}/models")
async def provider_models(provider_id: str) -> dict:
    provider = require_provider(provider_id)
    try:
        models = await providers.list_models(
            base_url=provider["base_url"], api_key=provider["api_key"], kind=provider["kind"]
        )
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from exc
    return {"models": models}


# --- conversations ---------------------------------------------------------------

@app.get("/api/conversations")
def list_conversations(q: str = "") -> list[dict]:
    return db.conv_list(q.strip())


@app.get("/api/conversations/{conv_id}")
def get_conversation(conv_id: str) -> dict:
    conv = db.conv_get(conv_id)
    if not conv:
        raise HTTPException(404, "Conversation not found.")
    return {"conversation": conv, "messages": db.msg_list(conv_id)}


@app.patch("/api/conversations/{conv_id}")
def update_conversation(conv_id: str, payload: ConversationUpdate) -> dict:
    if not db.conv_get(conv_id):
        raise HTTPException(404, "Conversation not found.")
    title = payload.title.strip() if payload.title is not None else None
    if title is not None and not title:
        raise HTTPException(400, "Title cannot be empty.")
    return db.conv_update(conv_id, {"title": title})


@app.delete("/api/conversations/{conv_id}", status_code=204)
def delete_conversation(conv_id: str) -> None:
    if not db.conv_delete(conv_id):
        raise HTTPException(404, "Conversation not found.")


# --- chat --------------------------------------------------------------------------

@app.post("/api/chat")
async def chat(payload: ChatIn) -> StreamingResponse:
    content = payload.content.strip()
    try:
        attachments = attachment_utils.normalize([a.model_dump() for a in payload.attachments])
    except attachment_utils.AttachmentError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not content and not attachments:
        raise HTTPException(400, "Message cannot be empty.")
    provider = require_provider(payload.provider_id)

    conv = None
    if payload.conversation_id:
        conv = db.conv_get(payload.conversation_id)
        if not conv:
            raise HTTPException(404, "Conversation not found.")

    created = False
    if conv is None:
        conv = db.conv_create(make_title(content, attachments), payload.provider_id, payload.model)
        created = True

    user_message = db.msg_add(conv["id"], "user", content, attachments=attachments)
    conv = db.conv_update(conv["id"], {"provider_id": payload.provider_id, "model": payload.model})
    history = history_payload(conv["id"], provider["kind"])

    meta = {"conversation": conv, "user_message": user_message, "created": created}
    return StreamingResponse(
        stream_reply(conv, provider, payload.model, history, meta),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@app.post("/api/conversations/{conv_id}/regenerate")
async def regenerate(conv_id: str, payload: RegenerateIn) -> StreamingResponse:
    conv = db.conv_get(conv_id)
    if not conv:
        raise HTTPException(404, "Conversation not found.")

    provider = require_provider(payload.provider_id or conv["provider_id"])
    model = payload.model or conv["model"]
    if not model:
        raise HTTPException(400, "No model selected.")

    db.msg_delete_trailing_assistant(conv_id)
    messages = db.msg_list(conv_id)
    if not messages or messages[-1]["role"] != "user":
        raise HTTPException(400, "Nothing to regenerate.")
    history = history_payload(conv_id, provider["kind"])

    meta = {"conversation": conv, "created": False}
    return StreamingResponse(
        stream_reply(conv, provider, model, history, meta),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


# --- image generation ----------------------------------------------------------------

@app.post("/api/images")
async def generate_image(payload: ImageIn) -> dict:
    prompt = payload.prompt.strip()
    if not prompt:
        raise HTTPException(400, "Describe the image you want.")

    conv = None
    if payload.conversation_id:
        conv = db.conv_get(payload.conversation_id)
        if not conv:
            raise HTTPException(404, "Conversation not found.")
    created = False
    if conv is None:
        conv = db.conv_create(make_title(prompt), payload.provider_id, payload.model)
        created = True

    try:
        data, media_type = await images.generate_image(prompt)
    except ProviderError as exc:
        if created:
            db.conv_delete(conv["id"])
        raise HTTPException(502, str(exc)) from exc

    user_message = db.msg_add(conv["id"], "user", prompt)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    extension = {"image/jpeg": "jpg", "image/webp": "webp"}.get(media_type, "png")
    attachment = {
        "media_type": media_type,
        "data": base64.b64encode(data).decode("ascii"),
        "name": f"maya-{stamp}.{extension}",
    }
    message = db.msg_add(
        conv["id"], "assistant", f"Here is your image: {prompt}", attachments=[attachment]
    )

    if payload.provider_id:
        conv = db.conv_update(conv["id"], {"provider_id": payload.provider_id, "model": payload.model})
    else:
        conv = db.conv_get(conv["id"])

    return {
        "conversation": conv,
        "user_message": user_message,
        "message": message,
        "created": created,
    }
