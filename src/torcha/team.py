"""The team's state, decided once: what a role is right now.

This is the domain layer the commands share. `Snapshot` is the world as one run
of a command sees it, and `role_state` is the only rule that turns that world
into a verdict about a role. `status` rules on the verdict and `ls` reports it
unchanged, so the two can never disagree about what `alive` means.

It decides, and does nothing else: no process is started here (`run_app` and
`run_hc` stay in `herdr.py`, so the fetch belongs to the command that owns the
run), nothing is printed, asked or exited, and no argument is parsed. The
dependency direction is `commands → team → herdr`, and nothing under
`torcha.commands` is imported.

The verdict asks the terminal's foreground, and only that. `app` from
`herdr-app ls` is a claim the workspace makes about a tab -- on 2026-12-02
`tabcabin`'s porteador tab claimed `pi` over a `/usr/bin/bash` -- so it is never
consulted: a role is alive when the program in the terminal's foreground is the
configured executable. The price is one herdr-core read per terminal, which
`Snapshot` pays once per run and never once per role.

A known second truth, left standing on purpose: `live.LiveTab.has_agent` still
answers `bool(app)` for the discovery and proposal loops. Routing those through
the foreground would put an `hc get` inside a loop over every live tab, which is
the multiplication the snapshot's memo exists to prevent. T5 closes it, when
those loops share this snapshot instead of each buying its own reads; until then
`has_agent` says "the workspace claims an agent" and decides no role's state.
"""

from __future__ import annotations

import os
from typing import Any

from .config import configured_executable
from .herdr import (argv_is_shell, argv_runs, foreground_process, space_id,
                    tab_id, tab_name, tabs_of, terminal_info)


class RoleState:
    """The six states a role can be in, and the sentence that explains it.

    These names are the contract: they are what the `--json` payloads carry and
    what the human reads, so they are stated once, here, and never restated as a
    literal by a command.
    """

    ALIVE = "alive"
    DOWN = "down"
    MISSING = "missing"
    MOVED = "moved"
    NOT_ADOPTED = "not adopted"
    UNKNOWN = "unknown"

    NAMES = (ALIVE, DOWN, MISSING, MOVED, NOT_ADOPTED, UNKNOWN)

    # Only these mean the registry no longer describes reality. A role that is
    # down is information, not a divergence: not every agent has to be running.
    DIVERGENT = frozenset({MISSING, MOVED})

    # The states whose detail is one sentence whatever else was found. The rest
    # say what was read -- the pid, the rename, the cause -- so their detail is
    # composed where that evidence is, and is never invented here.
    DETAIL = {
        DOWN: "no agent (shell)",
        NOT_ADOPTED: "no tab in the registry",
    }


class Snapshot:
    """One role-visible view of the world, built once per command run.

    The space the registry recorded and `herdr-app ls` still reports, the tabs
    and terminals inside it, the registry itself, the loaded `agents.json` and
    the executable a role has to be running: a consumer receives this instead of
    meeting the workspace again.

    The one live read `herdr-app` cannot answer is the program in a terminal's
    foreground, so it is bought from herdr-core -- and bought here, memoised per
    terminal id. A run therefore pays one `hc get` per terminal, not one per
    `role_state` call, which is what keeps the verdict affordable for a team.

    `config` is the loaded `agents.json` when the command that built the snapshot
    read it, and the executable comes from that same value when it is there. A
    command that rules on the registry alone (`status`) passes nothing, so the
    executable is read from the project's configuration by `config`'s one
    tolerant reader instead of being defaulted here: two commands deciding
    `alive` against two different executables would be two verdicts for one role.
    """

    def __init__(self, registry: dict[str, Any] | None,
                 spaces: list[dict[str, Any]],
                 config: dict[str, Any] | None = None) -> None:
        self.registry = registry
        self.spaces = spaces
        self.config = config
        pi = (config or {}).get("pi")
        self.executable = (pi.get("executable") if isinstance(pi, dict) else None) \
            or configured_executable()
        # The space the registry recorded, when `herdr-app ls` still reports it.
        # The check is on `wanted`, not on the live id: two unknowns are not a
        # match. Pairing a role with a space we cannot identify would produce the
        # claim "the tab no longer exists" from data that supports only "we do not
        # know the space", so no recorded space is no space to compare against.
        self.wanted = ((registry or {}).get("herdr") or {}).get("space_id")
        self.space = (next((space for space in spaces
                            if space_id(space) == self.wanted), None)
                      if self.wanted else None)
        self.tabs = tabs_of(self.space) if self.space is not None else []
        self._terminals: dict[str | None, dict[str, Any] | None] = {}

    def tab(self, wanted_id: str | None) -> dict[str, Any] | None:
        """The live tab the registry recorded by id, or None."""
        return next((tab for tab in self.tabs if tab_id(tab) == wanted_id), None)

    def terminal_info(self, terminal_id: str | None) -> dict[str, Any] | None:
        """What herdr-core reports about the terminal, asked once per terminal."""
        if terminal_id not in self._terminals:
            self._terminals[terminal_id] = (terminal_info(terminal_id)
                                            if terminal_id else None)
        return self._terminals[terminal_id]


def _find_terminal(tab: dict[str, Any],
                   terminal_id: str | None) -> dict[str, Any] | None:
    for terminal in tab.get("terminals") or []:
        if isinstance(terminal, dict) and terminal.get("terminal") == terminal_id:
            return terminal
    return None


def role_state(entry: dict[str, Any], snapshot: Snapshot) -> tuple[str, str]:
    """What this role is right now, and the sentence that says why.

    The one verdict: `status` rules on it and `ls` reports it unchanged, so both
    always agree about what a state means. It reads the program in the terminal's
    foreground and the pid herdr-core reports. It does not read `app`: that is
    the workspace's claim about a tab, and a claim is not a process.
    """
    if snapshot.space is None:
        return RoleState.MISSING, "the space no longer exists"

    tab = snapshot.tab(entry.get("tab_id"))
    if tab is None:
        return RoleState.MISSING, "the tab no longer exists"

    terminal_id = entry.get("terminal_id")
    terminal = _find_terminal(tab, terminal_id)
    if terminal is None:
        return RoleState.MISSING, "the terminal no longer exists"

    argv, live = foreground_process(snapshot.terminal_info(terminal_id))
    if not argv:
        # The terminal is there, but neither herdr-core nor the workspace names
        # the program inside it: that is not a verdict, it is a missing one.
        return RoleState.UNKNOWN, "the foreground process could not be read"

    if not argv_runs(argv, snapshot.executable):
        detail = (RoleState.DETAIL[RoleState.DOWN] if argv_is_shell(argv)
                  else f"no agent ({os.path.basename(argv[0])})")
        return RoleState.DOWN, detail

    recorded = entry.get("pid")
    if recorded and live and recorded != live:
        return RoleState.MOVED, f"the pid changed: {recorded} → {live}"

    detail = f"pid {live}" if live else "no pid"
    renamed = tab_name(tab)
    if renamed and entry.get("name") and renamed != entry["name"]:
        detail += f", renamed to {renamed!r}"
    return RoleState.ALIVE, detail
