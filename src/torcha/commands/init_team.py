"""The team helpers of `init`: what is on screen, what is pending, what to ignore."""

from __future__ import annotations

import json
import uuid

from pathlib import Path

from .. import project
from ..config import configured_executable
from ..discovery import role_name, slug
from ..herdr import tab_id, tab_name
from ..live import names_the_role
from ..output import note


def match_tab_entry(label: str, tabs: list[dict], claimed: set[str]):
    """Find the Herdr tab for a configured label: by name first, then by role.

    Without the second step, a config seeded from the live workspace with role
    names would not recognise a tab called "Lead" and would create a duplicate,
    losing the session the human wanted to keep.
    """
    for candidate in tabs:
        if (tab_id(candidate) or "") in claimed:
            continue
        if (tab_name(candidate) or "").casefold() == label.casefold():
            return candidate
    wanted = slug(role_name(label))
    for candidate in tabs:
        if (tab_id(candidate) or "") in claimed:
            continue
        tab_label = tab_name(candidate) or ""
        if wanted == "orchestrator" and names_the_role(tab_label):
            return candidate
        if slug(role_name(tab_label)) == wanted:
            return candidate
    return None


IGNORED_ENTRIES = ("registry.json", "bootstrap/", "proposals/", "last-ls.json",
                   "state/", "local.json")
"""What lives in `.torcha/` only on this machine, and must never be committed.

`agents.json` and `handoffs/` are the shared truth and the history: they are not
here on purpose, because a team commits them.

`state/` is legacy and stays on purpose: 0.2.0 kept its baselines there, nothing
writes it now, and dropping the entry would make those files committable in a
project that still has them. It is ignored because it is machine-local, which is
true whether or not anything writes it today.
"""


def write_ignore_file() -> Path | None:
    """Write `.torcha/.gitignore`, and leave it alone when it is already right.

    The rule travels with the directory instead of depending on the project's own
    ignore file, and rewriting an identical file on every run would show up as a
    change that never happened. Returns the path only when it wrote something.
    """
    # `ignore_file_content` se queda en `init` y el import de arriba sería un
    # ciclo, porque `init` importa este módulo: se pide al usarlo.
    from .init import ignore_file_content

    path = project.TORCHA_DIR / ".gitignore"
    content = ignore_file_content()
    if path.exists():
        try:
            if path.read_text(encoding="utf-8") == content:
                return None
        except OSError:
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def proposed_sessions() -> dict[str, str]:
    """Session ids the interview collected. Ignored if absent; validated if not."""
    path = project.TORCHA_DIR / "proposals" / "sessions.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        note(f"Could not read {path}: it is ignored and the sessions will "
             "not be resumed.")
        return {}
    if not isinstance(data, dict):
        return {}
    result = {}
    for key, value in data.items():
        try:
            uuid.UUID(str(value))
        except ValueError:
            note(f"invalid session_id for {key!r}: it is ignored.")
            continue
        result[str(key)] = str(value)
    return result


def recorded_sessions() -> dict[str, str]:
    """The session ids the registry on disk records, keyed by role.

    This is the record `init` resumes from: the run rebuilds the registry from a
    template, so a role whose conversation is not read here loses it on the next
    write. It is read before that write, and again by the launch offered during
    the interview, which runs before the rebuild.

    A registry that cannot be read is not a refusal. Reconciling a workspace in
    that state is exactly what `init` is for, so the answer is "nothing was
    recorded" and the launches start new conversations instead of failing.
    """
    if not project.REGISTRY_FILE.exists():
        return {}
    try:
        data = json.loads(project.REGISTRY_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    entries = ((data.get("herdr") or {}).get("tabs")
               if isinstance(data, dict) else None)
    if not isinstance(entries, dict):
        return {}
    recorded = {}
    for key, entry in entries.items():
        value = entry.get("session_id") if isinstance(entry, dict) else None
        # The same test the one rule makes (`team.session_to_launch`): an empty
        # value is nothing to resume, and only a string can be an id.
        if isinstance(value, str) and value:
            recorded[str(key)] = value
    return recorded


def _missing_fields(tab: dict) -> list[str]:
    """The fields of a role that still carry no text.

    The test is emptiness, not the wording: `initial_tabs` and `discover` write
    a `role` nobody chose and leave `instructions` empty, and such a role is as
    unfinished as one with no `role` at all.
    """
    # `ROLE_FIELDS` se queda en `init`, que también lo usa, y el import de arriba
    # sería un ciclo: se pide al usarlo.
    from .init import ROLE_FIELDS

    return [field for field in ROLE_FIELDS
            if not str(tab.get(field) or "").strip()]


def _pending_keys(tabs: list) -> list[str]:
    """Keys with an empty `role` or an empty `instructions`: still to be written."""
    return [str(tab.get("key")) for tab in tabs
            if isinstance(tab, dict) and _missing_fields(tab)]


def _orchestrator_refusal(tabs: list[dict]) -> str | None:
    """Why this skeleton cannot be written, or None.

    The loader rejects a configuration whose first tab is not the orchestrator,
    so writing one only moves the failure further away. The role cannot be
    synthesised here: the only live tab that names it may be the one running
    this command, and that tab is never a role.
    """
    first = str(tabs[0].get("key")) if tabs else ""
    if first == "orchestrator":
        return None
    return (f"The configuration skeleton would start with '{first}', and a "
            "configuration whose first tab is not 'orchestrator' is rejected "
            "when it is read. The tab running this command cannot be a role, so "
            "no live tab names the coordinating role: run 'torcha init' from a "
            "tab that is not part of the team. Nothing was written.")


def load_config_default_executable() -> str:
    """The configured pi executable without requiring a full config.

    Delegates to `config.configured_executable`, the one reader of that value:
    `init` asks here before a configuration exists, and `status` decides `alive`
    with the same answer (`Snapshot`), so the interview and the verdict can never
    name two different executables. An invalid file is refused by both.
    """
    return configured_executable()
