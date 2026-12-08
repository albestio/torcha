# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""Resolved paths of the target project.

The path globals live here and are reassigned by `configure_project()`. Other
modules must read them as `project.PROJECT_DIR` and never import the value
directly: a `from .project import PROJECT_DIR` would freeze it at import time.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .errors import TorchaError

PROJECT_DIR = Path.cwd().resolve()


PROJECT_NAME = PROJECT_DIR.name


TORCHA_DIR = PROJECT_DIR / ".torcha"


LOCAL_FILE = TORCHA_DIR / "local.json"
"""The machine's own answers, never committed: the author among them."""


DIR_NAME = ".torcha"
"""The runtime data directory of a project, inside its root."""


LEGACY_DIR_NAME = ".agentorch"
"""The runtime data directory before the rename, still present in adopted projects."""

STATE_HOME_ENV = "XDG_STATE_HOME"
"""The base of the machine's state directory; `~/.local/state` when it is unset."""


CONFIG_FILE = TORCHA_DIR / "agents.json"


REGISTRY_FILE = TORCHA_DIR / "registry.json"


BOOTSTRAP_DIR = TORCHA_DIR / "bootstrap"


def configure_project(path: Path | None = None) -> None:
    """Resuelve las rutas del proyecto objetivo: el directorio actual por defecto.

    Las demás funciones leen estos nombres como atributos del módulo, así que el
    cambio se propaga sin reimportar nada.
    """
    global PROJECT_DIR, PROJECT_NAME, TORCHA_DIR
    global CONFIG_FILE, REGISTRY_FILE, BOOTSTRAP_DIR, LOCAL_FILE
    target = (path or Path.cwd()).expanduser().resolve()
    if not target.is_dir():
        raise TorchaError(f"The project directory does not exist: {target}")
    PROJECT_DIR = target
    PROJECT_NAME = target.name
    TORCHA_DIR = target / DIR_NAME
    CONFIG_FILE = TORCHA_DIR / "agents.json"
    REGISTRY_FILE = TORCHA_DIR / "registry.json"
    BOOTSTRAP_DIR = TORCHA_DIR / "bootstrap"
    LOCAL_FILE = TORCHA_DIR / "local.json"

def legacy_dir() -> Path:
    """The old data directory of the project being acted on."""
    return PROJECT_DIR / LEGACY_DIR_NAME


def saved_snapshot_file() -> Path:
    """The snapshot of the pinned terminals: one file for the whole machine.

    The pinned set is a meta-workspace across projects, so the snapshot cannot
    live inside any one of them (S2). It is the only global state torcha keeps,
    and it holds only what `save` wrote. A relative `XDG_STATE_HOME` is ignored,
    as the XDG specification requires, instead of being resolved against the
    current directory.
    """
    base = os.environ.get(STATE_HOME_ENV, "").strip()
    root = Path(base).expanduser() if base else None
    if root is None or not root.is_absolute():
        root = Path.home() / ".local" / "state"
    return root / "torcha" / "saved.json"

def require_current_layout() -> None:
    """Refuse a project that still keeps its data under the old directory name.

    The migration is explicit on purpose: copying a project behind the human's
    back is worse than stopping. `torcha init --migrate` is the only run that
    may happen on that layout, so it never calls this.
    """
    legacy, current = legacy_dir(), TORCHA_DIR
    if legacy.is_dir() and not current.is_dir():
        raise TorchaError(
            f"This project still keeps its data in {legacy}: run "
            f"'torcha init --migrate' to copy it to {current}.")


def norm_path(value: Any) -> str | None:
    """Normaliza una ruta que llega de Herdr, resolviendo las relativas contra el proyecto."""
    if not isinstance(value, str) or not value:
        return None
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = PROJECT_DIR / path
    try:
        return str(path.resolve())
    except OSError:
        return os.path.abspath(path)
