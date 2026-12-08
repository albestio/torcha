# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""What the inspection surface shows: the team, its prompts and its handoffs.

One model, read once per request and rendered by `inspect_page`, so the page and
`torcha inspect --json` can never disagree about what the team is. Nothing here
writes: `agents.json`, the rendered bootstrap files, the registry and the handoff
directory are read, and the live workspace is asked the same question `status`
asks through the same `role_state` rule.

Every source that can be missing degrades instead of refusing, because this is
the surface a human opens when something is broken: no registry, an unreadable
workspace or a handoff that is not JSON are reported where they belong and the
rest of the team still shows. The one refusal is a project with no `agents.json`,
where there is no team to inspect at all.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import project
from .bootstrap import (RENDERED_MODES, bootstrap_disagreement, bootstrap_mode,
                        bootstrap_path, bootstrap_text)
from .config import load_config
from .errors import TorchaError
from .git import repo_state
from .handoff import STATUSES, handoff_documents, handoff_recency, load_handoff
from .herdr import get_spaces, parse_json_output, run_app
from .registry import load_registry
from .team import RoleState, Snapshot, role_state

SCHEMA = 1
"""The shape of the model. A surface that changes payload adds one, never renames."""

NO_REGISTRY = "there is no registry to compare against"
"""Why the live verdict cannot be given: the same sentence `live.error` carries."""


def _shown(path: Path) -> str:
    """A path as the project sees it: relative when it is inside the project."""
    try:
        return path.relative_to(project.PROJECT_DIR).as_posix()
    except ValueError:
        return str(path)


def _text(value: Any) -> str | None:
    """A non-empty string, or None: a document is data, not a promise."""
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()


def _strings(value: Any) -> list[str]:
    return [item for item in value if isinstance(item, str)] \
        if isinstance(value, list) else []


def _objects(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] \
        if isinstance(value, list) else []


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _moment(value: Any) -> datetime | None:
    text = _text(value)
    if text is None:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def _age_seconds(created_at: Any, path: Path) -> int | None:
    """How old the document is: from `created_at`, else from the file's mtime."""
    moment = _moment(created_at)
    if moment is None:
        try:
            moment = datetime.fromtimestamp(path.stat().st_mtime).astimezone()
        except OSError:
            return None
    now = datetime.now(tz=moment.tzinfo) if moment.tzinfo else datetime.now()
    return int((now - moment).total_seconds())


def age_text(seconds: int | None) -> str:
    """A span the way a human reads it beside a timestamp."""
    if seconds is None:
        return "age unknown"
    if seconds < 90:
        return f"{max(seconds, 0)}s ago"
    minutes = seconds // 60
    if minutes < 90:
        return f"{minutes}m ago"
    hours = minutes // 60
    if hours < 36:
        return f"{hours}h ago"
    return f"{hours // 24}d ago"


# --- the configuration -------------------------------------------------------


def _config_block(config: dict[str, Any]) -> dict[str, Any]:
    pi = _mapping(config.get("pi"))
    return {
        "path": _shown(project.CONFIG_FILE),
        "schema": config.get("schema", SCHEMA),
        "max_tabs": config.get("max_tabs"),
        "max_handoffs": config.get("max_handoffs"),
        "pi": {"executable": pi.get("executable"),
               "bootstrap": pi.get("bootstrap")},
    }


def _prompt(item: dict[str, str], config: dict[str, Any],
            entry: dict[str, Any] | None = None) -> dict[str, Any]:
    """The prompt Pi reads, in both modes, and what the file on disk holds.

    The modes are rendered here with the same `bootstrap_text` `init` writes with,
    and the drift sentence is `bootstrap_disagreement`'s own, given the same
    inputs the launch gives it -- the configuration and the role's registry entry
    -- so the surface reports the rule the launch refuses on, it never restates
    it. A file a swap rendered in `recover` on purpose is therefore not drift: the
    entry records that mode, and the launch accepts it.
    """
    key = item["key"]
    mode = bootstrap_mode(config)
    path = bootstrap_path(key)
    modes = {name: bootstrap_text(item, name) for name in RENDERED_MODES}
    content: str | None = None
    read_error: str | None = None
    exists = path.is_file()
    if exists:
        try:
            content = path.read_text(encoding="utf-8")
        except OSError as exc:
            read_error = str(exc)
    on_disk_mode = None
    if content is not None:
        on_disk_mode = next((name for name, text in modes.items()
                             if text == content), None)
    return {
        "configured_mode": mode,
        "path": _shown(path),
        "exists": exists,
        "read_error": read_error,
        "on_disk_mode": on_disk_mode,
        "drift": None if mode == "none" else bootstrap_disagreement(
            key, item, config, entry),
        "modes": modes,
    }


# --- the handoff history -----------------------------------------------------


