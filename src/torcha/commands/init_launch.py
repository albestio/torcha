# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The launch offers of `init`: ask before opening the tabs, then open them."""

from __future__ import annotations

import sys

from .. import preflight
from ..bootstrap import bootstrap_mode, pi_argv, write_bootstrap_files
from .init_team import recorded_sessions
from ..config import load_config
from ..errors import TorchaError
# Cerrar una tab y abrirla con `--argv` es una operación, y vive en la primitiva
# (`herdr.create_tab`), no en otro comando: un comando que pidiera prestados los
# ayudantes de `start` ataba las dos rutas a que una no cambiara nunca.
from ..herdr import create_tab, tab_id, wait_for_agent
from ..live import (LiveTab, live_payload, match_tab_entry,
                    report_tabs_without_agent, role_tabs)
from ..output import log, note
from ..team import session_to_launch

# --- bringing the named tabs to life --------------------------------------

# The same wait `start` gives an agent, kept in module constants so a run and a
# test can shorten it without a second launcher.
AGENT_TIMEOUT = 60.0
AGENT_INTERVAL = 1.0

CALL_UP_PROMPT = "Choose 1 start / 2 later (default 2 later): "

_START_CHOICES = ("1", "start")

_COUNT_WORDS = {2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six",
                7: "Seven", 8: "Eight", 9: "Nine", 10: "Ten"}


def _count_word(count: int) -> str:
    return _COUNT_WORDS.get(count, str(count))


def call_up_offer(names: list[str]) -> str:
    """The menu that offers to start Pi in the named tabs that have no agent.

    The list is one sentence and not one line per tab, because the header has to
    stay readable above a two-line option. Option 2 is the default, and its text
    says what it means: the tabs are not touched and the roles stay pending.
    """
    if len(names) == 1:
        subject = f"One tab is named but has no agent running: {names[0]}."
    else:
        subject = (f"{_count_word(len(names))} tabs are named but have no "
                   f"agent running: {', '.join(names)}.")
    first = "  1) Start Pi in them now (recommended)"
    return "\n".join([
        subject,
        "",
        f"{first}   closes each tab and reopens it with the",
        " " * (len(first) + 3) + "role's bootstrap; the tab id changes",
        "  2) Later - do not touch them; they stay pending",
        "",
    ])


