# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""Project registry: template, atomic write and persistence."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import project
from .errors import TorchaError

def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()

def write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp",
                                     dir=path.parent, text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise

def registry_template(tabs: list[dict[str, str]]) -> dict[str, Any]:
    """A brand-new registry: one entry per configured role, and no ids yet.

    The entries carry no `bootstrap_mode` on purpose. `init` builds this template
    right after rendering every file from the configured mode, so re-creating the
    entries is how it clears a mode a swap recorded: after `init`, `agents.json`
    is the truth again for every role. There is no separate step to forget.
    """
    return {
        "status": "initializing",
        "project": {"name": project.PROJECT_NAME, "path": str(project.PROJECT_DIR)},
        "herdr": {"space_id": None, "tabs": {
            item["key"]: {
                "name": item["name"], "tab_id": None,
                "terminal_id": None, "pane_id": None, "pid": None,
                "session_id": None
            } for item in tabs
        }},
        "updated_at": timestamp(),
        "error": None,
    }

def save_registry(registry: dict[str, Any]) -> None:
    registry["updated_at"] = timestamp()
    write_json_atomic(project.REGISTRY_FILE, registry)


def read_registry_file(path: Path) -> dict[str, Any]:
    """The registry at that path, or the reason it cannot be read.

    The path is a parameter because the registry of *another* project is also
    read (`save` asks each pinned terminal's own project who its role is), and
    one reader keeps every answer about a registry identical.
    """
    if not path.exists():
        raise TorchaError(
            f"The registry does not exist: {path}. Run 'torcha init'.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TorchaError(f"Could not read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise TorchaError(f"The registry is not a JSON object: {path}")
    return data


def load_registry() -> dict[str, Any]:
    """Read the registry, or fail with the reason it cannot be read."""
    return read_registry_file(project.REGISTRY_FILE)