def _document(path: Path) -> dict[str, Any]:
    """One handoff document, whole, and its own failure when it cannot be read."""
    document: dict[str, Any] = {
        "file": _shown(path), "author": path.parent.name, "readable": True,
        "error": None, "handoff_id": None, "status": None, "project": None,
        "agent_id": None, "role_text": None, "author_field": None,
        "created_at": None, "source_pi_session_id": None, "objective": None,
        "current_state": None, "completed": [], "in_progress": [],
        "next_actions": [], "decisions": [], "blockers": [], "files_touched": [],
        "validation": {}, "git": {}, "engram_refs": [],
        "age_seconds": None, "age": "age unknown",
    }
    try:
        data = load_handoff(path)
    except TorchaError as exc:
        seconds = _age_seconds(None, path)
        document.update(readable=False, error=str(exc), age_seconds=seconds,
                        age=age_text(seconds))
        return document
    seconds = _age_seconds(data.get("created_at"), path)
    document.update(
        handoff_id=_text(data.get("handoff_id")),
        status=_text(data.get("status")),
        project=_text(data.get("project")),
        agent_id=_text(data.get("agent_id")),
        role_text=_text(data.get("role")),
        author_field=_text(data.get("author")),
        created_at=_text(data.get("created_at")),
        source_pi_session_id=_text(data.get("source_pi_session_id")),
        objective=_text(data.get("objective")),
        current_state=_text(data.get("current_state")),
        completed=_strings(data.get("completed")),
        in_progress=_strings(data.get("in_progress")),
        next_actions=_strings(data.get("next_actions")),
        decisions=_strings(data.get("decisions")),
        blockers=_strings(data.get("blockers")),
        files_touched=_objects(data.get("files_touched")),
        validation=_mapping(data.get("validation")),
        git=_mapping(data.get("git")),
        engram_refs=_strings(data.get("engram_refs")),
        age_seconds=seconds,
        age=age_text(seconds),
    )
    return document


def _handoffs(role: str) -> dict[str, Any]:
    """Every document of the role, newest first, with the count of each status.

    The order is `handoff_recency`'s, the one `newest_handoff` reads: the surface
    and the commands that consume a handoff must agree about which one is last.
    """
    documents = [_document(path) for path in
                 sorted(handoff_documents(role), key=handoff_recency, reverse=True)]
    counts = {name: 0 for name in STATUSES}
    counts["other"] = 0
    for document in documents:
        status = document["status"]
        counts[status if status in STATUSES else "other"] += 1
    return {"total": len(documents), "counts": counts, "documents": documents,
            "newest": documents[0] if documents else None}


# --- the live world ----------------------------------------------------------


def _registry() -> tuple[dict[str, Any] | None, str | None]:
    try:
        return load_registry(), None
    except TorchaError as exc:
        return None, str(exc)


def _live(registry: dict[str, Any] | None,
          config: dict[str, Any]) -> tuple[Snapshot | None, str | None]:
    """The snapshot the verdict is ruled on, or why there is none."""
    if registry is None:
        return None, NO_REGISTRY
    # Both steps are the same read: `herdr-app` answering an error object is a
    # workspace that could not be read, not a reason to refuse the whole surface.
    try:
        data = parse_json_output(run_app(["ls"]), "herdr-app ls")
        spaces = get_spaces(data)
    except TorchaError as exc:
        return None, str(exc)
    return Snapshot(registry=registry, spaces=spaces, config=config), None


def _registry_entry(entry: dict[str, Any] | None) -> dict[str, Any]:
    if entry is None:
        return {}
    return {name: entry.get(name) for name in
            ("name", "tab_id", "terminal_id", "pane_id", "pid", "session_id")}


def _repository() -> dict[str, Any]:
    try:
        state = repo_state()
    except OSError as exc:
        return {"head": None, "branch": None, "status_summary": None,
                "error": str(exc)}
    return {"head": state["head"] or None, "branch": state["branch"],
            "status_summary": state["status_summary"], "error": None}


# --- the model ---------------------------------------------------------------


def build() -> dict[str, Any]:
    """The whole surface as one JSON-able model, read now.

    Raises `TorchaError` only when the project has no readable `agents.json`:
    without a declaration there is no team, and every other absence is a fact the
    model reports instead of a reason to refuse.
    """
    config = load_config()
    registry, registry_error = _registry()
    snapshot, live_error = _live(registry, config)
    entries = _mapping(_mapping(_mapping(registry).get("herdr")).get("tabs"))

    roles: list[dict[str, Any]] = []
    for item in config["tabs"]:
        key = item["key"]
        entry = entries.get(key)
        entry = entry if isinstance(entry, dict) else None
        if entry is None:
            state = RoleState.NOT_ADOPTED
            detail = RoleState.DETAIL[RoleState.NOT_ADOPTED]
        elif snapshot is None:
            state = RoleState.UNKNOWN
            detail = live_error or "the live workspace could not be read"
        else:
            state, detail = role_state(entry, snapshot)
        roles.append({
            "key": key,
            "name": item["name"],
            "role": item["role"],
            "instructions": item["instructions"],
            "state": state,
            "detail": detail,
            "registry": _registry_entry(entry),
            "prompt": _prompt(item, config, entry),
            "handoffs": _handoffs(key),
        })

    alive = sum(1 for role in roles if role["state"] == RoleState.ALIVE)
    diverged = any(role["state"] in RoleState.DIVERGENT for role in roles)
    return {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "project": {"name": project.PROJECT_NAME, "path": str(project.PROJECT_DIR)},
        "config": _config_block(config),
        "registry": {
            "present": registry is not None,
            "error": registry_error,
            "status": _mapping(registry).get("status"),
            "updated_at": _mapping(registry).get("updated_at"),
            "space_id": _mapping(_mapping(registry).get("herdr")).get("space_id"),
        },
        "live": {"available": snapshot is not None, "error": live_error},
        "repository": _repository(),
        "roles": roles,
        "summary": {
            "roles": len(roles),
            "alive": alive,
            "diverged": diverged,
            "handoffs": sum(role["handoffs"]["total"] for role in roles),
            "roles_with_handoffs": sum(1 for role in roles
                                       if role["handoffs"]["total"]),
        },
    }
