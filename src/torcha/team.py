# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The team's state, decided once: what a role is right now.

This is the domain layer the commands share. `Snapshot` is the world as one run
of a command sees it, and `role_state` is the only rule that turns that world
into a verdict about a role. `status` rules on the verdict and `inspect` shows
it, so the two can never disagree about what `alive` means.

`launch_plan` is the same for a launch: which prompt, which session, resume or
fresh, and whether at all. It spawns nothing; the mechanical sequence -- close
the tab, open it with `--argv`, re-read `ls` -- is `herdr.create_tab`, and the
composition every launching command shares -- the space the tab goes in or the
fact that it is gone, the recorded tab to release, and the ids or the reason it
has none -- is `herdr.open_role_tab`.

Which session that launch gets is `session_to_launch`, and it is one function
because it is one rule: the id the registry recorded is resumed, `--fresh` is
the explicit way to start another one, and a role with nothing recorded starts
new because there is nothing to resume. `start` plans with it and `init` asks it
directly at the three places it opens a tab, so the two roads to the same argv
still agree on the conversation -- `init` is not routed through `launch_plan`,
which keeps deciding the tab and the prompt and nothing else.

It decides, and does nothing else: no process is started here (`run_app` and
`run_hc` stay in `herdr.py`, so the fetch belongs to the command that owns the
run), nothing is printed, asked or exited, and no argument is parsed. The one
exception is `send_to_role`, which types one text into a role's terminal: the
guards in front of that send read a live terminal, and composing them per command
is how two verbs came to disagree about who may be typed into. The dependency
direction is `commands → team → herdr`, and nothing under `torcha.commands` is
imported.

The verdict asks the terminal's foreground, and only that. `app` from
`herdr-app ls` is a claim the workspace makes about a tab -- on 2026-12-02
`tabcabin`'s porteador tab claimed `pi` over a `/usr/bin/bash` -- so it is never
consulted: a role is alive when the program in the terminal's foreground is the
configured executable **and** that program runs the conversation the registry
recorded. The executable alone is not the role: `torcha` launches every agent
with `--session-id <uuid>`, so the running conversation is readable from the
same answer, and a `pi` somebody started by hand in the role's tab carries none.
The price is one herdr-core read per terminal, which `Snapshot` pays once per run
and never once per role.

That read is also the only place the question is asked. `Foregrounds` owns the
questions a run asks about one terminal -- does its foreground run the configured
executable, is it a shell, which pid is in it, which session it carries -- and
answers all of them from one `hc get`, so a command that needs two of them pays
for one. `herdr.py` keeps the parsers that read an answer (`foreground_process`,
`argv_runs`, `argv_is_shell`) and the reads that must be fresh (`terminal_info`,
`wait_for_agent`, which polls a world that is changing); it no longer exports a
second decision about a terminal's foreground. The `--session-id` parser lives
here, beside the rule that obeys it, because which session a foreground runs is
the verdict's question and `herdr.py` reads the answer without owning it.

`role_state` is that rule applied to a tab the registry recorded; the half of it
a terminal's foreground decides is `foreground_state`, which is public because a
command that is about to close a tab must ask the same question `status` asks --
`init` decides whether to destroy a tab before any registry entry describes it,
and composing its own answer there is how two commands came to hold opposite
verdicts about one tab.

The claim is not the verdict: `live.LiveTab.claims_agent` is `bool(app)`, the
fact the workspace announces over OSC 7501, and every loop in `live.py` reports
it because routing those through the foreground would put an `hc get` inside a
loop over every live tab. A report may be a claim. A decision may not, so
`herdr.wait_for_agent` and `foreground_state` are the same rule read two ways --
one polls a world that is changing, the other answers from the memo `Snapshot`
paid for once -- and nothing closes, creates or fails a tab from the claim.
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from typing import Any

from .bootstrap import bootstrap_disagreement, bootstrap_mode, pi_argv
from .config import configured_executable
from .herdr import (agent_state, argv_is_shell, argv_runs, foreground_process,
                    osc_state, pid_is_ancestor, send_text, space_id, tab_id,
                    tab_name, tab_of_terminal, tabs_of, terminal_info)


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


