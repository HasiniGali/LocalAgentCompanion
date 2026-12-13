"""Agent engine: ask the model for a JSON decision, validate it, run the tool."""

from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

import approvals
from organize import plan_move
from tools import TOOLS, ToolError

OLLAMA_URL = "http://127.0.0.1:11434"  # local only, never a cloud API
MODEL = "qwen2.5:1.5b"

SYSTEM_PROMPT = """You are a file assistant. Reply only with JSON.
Tools:
- list_files: show the contents of a folder. "path" is relative to the workspace; use "." for the workspace itself.
- search_files: find a file by name, including in subfolders. Set "query" to part of the name.
- move_by_type: move all files of one type into a folder. Set "extension" and "destination".
- none: use this when no tool fits. Put your answer in "reply".
Set arguments you do not need to "".

Examples:
User: what files do I have?
{"tool": "list_files", "arguments": {"path": ".", "extension": "", "destination": "", "query": ""}, "reply": ""}
User: where is my resume?
{"tool": "search_files", "arguments": {"path": ".", "extension": "", "destination": "", "query": "resume"}, "reply": ""}
User: put all my text files in a folder called Notes
{"tool": "move_by_type", "arguments": {"path": ".", "extension": "txt", "destination": "Notes", "query": ""}, "reply": ""}
User: hello
{"tool": "none", "arguments": {"path": ".", "extension": "", "destination": "", "query": ""}, "reply": "Hello! I can list and organize your files."}
"""


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: str
    extension: str
    destination: str
    query: str


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    tool: Literal["list_files", "search_files", "move_by_type", "none"]
    arguments: Arguments
    reply: str


async def ask_model(messages: list[dict], schema: dict | None = None) -> str:
    payload = {
        "model": MODEL,
        "messages": messages,
        "stream": False,
        # Small context and reply limit keep memory use and waits low.
        "options": {"num_ctx": 2048, "num_predict": 256},
    }
    if schema:
        payload["format"] = schema  # Ollama constrains the output to this shape
        payload["options"]["temperature"] = 0

    # trust_env=False: ignore system proxy settings for this local connection.
    async with httpx.AsyncClient(base_url=OLLAMA_URL, timeout=180, trust_env=False) as client:
        response = await client.post("/api/chat", json=payload)
        response.raise_for_status()
    return response.json()["message"]["content"]


async def run_agent(message: str, emit=lambda kind, data=None: None) -> dict:
    """emit() reports progress; by default it does nothing."""
    emit("thinking", "Asking the local model")
    raw = await ask_model(
        [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": message}],
        schema=Decision.model_json_schema(),
    )
    try:
        decision = Decision.model_validate_json(raw)
    except ValidationError:
        return {"status": "rejected", "tool": None, "detail": "Model returned an invalid tool call."}

    if decision.tool == "none":
        return {"status": "ok", "tool": None, "detail": decision.reply}

    args = decision.arguments
    emit("tool_selected", {"tool": decision.tool, "arguments": args.model_dump()})
    try:
        if decision.tool == "move_by_type":
            return propose_move(args.extension, args.destination)
        value = args.query if decision.tool == "search_files" else args.path
        result = TOOLS[decision.tool](value)
    except (ToolError, OSError) as error:
        return {"status": "rejected", "tool": decision.tool, "detail": str(error)}
    return {"status": "ok", "tool": decision.tool, "detail": result}


def propose_move(extension: str, destination: str) -> dict:
    """Save a plan for approval. Nothing on disk is changed here."""
    plan = plan_move(extension, destination)
    if not plan["files"]:
        return {"status": "ok", "tool": "move_by_type", "detail": "No files to move.", "plan": plan}
    return {
        "status": "needs_approval",
        "tool": "move_by_type",
        "operation_id": approvals.create(plan),
        "plan": plan,
    }