def _interactive() -> bool:
    """Whether this run may ask the human: the same test `init` makes."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def _idle_roles(skeleton: list[dict], live_tabs: list[LiveTab],
                own_tab_id: str | None) -> list[tuple[dict, LiveTab]]:
    """The skeleton roles whose named tab is open with no agent in it.

    `role_tabs` is the one predicate for who is a role, so the setup marker, a
    tab Herdr still names after its number and the caller's own tab reach
    neither the proposal nor the launch. The pairing is by live name, because
    the skeleton copies the live name verbatim: a configured name that no tab on
    screen carries is not a tab this run may close.
    """
    idle = {tab.name: tab for tab in role_tabs(live_tabs, own_tab_id)
            if not tab.has_agent}
    return [(item, idle[item["name"]]) for item in skeleton
            if item.get("name") in idle]


def _start_agents(idle: list[tuple[dict, LiveTab]], payload: dict,
                  config: dict, say=log, fresh: bool = False) -> dict[str, str]:
    """Close and reopen each idle tab with Pi, one report per tab.

    A tab that fails is reported and the run goes on with the next one: one
    broken tab does not make the team worse, and it never changes the exit code
    of a run that otherwise succeeded. The ids the registry keeps are the ones
    the listing reports after the reopen, never the closed tab's.

    Reopening a tab is reopening a conversation: the id comes from the record the
    registry already holds, through the one rule every launch shares, so a
    re-run of `init` continues the thread instead of abandoning it. `fresh` is
    the way to ask for a new one.
    """
    space = payload.get("space_id")
    known_ids = {tab["tab_id"] for tab in payload.get("tabs") or []
                 if tab.get("tab_id")}
    executable = config["pi"]["executable"]
    mode = bootstrap_mode(config)
    recorded = recorded_sessions()

    launched: dict[str, str] = {}
    for item, tab in idle:
        name = item.get("name") or item["key"]
        if not space:
            note(f"{name}: there is no Herdr space to open the tab in.")
            continue
        if not tab.tab_id:
            note(f"{name}: Herdr reports no tab id for it; nothing was touched.")
            continue
        session_id = session_to_launch(recorded.get(item["key"]),
                                       fresh=fresh).session_id
        # El llamador ya comprobó que el modo no es `none`, y `pi_argv` solo
        # devuelve None en ese modo: no hay argv nulo que rechazar aquí.
        argv = pi_argv(config, item, session_id)
        # `pi` reads the file, not the mode: the launch needs it on disk now.
        write_bootstrap_files([item], mode)
        try:
            created = create_tab(name, space, argv, previous_tab=tab.tab_id,
                                 known_ids=known_ids, label=item["key"])
        except TorchaError as exc:
            note(f"{name}: could not be started: {exc}")
            continue
        if created is None:
            note(f"{name}: the tab was closed and the new one could not be "
                 f"created.")
            continue
        if not wait_for_agent(created["terminal_id"], executable,
                              AGENT_TIMEOUT, AGENT_INTERVAL):
            note(f"{name}: the tab was recreated but the agent did not appear "
                 f"in {AGENT_TIMEOUT:g}s.")
            continue
        launched[item["key"]] = session_id
        say(f"{name}: Pi started in a new tab ({created['tab_id']}).")
    return launched


def _maybe_bring_up_agents(candidates, skeleton: list[dict],
                           live_tabs: list[LiveTab], payload: dict,
                           own_tab_id: str | None,
                           seen: set[tuple[str, str | None]] | None,
                           say=log, fresh: bool = False
                           ) -> tuple[dict[str, str], dict, list[LiveTab]]:
    """Offer once to start Pi in the named tabs that have no agent, and do it.

    Returns the sessions started and the listing re-read afterwards, so the
    interview carries the new tab ids: reopening changes the id of the tab and
    the setup session joins its agents by that id. A run whose terminal cannot
    be asked, a human who answers "later" and a project with no startup prompt
    all leave the roles pending and print the way forward instead.
    """
    idle = _idle_roles(skeleton, live_tabs, own_tab_id)
    # La configuración se lee una vez, y solo si el humano puede ser preguntado:
    # el modo decide si hay algo que arrancar.
    config = load_config() if idle and _interactive() else None
    if config is not None and bootstrap_mode(config) != "none":
        say(call_up_offer([item.get("name") or item["key"]
                           for item, _tab in idle]))
        say(CALL_UP_PROMPT)
        if preflight.read_answer().strip().casefold() in _START_CHOICES:
            launched = _start_agents(idle, payload, config, say, fresh)
            # Los ids cambiaron con las tabs: `ls` dice a quién preguntar.
            payload, live_tabs = live_payload(candidates)
            report_tabs_without_agent(live_tabs, own_tab_id, seen)
            return launched, payload, live_tabs
    report_tabs_without_agent(live_tabs, own_tab_id, seen)
    return {}, payload, live_tabs


START_PI_PROMPT = "Choose 1 start / 2 leave them for later (default 1 start): "


def start_offer(names: list[str]) -> str:
    """The menu that offers to open the sessions of tabs this run will create.

    Asked before the tabs exist, because the answer decides whether each one is
    created with its Pi already running. Deferring is a real option and not a
    retry: `torcha start` opens the session later.
    """
    if len(names) == 1:
        subject = f"One tab is about to be created: {names[0]}."
        options = ["  1) Start Pi in it now (default)",
                   "  2) Create it without Pi; 'torcha start' opens its session "
                   "later"]
    else:
        subject = (f"{_count_word(len(names))} tabs are about to be created: "
                   f"{', '.join(names)}.")
        options = ["  1) Start Pi in them now (default)",
                   "  2) Create them without Pi; 'torcha start' opens their "
                   "sessions later"]
    return "\n".join([subject, "", *options, ""])


def _planned_tabs(tabs_config: list[dict], current_tabs: list[dict],
                  has_space: bool,
                  recorded_ids: dict[str, str] | None = None) -> list[dict]:
    """The configured tabs this run will create, mirroring the creation loop.

    The `claimed` set is rebuilt instead of shared with the loop: asking about a
    count needs a pure answer, and the loop keeps its own. `recorded_ids` is the
    same record the loop matches by, so the offer and the loop cannot disagree
    about which role already has its tab.
    """
    planned: list[dict] = []
    claimed: set[str] = set()
    for index, item in enumerate(tabs_config):
        found = match_tab_entry(item["name"], current_tabs, claimed,
                                (recorded_ids or {}).get(item["key"]))
        if found is not None:
            claimed.add(tab_id(found) or "")
            continue
        if index == 0 and not has_space:
            continue
        planned.append(item)
    return planned


def _start_pi_now(names: list[str], config: dict, say=log,
                  plain: bool = False) -> bool:
    """Whether to launch Pi in the tabs about to be created.

    An interactive run asks, and Enter starts them: the human has just decided
    the team, and a tab with no session is a half-built team. `--plain` means
    "do not ask" like every other question of this command, so a run that cannot
    or must not ask keeps the documented meaning of the flag: materialise,
    sessions included. `bootstrap: none` has nothing to start.
    """
    if bootstrap_mode(config) == "none":
        # Nothing to launch: no prompt means no session to open, so the caller
        # must not wait for an application that is not coming. The mode prints
        # its own line.
        return False
    if not names or plain or not _interactive():
        return True
    say(start_offer(names))
    say(START_PI_PROMPT)
    answer = preflight.read_answer().strip().casefold()
    return answer in _START_CHOICES or not answer

