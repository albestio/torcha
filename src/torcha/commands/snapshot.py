# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The snapshot command: copy the pinned terminals out before the pin dies with
them.

The pin is a label on the terminal in herdr-core, and a label dies with the
terminal it is on: it answers "what is pinned now" and nothing about tomorrow.
Snapshotting therefore means reading that live set once and writing it down
outside every project, because the set spans projects (S2).

What torcha adds is what torcha knows and herdr-core cannot: for each pinned
terminal whose `cwd` is a torcha project, the role whose registry entry records
that terminal, and the session that role was last launched with. A terminal
that is nobody's role is stored as a terminal, and said so: "pinned agent" and
"pinned terminal running a shell" are different facts, and a role is never
derived from a tab name or a cwd (S3).

Once the snapshot is on disk, `--memory` asks the pinned agents of torcha projects
-- one at a time, in the order the snapshot stores them -- to write their
session memory to Engram (S4). Without it no terminal is typed into at all, and
the run says so once: writing into a live terminal is never the default. Two
rules decide who is asked, and both are about not breaking live work: the
program in the terminal's foreground has to be the executable its own project
configures (`Foregrounds.runs_agent`, the rule the verdict and `handoff`
already apply), and an agent whose OSC state is `working` is in the middle of a
turn, where a prompt lands inside somebody's edit. What
the command reports is **asked**, never **saved**: what an agent writes to
Engram cannot be verified from outside, and claiming it was is the lie this
command exists to avoid.

The snapshot is written before the first ask, so a slow or unreachable agent
cannot cost the record. The sending is `herdr.send_text`, the channel
`handoff run` uses to talk to a live tab; the command still launches nothing,
closes nothing and changes no file inside any project.
"""

from __future__ import annotations

import json
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import project
from ..config import parse_executable
from ..errors import TorchaError
from ..herdr import pinned_terminals, send_text
from ..output import log, note
from ..registry import read_registry_file, timestamp, write_json_atomic
from ..team import Foregrounds

MEMORY_ASK = (
    "Project {project}: write to Engram what this session must not lose — the "
    "decisions you made, the state you are in and the next steps you would "
    "take.\n"
    "Engram is the only place to write.\n"
    "Change no file: no code, no document, nothing on disk.\n"
    "The reply is the keys you wrote, one per line, and nothing else."
)
"""The ask, and nothing but the ask.

Four lines: the duty, the destination, the prohibition and the reply. It names
no protocol the agent could turn into an invented obligation, which is what a
prompt describing *how* to save produced before: agents started reading it as a
document to write. It says nothing about this command, and nothing it could not
obey in one turn.
"""

NO_AGENT = "not asked: no agent in the foreground"
WORKING = "not asked: the agent is working"
UNREADABLE = "not asked: the foreground process could not be read"
REFUSED = "ask failed: herdr-core did not accept the send"

ASKED, SKIPPED, FAILED = "asked", "skipped", "failed"


def _text(value: Any) -> str | None:
    """A field of herdr-core's answer as text, or None when it said nothing."""
    return value.strip() if isinstance(value, str) and value.strip() else None


@dataclass(frozen=True)
class Found:
    """The role a pinned terminal is, and the project whose registry says so."""

    role: str
    project: str
    folder: Path
    session: str | None


def _described(found: Found) -> str:
    if found.session is None:
        return f"role {found.role} of project {found.project}, no session recorded"
    return f"role {found.role} of project {found.project}, session {found.session}"


def _role_of(cwd: Any, address: str) -> tuple[Found | None, str]:
    """The role the terminal's own project records, and the reason there is none.

    Four answers, and the second element is the sentence the human reads when
    there is no role: a role with its session, a role whose registry recorded no
    session, or the reason this terminal is stored without one. Nothing is
    derived from the cwd's name, from the tab's name or from the `agent` field:
    only a registry entry whose `terminal_id` is this address makes the terminal
    a role.
    """
    folder = Path(cwd) if isinstance(cwd, str) and cwd.strip() else None
    if folder is None or not (folder / project.DIR_NAME / "agents.json").is_file():
        return None, "not a torcha project"

    name = folder.name or str(folder)
    try:
        registry = read_registry_file(folder / project.DIR_NAME / "registry.json")
    except TorchaError as exc:
        # One unreadable project does not abort the snapshot: the terminal is
        # saved, and the reason it carries no role is named on the line.
        return None, str(exc)

    herdr = registry.get("herdr")
    entries = herdr.get("tabs") if isinstance(herdr, dict) else None
    for key, entry in (entries if isinstance(entries, dict) else {}).items():
        if not isinstance(entry, dict) or entry.get("terminal_id") != address:
            continue
        session = entry.get("session_id")
        session = session.strip() if isinstance(session, str) and session.strip() else None
        return Found(role=key, project=name, folder=folder, session=session), ""
    return None, f"no role of {name} records this terminal"


