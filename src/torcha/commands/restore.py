# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The restore command: bring the pinned agents back, project by project.

`torcha snapshot` copied the pinned set out because a pin dies with its
terminal. This is the reader of that file (S6): it walks the snapshot in the
order it was written and, for every entry that is a role of a project that still
exists, reopens the role's tab with its bootstrap and the conversation torcha
recorded.

What can be brought back is decided by the project that owns it, never by the
snapshot alone: an entry whose directory is gone, or whose `agents.json` no
longer declares that role, is reported and skipped, because a role invented from
a stale record would be a stranger in the team. An entry with no role or no
session is a terminal that was pinned, not an agent that was running, and says
so. Nothing is ever guessed, and no session id is ever minted here: the id in the
snapshot is the conversation, and it comes from the registry that recorded it at
snapshot time.

**The hazard this command is written around.** The project's paths are
module-level globals (`project.PROJECT_DIR`, `TORCHA_DIR`, `CONFIG_FILE`,
`REGISTRY_FILE`, `BOOTSTRAP_DIR`, `LOCAL_FILE`), configured once per process by
`--project`. Restoring five pinned projects in one run means re-pointing them per
entry (`configure_project`) and then reading every per-project file again --
configuration, registry, bootstrap, the `ls` of the workspace -- because a value
read before the re-pointing describes the project the run started in. No
`Snapshot`, `Foregrounds` or configuration survives an entry; each one is built
inside `_one()` for the entry being restored, and the run puts the globals back
where it found them when it is done (`_restores_the_project_it_started_in`).

**The second hazard: an id is not a conversation.** `pi --session-id <id>` does
not fail on an id whose transcript Pi no longer holds: it starts an *empty*
conversation under that id, which looks exactly like a continuation and is the
opposite of one. So the store is asked before anything is launched
(`find_transcript`, the lookup `status` already makes), and a recorded id it does
not hold is skipped with its reason (S10). A restore is a continuation or it is
nothing.

A tab that holds a conversation is never closed to make room for the recorded
one (S7, the rule of the `alive-is-the-session` work): a role already running
its own session is left alone and reported as `already running`, and a tab
running a different session is reported and skipped, tab and all. Only a
terminal holding a shell -- no conversation at all -- is replaced, which is what
`start` does with the same verdict.