class Foregrounds:
    """The questions one run asks about terminal foregrounds, asked once each.

    One terminal answers four questions in a run: does the program in its
    foreground run the configured executable, is that program an interactive
    shell, which pid is in it, and which Pi session it carries. Every one of
    them is read out of the same `hc get`, and each of them used to buy its own:
    `handoff`'s notice to the orchestrator paid three reads for one terminal.
    The answer is bought here, once per terminal, and the questions are asked
    against it.

    Reading and deciding stay apart on purpose. `argv_runs` and `argv_is_shell`
    remain parsers in `herdr.py`, over an answer somebody else read; the decision
    "the foreground of this terminal runs the configured executable" is composed
    here, once, for the whole product.

    The memo is per terminal and per object, never a module global: a run that
    replaces a tab reads a new terminal id, and a run that waits for a program to
    appear must poll a changing world instead of this (`herdr.wait_for_agent`).
    It also answers nothing about a terminal created by closing another, because
    herdr-core can hand a closed tab's id to the new one: a read taken before the
    close would then be reported as the terminal that replaced it.
    """

    def __init__(self, executable: str) -> None:
        self.executable = executable
        self._read: dict[str | None, dict[str, Any] | None] = {}

    def _info(self, terminal_id: str | None) -> dict[str, Any] | None:
        """Everything herdr-core reports about the terminal, asked once."""
        if terminal_id not in self._read:
            self._read[terminal_id] = (terminal_info(terminal_id)
                                       if terminal_id else None)
        return self._read[terminal_id]

    def argv(self, terminal_id: str | None) -> list[str]:
        """The argv of the program in the foreground, from that one answer."""
        return foreground_process(self._info(terminal_id))[0]

    def pid(self, terminal_id: str | None) -> int | None:
        """The pid of the program in the foreground, from that one answer."""
        return foreground_process(self._info(terminal_id))[1]

    def runs_agent(self, terminal_id: str | None) -> bool:
        """The one predicate: this terminal's foreground is that executable."""
        return argv_runs(self.argv(terminal_id), self.executable)

    def is_shell(self, terminal_id: str | None) -> bool:
        """True when the foreground is an interactive shell.

        `app` being empty is not enough: a program that reports nothing over OSC
        7501 looks identical, and sending text into it would type into live work.
        """
        return argv_is_shell(self.argv(terminal_id))

    def session(self, terminal_id: str | None) -> str | None:
        """The Pi session the foreground carries, from that same answer."""
        return argv_session(self.argv(terminal_id))

    def state(self, terminal_id: str | None) -> str | None:
        """The OSC state the program reported, from that same answer.

        `working` is a turn in flight, and a prompt sent into one lands in the
        middle of whatever that turn is doing; the state rides the same `hc get`
        the guards above already paid, so asking it costs no read.
        """
        return osc_state(self._info(terminal_id))


SESSION_FLAGS = ("--session-id", "--session")
"""Every spelling of the flag that names the conversation a Pi starts on."""


def argv_session(argv: list[str]) -> str | None:
    """The `--session-id` an argv carries, when it carries one.

    Torcha launches every agent with `--session-id <uuid>` (`pi_argv`), which is
    what makes the running conversation readable from the argv the verdict
    already holds. A `pi` started by hand carries none -- and that absence says
    nothing about which conversation it holds, because a hand-started Pi can
    resume any session, including the recorded one. Absence is therefore `None`
    here and no evidence anywhere; only an id that is present can be compared.
    Both spellings of the flag are read, because Pi accepts both: torcha writes
    `--session-id`, and a Pi started by hand in a real workspace used
    `--session <id>` (seen in `hc get t9y`, running the recorded conversation
    while the verdict called it unreadable). A parser that knew one spelling
    refused to resume a tab that was already on the right session.
    """
    for index, part in enumerate(argv):
        for flag in SESSION_FLAGS:
            if part.startswith(flag + "="):
                return part.split("=", 1)[1] or None
            if part == flag:
                following = argv[index + 1] if index + 1 < len(argv) else ""
                if following and not following.startswith("-"):
                    return following
                # A flag where the id should be is not an id: absence, not a value.
                return None
    return None


def runs_inside(foregrounds: Foregrounds, terminal_id: str | None) -> bool:
    """Whether this process is a descendant of the program in that terminal.

    Replacing a session from inside that same session kills the executor halfway
    through the swap, leaving a terminal with no agent and no way to report it.
    The pid comes out of the answer `foregrounds` already holds, so guarding a
    send costs no read of its own; `herdr.runs_inside` is the same decision when
    the caller holds no memo and must buy the pid.
    """
    return pid_is_ancestor(foregrounds.pid(terminal_id))


