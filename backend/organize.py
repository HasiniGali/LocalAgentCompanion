"""Plan a file move (changes nothing), and carry it out after approval."""

import re

from tools import WORKSPACE, ToolError, safe_path

EXTENSION = re.compile(r"\.?[A-Za-z0-9]{1,10}")
FOLDER_NAME = re.compile(r"[A-Za-z0-9]([A-Za-z0-9 _-]{0,62}[A-Za-z0-9_-])?")


def fingerprint(path) -> dict:
    info = path.lstat()
    return {"name": path.name, "size": info.st_size, "modified": info.st_mtime_ns}


def plan_move(extension: str, destination: str) -> dict:
    """List what WOULD move. Only looks at files directly inside the workspace."""
    if not EXTENSION.fullmatch(extension):
        raise ToolError("Invalid file type.")
    if not FOLDER_NAME.fullmatch(destination):
        raise ToolError("Destination must be a plain folder name.")
    suffix = "." + extension.lstrip(".").lower()
    target = safe_path(destination)
    if target.exists() and not target.is_dir():
        raise ToolError("Destination exists and is not a folder.")

    files, skipped = [], []
    for item in sorted(WORKSPACE.iterdir()):
        if item.is_symlink() or not item.is_file() or item.suffix.lower() != suffix:
            continue
        if (target / item.name).exists():
            skipped.append(item.name)  # never overwrite
        else:
            files.append(fingerprint(item))
    return {"destination": destination, "files": files, "skipped": skipped}


def execute_move(plan: dict, report=lambda result: None) -> list[dict]:
    """Move exactly the approved files. Everything is checked again first."""
    target = safe_path(plan["destination"])
    target.mkdir(exist_ok=True)
    results = []
    for approved in plan["files"]:
        name = approved["name"]
        try:
            source = WORKSPACE / name
            safe_path(name)
            if source.is_symlink() or fingerprint(source) != approved:
                raise ToolError("File changed since you approved it.")
            if (target / name).exists():
                raise ToolError("A file with this name already exists there.")
            source.rename(target / name)
            results.append({"name": name, "moved": True})
        except (ToolError, OSError) as error:
            results.append({"name": name, "moved": False, "reason": str(error)})
        report(results[-1])
    return results
