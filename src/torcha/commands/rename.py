# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The rename command: give a role's tab its final name.

The agent never touches `herdr-app`. It asks torcha by role, and torcha
resolves the tab id from the registry, checks the tab still exists and performs
the rename.
"""

from __future__ import annotations

from .. import project
from ..config import load_config
from ..errors import TorchaError
from ..herdr import get_spaces, parse_json_output, run_app, tab_id, tabs_of
from ..output import log, note
from ..registry import load_registry, save_registry


def _configured_name(role: str) -> str | None:
    """The name `agents.json` gives this role, or None when it does not name it.

    This command cannot keep the two files in step: `agents.json` is the truth a
    human edits, and the registry is what this command writes. Reading the file
    is how the run knows whether it just left them disagreeing.
    """
    try:
        config = load_config()
    except TorchaError:
        return None
    for tab in config["tabs"]:
        if tab["key"] == role:
            return str(tab["name"])
    return None


def rename(role: str, name: str) -> int:
    name = name.strip()
    if not name:
        note("The new name cannot be empty.")
        return 1

    registry = load_registry()
    entries = (registry.get("herdr") or {}).get("tabs") or {}
    entry = entries.get(role)
    if entry is None:
        note(f"There is no role {role!r} in the registry. Run 'torcha init'.")
        return 1

    tab = entry.get("tab_id")
    if not tab:
        note(f"{role}: the registry has no tab_id; run 'torcha init'.")
        return 1

    data = parse_json_output(run_app(["ls"]), "herdr-app ls")
    exists = any(tab_id(inner) == tab
                 for space in get_spaces(data) for inner in tabs_of(space))
    if not exists:
        note(f"{role}: tab {tab} no longer exists.")
        return 1

    try:
        run_app(["do", "tab.rename", "--id", tab, "--name", name])
    except TorchaError as exc:
        note(f"{role}: {exc}")
        return 1

    entry["name"] = name
    save_registry(registry)
    log(f"{role}: tab renamed to {name!r}")
    # El fichero que este comando no puede tocar: si sigue llamando al rol por el
    # nombre viejo, el humano tiene que saberlo una vez, no tropezarse con una
    # segunda tab. `init` reconoce la tab por el id que el registro guarda, así
    # que la discrepancia no duplica nada; callarla sí deja dos verdades.
    configured = _configured_name(role)
    if configured is not None and configured.casefold() != name.casefold():
        note(f"{project.CONFIG_FILE} still calls this role {configured!r}, so "
             "the file and the tab now disagree. 'torcha init' matches the tab "
             "by the id the registry records and reuses it either way; edit the "
             "name in that file to make the two agree.")
    return 0