`--dry-run` prints that plan and touches nothing: no space, no tab, no registry
write. It is the way a human checks five projects before trusting the command
with them.
"""

from __future__ import annotations

import json
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import project
from ..bootstrap import BOOTSTRAP_DISABLED_REFUSAL
from ..config import load_config
from ..errors import TorchaError
from ..herdr import (OpeningFailure, get_spaces, live_terminals,
                     open_role_tab, parse_json_output, run_app, space_id,
                     tab_id, terminal_pid, wait_for_agent)
from ..output import log, note
from ..registry import load_registry, save_registry
from ..team import Snapshot, launch_plan, runs_inside, session_changed
# Is the recorded id still a conversation Pi can continue? The lookup is the one
# `status` already makes, not a second reading of Pi's store.
from .status import find_transcript

# The wait `start` gives an agent whose tab has just been reopened, kept in
# module constants so a run and a test can shorten it without a second launcher.
AGENT_TIMEOUT = 60.0
AGENT_INTERVAL = 1.0

RESTORED = "restored"
ALREADY = "already running"
SKIPPED = "skipped"

NOTHING = "stored in the snapshot as a terminal only, nothing to restore"
"""The reason an entry with no role, or no session, is not an agent to bring back."""


def _text(value: Any) -> str | None:
    """A field of the snapshot as text, or None when it holds nothing."""
    return value.strip() if isinstance(value, str) and value.strip() else None


@dataclass(frozen=True)
class Outcome:
    """What happened to one entry, and what the run reports about it.

    `restored` answers the only question the exit code asks: was there
    something to bring back, and is it back? An entry with nothing to restore is
    not a failure -- it was never a conversation -- while one that had a session
    and did not get it is.
    """

    address: str | None
    project: str | None
    role: str | None
    session: str | None
    state: str
    reason: str | None = None
    restored: bool = True
    tab_id: str | None = None
    terminal_id: str | None = None
    space_created: bool = False
    performed: bool = False


def _skipped(entry: dict[str, Any], reason: str, *, restored: bool,
             name: str | None = None, role: str | None = None,
             session: str | None = None) -> Outcome:
    """One entry that was not brought back, with the sentence that says why."""
    return Outcome(address=_text(entry.get("address")),
                   project=name, role=role, session=session,
                   state=SKIPPED, reason=reason, restored=restored)


def _snapshot() -> tuple[dict[str, Any], Path]:
    """The snapshot `snapshot` wrote, or the reason this is not one.

    A missing file, a file that is not JSON and a JSON object without `entries`
    are three different answers and all three are failures: reading none of them
    as an empty snapshot would report "everything came back" about a run that
    brought nothing back.

    The name it was found under comes back too. `snapshot.json` decides; a file
    0.6.3 left under `saved.json` is read rather than lost, and the run says
    which name it read so a human can write the current one with `torcha
    snapshot`.
    """
    path = project.existing_snapshot_file()
    if path is None:
        raise TorchaError(
            "There is no snapshot to restore from: "
            f"{project.snapshot_file()}. Run 'torcha snapshot' while the agents "
            "are pinned, or 'torcha start' to bring this project's roles back "
            "without one.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TorchaError(f"Could not read the snapshot {path}: {exc}") from exc
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise TorchaError(
            f"The snapshot {path} has no 'entries' list, so there is nothing to "
            "restore: it is not the file 'torcha snapshot' writes.")
    return data, path


def _staleness(snapshot: dict[str, Any]) -> list[str]:
    """The warnings S9 asks for: a snapshot that describes a world that is gone.

    The snapshot records when it was written and from which machine, and a pin
    that died and was recreated is a different address. So the two facts worth
    saying out loud are "this file came from another machine" and "none of the
    terminals it names is live any more": the run can still bring a role and its
    session back, but the addresses in it are history. One question to
    herdr-core, not one per entry, and a silence there is not a warning: an
    unread listing is a missing verdict, like everywhere else.
    """
    messages: list[str] = []
    machine = _text(snapshot.get("machine"))
    here = socket.gethostname()
    if machine and machine != here:
        messages.append(
            f"this snapshot was written on {machine} and this machine is {here}: "
            "its addresses may not be the same terminals.")
    entries = [item for item in snapshot.get("entries") or []
               if isinstance(item, dict)]
    addresses = [_text(item.get("address")) for item in entries]
    recorded = {address for address in addresses if address}
    live = live_terminals()
    if recorded and live is not None and not (recorded & live):
        messages.append(
            f"none of the {len(recorded)} terminal(s) this snapshot records is "
            "live any more: the pins died, and a pin that was recreated is a "
            "different address.")
    return messages


def _terminal_of(tab: dict[str, Any] | None,
                 terminal_id: str | None) -> dict[str, Any] | None:
    """The terminal the registry recorded, inside the tab it recorded."""
    for terminal in (tab or {}).get("terminals") or []:
        if isinstance(terminal, dict) and terminal.get("terminal") == terminal_id:
            return terminal
    return None


def _one(entry: dict[str, Any], *, dry_run: bool) -> Outcome:
    """One entry: re-point at its project, decide, and do it unless it is a plan.

    Every read below happens *after* `configure_project`, and none of them is
    shared with the next entry: that is the whole of the hazard this command has
    to survive, and it is why this is one function per entry instead of one
    project loop with the entry loop inside.
    """
    role = _text(entry.get("role"))
    session = _text(entry.get("session_id"))
    if not role or not session:
        return _skipped(entry, NOTHING, restored=True)

    cwd = _text(entry.get("cwd"))
    folder = Path(cwd) if cwd else None
    if folder is None or not folder.is_dir():
        # Never guessed from the project's name: a directory that is not there is
        # a project that is not there.
        return _skipped(entry, f"{cwd or 'the project directory'} is gone",
                        restored=False, role=role, session=session)

    project.configure_project(folder)
    name = project.PROJECT_NAME
    if not project.CONFIG_FILE.is_file():
        return _skipped(entry, f"project {name} no longer declares role {role}",
                        restored=False, name=name, role=role, session=session)
    try:
        config = load_config()
    except TorchaError as exc:
        return _skipped(entry, f"project {name} could not be read: {exc}",
                        restored=False, name=name, role=role, session=session)
    item = next((tab for tab in config["tabs"] if tab["key"] == role), None)
    if item is None:
        return _skipped(entry, f"project {name} no longer declares role {role}",
                        restored=False, name=name, role=role, session=session)

    try:
        registry = load_registry()
    except TorchaError as exc:
        return _skipped(
            entry, f"the registry of {name} cannot be read, so its role has no "
                   f"tab to reopen: {exc}",
            restored=False, name=name, role=role, session=session)

    herdr = registry.get("herdr")
    if not isinstance(herdr, dict):
        herdr = registry["herdr"] = {}
    tabs = herdr.get("tabs")
    if not isinstance(tabs, dict):
        tabs = herdr["tabs"] = {}
    recorded = tabs.get(role)
    role_entry = dict(recorded) if isinstance(recorded, dict) else {}
    # The conversation to bring back is the one torcha's own snapshot recorded
    # (S6). The registry may have lost it -- `start` clears a role's session when
    # a closed tab could not be reopened -- and this is not a place to mint one:
    # `launch_plan` decides the session from this entry through
    # `session_to_launch`, so the entry carries the snapshot's id, not a new one.
    role_entry["session_id"] = session
    tabs[role] = role_entry

    try:
        data = parse_json_output(run_app(["ls"]), "herdr-app ls")
        spaces = get_spaces(data)
    except TorchaError as exc:
        return _skipped(entry, f"the workspace could not be read: {exc}",
                        restored=False, name=name, role=role, session=session)

    # One world, built here for this entry: the fresh registry, the spaces just
    # read and this project's configuration. Nothing is carried into the next one.
    view = Snapshot(registry, spaces, config)
    foregrounds = view.foregrounds

    previous_tab: str | None = None
    live_tab = view.tab(role_entry.get("tab_id"))
    if live_tab is not None:
        terminal_id = role_entry.get("terminal_id")
        if _terminal_of(live_tab, terminal_id) is None:
            # The tab the registry recorded still exists but holds something
            # this role does not record. Closing it would delete whatever that is.
            return _skipped(
                entry, f"the tab {tab_id(live_tab)} of {role} of {name} holds no "
                       "terminal this role records; nothing was closed",
                restored=False, name=name, role=role, session=session)
        # The session comparison is `team.session_changed`, the one rule for "is
        # this the conversation I recorded" that `status` and `start` obey too.
        changed = session_changed(role_entry, foregrounds, terminal_id)
        if changed is not None:
            running = foregrounds.session(terminal_id)
            return _skipped(
                entry, f"the tab of {role} of {name} runs session {running}, not "
                       f"{session}; nothing was closed",
                restored=False, name=name, role=role, session=session)
        if foregrounds.runs_agent(terminal_id):
            running = foregrounds.session(terminal_id)
            if running == session:
                return Outcome(address=_text(entry.get("address")), project=name,
                               role=role, session=session, state=ALREADY,
                               restored=True,
                               tab_id=role_entry.get("tab_id"),
                               terminal_id=terminal_id)
            # `runs_agent` is true and the argv carries no `--session-id`, so
            # which conversation is in there cannot be read. Absence is not
            # evidence of another session, but it is not this one either, and a
            # tab is not closed on a guess.
            return _skipped(
                entry, f"the tab of {role} of {name} holds a Pi whose session "
                       "cannot be read; nothing was closed",
                restored=False, name=name, role=role, session=session)
        if not foregrounds.is_shell(terminal_id):
            return _skipped(
                entry, f"the terminal of {role} of {name} is not a shell; "
                       "nothing is sent blindly",
                restored=False, name=name, role=role, session=session)
        if runs_inside(foregrounds, terminal_id):
            # Replacing this tab would kill the process halfway through the
            # restore (`team.runs_inside` is the same guard the handoff swap and
            # `recover` apply): the run reports it and the human reruns it from
            # a tab of their own.
            return _skipped(
                entry, f"this command runs in the tab of {role} of {name}, so "
                       "that tab is not replaced",
                restored=False, name=name, role=role, session=session)
        # A shell: the agent is gone and the tab is not holding a conversation.
        previous_tab = role_entry.get("tab_id")

    # S10, before anything is launched: Pi accepts `--session-id` for an id whose
    # transcript is gone and silently starts an empty conversation under it, so
    # an id the store does not hold is not a continuation. Nothing is created,
    # closed or written for this entry; the run says why and keeps going.
    if find_transcript(session) is None:
        return _skipped(
            entry, f"the recorded session is not in Pi's store: {session}",
            restored=False, name=name, role=role, session=session)

    # The plan decides the prompt and the session, and it is asked for only where
    # its answer is used: a role already running never reaches this line.
    plan = launch_plan(role, config, view)
    if plan.stale is not None:
        return _skipped(
            entry, f"{plan.stale}; run 'torcha init' in {folder} to reconcile it, "
                   "nothing was launched",
            restored=False, name=name, role=role, session=session)
    if plan.argv is None:
        return _skipped(entry, f"{BOOTSTRAP_DISABLED_REFUSAL}, nothing was launched",
                        restored=False, name=name, role=role, session=session)

    if dry_run:
        return Outcome(address=_text(entry.get("address")), project=name,
                       role=role, session=plan.session_id, state=RESTORED,
                       restored=True, space_created=view.space is None)

    current_space = space_id(view.space) if view.space is not None else None
    # La composición es una: el space grabado o el hecho de que falta (y entonces
    # nace con la tab del rol dentro), la tab grabada que hay que soltar, y los
    # ids que se escriben después. `open_role_tab` dice cuál de los tres fallos
    # fue; aquí solo se elige la frase.
    known_ids = {tab_id(tab) for tab in view.tabs if tab_id(tab)}
    opened = open_role_tab(item["name"], current_space, plan.argv,
                           space_name=name,
                           previous_tab=previous_tab,
                           known_ids=known_ids, label=role)
    if opened.failure == OpeningFailure.CLOSE:
        return _skipped(
            entry, f"could not close the tab of {role} of {name}: "
                   f"{opened.reason}",
            restored=False, name=name, role=role, session=session)
    if opened.failure is not None:
        return _skipped(entry, f"the tab of {role} of {name} could not be created",
                        restored=False, name=name, role=role, session=session)

    new_space = opened.space_id
    if new_space:
        herdr["space_id"] = new_space
    role_entry.update({"tab_id": opened.tab_id,
                       "terminal_id": opened.terminal_id,
                       "pane_id": opened.pane_id,
                       "session_id": plan.session_id})
    terminal_id = opened.terminal_id
    arrived = wait_for_agent(terminal_id, view.executable,
                             AGENT_TIMEOUT, AGENT_INTERVAL)
    role_entry["pid"] = terminal_pid(terminal_id) if arrived else None
    save_registry(registry)
    if not arrived:
        return Outcome(address=_text(entry.get("address")), project=name,
                       role=role, session=plan.session_id, state=SKIPPED,
                       reason=f"the tab was opened but the agent did not appear "
                              f"in {AGENT_TIMEOUT:g}s",
                       restored=False, tab_id=role_entry.get("tab_id"),
                       terminal_id=terminal_id,
                       space_created=bool(new_space))
    return Outcome(address=_text(entry.get("address")), project=name, role=role,
                   session=plan.session_id, state=RESTORED, restored=True,
                   tab_id=role_entry.get("tab_id"), terminal_id=terminal_id,
                   space_created=bool(new_space), performed=True)


def _line(outcome: Outcome, dry_run: bool) -> str:
    """The sentence one entry gets, on the human's line."""
    where = f"{outcome.role} of {outcome.project}" \
        if outcome.role and outcome.project else (outcome.project or "?")
    if outcome.state == RESTORED:
        sentence = f"{'would restore' if dry_run else 'restored'} {where} " \
                   f"(session {outcome.session})"
        if outcome.space_created:
            sentence += ", in a new space"
        return sentence
    if outcome.state == ALREADY:
        return f"already running {where} (session {outcome.session})"
    return f"skipped: {outcome.reason}"


