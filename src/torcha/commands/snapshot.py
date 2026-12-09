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

Once the snapshot is on disk the command is over: it records, and it types into
nobody's terminal. Asking a live agent for the memory its session must not lose
is `torcha memory`, a verb of its own — a command that writes one file outside
every project does not reach into the terminals it recorded. What the record is
for is `torcha restore`, its only reader.

The snapshot is written atomically, and nothing follows the write that could fail
before a reader sees it. The command still launches nothing, closes nothing and
changes no file inside any project.
"""

from __future__ import annotations

import json
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import project
from ..errors import TorchaError
from ..herdr import pinned_terminals
from ..output import log, note
from ..registry import read_registry_file, timestamp, write_json_atomic


def _text(value: Any) -> str | None:
    """A field of herdr-core's answer as text, or None when it said nothing."""
    return value.strip() if isinstance(value, str) and value.strip() else None


@dataclass(frozen=True)
class Found:
    """The role a pinned terminal is, and the project whose registry says so."""

    role: str
    project: str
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
        return Found(role=key, project=name, session=session), ""
    return None, f"no role of {name} records this terminal"


@dataclass(frozen=True)
class Recorded:
    """One pinned terminal: what the snapshot stores, and the line that says what
    it turned out to be."""

    entry: dict[str, Any]
    sentence: str


def _recorded(terminal: dict[str, Any]) -> Recorded:
    """One snapshot entry and the sentence that says what it is."""
    address = terminal["address"]
    found, reason = _role_of(terminal.get("cwd"), address)
    entry = {"address": address,
             "cwd": _text(terminal.get("cwd")),
             "agent": _text(terminal.get("agent")),
             "where": _text(terminal.get("where")),
             "role": found.role if found else None,
             "session_id": found.session if found else None}
    sentence = _described(found) if found else f"terminal only: {reason}"
    return Recorded(entry=entry, sentence=sentence)


def snapshot(as_json: bool = False) -> int:
    """Write the pinned set to the machine's state file and report each entry.

    A record, and only a record: this command types into nobody's terminal. The
    ask is `torcha memory`, and the snapshot says where the file went.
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
    write_json_atomic(path, record)

    for item in recorded:
        say(f"  {item.entry['address']}  {item.entry['agent'] or '?'}  "
            f"{item.entry['where'] or '?'}  {item.sentence}")
    say(f"{len(entries)} pinned terminal(s) written to {path}")
    say("no agent was asked: asking an agent for its memory is 'torcha memory'.")

    if as_json:
        print(json.dumps(record, indent=2, ensure_ascii=False))
    return 0
