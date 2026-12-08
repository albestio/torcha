# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The inspect command: serve the team, its prompts and its handoffs on loopback.

The surface answers on `127.0.0.1` and only there (`inspect_server` owns that
rule), it reads the project it was launched in and never another one, and the two
things it can do are the two commands that repair a role: `start` and
`handoff catch-up`. Nothing else is reachable from a browser.

One guard is added here because only this process knows it: the tab the surface
was started from. Replacing that tab kills the server halfway through the action
and leaves a role with no agent and no page to report it from, which is the same
reason the catch-up refuses the terminal running it.
"""

from __future__ import annotations

import json
import sys
import webbrowser
from typing import Callable

from .. import project
from ..errors import TorchaError
from ..inspect import build
from ..inspect_server import DEFAULT_PORT, Surface, make_server
from ..live import own_tab
from ..output import log, note
from ..registry import load_registry
from .handoff import catch_up
from .start import start

# The page's second action is still the recover action -- its form posts to
# `/role/<key>/recover` -- and it runs the catch-up `handoff catch-up` runs: one
# command with a name in each surface, never two functions.
recover = catch_up

OWN_TAB_REFUSAL = (
    "{role}: this surface runs in that role's own tab, so launching or "
    "recovering it would replace the process serving this page")


def _own_tab_id() -> str | None:
    """The tab this process was started in, when Herdr can say which it is."""
    try:
        found = own_tab() or {}
    except (TorchaError, OSError):
        return None
    tab = found.get("id") if isinstance(found, dict) else None
    return tab if isinstance(tab, str) and tab else None


def _recorded_tab(role: str) -> str | None:
    """The tab the registry records for a role, read now: a launch rewrites it."""
    try:
        registry = load_registry()
    except TorchaError:
        return None
    entries = (registry.get("herdr") or {}).get("tabs") or {}
    entry = entries.get(role) if isinstance(entries, dict) else None
    tab = entry.get("tab_id") if isinstance(entry, dict) else None
    return tab if isinstance(tab, str) and tab else None


def _refusal(role: str) -> str | None:
    own = _own_tab_id()
    if own is None or _recorded_tab(role) != own:
        return None
    return OWN_TAB_REFUSAL.format(role=role)


def actions() -> dict[str, Callable[[str], int]]:
    """The two actions the page may run, both behind the one guard above."""

    def guarded(role: str, run: Callable[[str], int]) -> int:
        refusal = _refusal(role)
        if refusal is not None:
            note(refusal)
            return 1
        return run(role)

    return {
        "launch": lambda role: guarded(role, lambda key: start(role=key)),
        "recover": lambda role: guarded(role, recover),
    }


def inspect(*, port: int = DEFAULT_PORT, open_browser: bool = True,
            as_json: bool = False) -> int:
    """Print the model, or serve it until Ctrl-C.

    The model is built once before the socket exists, so a project with no
    `agents.json` refuses with the command's own message instead of serving a
    page whose every request fails.
    """
    if as_json:
        print(json.dumps(build(), indent=2, ensure_ascii=False))
        return 0

    if not 0 <= port <= 65535:
        raise TorchaError(
            f"--port must be between 0 and 65535, and {port} is not.")

    build()
    surface = Surface(loader=build, actions=actions())
    try:
        server = make_server(surface, port=port)
    except OSError as exc:
        raise TorchaError(
            f"Could not serve on 127.0.0.1:{port}: {exc}") from exc

    url = f"http://127.0.0.1:{server.server_address[1]}/"
    log(f"Inspecting {project.PROJECT_NAME} at {url} — Ctrl-C stops it")
    if open_browser:
        try:
            opened = webbrowser.open(url)
        except (OSError, webbrowser.Error):
            opened = False
        if not opened:
            note("No browser was opened; the URL above works.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log("Stopped.")
    finally:
        server.server_close()
        sys.stderr.flush()
    return 0