@dataclass(frozen=True)
class Delivery:
    """What one attempt to type into a role's terminal came to.

    `sent` is the only verdict a caller exits on. The other three are what the
    human is told: `problem` is why nothing was typed at all, `drift` is the tab
    that was renamed under the registry's label, and `queued` is an agent whose
    turn is still running, so the text waits behind it instead of landing in it.
    """

    sent: bool
    problem: str | None = None
    drift: str | None = None
    queued: bool = False


QUEUED = ("the agent is working; the message queues behind its current turn, "
          "so it has not been answered yet.")
"""The sentence a mid-turn agent gets, said the same way by every sender."""


def tab_identity(role: str, entry: dict[str, Any],
                 terminal: str) -> tuple[str | None, str | None]:
    """Whether the terminal is in the tab the registry records, and any drift.

    A terminal running the configured executable proves nothing about who is in
    it: terminal ids are reused, so the entry can end on another role's tab and
    the text meant for this role would reach a stranger. The tab id is the
    identity and it is fatal when it disagrees. The name is the human's label:
    renaming a tab in Herdr does not change who is inside it, so that is reported
    and the message still goes to the agent the id points at.
    """
    tab = tab_of_terminal(terminal)
    if tab is None:
        return (f"its terminal {terminal} is in no tab of this workspace; "
                f"nothing was sent — run 'torcha start {role}'"), None
    live_id, live_name = tab_id(tab), tab_name(tab)
    recorded_id, recorded_name = entry.get("tab_id"), entry.get("name")
    if recorded_id and live_id and live_id != recorded_id:
        where = f" ({live_name})" if live_name else ""
        return (f"terminal {terminal} now lives in tab {live_id}{where}, not the "
                f"tab the registry records for it ({recorded_id}); nothing was "
                f"sent — run 'torcha start {role}'"), None
    if recorded_name and live_name and live_name != recorded_name:
        return None, (f"the tab holding terminal {terminal} is named {live_name!r} "
                      f"but the registry records {recorded_name!r}; sending anyway, "
                      f"run 'torcha start {role}' to refresh the name")
    return None, None


def send_to_role(role: str, entry: dict[str, Any], config: dict[str, Any],
                 text: str) -> Delivery:
    """Type one text into the terminal a role's registry entry records.

    Every verb that talks to a live agent sends through here, so the guards are
    asked once and answered the same way by `torcha memory`, by
    `torcha handoff catch-up` and by the swap's memory ask. Three refusals, each
    one a reason not to type into that terminal at all: no terminal recorded, a
    foreground that is not the configured executable (a shell is not an agent,
    and a foreground that cannot be read is a missing verdict rather than a
    permission), a terminal that no longer lives in the tab the registry records
    for the role, and the terminal running this command itself.

    `working` is not a refusal. The text is sent, it queues behind the current
    turn, and the caller says so instead of reporting an answer nobody gave.
    """
    terminal = entry.get("terminal_id")
    if not terminal:
        return Delivery(False, f"the registry has no terminal; run 'torcha start {role}'")
    foregrounds = Foregrounds(config["pi"]["executable"])
    if not foregrounds.runs_agent(terminal):
        return Delivery(False, f"no agent is running in terminal {terminal}; "
                                f"start it with 'torcha start {role}'")
    problem, drift = tab_identity(role, entry, terminal)
    if problem:
        return Delivery(False, problem)
    if runs_inside(foregrounds, terminal):
        return Delivery(False, "that terminal is the one running this command",
                        drift=drift)
    # El estado se lee aparte, y no del memo de arriba: un turno que se cierra no
    # se decide con una respuesta tomada antes de que acabara el anterior.
    queued = agent_state(terminal) == "working"
    if not send_text(terminal, text):
        return Delivery(False,
                        f"herdr-core did not accept the send to terminal {terminal}",
                        drift=drift, queued=queued)
    return Delivery(True, drift=drift, queued=queued)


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
    command that rules without a declaration -- no `agents.json`, or one not read
    yet -- passes nothing, so the executable is read from the project's
    configuration by `config`'s one tolerant reader instead of being defaulted
    here: two commands deciding `alive` against two different executables would be
    two verdicts for one role.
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
        # The one live read `herdr-app` cannot answer, bought once per terminal and
        # shared by every question a consumer asks about a foreground. `status`
        # and its siblings rule through this, so the verdict costs one `hc get`
        # per terminal and not one per role.
        self.foregrounds = Foregrounds(self.executable)

    def tab(self, wanted_id: str | None) -> dict[str, Any] | None:
        """The live tab the registry recorded by id, or None."""
        return next((tab for tab in self.tabs if tab_id(tab) == wanted_id), None)

    def entry(self, role: str) -> dict[str, Any] | None:
        """The registry entry recorded for a role, from the registry held here."""
        entries = ((self.registry or {}).get("herdr") or {}).get("tabs")
        entry = entries.get(role) if isinstance(entries, dict) else None
        return entry if isinstance(entry, dict) else None


