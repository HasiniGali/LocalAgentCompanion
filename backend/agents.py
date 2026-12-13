"""Agent engine: ask the model for a JSON decision, validate it, run the tool."""

from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from tools import TOOLS, ToolError

OLLAMA_URL = "http://127.0.0.1:11434"  # local only, never a cloud API
MODEL = "qwen2.5:1.5b"

SYSTEM_PROMPT = """You are a file assistant. Reply only with JSON.
Tools:
- list_files: show the contents of a folder. "path" is relative to the workspace; use "." for the workspace itself.
- none: use this when no tool fits. Put your answer in "reply".

Examples:
User: what files do I have?
{"tool": "list_files", "arguments": {"path": "."}, "reply": ""}
User: show the College folder
{"tool": "list_files", "arguments": {"path": "College"}, "reply": ""}
User: hello
{"tool": "none", "arguments": {"path": "."}, "reply": "Hello! I can list your workspace files."}
"""


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: str


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    tool: Literal["list_files", "none"]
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


async def run_agent(message: str) -> dict:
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

    path = decision.arguments.path
    try:
        result = TOOLS[decision.tool](path)
    except (ToolError, OSError) as error:
        return {"status": "rejected", "tool": decision.tool, "path": path, "detail": str(error)}
    return {"status": "ok", "tool": decision.tool, "path": path, "detail": result}