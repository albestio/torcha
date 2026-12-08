# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""Bootstrap prompts handed to every Pi session."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import project

# The team skill travels with the package, like the setup skill `init` loads:
# nothing has to exist in the target project for an agent to read it.
TEAM_SKILL = Path(__file__).resolve().parent / "skills" / "torcha" / "SKILL.md"


def bootstrap_path(key: str) -> Path:
    return project.BOOTSTRAP_DIR / f"{key}.md"

def bootstrap_text(item: dict[str, str], mode: str) -> str:
    """Prompt de arranque de un agente, según el modo configurado."""
    lines = [
        f"# Torcha bootstrap — {item['name']}",
        "",
        f"You are **{item['name']}** (`{item['key']}`), a member of the torcha team "
        f"for the project `{project.PROJECT_NAME}`.",
        "",
        "## Context",
        "",
        f"- Project root: `{project.PROJECT_DIR}`",
        f"- Role: {item['role']}",
        "",
    ]
    if item.get("instructions"):
        lines += ["## Instructions", "", item["instructions"], ""]
    if mode == "recover":
        lines += [
            "## Recovery protocol",
            "",
            "1. Confirm your identity, your role and the project root.",
            "",
            f"2. Read your latest handoff: the newest file anywhere under "
            f"`.torcha/handoffs/{item['key']}/`, at any depth — the layout has one"
            "   directory per author. It is the state your previous",
            "   session left. If there is none, say so and continue. This document",
            "   is read here, at the start of a session; a handoff is written only",
            "   when this session is about to be replaced by its successor, not at",
            "   the end of a working day, and 'save the session' means memory, not",
            "   a handoff.",
            "",
            "3. Validate that handoff against the repository before trusting it:",
            "   compare its `git.head` with `git rev-parse HEAD`. If HEAD moved, the",
            "   handoff is stale — re-measure what it claims and say what changed.",
            "   The working tree is the source of truth, never the document.",
            "",
            "4. Consult Engram for durable knowledge about this role:",
            "   `mem_search` with the project and your role, then",
            "   `mem_get_observation` on the best hit and read it in full; a snippet",
            "   is not enough. If there is nothing, say so and continue.",
            "",
            "5. Reply with a short recovery summary: what you were doing, what is",
            "   done, what is pending, and anything the repository contradicts.",
            "",
            "6. Declare `READY` only when you can continue safely, then wait for",
            "   instructions. Do not start work on your own.",
            "",
        ]
    else:
        lines += [
            "## Now",
            "",
            "Reply with one short line confirming who you are, then wait for instructions.",
            "Do not run any command, do not inspect the repository and do not start "
            "work on your own.",
            "",
        ]
    return "\n".join(lines)

# The two modes that render a prompt: `none` launches no session, so it never
# writes a file and there is nothing to compare.
RENDERED_MODES = ("greet", "recover")

RECORDED_MODE_FIELD = "bootstrap_mode"
"""The registry key that records the mode a role's file was rendered in.

A swap renders `recover` for the successor of a session even when `agents.json`
configures `greet`, and the successor is exactly the agent that has to read the
recovery protocol, so the file and the configuration disagree on purpose. The
next launch therefore cannot decide from `agents.json` alone which prompt the
file is expected to hold; the mode travels with the tab, in the entry the swap
already writes, and this key is where. Its absence means the configuration is
the only truth, which is every registry written before this key existed and
every role `init` has just rendered.
"""

# What a launch tells the human when `bootstrap: none` leaves no argv: a tab
# opened without one is a bare shell, never a session. It lives here, with the
# modes, because this is its one home; the commands that print it import it and
# add their own full stop.
BOOTSTRAP_DISABLED_REFUSAL = "bootstrap is disabled in agents.json"


def bootstrap_mode(config: dict[str, Any]) -> str:
    """The configured mode, read here and nowhere else.

    `config.parse_bootstrap` is the one place that validates the mode and this
    is the one place that reads it back out of the parsed configuration, so a
    command asks what the mode is instead of indexing the dict. The value is
    already normalised by the time it gets here: this returns it unchanged and
    never re-validates, because a second parser is how two answers appear.
    """
    return config["pi"]["bootstrap"]