def _find_terminal(tab: dict[str, Any],
                   terminal_id: str | None) -> dict[str, Any] | None:
    for terminal in tab.get("terminals") or []:
        if isinstance(terminal, dict) and terminal.get("terminal") == terminal_id:
            return terminal
    return None


def session_changed(entry: dict[str, Any], foregrounds: Foregrounds,
                    terminal_id: str | None) -> str | None:
    """The sentence for a foreground that runs another session, or None.

    The executable is not yet the role: the conversation it runs has to be the
    one the registry recorded (S2). `None` means there is nothing to compare and
    nothing to report, in two cases that must not be confused with a match: the
    foreground does not run the configured executable at all (a shell, or another
    program: that is `down`, not `moved`), or the registry recorded no session.
    The second is the legacy entry -- a registry written before sessions were
    recorded cannot say which conversation a role should be running, so the
    executable alone decides, exactly as it did before. A rule applied to an
    empty record, not a hole in the rule. The third is a foreground whose argv
    carries no session at all: a Pi resumed by hand looks exactly like that, and
    the argv does not say which conversation it holds, so there is nothing to
    report.

    One home for the comparison, so `role_state` and `start` cannot disagree
    about what "the same conversation" means: `start` asks this before it closes
    anything, and it closes nothing when there is a sentence here (S4).
    """
    if not foregrounds.runs_agent(terminal_id):
        return None
    recorded = entry.get("session_id")
    if not recorded:
        return None
    running = foregrounds.session(terminal_id)
    # No id in the argv is not evidence of another conversation. A Pi resumed by
    # hand starts as a bare `pi` and holds whatever session the human picked,
    # which may well be the recorded one; claiming otherwise would call a healthy
    # role broken. Only an id that is there and differs is a fact.
    if not running or running == recorded:
        return None
    return f"the session changed: {recorded} → {running}"


def foreground_state(entry: dict[str, Any], foregrounds: Foregrounds,
                     terminal_id: str | None) -> tuple[str, str]:
    """What one terminal's foreground says about the role it is meant to run.

    The half of the verdict that is about a process, and the whole of it for a
    caller that has no registry entry to compare against: `init` decides whether
    to close a tab before that tab was ever adopted, and it has to ask this or it
    closes a tab `torcha start` calls "already running".

    `ALIVE` is the executable **and** the conversation, never the executable
    alone: `session_changed` is what tells a resumed conversation from another
    one. `UNKNOWN` is a terminal whose foreground nobody can read -- a missing
    answer, never a verdict, so a caller that destroys things reads it as "do not".
    The pid a registry recorded is not compared here: a new pid is the same role
    running again, and only `role_state` reports it as a divergence.
    """
    argv = foregrounds.argv(terminal_id)
    if not argv:
        # The terminal is there, but neither herdr-core nor the workspace names
        # the program inside it: that is not a verdict, it is a missing one.
        return RoleState.UNKNOWN, "the foreground process could not be read"

    if not foregrounds.runs_agent(terminal_id):
        detail = (RoleState.DETAIL[RoleState.DOWN]
                  if foregrounds.is_shell(terminal_id)
                  else f"no agent ({os.path.basename(argv[0])})")
        return RoleState.DOWN, detail

    # The conversation is checked before the pid, so two differences -- another
    # session and another pid -- can never hide the one that decides what the
    # role is; the sentence names whichever difference was found.
    changed = session_changed(entry, foregrounds, terminal_id)
    if changed is not None:
        return RoleState.MOVED, changed

    live = foregrounds.pid(terminal_id)
    return RoleState.ALIVE, f"pid {live}" if live else "no pid"


