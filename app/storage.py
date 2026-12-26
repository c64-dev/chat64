"""Small SQLite store for persistent chat sessions."""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from pathlib import Path

from .config import BASE_DIR

DB_PATH = Path(os.getenv("CHAT64_DB_PATH", str(BASE_DIR / "chat64.db")))


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    with _connect() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                messages TEXT NOT NULL,
                tokens INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
            """
        )


init_db()


def new_id() -> str:
    return str(uuid.uuid4())


def list_sessions() -> list[dict]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT id, title, tokens, created_at, updated_at "
            "FROM sessions ORDER BY updated_at DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def get_session(session_id: str) -> dict | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT * FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
    if row is None:
        return None
    data = dict(row)
    data["messages"] = json.loads(data["messages"])
    return data


def save_session(
    session_id: str, title: str, messages: list[dict], tokens: int = 0
) -> dict | None:
    now = time.time()
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO sessions (id, title, messages, tokens, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                title = excluded.title,
                messages = excluded.messages,
                tokens = excluded.tokens,
                updated_at = excluded.updated_at
            """,
            (
                session_id,
                title,
                json.dumps(messages, ensure_ascii=False),
                tokens,
                now,
                now,
            ),
        )
    return get_session(session_id)


def delete_session(session_id: str) -> bool:
    with _connect() as connection:
        cursor = connection.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
    return cursor.rowcount > 0
