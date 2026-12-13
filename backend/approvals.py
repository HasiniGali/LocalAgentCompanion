"""SQLite-backed approval queue for sensitive workspace operations."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from history import update_task_by_operation_id

DB_PATH = (Path(__file__).resolve().parent.parent / "database" / "approvals.db").resolve()
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

_LOCK = threading.Lock()


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def _init_db() -> None:
    with _LOCK:
        with connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS operations (
                    id TEXT PRIMARY KEY,
                    tool TEXT NOT NULL,
                    status TEXT NOT NULL,
                    plan_json TEXT NOT NULL,
                    result_json TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            conn.commit()


def create(plan: dict[str, Any], tool: str = "move_by_type") -> str:
    """Create a pending approval record and return its operation_id."""
    op_id = uuid.uuid4().hex
    now = time.time()
    with _LOCK:
        with connect() as conn:
            conn.execute(
                """
                INSERT INTO operations (id, tool, status, plan_json, result_json, created_at, updated_at)
                VALUES (?, ?, 'pending', ?, NULL, ?, ?)
                """,
                (op_id, tool, json.dumps(plan, default=str), now, now),
            )
            conn.commit()
    return op_id


def pending() -> list[dict[str, Any]]:
    """Return all operations currently waiting for user approval."""
    with _LOCK:
        with connect() as conn:
            rows = conn.execute(
                """
                SELECT id, tool, status, plan_json, result_json, created_at, updated_at
                FROM operations
                WHERE status = 'pending'
                ORDER BY created_at ASC
                """
            ).fetchall()

    items: list[dict[str, Any]] = []
    for row in rows:
        items.append(
            {
                "id": row["id"],
                "tool": row["tool"],
                "status": row["status"],
                "plan": json.loads(row["plan_json"]),
                "result": json.loads(row["result_json"]) if row["result_json"] else None,
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
        )
    return items


def decide(operation_id: str, status: str) -> dict[str, Any] | None:
    """Approve or reject a pending operation once, and mirror the decision in task history."""
    if status not in ("approved", "rejected"):
        raise ValueError(f"Invalid approval status: {status}")

    now = time.time()
    with _LOCK:
        with connect() as conn:
            row = conn.execute(
                """
                SELECT id, tool, status, plan_json, result_json, created_at, updated_at
                FROM operations
                WHERE id = ?
                """,
                (operation_id,),
            ).fetchone()

            if row is None:
                return None

            if row["status"] != "pending":
                return {
                    "id": row["id"],
                    "tool": row["tool"],
                    "status": row["status"],
                    "already_decided": True,
                    "plan": json.loads(row["plan_json"]),
                    "result": json.loads(row["result_json"]) if row["result_json"] else None,
                }

            conn.execute(
                """
                UPDATE operations
                SET status = ?, updated_at = ?
                WHERE id = ? AND status = 'pending'
                """,
                (status, now, operation_id),
            )
            conn.commit()

    summary = "Approved operation" if status == "approved" else "Rejected operation"
    update_task_by_operation_id(operation_id, status=status, summary=summary)

    return {
        "id": row["id"],
        "tool": row["tool"],
        "status": status,
        "already_decided": False,
        "plan": json.loads(row["plan_json"]),
        "result": json.loads(row["result_json"]) if row["result_json"] else None,
    }


def save_result(operation_id: str, result: list[dict[str, Any]]) -> None:
    """Persist execution results for an operation and update task history."""
    now = time.time()
    serialized = json.dumps(result, default=str)
    with _LOCK:
        with connect() as conn:
            conn.execute(
                """
                UPDATE operations
                SET result_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (serialized, now, operation_id),
            )
            conn.commit()

    moved_count = sum(1 for item in result if item.get("moved"))
    update_task_by_operation_id(
        operation_id,
        status="done",
        summary=f"Moved {moved_count} file(s)",
        detail=result,
    )


_init_db()