def role_state(entry: dict[str, Any], snapshot: Snapshot) -> tuple[str, str]:
    """What this role is right now, and the sentence that says why.

    The one verdict: `status` rules on it and `inspect` shows it, so both always
    agree about what a state means. It adds the three states a registry entry has
    and a foreground cannot -- a role whose space, tab or terminal is gone is
    `missing`, whatever a process says -- and the `moved` a recorded pid
    different from the live one means.

    It reads the program in the terminal's foreground, the `--session-id` it
    carries and the pid herdr-core reports, through `foreground_state`. It does
    not read `app`: that is the workspace's claim about a tab, and a claim is not
    a process.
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

    state, detail = foreground_state(entry, snapshot.foregrounds, terminal_id)
    if state != RoleState.ALIVE:
        return state, detail

    live = snapshot.foregrounds.pid(terminal_id)
    recorded = entry.get("pid")
    if recorded and live and recorded != live:
        return RoleState.MOVED, f"the pid changed: {recorded} → {live}"

    renamed = tab_name(tab)
    if renamed and entry.get("name") and renamed != entry["name"]:
        detail += f", renamed to {renamed!r}"
    return RoleState.ALIVE, detail


@dataclass(frozen=True)
class Session:
    """Which Pi session a launch gets, decided before anything is spawned.

    `resumed` is not a label for the log line: it says whether the conversation
    the registry recorded is the one that comes back.
    """

    session_id: str
    resumed: bool


def session_to_launch(recorded: str | None, *, fresh: bool = False) -> Session:
    """The session a launch gets: the recorded one, or a new one.

    One rule for every path that opens or reopens a tab, and it lives here so no
    command can answer it differently: a role whose session the registry recorded
    continues that conversation, `fresh` is the explicit way to start another
    one, and a role with nothing recorded starts new because there is nothing to
    resume. That last case is not an exception to the rule -- it is the rule
    applied to an empty record -- which is why it is decided once, here, instead
    of being re-read by each caller.

    It resumes without minting anything, and mints one id only when it does not
    resume; the three writers of a fresh id that `init` carried had no other job.
    """
    if recorded and not fresh:
        return Session(session_id=recorded, resumed=True)
    return Session(session_id=str(uuid.uuid4()), resumed=False)


@dataclass(frozen=True)
class Launch:
    """What launching one role comes down to, decided before anything is spawned.

    `argv` is None when `bootstrap: none` leaves nothing to launch, and `stale`
    says why there is an argv that must not be launched anyway. The two are never
    both set: the mode that leaves no argv is also the mode whose prompt nobody
    reads, so the file cannot disagree with it.
    """

    session_id: str
    resumed: bool
    argv: list[str] | None
    stale: str | None


def _stale_bootstrap(role: str, config: dict[str, Any],
                     snapshot: Snapshot) -> str | None:
    """Why the prompt on disk cannot be launched for `role`, or None.

    `pi` reads the rendered file, never a mode, and the mode that file is
    expected to hold is not always the configured one. When the two disagree,
    the file wins and the launch refuses: `torcha init` is the explicit way to
    reconcile them, and it is the only thing that rewrites it. With
    `bootstrap: "none"` no session is launched, so no file is read.

    A swap renders `recover` for the successor it launches, whatever the
    configuration says, and records that on the role's registry entry: that file
    and `agents.json` disagree on purpose, and the launch the swap created must
    not be refused for the state the swap itself created. The recorded mode is
    therefore the one the file is compared with, and `agents.json` answers only
    when the registry records none -- a legacy entry, or one `init` has just
    rebuilt. No third answer exists: a file matching neither mode still refuses.
    """
    mode = bootstrap_mode(config)
    if mode == "none":
        return None
    item = next((tab for tab in config.get("tabs") or []
                 if tab.get("key") == role), None)
    if item is None:
        return "the role is no longer in agents.json"
    entry = snapshot.entry(role)
    return bootstrap_disagreement(role, item, config, entry)


def launch_plan(role: str, config: dict[str, Any], snapshot: Snapshot,
                *, fresh: bool = False) -> Launch:
    """Decide one role's launch: which prompt, which session, and whether at all.

    Spawns nothing, prints nothing, writes nothing: it reads the registry entry
    the snapshot holds and the configuration, and returns what
    `herdr.create_tab` would open. The registry write stays with the command
    that asked, because what to record about a tab is not the tab's business.

    A session the registry recorded is resumed, which is why a tab lost to a
    closed Herdr comes back as the same conversation instead of as a stranger;
    `fresh` is the explicit way to start another one instead. No recorded
    session and nothing to resume are the same thing here: a new id, not a
    refusal. Which of the two it is belongs to `session_to_launch`, so a launch
    this module does not plan answers it the same way.
    """
    entry = snapshot.entry(role) or {}
    session = session_to_launch(entry.get("session_id"), fresh=fresh)
    return Launch(session_id=session.session_id, resumed=session.resumed,
                  argv=pi_argv(config, {"key": role}, session.session_id),
                  stale=_stale_bootstrap(role, config, snapshot))