def recorded_bootstrap_mode(entry: dict[str, Any] | None) -> str | None:
    """The mode the registry records for this role, when it records one.

    Only a rendered mode can be recorded: `none` renders no file, so no file can
    be said to hold it. A value this build does not know is ignored rather than
    trusted, and the comparison falls back to `agents.json`: an unknown mode
    names nothing, and guessing one would be the guard deciding a prompt nobody
    rendered.

    This is half of the rule, not the whole of it: `bootstrap_disagreement`
    compares the file with `recorded or bootstrap_mode(config)`, so absence is the
    configuration answering, never a mode invented here.
    """
    recorded = (entry or {}).get(RECORDED_MODE_FIELD)
    return recorded if recorded in RENDERED_MODES else None


def _shown_path(path: Path) -> str:
    try:
        return path.relative_to(project.PROJECT_DIR).as_posix()
    except ValueError:
        return str(path)


def bootstrap_disagreement(key: str, item: dict[str, str],
                           config: dict[str, Any],
                           entry: dict[str, Any] | None = None) -> str | None:
    """Why `pi` would read a prompt other than the expected one, or None.

    The mode is not consulted at launch: it is rendered into this file, and the
    file is what `pi` reads as its first message. Editing `agents.json` from
    `greet` to `recover` therefore changes nothing until something renders the
    file again, so a launch whose file disagrees refuses instead of running the
    old prompt in silence. `torcha init` is the command that renders them.

    `entry` is the role's registry entry, and the expected mode is decided here
    and nowhere else: what that entry records when a swap rendered this file,
    otherwise `agents.json` (`recorded_bootstrap_mode`). The sentence names the
    source that was used -- a refusal that blamed `agents.json` for a mode the
    registry recorded would send the human to the wrong place -- and there is no
    third case in which any other mode would be accepted. Every caller passes the
    same inputs, so `start`, `resume`, `doctor` and `inspect` cannot disagree
    about whether a file is one torcha wrote.

    Writes nothing: the file is authoritative, and reconciling it is explicit.
    """
    recorded_mode = recorded_bootstrap_mode(entry)
    mode = recorded_mode or bootstrap_mode(config)
    expected = (f"the registry records the {mode!r} mode for it"
                if recorded_mode is not None
                else f"agents.json configures the {mode!r} mode")
    path = bootstrap_path(key)
    shown = _shown_path(path)
    if not path.is_file():
        return f"the bootstrap file {shown} does not exist"
    try:
        content = path.read_text(encoding="utf-8")
    except OSError as exc:
        return f"the bootstrap file {shown} cannot be read: {exc}"
    if content == bootstrap_text(item, mode):
        return None
    written = next((other for other in RENDERED_MODES
                    if content == bootstrap_text(item, other)), None)
    if written is None:
        return (f"the bootstrap file {shown} holds neither the 'greet' nor the "
                f"'recover' prompt, but {expected}")
    return (f"the bootstrap file {shown} holds the {written!r} prompt, "
            f"but {expected}")


def write_bootstrap_files(tabs: list[dict[str, str]], mode: str) -> list[Path]:
    project.BOOTSTRAP_DIR.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for item in tabs:
        path = bootstrap_path(item["key"])
        content = bootstrap_text(item, mode)
        if not path.exists() or path.read_text(encoding="utf-8") != content:
            path.write_text(content, encoding="utf-8")
        written.append(path)
    return written

def pi_argv(config: dict[str, Any], item: dict[str, str],
            session_id: str | None = None) -> list[str] | None:
    """The argv that starts Pi with the bootstrap prompt as its first message.

    The prompt travels as an `@file` reference: there is no race with Pi's
    startup and no quoting of quotes, newlines or backticks. torcha assigns
    the `--session-id`, so the id is known from the start and the handoff can
    check that this session wrote it and not an earlier one.

    Every launch also gets the packaged team skill with an absolute `--skill`
    path: catching up and handing over cannot be commands, because `recover`
    and `handoff run --swap` both refuse the terminal running them, so the
    procedure has to be in the agent's own context from the first turn. The
    token cost in every session is accepted on purpose.

    Does not render the prompt: whoever needs a mode other than the configured
    one writes the file first with `write_bootstrap_files(tabs, mode)`.
    """
    if bootstrap_mode(config) == "none":
        return None
    relative = bootstrap_path(item["key"]).relative_to(project.PROJECT_DIR).as_posix()
    argv = [config["pi"]["executable"], "--skill", str(TEAM_SKILL)]
    if session_id:
        argv += ["--session-id", session_id]
    return argv + [f"@{relative}"]
