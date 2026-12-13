"""Local Agent Companion - backend API."""

import mimetypes
import os
from pathlib import Path

import httpx
import psutil
from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import approvals
import auth
import history
import tasks
from agent import MODEL, OLLAMA_URL, ask_model, run_agent
from organize import execute_move
from sandbox_exec import SandboxViolation, run_sandboxed_python

app = FastAPI(title="Local Agent Companion", docs_url=None, redoc_url=None, openapi_url=None)

extra_hosts = [h for h in os.environ.get("LAC_HOSTS", "").split(",") if h]
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", *extra_hosts])

api = APIRouter(dependencies=[Depends(auth.require_login)])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class PythonRunRequest(BaseModel):
    code: str = Field(min_length=1, max_length=4000)


@app.exception_handler(httpx.HTTPError)
async def ollama_failed(request, error):
    return JSONResponse(status_code=502, content={"detail": f"Ollama request failed: {type(error).__name__}"})


@api.get("/health")
async def health():
    try:
        async with httpx.AsyncClient(base_url=OLLAMA_URL, timeout=5, trust_env=False) as client:
            response = await client.get("/api/tags")
            response.raise_for_status()
            names = [m["name"] for m in response.json().get("models", [])]
    except httpx.HTTPError:
        return {"backend": "ok", "ollama": "unreachable", "model_installed": False}
    return {"backend": "ok", "ollama": "ok", "model_installed": MODEL in names}


@api.get("/system")
def system_stats():
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(str(Path(__file__).resolve().parent.parent))
    return {
        "cpu_percent": psutil.cpu_percent(interval=0.1),
        "ram_used_gb": round(vm.used / (1024**3), 2),
        "ram_total_gb": round(vm.total / (1024**3), 2),
        "ram_percent": vm.percent,
        "disk_free_gb": round(disk.free / (1024**3), 2),
    }


@api.get("/history")
def get_history(limit: int = 50):
    return {"tasks": history.list_task_history(limit=limit)}


@api.post("/sandbox/run")
def sandbox_run(request: PythonRunRequest):
    try:
        return run_sandboxed_python(request.code)
    except SandboxViolation as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@api.post("/chat")
async def chat(request: ChatRequest):
    reply = await ask_model([{"role": "user", "content": request.message}])
    return {"reply": reply, "model": MODEL}


@api.post("/agent")
async def agent(request: ChatRequest):
    return await run_agent(request.message)


@api.get("/operations")
def operations():
    return {"pending": approvals.pending()}


@api.post("/operations/{operation_id}/approve")
def approve(operation_id: str):
    plan = approvals.decide(operation_id, "approved")
    if plan is None:
        raise HTTPException(404, "No pending operation with that id.")
    task_id = tasks.task_for(operation_id)
    tasks.emit(task_id, "approved")
    try:
        result = execute_move(plan, lambda item: tasks.emit(task_id, "file", item))
    except Exception as error:
        tasks.emit(task_id, "failed", f"{type(error).__name__}: {error}")
        raise
    approvals.save_result(operation_id, result)
    tasks.emit(task_id, "done", result)
    return {"status": "approved", "result": result}


@api.post("/operations/{operation_id}/reject")
def reject(operation_id: str):
    if approvals.decide(operation_id, "rejected") is None:
        raise HTTPException(404, "No pending operation with that id.")
    tasks.emit(tasks.task_for(operation_id), "rejected")
    return {"status": "rejected"}


api.include_router(tasks.router)
app.include_router(auth.router, prefix="/api")
app.include_router(api, prefix="/api")

DASHBOARD = Path(__file__).resolve().parent.parent / "frontend" / "dist"
mimetypes.add_type("text/javascript", ".js")
if DASHBOARD.is_dir():
    app.mount("/", StaticFiles(directory=DASHBOARD, html=True))
