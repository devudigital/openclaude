import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_DIR = Path(os.environ.get("OPENCLAUDE_DATA_DIR", DEFAULT_DATA_DIR))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "openclaude.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS providers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('anthropic', 'openai')),
    base_url TEXT NOT NULL,
    api_key TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT 'New chat',
    provider_id TEXT,
    model TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    model TEXT,
    attachments TEXT NOT NULL DEFAULT '[]',
    usage TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conversation
    ON messages(conversation_id, created_at);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id() -> str:
    return uuid.uuid4().hex


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
    if column not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        _ensure_column(conn, "messages", "attachments", "TEXT NOT NULL DEFAULT '[]'")
        _ensure_column(conn, "messages", "usage", "TEXT")


def _row(row) -> dict | None:
    return dict(row) if row is not None else None


# --- settings ---------------------------------------------------------------

def setting_get(key: str, default: str = "") -> str:
    with connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def setting_set(key: str, value: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


# --- providers --------------------------------------------------------------

def provider_list() -> list[dict]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM providers ORDER BY created_at").fetchall()
    return [dict(r) for r in rows]


def provider_get(provider_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM providers WHERE id = ?", (provider_id,)).fetchone()
    return _row(row)


def provider_create(name: str, kind: str, base_url: str, api_key: str) -> dict:
    provider = {
        "id": new_id(),
        "name": name,
        "kind": kind,
        "base_url": base_url,
        "api_key": api_key,
        "created_at": now(),
    }
    with connect() as conn:
        conn.execute(
            "INSERT INTO providers(id, name, kind, base_url, api_key, created_at) "
            "VALUES(:id, :name, :kind, :base_url, :api_key, :created_at)",
            provider,
        )
    return provider


def provider_update(provider_id: str, fields: dict) -> dict | None:
    allowed = {k: v for k, v in fields.items() if k in ("name", "kind", "base_url", "api_key") and v is not None}
    if allowed:
        assignments = ", ".join(f"{k} = :{k}" for k in allowed)
        with connect() as conn:
            conn.execute(
                f"UPDATE providers SET {assignments} WHERE id = :id",
                {**allowed, "id": provider_id},
            )
    return provider_get(provider_id)


def provider_delete(provider_id: str) -> bool:
    with connect() as conn:
        cur = conn.execute("DELETE FROM providers WHERE id = ?", (provider_id,))
    return cur.rowcount > 0


# --- conversations ----------------------------------------------------------

def conv_list(query: str = "") -> list[dict]:
    with connect() as conn:
        if query:
            like = f"%{query}%"
            rows = conn.execute(
                "SELECT * FROM conversations c WHERE c.title LIKE ? OR EXISTS ("
                "SELECT 1 FROM messages m WHERE m.conversation_id = c.id AND m.content LIKE ?"
                ") ORDER BY c.updated_at DESC",
                (like, like),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM conversations ORDER BY updated_at DESC"
            ).fetchall()
    return [dict(r) for r in rows]


def conv_get(conv_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
    return _row(row)


def conv_create(title: str, provider_id: str | None, model: str | None) -> dict:
    timestamp = now()
    conv = {
        "id": new_id(),
        "title": title,
        "provider_id": provider_id,
        "model": model,
        "created_at": timestamp,
        "updated_at": timestamp,
    }
    with connect() as conn:
        conn.execute(
            "INSERT INTO conversations(id, title, provider_id, model, created_at, updated_at) "
            "VALUES(:id, :title, :provider_id, :model, :created_at, :updated_at)",
            conv,
        )
    return conv


def conv_update(conv_id: str, fields: dict) -> dict | None:
    allowed = {k: v for k, v in fields.items() if k in ("title", "provider_id", "model")}
    allowed["updated_at"] = now()
    assignments = ", ".join(f"{k} = :{k}" for k in allowed)
    with connect() as conn:
        conn.execute(
            f"UPDATE conversations SET {assignments} WHERE id = :id",
            {**allowed, "id": conv_id},
        )
    return conv_get(conv_id)


def conv_touch(conv_id: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now(), conv_id))


def conv_delete(conv_id: str) -> bool:
    with connect() as conn:
        cur = conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
    return cur.rowcount > 0


# --- messages ---------------------------------------------------------------

def _msg_public(row) -> dict:
    msg = dict(row)
    try:
        msg["attachments"] = json.loads(msg.get("attachments") or "[]")
    except json.JSONDecodeError:
        msg["attachments"] = []
    try:
        msg["usage"] = json.loads(msg["usage"]) if msg.get("usage") else None
    except json.JSONDecodeError:
        msg["usage"] = None
    return msg


def msg_list(conv_id: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM messages WHERE conversation_id = ? "
            "ORDER BY created_at, rowid",
            (conv_id,),
        ).fetchall()
    return [_msg_public(r) for r in rows]


def msg_add(
    conv_id: str,
    role: str,
    content: str,
    model: str | None = None,
    attachments: list[dict] | None = None,
    usage: dict | None = None,
) -> dict:
    msg = {
        "id": new_id(),
        "conversation_id": conv_id,
        "role": role,
        "content": content,
        "model": model,
        "attachments": json.dumps(attachments or []),
        "usage": json.dumps(usage) if usage else None,
        "created_at": now(),
    }
    with connect() as conn:
        conn.execute(
            "INSERT INTO messages(id, conversation_id, role, content, model, attachments, usage, created_at) "
            "VALUES(:id, :conversation_id, :role, :content, :model, :attachments, :usage, :created_at)",
            msg,
        )
        conn.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (msg["created_at"], conv_id),
        )
    return _msg_public(msg)


def msg_delete_trailing_assistant(conv_id: str) -> int:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, role FROM messages WHERE conversation_id = ? ORDER BY created_at, rowid",
            (conv_id,),
        ).fetchall()
        deleted = 0
        for row in reversed(rows):
            if row["role"] != "assistant":
                break
            conn.execute("DELETE FROM messages WHERE id = ?", (row["id"],))
            deleted += 1
    return deleted
