"""Local project / workspace registry for project-aware council runs."""

from __future__ import annotations

import json
import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

PROJECTS_FILE = Path(__file__).parent.parent / "data" / "projects.json"
MAX_PROJECTS = 100
CONTEXT_MARKER_FILES = (
    "CLAUDE.md",
    "AGENTS.md",
    "GEMINI.md",
    "README.md",
    "package.json",
    "pyproject.toml",
    "Cargo.toml",
    "go.mod",
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_project_path(raw_path: str) -> str:
    """Expand ~ and normalize an absolute local directory path."""
    cleaned = (raw_path or "").strip()
    if not cleaned:
        return ""
    return os.path.abspath(os.path.expanduser(cleaned))


def inspect_path(raw_path: str) -> Dict[str, Any]:
    """Inspect a local path without modifying it."""
    resolved = normalize_project_path(raw_path)
    if not resolved:
        return {
            "resolved_path": "",
            "exists": False,
            "is_dir": False,
            "is_git_repo": False,
            "context_files": [],
        }

    p = Path(resolved)
    exists = p.exists()
    is_dir = p.is_dir() if exists else False
    is_git_repo = False
    context_files: List[str] = []

    if is_dir:
        try:
            is_git_repo = (p / ".git").exists()
            for fname in CONTEXT_MARKER_FILES:
                if (p / fname).is_file():
                    context_files.append(fname)
        except OSError:
            pass

    return {
        "resolved_path": resolved,
        "exists": exists,
        "is_dir": is_dir,
        "is_git_repo": is_git_repo,
        "context_files": context_files,
    }


def _load_raw_projects() -> List[Dict[str, Any]]:
    if not PROJECTS_FILE.exists():
        return []
    try:
        with open(PROJECTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict) and item.get("id")]
        if isinstance(data, dict) and isinstance(data.get("projects"), list):
            return [item for item in data["projects"] if isinstance(item, dict) and item.get("id")]
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Failed to read projects registry %s: %s", PROJECTS_FILE, exc)
    return []


def _save_raw_projects(projects: List[Dict[str, Any]]) -> None:
    PROJECTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(PROJECTS_FILE, "w", encoding="utf-8") as f:
        json.dump(projects[:MAX_PROJECTS], f, indent=2)


def _hydrate_project(item: Dict[str, Any]) -> Dict[str, Any]:
    status = inspect_path(item.get("path", ""))
    return {
        "id": str(item["id"]),
        "name": str(item.get("name") or Path(status["resolved_path"]).name or "Untitled Project"),
        "path": status["resolved_path"] or str(item.get("path") or ""),
        "description": str(item.get("description") or ""),
        "instructions": str(item.get("instructions") or ""),
        "read_only": bool(item.get("read_only", True)),
        "created_at": item.get("created_at") or _now_iso(),
        "last_used_at": item.get("last_used_at"),
        "exists": status["exists"],
        "is_dir": status["is_dir"],
        "is_git_repo": status["is_git_repo"],
        "context_files": status["context_files"],
    }


def list_projects() -> List[Dict[str, Any]]:
    """Return all registered projects hydrated with live filesystem status."""
    items = [_hydrate_project(p) for p in _load_raw_projects()]
    items.sort(key=lambda p: (p.get("last_used_at") or p.get("created_at") or ""), reverse=True)
    return items


def get_project(project_id: Optional[str]) -> Optional[Dict[str, Any]]:
    if not project_id:
        return None
    for item in _load_raw_projects():
        if item.get("id") == project_id:
            return _hydrate_project(item)
    return None


def create_project(
    *,
    name: str,
    path: str,
    description: str = "",
    instructions: str = "",
    read_only: bool = True,
) -> Dict[str, Any]:
    """Register a new local project directory."""
    resolved = normalize_project_path(path)
    if not resolved:
        raise ValueError("Project path is required")

    projects = _load_raw_projects()
    if len(projects) >= MAX_PROJECTS:
        raise ValueError(f"Maximum of {MAX_PROJECTS} projects reached")

    # Avoid exact duplicate path entries
    for existing in projects:
        if normalize_project_path(existing.get("path", "")) == resolved:
            raise ValueError(f"A project for path '{resolved}' already exists ({existing.get('name')})")

    clean_name = (name or "").strip() or Path(resolved).name or "Project"
    now = _now_iso()
    record = {
        "id": str(uuid.uuid4()),
        "name": clean_name[:80],
        "path": resolved,
        "description": (description or "").strip()[:300],
        "instructions": (instructions or "").strip()[:8000],
        "read_only": bool(read_only),
        "created_at": now,
        "last_used_at": now,
    }
    projects.append(record)
    _save_raw_projects(projects)
    return _hydrate_project(record)