def _payload(snapshot: dict[str, Any], outcomes: list[Outcome],
             dry_run: bool) -> dict[str, Any]:
    """The object `--json` prints: what the run found and what it did with it."""
    return {
        "dry_run": dry_run,
        "snapshot": {"written_at": _text(snapshot.get("written_at")),
                     "machine": _text(snapshot.get("machine"))},
        "entries": [{
            "address": item.address,
            "project": item.project,
            "role": item.role,
            "session_id": item.session,
            "outcome": item.state,
            "reason": item.reason,
            "performed": item.performed,
            "tab_id": item.tab_id,
            "terminal_id": item.terminal_id,
        } for item in outcomes],
        "summary": {
            "restored": sum(1 for item in outcomes if item.state == RESTORED),
            "already_running": sum(1 for item in outcomes if item.state == ALREADY),
            "skipped": sum(1 for item in outcomes if item.state == SKIPPED),
            "not_restored": sum(1 for item in outcomes if not item.restored),
        },
    }


def _restores_the_project_it_started_in(call) -> Any:
    """Run `call` with the project's globals put back where they were.

    The paths are globals, and this command moves them once per entry: a run that
    ended in the last project would leave the process describing somebody else's
    project. Nothing else is restored, because nothing else survives an entry.
    """
    home = project.PROJECT_DIR
    try:
        return call()
    finally:
        project.configure_project(home)


