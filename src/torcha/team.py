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

The verdict still reads `app` from `herdr-app ls`. That is deliberate: this
layer collapses the two copies of the rule, it does not decide whether `app` is
evidence of a live agent.
"""

from __future__ import annotations

from typing import Any

from .herdr import space_id, tab_id, tab_name, tabs_of, terminal_pid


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
    and terminals inside it, the registry itself and the loaded `agents.json`: a
    consumer receives this instead of meeting the workspace again. The one live
    read left over is the pid in a terminal's foreground, which `herdr-app`
    cannot report; it is asked here, once per terminal, so two consumers of one
    snapshot never ask twice either.

    `config` is the loaded `agents.json` when the command that built the snapshot
    read it. `status` rules on the registry alone and passes nothing.
    """

    def __init__(self, registry: dict[str, Any] | None,
                 spaces: list[dict[str, Any]],
                 config: dict[str, Any] | None = None) -> None:
        self.registry = registry
        self.spaces = spaces
        self.config = config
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
        self._pids: dict[str | None, int | None] = {}

    def tab(self, wanted_id: str | None) -> dict[str, Any] | None:
        """The live tab the registry recorded by id, or None."""
        return next((tab for tab in self.tabs if tab_id(tab) == wanted_id), None)

    def pid_of(self, terminal_id: str | None) -> int | None:
        """The pid in the terminal's foreground, asked once per terminal."""
        if terminal_id not in self._pids:
            self._pids[terminal_id] = terminal_pid(terminal_id)
        return self._pids[terminal_id]


def _find_terminal(tab: dict[str, Any],
                   terminal_id: str | None) -> dict[str, Any] | None:
    for terminal in tab.get("terminals") or []:
        if isinstance(terminal, dict) and terminal.get("terminal") == terminal_id:
            return terminal
    return None


def role_state(entry: dict[str, Any], snapshot: Snapshot) -> tuple[str, str]:
    """What this role is right now, and the sentence that says why.

    The one verdict: `status` rules on it and `ls` reports it unchanged, so both
    always agree about what a state means. It reads `app` from `herdr-app ls` and
    takes the pid from herdr-core, exactly as each command did when it kept a
    private copy of this rule.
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

    if not terminal.get("app"):
        return RoleState.DOWN, RoleState.DETAIL[RoleState.DOWN]

    live = snapshot.pid_of(terminal_id)
    recorded = entry.get("pid")
    if recorded and live and recorded != live:
        return RoleState.MOVED, f"the pid changed: {recorded} → {live}"

    detail = f"pid {live}" if live else "no pid"
    renamed = tab_name(tab)
    if renamed and entry.get("name") and renamed != entry["name"]:
        detail += f", renamed to {renamed!r}"
    return RoleState.ALIVE, detail
