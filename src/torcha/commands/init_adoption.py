# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The adoption of the session already open, for `init`."""

from __future__ import annotations

from ..config import SINGLE_ROLE_TABS
from ..errors import TorchaError
from ..herdr import own_terminal, tab_id
from ..live import LiveTab, orchestrator_candidates
from ..output import log, note


def _tab_role_cell(entry: dict, own_tab_id: str | None) -> str:
    """What the listing says about one tab: its role, or why it carries none."""
    if own_tab_id and entry.get("tab_id") == own_tab_id:
        return "this command's tab"
    return str(entry.get("role") or "no role")


def _own_tab_id_from(tabs: list[dict]) -> str | None:
    """The tab this command runs in, resolved against the listing already read.

    Asking Herdr for another listing here would be a poll, not a measurement: the
    run has just reconciled the workspace, and this is that same state. The
    terminal is the identity; a run outside Herdr has none and nothing is
    excluded.
    """
    try:
        terminal = own_terminal()
    except OSError:
        # A report never gets to fail a run that has already finished.
        return None
    if not terminal:
        return None
    for tab in tabs:
        for item in tab.get("terminals") or []:
            if isinstance(item, dict) and item.get("terminal") == terminal:
                return tab_id(tab)
    return None


def _adopt_open_session(live_tabs: list[LiveTab], own_tab_id: str | None,
                        say=log) -> list[dict[str, str]]:
    """The skeleton of a project whose only open session becomes the orchestrator.

    `role_tabs` keeps its meaning for a team that exists: a tab Herdr still names
    after its number is not a role. A project with no `agents.json` and no role
    tab is the named exception -- that session is the only thing that can hold
    context about the project -- and it takes the coordinating slot only.

    The tab is renamed to the name the configuration declares, so the config and
    the tab agree, this run recovers that tab instead of opening another, and the
    next `init` adopts it by name like any other role. One candidate is adopted
    without asking; with several the interview puts them in front of the human,
    and nothing is adopted here.
    """
    # `run_app` es un nombre que la suite intercepta en `init`, y `init` lo tiene
    # que seguir exponiendo: se pide al usarlo, porque una copia de arriba no
    # vería ese parche. No se levanta nunca: `run_app` se queda en `init` (es una
    # de las costuras que los tests parchean) y un import de arriba sería además
    # un ciclo, porque `init` importa este módulo.
    from .init import run_app

    candidates = orchestrator_candidates(live_tabs, own_tab_id)
    if len(candidates) != 1:
        return []
    tab = candidates[0]
    if not tab.tab_id:
        return []
    adopted = dict(SINGLE_ROLE_TABS[0])
    try:
        run_app(["do", "tab.rename", "--id", tab.tab_id,
                 "--name", adopted["name"]])
    except TorchaError as exc:
        # Sin el renombrado la configuración y la tab no dirían lo mismo, y el
        # siguiente `init` abriría otra: mejor dejar el equipo a la entrevista.
        note(f"Could not rename the open session in tab {tab.tab_id}: {exc}. "
             "It stays out of the team.")
        return []
    say(f"Adopted the open session in {tab.tab_id} as the orchestrator.")
    return [adopted]
