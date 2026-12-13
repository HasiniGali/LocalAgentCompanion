"""AST validation and isolated subprocess execution for untrusted Python snippets."""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path
from typing import Any

WORKSPACE = (Path(__file__).resolve().parent.parent / "workspace").resolve()
WORKSPACE.mkdir(exist_ok=True)

MAX_CODE_CHARS = 4000
MAX_OUTPUT_CHARS = 4000
TIMEOUT_SECONDS = 5

FORBIDDEN_CALLS = {
    "eval", "exec", "compile", "open", "__import__", "input",
    "breakpoint", "globals", "locals", "vars", "dir", "getattr", "setattr", "delattr",
}

FORBIDDEN_ATTRS = {
    "__class__", "__bases__", "__subclasses__", "__mro__", "__code__",
    "__globals__", "__builtins__", "__dict__", "__import__",
}


class SandboxViolation(Exception):
    """Raised when Python code fails static AST inspection."""


def inspect_ast(code: str) -> None:
    if len(code) > MAX_CODE_CHARS:
        raise SandboxViolation(f"Code exceeds {MAX_CODE_CHARS} characters.")
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as exc:
        raise SandboxViolation(f"Syntax error on line {exc.lineno}: {exc.msg}")

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            raise SandboxViolation("Import statements are blocked in the sandbox.")
        if isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_ATTRS:
            raise SandboxViolation(f"Access to '{node.attr}' is blocked.")
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                raise SandboxViolation(f"Call to '{node.func.id}()' is blocked.")
            if isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_CALLS:
                raise SandboxViolation(f"Call to '.{node.func.attr}()' is blocked.")


def run_sandboxed_python(code: str) -> dict[str, Any]:
    """Validate AST first, then run inside an isolated subprocess in WORKSPACE with a hard timeout."""
    inspect_ast(code)

    # -I: isolated mode (ignores user site-packages and PYTHON* env vars)
    # -B: no .pyc bytecode writes
    cmd = [sys.executable, "-I", "-B", "-c", code]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(WORKSPACE),
            env={"PATH": "", "SYSTEMROOT": r"C:\Windows"},
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return {
            "status": "timeout",
            "returncode": None,
            "stdout": "",
            "stderr": f"Execution exceeded {TIMEOUT_SECONDS}s limit and was terminated.",
        }

    return {
        "status": "ok" if proc.returncode == 0 else "runtime_error",
        "returncode": proc.returncode,
        "stdout": proc.stdout[:MAX_OUTPUT_CHARS],
        "stderr": proc.stderr[:MAX_OUTPUT_CHARS],
    }
