# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The migrate command: copy the old data directory and raise the schema version.

The rename moved the data directory from `.agentorch/` to `.torcha/`. An adopted
project still holds the old one, so this command copies it, verifies the copy and
leaves the original in place: nothing is moved, nothing is deleted, and nothing
migrates on its own. The copy is only trusted after the file count matches, every
copied file is byte-identical and the agents configuration and the registry read
back through the loaders the rest of the tool uses.

Then it raises the schema of what it finds, one version at a time. Version 1 is
the shape this tool writes, so the first entry of the table has nowhere to go:
the seam is what matters, not the step, and every result is read back through the
loader of the file it belongs to.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Callable

from .. import handoff, project
from ..config import SCHEMA_VERSION, load_config
from ..errors import TorchaError
from ..handoff import load_handoff
from ..output import log
from ..registry import load_registry

CONFIG_NAME = "agents.json"
REGISTRY_NAME = "registry.json"
HANDOFFS_DIR = "handoffs"


def _migrate_1_to_1() -> None:
    """Version 1 is the shape this tool writes: read it again, rewrite nothing.

    A migration may rewrite the schema fields and nothing else (L6), and there is
    nothing to rewrite here. The step exists so the next change to the format has
    a version to arrive from, a place to land and a test that runs it (L4).
    """


MIGRATIONS: dict[int, tuple[int, Callable[[], None]]] = {
    SCHEMA_VERSION: (SCHEMA_VERSION, _migrate_1_to_1),
}
"""Schema version -> the version it upgrades to, and the step that does it."""


def _files(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*") if path.is_file())


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _verify(source: Path, copy: Path) -> list[str]:
    """Check the copy against its source and return the copied relative names."""
    original = _files(source)
    copied = _files(copy)
    if len(original) != len(copied):
        raise TorchaError(
            f"The copy is incomplete: {source} has {len(original)} file(s) and "
            f"{copy} has {len(copied)}.")
    for path in original:
        relative = _relative(source, path)
        target = copy / relative
        if not target.is_file() or target.read_bytes() != path.read_bytes():
            raise TorchaError(
                f"The copy is wrong: {target} does not match {path}.")
    return [_relative(source, path) for path in original]


def _read_back(copy: Path) -> list[str]:
    """Read through the loaders the tool depends on, when the copy carries them."""
    checked = []
    if (copy / CONFIG_NAME).exists():
        load_config()
        checked.append(CONFIG_NAME)
    if (copy / REGISTRY_NAME).exists():
        load_registry()
        checked.append(REGISTRY_NAME)
    return checked


def _handoff_documents() -> list[Path]:
    """Every handoff document of the project, at any depth under its directory.

    Only `*.json`: the role directory holds the documents this tool writes, and a
    migration must never decide that something else there is one of them.
    """
    root = project.TORCHA_DIR / HANDOFFS_DIR
    if not root.is_dir():
        return []
    return sorted(path for path in root.rglob("*.json") if path.is_file())


def upgrade_schema() -> None:
    """Raise the project's schema one version at a time, and verify the result.

    The version comes from the loader, so one this torcha does not know is
    refused by name before anything is written. The result is then read back the
    same way: "migrated" is what the loaders say, not what a step claims.
    """
    if not project.CONFIG_FILE.exists():
        log(f"No {CONFIG_NAME} in {project.TORCHA_DIR}: no schema to upgrade.")
        return
    start = load_config()["schema"]
    version, target = start, start
    applied: list[tuple[int, int]] = []
    while version in MIGRATIONS:
        target, step = MIGRATIONS[version]
        step()
        applied.append((version, target))
        if target == version:
            break
        if len(applied) > len(MIGRATIONS):
            raise TorchaError(
                f"The migration from schema {start} does not end: "
                f"{' -> '.join(str(source) for source, _next in applied)}.")
        version = target
    if not applied:
        raise TorchaError(
            f"agents.json is at schema {start}, and there is no migration from "
            f"it: this torcha knows {sorted(MIGRATIONS)}.")

    documents = _handoff_documents()
    version_now = load_config()["schema"]
    if version_now != target:
        raise TorchaError(
            f"The migration from schema {start} was expected to leave "
            f"{CONFIG_NAME} at schema {target}, and it reads {version_now}.")
    # Un fichero sin versión no es un handoff: el formato empieza por ese campo, y
    # una migración no puede decidir que algo ajeno bajo `handoffs/` es un
    # documento suyo. Se deja intacto, se dice y se sigue: `migrate` es la única
    # salida de un proyecto en el layout viejo, así que no puede quedarse cerrada
    # por basura que no escribió.
    not_handoffs: list[str] = []
    readable = 0
    for path in documents:
        try:
            data = load_handoff(path)
        except TorchaError:
            not_handoffs.append(f"{path}: not readable as a handoff document")
            continue
        if not isinstance(data, dict) or "schema_version" not in data:
            not_handoffs.append(f"{path}: no schema_version, so not a handoff")
            continue
        # Un documento con versión sí es un handoff: si declara una que este
        # torcha no lee, se nombra y no se sigue.
        handoff.schema_version_of(data)
        readable += 1

    steps = " -> ".join(str(source) for source, _next in applied) + f" -> {target}"
    if all(source == next_version for source, next_version in applied):
        log(f"Schema {steps}: the shape this torcha writes, nothing to rewrite.")
    else:
        log(f"Schema {steps}: upgraded.")
    verified = f"{CONFIG_NAME} read back at schema {version_now}"
    if documents:
        verified += f", {readable} handoff document(s) read back"
    log(f"Verified the schema: {verified}.")
    for line in not_handoffs:
        log(f"Left alone, not a handoff document: {line}")


def migrate() -> int:
    legacy, current = project.legacy_dir(), project.TORCHA_DIR
    if legacy.exists() and current.exists():
        raise TorchaError(
            f"Both {legacy} and {current} exist: refusing to guess which one is "
            f"current. Remove one of them by hand and run 'torcha migrate' again.")
    if not legacy.exists():
        log(f"Nothing to migrate: {legacy} does not exist and {current} is "
            f"already the project's data directory.")
    else:
        if not legacy.is_dir():
            raise TorchaError(f"The old data path is not a directory: {legacy}")
        shutil.copytree(legacy, current)
        names = _verify(legacy, current)
        checked = _read_back(current)

        log(f"Copied {len(names)} file(s) from {legacy} to {current}:")
        for name in names:
            log(f"  {name}")
        verified = f"{len(names)} file(s)"
        if checked:
            verified += f", with {', '.join(checked)} read back"
        log(f"Verified the copy: {verified}.")
        log(f"The original is still in place, unchanged: {legacy}.")

    upgrade_schema()
    return 0
