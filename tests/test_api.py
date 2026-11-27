import base64
import json
from io import BytesIO

from app import images, providers
from app.providers import ProviderError


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def parse_sse(response):
    events = []
    for line in response.iter_lines():
        if line.startswith("data: "):
            events.append(json.loads(line[len("data: "):]))
    return events


def fake_stream(chunks, captured=None, error=None, usage=None):
    async def _stream(*, base_url, api_key, model, system, messages, **kwargs):
        if captured is not None:
            captured.update(
                base_url=base_url,
                api_key=api_key,
                model=model,
                system=system,
                messages=messages,
            )
        for chunk in chunks:
            yield {"type": "text", "text": chunk}
        if usage is not None:
            yield {"type": "usage", "usage": usage}
        if error is not None:
            raise error

    return _stream


def chat(client, provider, content, conversation_id=None, model="mock-model", attachments=None):
    payload = {
        "content": content,
        "provider_id": provider["id"],
        "model": model,
    }
    if conversation_id:
        payload["conversation_id"] = conversation_id
    if attachments:
        payload["attachments"] = attachments
    with client.stream("POST", "/api/chat", json=payload) as resp:
        assert resp.status_code == 200
        return parse_sse(resp)


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_provider_crud_and_key_masking(client):
    created = client.post(
        "/api/providers",
        json={
            "name": "Anthropic",
            "kind": "anthropic",
            "base_url": "https://api.anthropic.com",
            "api_key": "sk-test",
        },
    )
    assert created.status_code == 201
    data = created.json()
    assert data["has_key"] is True
    assert "api_key" not in data

    patched = client.patch(
        f"/api/providers/{data['id']}", json={"name": "Anthropic direct"}
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "Anthropic direct"

    listed = client.get("/api/providers").json()
    assert any(p["id"] == data["id"] for p in listed)

    assert client.delete(f"/api/providers/{data['id']}").status_code == 204
    assert client.get(f"/api/providers/{data['id']}/models").status_code == 404

    bad = client.post(
        "/api/providers",
        json={"name": "x", "kind": "nope", "base_url": "u", "api_key": ""},
    )
    assert bad.status_code == 422


def test_settings_roundtrip(client):
    assert (
        client.patch("/api/settings", json={"system_prompt": "be nice"}).json()
        == {"system_prompt": "be nice"}
    )
    assert client.get("/api/settings").json() == {
        "system_prompt": "be nice",
        "password_protected": False,
    }
    client.patch("/api/settings", json={"system_prompt": ""})


def test_password_lock_flow(client, monkeypatch):
    monkeypatch.setenv("MAYA_PASSWORD", "s3cret")

    assert client.get("/api/conversations").status_code == 401
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/favicon.svg").status_code == 200
    assert client.get("/static/css/app.css").status_code == 200
    login_page = client.get("/login")
    assert login_page.status_code == 200
    assert "Unlock" in login_page.text

    assert client.post("/api/login", json={"password": "nope"}).status_code == 401
    assert client.post("/api/login", json={"password": "s3cret"}).status_code == 200
    assert client.get("/api/conversations").status_code == 200
    assert client.get("/api/settings").json()["password_protected"] is True
    assert client.get("/login").status_code == 200  # follows redirect to the app

    assert client.post("/api/logout").status_code == 200
    assert client.get("/api/conversations").status_code == 401
    monkeypatch.delenv("MAYA_PASSWORD", raising=False)


def test_models_endpoint(client, provider, monkeypatch):
    async def fake_list_models(**kwargs):
        return [{"id": "m1", "name": "m1"}]

    monkeypatch.setattr(providers, "list_models", fake_list_models)
    resp = client.get(f"/api/providers/{provider['id']}/models")
    assert resp.status_code == 200
    assert resp.json() == {"models": [{"id": "m1", "name": "m1"}]}

    async def broken_list_models(**kwargs):
        raise ProviderError("Provider returned HTTP 500: nope", 500)

    monkeypatch.setattr(providers, "list_models", broken_list_models)
    resp = client.get(f"/api/providers/{provider['id']}/models")
    assert resp.status_code == 502


def test_provider_test_endpoint(client, provider, monkeypatch):
    captured = {}

    async def fake_list_models(**kwargs):
        captured.update(kwargs)
        return [{"id": f"m{i}", "name": f"m{i}"} for i in range(3)]

    monkeypatch.setattr(providers, "list_models", fake_list_models)
    resp = client.post(
        "/api/providers/test",
        json={
            "kind": "openai",
            "base_url": "http://mock.local/v1",
            "api_key": "",
            "provider_id": provider["id"],
        },
    )
    assert resp.status_code == 200
    assert resp.json() == {"ok": True, "count": 3, "sample": ["m0", "m1", "m2"]}
    assert captured["api_key"] == "test-key"
    assert captured["base_url"] == "http://mock.local/v1"


def test_provider_test_endpoint_surfaces_errors(client, monkeypatch):
    async def broken_list_models(**kwargs):
        raise ProviderError("Authentication failed — check the API key", 401)

    monkeypatch.setattr(providers, "list_models", broken_list_models)
    resp = client.post(
        "/api/providers/test",
        json={"kind": "openai", "base_url": "http://x/v1", "api_key": "k"},
    )
    assert resp.status_code == 502
    assert "Authentication failed" in resp.json()["detail"]


def test_http_error_messages_are_friendly():
    err = providers._http_error(401, '{"error": {"message": "Invalid API key"}}')
    assert err.status == 401
    assert "Authentication failed" in str(err)
    assert "Invalid API key" in str(err)

    assert "not found" in str(providers._http_error(404, "not json"))
    assert "server error" in str(providers._http_error(503, ""))
    assert str(providers._http_error(422, '{"error": "bad thing"}')) == "bad thing"


def test_chat_streams_and_persists(client, provider, monkeypatch):
    captured = {}
    monkeypatch.setattr(
        providers,
        "stream_openai",
        fake_stream(["Hello", " from", " mock"], captured=captured),
    )

    events = chat(client, provider, "Hi there, this is my first message")

    assert events[0]["type"] == "meta"
    assert events[0]["created"] is True
    assert [e["text"] for e in events if e["type"] == "delta"] == [
        "Hello",
        " from",
        " mock",
    ]
    assert events[-1]["type"] == "done"
    assert events[-1]["message"]["content"] == "Hello from mock"

    conv_id = events[0]["conversation"]["id"]
    assert events[0]["conversation"]["title"] == "Hi there, this is my first message"

    detail = client.get(f"/api/conversations/{conv_id}").json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert captured["api_key"] == "test-key"
    assert captured["base_url"] == "http://mock.local/v1"


def test_chat_includes_history_on_followup(client, provider, monkeypatch):
    captured = {}
    monkeypatch.setattr(
        providers, "stream_openai", fake_stream(["ok"], captured=captured)
    )

    first = chat(client, provider, "first question")
    conv_id = first[0]["conversation"]["id"]
    chat(client, provider, "second question", conversation_id=conv_id)

    assert [m["role"] for m in captured["messages"]] == ["user", "assistant", "user"]
    assert captured["messages"][-1]["content"] == "second question"


def test_chat_uses_system_prompt(client, provider, monkeypatch):
    captured = {}
    monkeypatch.setattr(
        providers, "stream_openai", fake_stream(["ok"], captured=captured)
    )
    client.patch("/api/settings", json={"system_prompt": "You are a test bot."})
    chat(client, provider, "hello")
    client.patch("/api/settings", json={"system_prompt": ""})

    assert captured["system"] == "You are a test bot."


def test_chat_provider_error_saves_partial(client, provider, monkeypatch):
    monkeypatch.setattr(
        providers,
        "stream_openai",
        fake_stream(["partial"], error=ProviderError("upstream exploded", 500)),
    )

    events = chat(client, provider, "do something")

    assert events[-1]["type"] == "error"
    assert "upstream exploded" in events[-1]["message"]

    conv_id = events[0]["conversation"]["id"]
    messages = client.get(f"/api/conversations/{conv_id}").json()["messages"]
    assert messages[-1]["role"] == "assistant"
    assert messages[-1]["content"] == "partial"


def test_chat_validation(client, provider):
    assert (
        client.post(
            "/api/chat",
            json={"content": "   ", "provider_id": provider["id"], "model": "m"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/chat",
            json={"content": "hi", "provider_id": "missing", "model": "m"},
        ).status_code
        == 404
    )


def test_regenerate_replaces_last_reply(client, provider, monkeypatch):
    monkeypatch.setattr(providers, "stream_openai", fake_stream(["original"]))
    events = chat(client, provider, "tell me something")
    conv_id = events[0]["conversation"]["id"]

    monkeypatch.setattr(providers, "stream_openai", fake_stream(["regenerated"]))
    with client.stream(
        "POST",
        f"/api/conversations/{conv_id}/regenerate",
        json={"provider_id": provider["id"], "model": "mock-model"},
    ) as resp:
        regen_events = parse_sse(resp)

    assert regen_events[-1]["type"] == "done"
    assert regen_events[-1]["message"]["content"] == "regenerated"

    messages = client.get(f"/api/conversations/{conv_id}").json()["messages"]
    assistants = [m for m in messages if m["role"] == "assistant"]
    assert [m["content"] for m in assistants] == ["regenerated"]


def test_chat_attachments_become_image_blocks(client, provider, monkeypatch):
    captured = {}
    monkeypatch.setattr(
        providers, "stream_openai", fake_stream(["looks good"], captured=captured)
    )
    attachment = {"media_type": "image/png", "data": "aGVsbG8="}

    events = chat(client, provider, "what is in this image?", attachments=[attachment])

    assert events[0]["user_message"]["attachments"] == [attachment]
    user_turn = captured["messages"][0]["content"]
    assert isinstance(user_turn, list)
    assert user_turn[0]["image_url"]["url"] == "data:image/png;base64,aGVsbG8="
    assert user_turn[-1] == {"type": "text", "text": "what is in this image?"}

    conv_id = events[0]["conversation"]["id"]
    stored = client.get(f"/api/conversations/{conv_id}").json()["messages"][0]
    assert stored["attachments"] == [attachment]


def test_attachment_only_message_is_allowed(client, provider, monkeypatch):
    monkeypatch.setattr(providers, "stream_openai", fake_stream(["ok"]))
    events = chat(
        client,
        provider,
        "",
        attachments=[{"media_type": "image/jpeg", "data": "aGVsbG8="}],
    )
    assert events[0]["conversation"]["title"] == "Image"
    assert events[-1]["type"] == "done"


def test_chat_usage_is_streamed_and_saved(client, provider, monkeypatch):
    usage = {"prompt_tokens": 12, "completion_tokens": 34}
    monkeypatch.setattr(
        providers, "stream_openai", fake_stream(["hi"], usage=usage)
    )
    events = chat(client, provider, "count tokens")
    assert events[-1]["type"] == "done"
    assert events[-1]["message"]["usage"] == usage

    conv_id = events[0]["conversation"]["id"]
    messages = client.get(f"/api/conversations/{conv_id}").json()["messages"]
    assert messages[-1]["usage"] == usage


def test_chat_extracts_text_document(client, provider, monkeypatch):
    captured = {}
    monkeypatch.setattr(
        providers, "stream_openai", fake_stream(["done"], captured=captured)
    )
    doc = {
        "media_type": "text/plain",
        "data": b64(b"Quarterly revenue was 42."),
        "name": "notes.txt",
    }

    events = chat(client, provider, "summarize this", attachments=[doc])

    user_turn = captured["messages"][0]["content"]
    assert user_turn[0] == {
        "type": "text",
        "text": "[Document: notes.txt]\nQuarterly revenue was 42.",
    }
    assert user_turn[-1] == {"type": "text", "text": "summarize this"}

    conv_id = events[0]["conversation"]["id"]
    stored = client.get(f"/api/conversations/{conv_id}").json()["messages"][0]
    assert stored["attachments"][0]["name"] == "notes.txt"
    assert "Quarterly revenue" in stored["attachments"][0]["text"]
    assert "data" not in stored["attachments"][0]


def test_document_only_message_is_titled_by_filename(client, provider, monkeypatch):
    monkeypatch.setattr(providers, "stream_openai", fake_stream(["ok"]))

    events = chat(
        client,
        provider,
        "",
        attachments=[
            {"media_type": "text/markdown", "data": b64(b"# Plan\nbody"), "name": "plan.md"}
        ],
    )

    assert events[0]["conversation"]["title"] == "plan.md"
    assert events[-1]["type"] == "done"


def test_docx_document_is_extracted(client, provider, monkeypatch):
    from docx import Document as DocxDocument

    captured = {}
    monkeypatch.setattr(
        providers, "stream_openai", fake_stream(["ok"], captured=captured)
    )
    buffer = BytesIO()
    document = DocxDocument()
    document.add_paragraph("Maya can read Word files.")
    document.save(buffer)

    chat(
        client,
        provider,
        "what does it say?",
        attachments=[
            {
                "media_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "data": b64(buffer.getvalue()),
                "name": "memo.docx",
            }
        ],
    )

    assert "Maya can read Word files." in captured["messages"][0]["content"][0]["text"]


def test_unreadable_document_is_rejected(client, provider):
    resp = client.post(
        "/api/chat",
        json={
            "content": "hi",
            "provider_id": provider["id"],
            "model": "m",
            "attachments": [
                {"media_type": "application/pdf", "data": b64(b"not a pdf"), "name": "broken.pdf"}
            ],
        },
    )
    assert resp.status_code == 400
    assert "Could not read the PDF" in resp.json()["detail"]


def test_image_generation_saves_conversation_and_attachment(client, monkeypatch):
    async def fake_generate_image(prompt, **kwargs):
        assert prompt == "a red fox in snow"
        return b"fake-image-bytes", "image/png"

    monkeypatch.setattr(images, "generate_image", fake_generate_image)
    resp = client.post("/api/images", json={"prompt": "a red fox in snow"})
    assert resp.status_code == 200
    data = resp.json()

    assert data["created"] is True
    assert data["conversation"]["title"] == "a red fox in snow"
    assert data["user_message"]["content"] == "a red fox in snow"
    message = data["message"]
    assert message["content"] == "Here is your image: a red fox in snow"
    attachment = message["attachments"][0]
    assert attachment["media_type"] == "image/png"
    assert base64.b64decode(attachment["data"]) == b"fake-image-bytes"
    assert attachment["name"].startswith("maya-")
    assert attachment["name"].endswith(".png")

    conv_id = data["conversation"]["id"]
    detail = client.get(f"/api/conversations/{conv_id}").json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]


def test_image_generation_failure_rolls_back_new_conversation(client, monkeypatch):
    async def broken_generate_image(prompt, **kwargs):
        raise ProviderError("image service down", 500)

    monkeypatch.setattr(images, "generate_image", broken_generate_image)
    before = len(client.get("/api/conversations").json())

    resp = client.post("/api/images", json={"prompt": "anything"})

    assert resp.status_code == 502
    assert "image service down" in resp.json()["detail"]
    assert len(client.get("/api/conversations").json()) == before


def test_search_conversations(client, provider, monkeypatch):
    monkeypatch.setattr(providers, "stream_openai", fake_stream(["ok"]))
    chat(client, provider, "alpha unique zebra question")
    chat(client, provider, "beta other topic")

    titles = [c["title"] for c in client.get("/api/conversations", params={"q": "zebra"}).json()]
    assert titles == ["alpha unique zebra question"]

    titles = [c["title"] for c in client.get("/api/conversations", params={"q": "other"}).json()]
    assert titles == ["beta other topic"]


def test_conversation_rename_and_delete(client, provider, monkeypatch):
    monkeypatch.setattr(providers, "stream_openai", fake_stream(["ok"]))
    conv_id = chat(client, provider, "title me")[0]["conversation"]["id"]

    renamed = client.patch(
        f"/api/conversations/{conv_id}", json={"title": "Renamed chat"}
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Renamed chat"

    empty = client.patch(f"/api/conversations/{conv_id}", json={"title": "  "})
    assert empty.status_code == 400

    assert client.delete(f"/api/conversations/{conv_id}").status_code == 204
    assert client.get(f"/api/conversations/{conv_id}").status_code == 404