@dataclass(frozen=True)
class Recorded:
    """One pinned terminal: what the snapshot stores, and what it turned out to be."""

    entry: dict[str, Any]
    sentence: str
    found: Found | None
    reason: str


def _recorded(terminal: dict[str, Any]) -> Recorded:
    """One snapshot entry, the sentence that says what it is, and its role."""
    address = terminal["address"]
    found, reason = _role_of(terminal.get("cwd"), address)
    entry = {"address": address,
             "cwd": _text(terminal.get("cwd")),
             "agent": _text(terminal.get("agent")),
             "where": _text(terminal.get("where")),
             "role": found.role if found else None,
             "session_id": found.session if found else None}
    sentence = _described(found) if found else f"terminal only: {reason}"
    return Recorded(entry=entry, sentence=sentence, found=found, reason=reason)


def _executable(found: Found) -> tuple[str | None, str]:
    """The program a role of that project has to be running, or why it is unknown.

    Read from the terminal's own project, not from the one `torcha` runs in: the
    pinned set spans projects, and each one configures its own agent. What the
    value means is `config.parse_executable`'s answer, so a shell configured as
    `pi.executable` is refused here exactly as every other command refuses it.
    """
    try:
        raw = json.loads((found.folder / project.DIR_NAME / "agents.json")
                         .read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"its agents.json could not be read: {exc}"
    try:
        return parse_executable(raw.get("pi") if isinstance(raw, dict) else None), ""
    except TorchaError as exc:
        return None, str(exc)


def _ask(address: str, found: Found) -> tuple[str, str]:
    """Ask one terminal's agent for its memory, or say why nobody was asked.

    The guards come first and in this order, because each one is a reason not to
    type into that terminal: an unreadable foreground is a missing verdict and
    not a permission, a foreground that is not the project's configured agent is
    a shell or another program (`runs_agent`), and an agent in `working` is
    inside a turn. All three answers ride one `hc get` per terminal.
    """
    executable, broken = _executable(found)
    if executable is None:
        return SKIPPED, f"not asked: {broken}"
    foregrounds = Foregrounds(executable)
    if not foregrounds.argv(address):
        return SKIPPED, UNREADABLE
    if not foregrounds.runs_agent(address):
        return SKIPPED, NO_AGENT
    if foregrounds.state(address) == "working":
        return SKIPPED, WORKING
    if not send_text(address, MEMORY_ASK.format(project=found.project)):
        return FAILED, REFUSED
    return ASKED, f"asked {found.role} of {found.project}"


def snapshot(as_json: bool = False, memory: bool = False) -> int:
    """Write the pinned set to the machine's state file, report each, then ask.

    `memory` is off by default: the snapshot is a record and a record types into
    nobody's terminal. Only an explicit `--memory` sends the prompt.
    """
    say = note if as_json else log

    pinned = pinned_terminals()
    if not pinned:
        # An empty snapshot is not a smaller snapshot: whatever reads it back
        # would read "there is nothing to bring back" and never learn why.
        raise TorchaError(
            "herdr-core reports no pinned terminals, so there is nothing to "
            "snapshot: an empty snapshot would restore nothing. Pin a terminal "
            "in Herdr and run the command again.")

    recorded = [_recorded(terminal) for terminal in pinned]
    entries = [item.entry for item in recorded]

    record = {"written_at": timestamp(),
              "machine": socket.gethostname(),
              "entries": entries}
    path = project.snapshot_file()
    # Before the first ask, always: an agent that never answers must not cost
    # the record of what was pinned.
    write_json_atomic(path, record)

    for item in recorded:
        say(f"  {item.entry['address']}  {item.entry['agent'] or '?'}  "
            f"{item.entry['where'] or '?'}  {item.sentence}")
    say(f"{len(entries)} pinned terminal(s) written to {path}")

    failed = 0
    if not memory:
        say("no agent was asked to write its memory: pass --memory to ask them.")
    else:
        counts = {ASKED: 0, SKIPPED: 0, FAILED: 0}
        for item in recorded:
            address = item.entry["address"]
            if item.found is None:
                outcome, message = SKIPPED, f"not asked: {item.reason}"
            else:
                outcome, message = _ask(address, item.found)
            counts[outcome] += 1
            say(f"  {address}  {message}")
        failed = counts[FAILED]
        say(f"{counts[ASKED]} pinned agent(s) asked to write their memory, "
            f"{counts[SKIPPED]} not asked"
            + (f", {failed} send(s) failed" if failed else ""))
        say("asked, not saved: what an agent writes to Engram cannot be verified "
            "from here.")

    if as_json:
        print(json.dumps(record, indent=2, ensure_ascii=False))
    return 1 if failed else 0