def restore(as_json: bool = False, dry_run: bool = False) -> int:
    """Bring back every pinned agent the snapshot records, project by project."""
    say = note if as_json else log
    snapshot, path = _snapshot()
    if path == project.legacy_snapshot_file():
        say(f"read the snapshot from its old name: {path}. Run 'torcha "
            f"snapshot' to write it to {project.snapshot_file()}.")
    for warning in _staleness(snapshot):
        say(f"warning: {warning}")

    def walk() -> list[Outcome]:
        found: list[Outcome] = []
        for entry in snapshot["entries"]:
            if isinstance(entry, dict):
                found.append(_one(entry, dry_run=dry_run))
            else:
                # Not an entry: reported, never read.
                found.append(_skipped({}, "the entry is not an object",
                                      restored=False))
        return found

    outcomes = _restores_the_project_it_started_in(walk)

    for outcome in outcomes:
        say(f"  {outcome.address or '?'}  {_line(outcome, dry_run)}")

    counts = {state: sum(1 for item in outcomes if item.state == state)
              for state in (RESTORED, ALREADY, SKIPPED)}
    lost = sum(1 for item in outcomes if not item.restored)
    say(f"{counts[RESTORED]} restored, {counts[ALREADY]} already running, "
        f"{counts[SKIPPED]} skipped"
        + (f", {lost} of them not brought back" if lost else ""))
    if dry_run:
        say("--dry-run: nothing was created, closed or written.")
    if as_json:
        print(json.dumps(_payload(snapshot, outcomes, dry_run), indent=2,
                         ensure_ascii=False))
    return 1 if lost else 0