def update_project(
    project_id: str,
    *,
    name: Optional[str] = None,
    path: Optional[str] = None,
    description: Optional[str] = None,
    instructions: Optional[str] = None,
    read_only: Optional[bool] = None,
) -> Optional[Dict[str, Any]]:
    projects = _load_raw_projects()
    target = None
    for item in projects:
        if item.get("id") == project_id:
            target = item
            break
    if target is None:
        return None

    if path is not None:
        resolved = normalize_project_path(path)
        if not resolved:
            raise ValueError("Project path cannot be empty")
        for other in projects:
            if other.get("id") != project_id and normalize_project_path(other.get("path", "")) == resolved:
                raise ValueError(f"Another project already uses path '{resolved}'")
        target["path"] = resolved

    if name is not None:
        clean_name = name.strip()
        if clean_name:
            target["name"] = clean_name[:80]
    if description is not None:
        target["description"] = description.strip()[:300]
    if instructions is not None:
        target["instructions"] = instructions.strip()[:8000]
    if read_only is not None:
        target["read_only"] = bool(read_only)

    _save_raw_projects(projects)
    return _hydrate_project(target)


def delete_project(project_id: str) -> bool:
    projects = _load_raw_projects()
    remaining = [item for item in projects if item.get("id") != project_id]
    if len(remaining) == len(projects):
        return False
    _save_raw_projects(remaining)
    return True


def touch_project(project_id: Optional[str]) -> None:
    if not project_id:
        return
    projects = _load_raw_projects()
    changed = False
    for item in projects:
        if item.get("id") == project_id:
            item["last_used_at"] = _now_iso()
            changed = True
            break
    if changed:
        _save_raw_projects(projects)


def resolve_project_context(project_id: Optional[str]) -> Dict[str, Any]:
    """Resolve effective working directory and instructions for a project ID."""
    if not project_id:
        return {
            "project": None,
            "cwd": None,
            "read_only": True,
            "instructions": "",
        }
    project = get_project(project_id)
    if not project:
        return {
            "project": None,
            "cwd": None,
            "read_only": True,
            "instructions": "",
        }
    cwd = project["path"] if project.get("is_dir") else None
    return {
        "project": project,
        "cwd": cwd,
        "read_only": bool(project.get("read_only", True)),
        "instructions": project.get("instructions") or "",
    }


def browse_directories(raw_path: Optional[str] = None, *, include_hidden: bool = False) -> Dict[str, Any]:
    """List subdirectories of a local path for the UI folder picker."""
    target_str = normalize_project_path(raw_path) if raw_path else str(Path.home())
    target = Path(target_str)
    if not target.exists() or not target.is_dir():
        target = Path.home()

    parent = str(target.parent) if target.parent != target else None
    entries: List[Dict[str, Any]] = []
    try:
        for child in sorted(target.iterdir(), key=lambda p: p.name.lower()):
            if not include_hidden and child.name.startswith("."):
                continue
            try:
                if not child.is_dir():
                    continue
                is_git = (child / ".git").exists()
            except OSError:
                continue
            entries.append(
                {
                    "name": child.name,
                    "path": str(child),
                    "is_git_repo": is_git,
                }
            )
            if len(entries) >= 200:
                break
    except OSError as exc:
        return {
            "current_path": str(target),
            "parent_path": parent,
            "is_git_repo": (target / ".git").exists() if target.exists() else False,
            "entries": [],
            "error": str(exc),
        }

    return {
        "current_path": str(target),
        "parent_path": parent,
        "is_git_repo": (target / ".git").exists(),
        "entries": entries,
        "error": None,
    }
