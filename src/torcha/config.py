# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""Project configuration: loading and validation of agents.json."""

from __future__ import annotations

import json
import re
from typing import Any

from . import project
from .errors import TorchaError
from .registry import write_json_atomic

PI_DEFAULT = "pi"
MAX_TABS = 10
"""Tope de tabs del equipo cuando el proyecto no fija el suyo en 'max_tabs'."""

MAX_HANDOFFS = 5
"""Consumed handoffs kept per role and author, unless 'max_handoffs' says otherwise."""

SCHEMA_VERSION = 1
"""The agents.json shape this torcha writes and reads. A file without the field
is this version: 0.5.0 could not write one, and refusing it is a break (L3)."""


def _instructions(key: str, value: Any) -> str:
    """Per-role instructions as one text block.

    A JSON array is accepted and joined: rejecting it silently would drop every
    rule an agent wrote, which is exactly the failure this function exists to
    stop. Anything else that is not text is an error, not an empty string.
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        lines = [str(part).strip() for part in value if str(part).strip()]
        return "\n".join(lines)
    raise TorchaError(
        f"'instructions' for {key!r} must be text or a list of texts, "
        f"not {type(value).__name__}")

SINGLE_ROLE_TABS = [
    {"key": "orchestrator", "name": "Orchestrator", "role": "",
     "instructions": ""},
]
"""The team nobody chose: one role, and nothing written about it.

`init` writes it only when it cannot ask an human — `--plain`, or no terminal —
because a worker tab nobody asked for is worse than no worker tab at all. The
empty `role` is deliberate: it is what `unfilled_roles()` reports, so the next
interactive `torcha init` interviews that role instead of accepting a team that
was never designed.
"""

def default_config(tabs: list[dict[str, str]]) -> dict[str, Any]:
    """The configuration this tool writes, header first.

    One function and not two literals: `init` writes this file and the setup
    interview hands the session the same header to create, so a field one path
    writes and the other forgets would be a file the loader refuses.
    """
    return {
        "schema": SCHEMA_VERSION,
        "pi": {"executable": PI_DEFAULT, "bootstrap": "greet"},
        "max_tabs": MAX_TABS,
        "max_handoffs": MAX_HANDOFFS,
        "tabs": tabs,
    }


def write_default_config(tabs: list[dict[str, str]]) -> None:
    """Write the initial agents.json with the tabs the caller decided on."""
    write_json_atomic(project.CONFIG_FILE, default_config(tabs))

BOOTSTRAP_MODES = ("none", "greet", "recover")

def parse_bootstrap(value: Any) -> str:
    """Modo de arranque de Pi: none, greet o recover (true/false por compatibilidad)."""
    if isinstance(value, bool):
        return "greet" if value else "none"
    if isinstance(value, str) and value.strip().lower() in BOOTSTRAP_MODES:
        return value.strip().lower()
    raise TorchaError(
        f"'pi.bootstrap' must be one of {BOOTSTRAP_MODES}, or true/false: {value!r}")

def parse_max_tabs(value: Any) -> int:
    """Tope de tabs del equipo: un entero positivo, como se escribe 'max_tabs'."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise TorchaError(
            f"'max_tabs' must be a positive integer "
            f"({MAX_TABS} by default): {value!r}")
    return value


