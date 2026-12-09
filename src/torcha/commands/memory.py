# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The memory command: ask an agent to write down what its session must not lose.

Memory is Engram's, and only the session holding it can write it. A successor
starts from the conversation it was given, not from the one its predecessor had,
so whatever a live session knows and has not written is lost with the tab the
moment that tab is replaced. `torcha memory` is the ask, and the ask is the whole
command.

The prompt is `MEMORY_ASK`, and it is the one `snapshot --memory` sent until
that flag was retired, kept word for word: the duty (the decisions, the state, the next steps),
the destination (Engram and nothing else), the prohibition (`Change no file`) and
the reply (the keys written, one per line). A prompt that described *how* to save
was read by agents as a document they had to write, so this one names no
protocol, no command and nothing this verb does.

Without a role every role of the registry is asked, in the order the registry
stores them, and a role that could not be asked does not stop the rest: the run
ends by saying how many were asked and how many were not, names each failure with
its reason, and exits 1. With a role, that role alone.

What it reports is **asked**, never **saved**: what an agent writes to Engram
cannot be verified from outside, and claiming it was is the lie this command
exists to avoid. It launches nothing, closes nothing, creates no tab, writes no
file and does not touch the registry. The send and the guards in front of it are
`team.send_to_role`, the primitive `handoff catch-up` sends through, so a
refusal reads the same in both verbs.
"""

from __future__ import annotations

from .. import project
from ..config import load_config
from ..output import error, log, note
from ..registry import load_registry
from ..team import QUEUED, send_to_role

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


def _ask(key: str, entry: dict, config: dict) -> bool:
    """Ask one role, say what happened, and report whether it was asked."""
    delivery = send_to_role(key, entry, config,
                            MEMORY_ASK.format(project=project.PROJECT_NAME))
    if delivery.drift:
        note(f"{key}: {delivery.drift}")
    if delivery.queued:
        note(f"{key}: {QUEUED}")
    if not delivery.sent:
        # La negativa es la razón de la salida, así que es la línea ERROR de los
        # verbos que dan las suyas; el resto de roles se piden igual.
        error(f"{key}: {delivery.problem}")
        return False
    log(f"{key}: memory asked; the agent writes its keys and touches no file")
    return True


def memory(role: str | None = None) -> int:
    """Ask one role, or every role of the registry, for its session memory."""
    registry = load_registry()
    config = load_config()
    entries = (registry.get("herdr") or {}).get("tabs") or {}

    # Sin roles no hay a quién pedir, y un recuento a cero se lee como éxito:
    # quien llega aquí con el registro vacío no ha adoptado nada todavía.
    if not entries:
        error("The registry has no role: run 'torcha init' to adopt the team. "
              "Nothing was asked.")
        return 1
    if role is not None and role not in entries:
        error(f"There is no role {role!r} in the registry. "
              f"Available: {', '.join(entries)}")
        return 1

    targets = [(role, entries[role])] if role is not None else list(entries.items())
    asked = 0
    for key, entry in targets:
        if _ask(key, entry, config):
            asked += 1
    failed = len(targets) - asked

    log(f"{asked} role(s) asked to write their memory, {failed} not asked")
    if asked:
        log("asked, not saved: what an agent writes to Engram cannot be verified "
            "from here.")
    return 1 if failed else 0
