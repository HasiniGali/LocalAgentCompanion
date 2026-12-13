"""Tools the agent may use. Every path from the model is treated as untrusted."""

import os
from pathlib import Path, PureWindowsPath

# The only folder the agent is allowed to see.
WORKSPACE = (Path(__file__).resolve().parent.parent / "workspace").resolve()
WORKSPACE.mkdir(exist_ok=True)

MAX_ENTRIES = 200


class ToolError(Exception):
    """A tool call was refused or could not be completed."""


def safe_path(relative: str) -> Path:
    """Turn a relative path into a full path, refusing anything outside WORKSPACE."""
    windows = PureWindowsPath(relative)
    if windows.drive or windows.root or ":" in relative or ".." in windows.parts:
        raise ToolError("Path must be a simple relative path inside the workspace.")
    try:
        # resolve() follows links and junctions, so we check the real location.
        full = (WORKSPACE / relative).resolve()
    except (OSError, ValueError):
        raise ToolError("Invalid path.")
    if not full.is_relative_to(WORKSPACE):
        raise ToolError("Path is outside the workspace.")
    return full


def list_files(path: str = ".") -> list[dict]:
    folder = safe_path(path)
    if not folder.is_dir():
        raise ToolError(f"Folder not found: {path}")
    entries = []
    for item in sorted(folder.iterdir(), key=lambda p: p.name.lower())[:MAX_ENTRIES]:
        entries.append({"name": item.name, "type": "folder" if item.is_dir() else "file"})
    return entries


def search_files(query: str) -> list[dict]:
    """Find files and folders whose NAME contains the query, in all subfolders."""
    wanted = query.strip().lower()
    if not wanted or len(wanted) > 100:
        raise ToolError("Tell me part of the file name to search for.")
    found = []
    for root, folders, files in os.walk(WORKSPACE):
        here = Path(root)
        # Never walk into links or junctions: they can point outside the workspace.
        folders[:] = [f for f in folders if not ((here / f).is_symlink() or (here / f).is_junction())]
        for kind, names in (("folder", folders), ("file", files)):
            for name in names:
                if wanted in name.lower():
                    found.append({"name": (here / name).relative_to(WORKSPACE).as_posix(), "type": kind})
        if len(found) >= MAX_ENTRIES:
            break
    return found[:MAX_ENTRIES]


# Allowlist: a tool that is not listed here can never run.
TOOLS = {"list_files": list_files, "search_files": search_files}
