"""Background task runner and Server-Sent Events (SSE) stream for Local Agent Companion."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

import approvals
import history
from agent import run_agent

router = APIRouter()

_TASKS: dict[str, dict[str, Any]] = {}
_OP_TO_TASK: dict[str, str] = {}


class TaskRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


def emit(task_id: str, kind: str, data: Any = None) -> None:
    task = _TASKS.get(task_id)
    if not task:
        return
    event = {"type": kind, "data": data}
    task["events"].append(event)
    for queue in list(task["subscribers"]):
        queue.put_nowait(event)


def task_for(operation_id: str) -> str | None:
    return _OP_TO_TASK.get(operation_id)


async def work(task_id: str, message: str) -> None:
    task = _TASKS.get(task_id)
    if not task:
        return

    emit(task_id, "received", message)
    if task.get("cancelled"):
        task["status"] = "cancelled"
        emit(task_id, "cancelled", None)
        history.update_task_history(task_id, status="cancelled", summary="Cancelled before model call")
        return

    emit(task_id, "thinking", "Asking the local model")
    try:
        outcome = await run_agent(message)
    except Exception as exc:
        task["status"] = "error"
        emit(task_id, "error", str(exc))
        history.update_task_history(task_id, status="error", summary=f"Agent error: {exc}")
        return

    if task.get("cancelled"):
        task["status"] = "cancelled"
        emit(task_id, "cancelled", None)
        history.update_task_history(task_id, status="cancelled", summary="Cancelled by user")
        return

    status = outcome.get("status")
    tool = outcome.get("tool")
    op_id = outcome.get("operation_id")

    if tool:
        emit(task_id, "tool_selected", {"tool": tool, "arguments": outcome.get("arguments", {})})

    if status == "needs_approval" and op_id:
        _OP_TO_TASK[op_id] = task_id
        task["status"] = "needs_approval"
        emit(task_id, "needs_approval", outcome)
        history.update_task_history(
            task_id,
            status="needs_approval",
            tool=tool,
            operation_id=op_id,
            summary="Waiting for approval",
            detail=outcome.get("plan"),
        )
        return

    if status == "ok":
        task["status"] = "done"
        detail = outcome.get("detail")
        emit(task_id, "done", detail)
        history.update_task_history(
            task_id,
            status="done",
            tool=tool,
            summary="Completed",
            detail=detail,
        )
        return

    task["status"] = "rejected"
    detail_msg = str(outcome.get("detail", "Operation rejected"))
    emit(task_id, "error", detail_msg)
    history.update_task_history(
        task_id,
        status="rejected",
        tool=tool,
        summary=detail_msg,
        detail=outcome,
    )


@router.post("/tasks")
async def start(request: TaskRequest):
    task_id = uuid.uuid4().hex
    _TASKS[task_id] = {
        "id": task_id,
        "message": request.message,
        "status": "running",
        "cancelled": False,
        "events": [],
        "subscribers": set(),
    }
    history.record_task_created(task_id, request.message, status="running")
    asyncio.create_task(work(task_id, request.message))
    return {"task_id": task_id, "status": "running"}


@router.get("/tasks/{task_id}/events")
async def stream(task_id: str):
    task = _TASKS.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    for past in list(task["events"]):
        queue.put_nowait(past)
    task["subscribers"].add(queue)

    async def event_generator():
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"data: {json.dumps(event, default=str)}\n\n"
                    if event["type"] in ("done", "cancelled", "error"):
                        break
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            task["subscribers"].discard(queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/tasks/{task_id}/cancel")
async def cancel(task_id: str):
    task = _TASKS.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    task["cancelled"] = True
    if task["status"] == "running":
        task["status"] = "cancelled"
        emit(task_id, "cancelled", None)
    history.update_task_history(task_id, status="cancelled", summary="Cancelled by user")
    return {"status": "cancelled"}