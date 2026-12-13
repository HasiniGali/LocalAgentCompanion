"""Persistent task history stored in SQLite for Local Agent Companion."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

DB_PATH = (Path(__file__).resolve().parent.parent / "database" / "history.db").resolve()
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

_LOCK = threading.Lock()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_history_db() -> None:
    """Create the task_history table if it does not already exist."""
    with _LOCK:
        with _connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS task_history (
                    task_id TEXT PRIMARY KEY,
                    prompt TEXT NOT NULL,
                    status TEXT NOT NULL,
                    tool TEXT,
                    operation_id TEXT,
                    summary TEXT,
                    detail_json TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_task_history_updated_at
                ON task_history (updated_at DESC)
                """
            )
            conn.commit()


def record_task_created(task_id: str, prompt: str, status: str = "running") -> None:
    """Insert a new task history record when a task starts."""
    now = time.time()
    with _LOCK:
        with _connect() as conn:
            conn.execute(
                """
                INSERT INTO task_history (
                    task_id, prompt, status, tool, operation_id, summary, detail_json, created_at, updated_at
                )
                VALUES (?, ?, ?, NULL, NULL, ?, NULL, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                    prompt = excluded.prompt,
                    status = excluded.status,
                    updated_at = excluded.updated_at
                """,
                (task_id, prompt, status, "Task started", now, now),
            )
            conn.commit()


def update_task_history(
    task_id: str,
    *,
    status: str,
    tool: str | None = None,
    operation_id: str | None = None,
    summary: str | None = None,
    detail: Any = None,
) -> None:
    """Update status, tool, operation_id, summary, or details for an existing task."""
    now = time.time()
    detail_serialized = json.dumps(detail, default=str) if detail is not None else None
    with _LOCK:
        with _connect() as conn:
            existing = conn.execute(
                "SELECT tool, operation_id, summary, detail_json FROM task_history WHERE task_id = ?",
                (task_id,),
            ).fetchone()

            if existing is None:
                conn.execute(
                    """
                    INSERT INTO task_history (
                        task_id, prompt, status, tool, operation_id, summary, detail_json, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        task_id,
                        "",
                        status,
                        tool,
                        operation_id,
                        summary or status,
                        detail_serialized,
                        now,
                        now,
                    ),
                )
            else:
                next_tool = tool if tool is not None else existing["tool"]
                next_op_id = operation_id if operation_id is not None else existing["operation_id"]
                next_summary = summary if summary is not None else existing["summary"]
                next_detail = (
                    detail_serialized if detail is not None else existing["detail_json"]
                )
                conn.execute(
                    """
                    UPDATE task_history
                    SET status = ?,
                        tool = ?,
                        operation_id = ?,
                        summary = ?,
                        detail_json = ?,
                        updated_at = ?
                    WHERE task_id = ?
                    """,
                    (status, next_tool, next_op_id, next_summary, next_detail, now, task_id),
                )
            conn.commit()


def update_task_by_operation_id(
    operation_id: str,
    *,
    status: str,
    summary: str | None = None,
    detail: Any = None,
) -> None:
    """Update task history when an approval or rejection happens by operation_id."""
    now = time.time()
    detail_serialized = json.dumps(detail, default=str) if detail is not None else None
    with _LOCK:
        with _connect() as conn:
            if detail is not None or summary is not None:
                conn.execute(
                    """
                    UPDATE task_history
                    SET status = ?,
                        summary = COALESCE(?, summary),
                        detail_json = COALESCE(?, detail_json),
                        updated_at = ?
                    WHERE operation_id = ?
                    """,
                    (status, summary, detail_serialized, now, operation_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE task_history
                    SET status = ?,
                        updated_at = ?
                    WHERE operation_id = ?
                    """,
                    (status, now, operation_id),
                )
            conn.commit()


def list_task_history(limit: int = 50) -> list[dict[str, Any]]:
    """Return recent tasks ordered by most recently updated."""
    safe_limit = max(1, min(int(limit), 200))
    with _LOCK:
        with _connect() as conn:
            rows = conn.execute(
                """
                SELECT task_id, prompt, status, tool, operation_id, summary, detail_json, created_at, updated_at
                FROM task_history
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()

    items: list[dict[str, Any]] = []
    for row in rows:
        parsed_detail = None
        if row["detail_json"]:
            try:
                parsed_detail = json.loads(row["detail_json"])
            except json.JSONDecodeError:
                parsed_detail = row["detail_json"]
        items.append(
            {
                "task_id": row["task_id"],
                "prompt": row["prompt"],
                "status": row["status"],
                "tool": row["tool"],
                "operation_id": row["operation_id"],
                "summary": row["summary"],
                "detail": parsed_detail,
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
        )
    return items


init_history_db()