def parse_max_handoffs(value: Any) -> int:
    """Consumed handoffs kept per role and author: a positive integer, like max_tabs."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise TorchaError(
            f"'max_handoffs' must be a positive integer "
            f"({MAX_HANDOFFS} by default): {value!r}")
    return value


def parse_schema(value: Any) -> int:
    """The schema agents.json declares: absent is 1, and anything else is named.

    The field is the question the reader has to answer before it can trust the
    rest of the file, so an unknown value is refused instead of guessed at, and
    the message carries the version that arrived (S3).
    """
    if value is None:
        return SCHEMA_VERSION
    if isinstance(value, bool) or not isinstance(value, int) or value != SCHEMA_VERSION:
        raise TorchaError(
            f"agents.json declares schema {value!r}, and this torcha reads "
            f"schema {SCHEMA_VERSION}.")
    return value


def parse_executable(pi_raw: Any) -> str:
    """The executable a `pi` block configures, `pi` when it configures none.

    One reader for the value: `load_config` validates it for every command and
    `configured_executable` reads it for the commands that need it without
    loading the team, so the two cannot drift into two rules about what a valid
    executable is. A value with arguments in it is refused, because the name is
    executed as one argv element.
    """
    value = pi_raw.get("executable") if isinstance(pi_raw, dict) else None
    if not isinstance(value, str) or not value.strip():
        return PI_DEFAULT
    executable = value.strip()
    if any(char.isspace() for char in executable):
        raise TorchaError(
            f"'pi.executable' must be a single executable, with no arguments: {executable!r}")
    return executable


def configured_executable() -> str:
    """The executable the project configures, or `pi` when it configures none.

    `status` compares the declaration with the registry, so it reads this value
    and `init` asks before a configuration exists: the absence of the file is not
    an error here, only a value that is there is read, and one that is invalid is
    refused instead of guessed. This is the same shape as `configured_max_tabs`,
    and the same answer `load_config` gives, because every command that decides
    "alive" uses it and they must never disagree about a role.
    """
    if not project.CONFIG_FILE.exists():
        return PI_DEFAULT
    try:
        raw = json.loads(project.CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TorchaError(
            f"Could not read {project.CONFIG_FILE}: {exc}") from exc
    return parse_executable(raw.get("pi") if isinstance(raw, dict) else None)


def configured_max_tabs() -> int:
    """El tope que fija el proyecto, o el de por defecto si no hay configuración.

    `init` construye el esqueleto *antes* de escribir agents.json, así que la
    ausencia del fichero no es un error: solo se lee el valor si ya existe uno,
    y uno inválido se rechaza en vez de ignorarse.
    """
    if not project.CONFIG_FILE.exists():
        return MAX_TABS
    try:
        raw = json.loads(project.CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TorchaError(
            f"Could not read {project.CONFIG_FILE}: {exc}") from exc
    if not isinstance(raw, dict) or "max_tabs" not in raw:
        return MAX_TABS
    return parse_max_tabs(raw["max_tabs"])


def load_config() -> dict[str, Any]:
    if not project.CONFIG_FILE.exists():
        raise TorchaError(f"The configuration file does not exist: {project.CONFIG_FILE}")
    try:
        raw = json.loads(project.CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TorchaError(f"Could not read {project.CONFIG_FILE}: {exc}") from exc

    executable, bootstrap = PI_DEFAULT, "greet"
    schema = SCHEMA_VERSION
    if isinstance(raw, dict) and "schema" in raw:
        schema = parse_schema(raw["schema"])
    max_tabs = MAX_TABS
    if isinstance(raw, dict) and "max_tabs" in raw:
        max_tabs = parse_max_tabs(raw["max_tabs"])
    # The retention limit is read here, not where the handoff is written: an
    # invalid one is refused by every command that reads the configuration.
    max_handoffs = MAX_HANDOFFS
    if isinstance(raw, dict) and "max_handoffs" in raw:
        max_handoffs = parse_max_handoffs(raw["max_handoffs"])
    pi_raw = raw.get("pi") if isinstance(raw, dict) else None
    executable = parse_executable(pi_raw)
    if isinstance(pi_raw, dict) and "bootstrap" in pi_raw:
        bootstrap = parse_bootstrap(pi_raw["bootstrap"])

    tabs = raw.get("tabs") if isinstance(raw, dict) else None
    if not isinstance(tabs, list) or not tabs:
        raise TorchaError("agents.json must contain a non-empty list in 'tabs'.")

    result: list[dict[str, str]] = []
    keys, names = set(), set()
    for item in tabs:
        if not isinstance(item, dict):
            raise TorchaError("Every element of 'tabs' must be an object.")
        key, name = item.get("key"), item.get("name")
        if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", key):
            raise TorchaError(f"Invalid tab key: {key!r}")
        if not isinstance(name, str) or not name.strip():
            raise TorchaError(f"Invalid tab name for {key!r}.")
        if key in keys or name.casefold() in names:
            raise TorchaError(f"Duplicate tab key or name: {key!r} / {name!r}")
        keys.add(key)
        names.add(name.casefold())
        role = item.get("role")
        instructions = _instructions(key, item.get("instructions"))
        result.append({
            "key": key,
            "name": name.strip(),
            "role": role.strip() if isinstance(role, str) and role.strip() else name.strip(),
            "instructions": instructions,
        })

    if result[0]["key"] != "orchestrator":
        raise TorchaError("The first tab must have key='orchestrator'.")
    return {"schema": schema, "tabs": result, "max_tabs": max_tabs,
            "max_handoffs": max_handoffs,
            "pi": {"executable": executable, "bootstrap": bootstrap}}
