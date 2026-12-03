"""The save command: copy the pinned terminals out before the pin dies with them.

The pin is a label on the terminal in herdr-core, and a label dies with the
terminal it is on: it answers "what is pinned now" and nothing about tomorrow.
Saving therefore means reading that live set once and writing it down outside
every project, because the set spans projects (S2).

What torcha adds is what torcha knows and herdr-core cannot: for each pinned
terminal whose `cwd` is a torcha project, the role whose registry entry records
that terminal, and the session that role was last launched with. A terminal
that is nobody's role is stored as a terminal, and said so: "pinned agent" and
"pinned terminal running a shell" are different facts, and a role is never
derived from a tab name or a cwd (S3).

The command launches nothing and types into nothing: asking the agents to write
their memory is a later, separate step, and what reads this file back is another.
"""

from __future__ import annotations

import json
import socket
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


def _described(role: str, name: str, session: str | None) -> str:
    if session is None:
        return f"role {role} of project {name}, no session recorded"
    return f"role {role} of project {name}, session {session}"


def _role_of(cwd: Any, address: str) -> tuple[str | None, str | None, str]:
    """The role and session the terminal's own project records, and the reason.

    Three answers, and the third is the sentence the human reads: a role with
    its session, a role whose registry recorded no session, or the reason this
    terminal is stored without one. Nothing is derived from the cwd's name, from
    the tab's name or from the `agent` field: only a registry entry whose
    `terminal_id` is this address makes the terminal a role.
    """
    folder = Path(cwd) if isinstance(cwd, str) and cwd.strip() else None
    if folder is None or not (folder / project.DIR_NAME / "agents.json").is_file():
        return None, None, "terminal only: not a torcha project"

    name = folder.name or str(folder)
    try:
        registry = read_registry_file(folder / project.DIR_NAME / "registry.json")
    except TorchaError as exc:
        # One unreadable project does not abort the snapshot: the terminal is
        # saved, and the reason it carries no role is named on the line.
        return None, None, f"terminal only: {exc}"

    herdr = registry.get("herdr")
    entries = herdr.get("tabs") if isinstance(herdr, dict) else None
    for key, entry in (entries if isinstance(entries, dict) else {}).items():
        if not isinstance(entry, dict) or entry.get("terminal_id") != address:
            continue
        session = entry.get("session_id")
        session = session.strip() if isinstance(session, str) and session.strip() else None
        return key, session, _described(key, name, session)
    return None, None, f"terminal only: no role of {name} records this terminal"


def _entry(terminal: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """One snapshot entry, and the sentence that says what it is and why."""
    address = terminal["address"]
    role, session, sentence = _role_of(terminal.get("cwd"), address)
    return {"address": address,
            "cwd": _text(terminal.get("cwd")),
            "agent": _text(terminal.get("agent")),
            "where": _text(terminal.get("where")),
            "role": role,
            "session_id": session}, sentence


def save(as_json: bool = False) -> int:
    """Write the pinned set to the machine's state file, and report each entry."""
    say = note if as_json else log

    pinned = pinned_terminals()
    if not pinned:
        # An empty snapshot is not a smaller snapshot: whatever reads it back
        # would read "there is nothing to bring back" and never learn why.
        raise TorchaError(
            "herdr-core reports no pinned terminals, so there is nothing to "
            "save: an empty snapshot would resume nothing. Pin a terminal in "
            "Herdr and run the command again.")

    entries, reasons = [], []
    for terminal in pinned:
        entry, sentence = _entry(terminal)
        entries.append(entry)
        reasons.append(sentence)

    snapshot = {"written_at": timestamp(),
                "machine": socket.gethostname(),
                "entries": entries}
    path = project.saved_snapshot_file()
    write_json_atomic(path, snapshot)

    for entry, sentence in zip(entries, reasons):
        say(f"  {entry['address']}  {entry['agent'] or '?'}  "
            f"{entry['where'] or '?'}  {sentence}")
    say(f"{len(entries)} pinned terminal(s) saved to {path}")

    if as_json:
        print(json.dumps(snapshot, indent=2, ensure_ascii=False))
    return 0
