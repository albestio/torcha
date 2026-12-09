# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""Inspection of the live Herdr workspace: which tabs already run an agent.

A tab that a human renamed and that has a coding agent running is evidence of
the team the project is actually using, which is often more accurate than the
files in the repository. This module only reports; it never decides, and the one
thing it says about a tab is what the workspace *claims*: `LiveTab.claims_agent`
is `bool(app)`, the fact `herdr-app ls` repeats from OSC 7501, which on
2026-12-02 claimed `pi` over a `/usr/bin/bash`. The verdict -- is this role
alive? -- is `team.role_state` over a `team.Snapshot`, and a command that closes,
creates or fails a tab asks that one instead.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from . import project
from .config import MAX_TABS
from .discovery import (DEFAULT_ORCHESTRATOR, ORCHESTRATOR_NAMES, Candidate,
                        is_orchestrator, repeated_prefixes, role_name, slug)
from .herdr import (get_spaces, own_terminal, parse_json_output, run_app,
                    space_id, spaces_for_project, tab_app, tab_id, tab_name,
                    tab_of_terminal, tabs_of, terminal_folders)
from .output import note

# `app` is what the program reports about itself over OSC 7501.
CODING_AGENTS = {
    "pi", "claude", "claude-code", "codex", "gemini", "cursor-agent",
    "aider", "opencode", "amp", "goose", "cline", "copilot", "devin",
}


@dataclass(frozen=True)
class LiveTab:
    name: str
    app: str | None
    status: str | None
    active: bool
    renamed: bool
    candidate: Candidate | None
    tab_id: str | None = None
    terminal_id: str | None = None

    @property
    def claims_agent(self) -> bool:
        """What the workspace claims about this tab: it says an agent runs here.

        A claim, not a verdict. It comes from `app`, which `herdr-app ls`
        repeats from what the program announced over OSC 7501, and a stale or
        wrong announcement is exactly what this is: `tabcabin` claimed `pi`
        over a `/usr/bin/bash`. Every loop in this module reports, so every
        loop reads this; anything that closes, creates or counts a tab as a
        failure asks the foreground instead (`team.Foregrounds` over one
        `Snapshot`), or it closes a tab that `torcha start` calls "already
        running".
        """
        return bool(self.app)


def normalize(value: str) -> str:
    """Casefold, strip accents and collapse separators, for name comparison."""
    decomposed = unicodedata.normalize("NFKD", value)
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", plain.casefold()).strip()


def is_renamed(name: str | None) -> bool:
    """Herdr names an untouched tab after its number; anything else was chosen."""
    if not name or not name.strip():
        return False
    return not name.strip().isdigit()


def match_tab(name: str, candidates: list[Candidate]) -> Candidate | None:
    """Find the candidate whose declaration accounts for every word of the tab name.

    Requiring all tokens keeps common words ("worker", "auditor") from matching
    the first candidate that happens to share one of them.
    """
    tokens = set(normalize(name).split())
    if not tokens:
        return None

    best: Candidate | None = None
    best_score = 0
    for candidate in candidates:
        haystack = set(normalize(f"{candidate.name} {candidate.role}").split())
        if not tokens <= haystack:
            continue
        score = 3 if tokens <= set(normalize(candidate.name).split()) else 2
        if score > best_score:
            best, best_score = candidate, score
    return best


def _status(tab: dict) -> str | None:
    for terminal in tab.get("terminals") or []:
        if isinstance(terminal, dict) and terminal.get("status"):
            return terminal["status"]
    return None


def names_the_role(name: str) -> bool:
    """Whether the tab name itself states the coordinating role."""
    return bool(set(normalize(name).split()) & ORCHESTRATOR_NAMES)


def designate_orchestrator(tabs: list[LiveTab]) -> LiveTab | None:
    """Identify the main session of the project.

    Order of evidence: a renamed tab whose name states the role, then a renamed
    tab matched to a candidate that claims it, then the only tab running an agent.
    """
    for tab in tabs:
        if tab.renamed and names_the_role(tab.name):
            return tab
    for tab in tabs:
        if tab.renamed and tab.candidate is not None and is_orchestrator(tab.candidate):
            return tab
    live = [tab for tab in tabs if tab.claims_agent]
    if len(live) == 1:
        return live[0]
    return None


UNDECLARED_ROLE = "Not declared in the repository; describe it."


def active_named(tabs: list[LiveTab]) -> list[LiveTab]:
    """Tabs a human named and where an agent is actually running.

    This is the team in use: the one that will carry handoffs. Declared roles in
    files are a catalogue; these are the sessions someone opened on purpose.
    """
    return [tab for tab in tabs if tab.renamed and tab.claims_agent]


# The name `_mark_setup_tab` writes on the tab the interview runs in. It is a
# marker, not a role: adopting it would add a tab nobody uses to the team.
SETUP_TAB_NAME = "Torcha"

# The marker before the rename. An adopted project still has this tab, and it
# must stay a marker rather than becoming an adoptable role.
LEGACY_SETUP_TAB_NAME = "Agentorch"

SETUP_TAB_NAMES = (SETUP_TAB_NAME, LEGACY_SETUP_TAB_NAME)


def is_setup_tab(tab: LiveTab) -> bool:
    """Whether the tab carries the setup marker a previous interview left."""
    name = tab.name.strip().casefold()
    return name in {marker.casefold() for marker in SETUP_TAB_NAMES}


def own_tab() -> dict | None:
    """The tab this process runs in, or None when it cannot be identified."""
    terminal = own_terminal()
    if terminal is None:
        return None
    return tab_of_terminal(terminal)


def role_tabs(tabs: list[LiveTab], own_tab_id: str | None = None) -> list[LiveTab]:
    """Tabs that can become roles: named, and neither the setup tab nor the caller's.

    One predicate on purpose. The skeleton, the proposal and the election of the
    orchestrator all have to ignore the same tabs, or they disagree about who
    the team is; the tab running the command is excluded because it is the setup
    terminal, not a role.

    A tab Herdr still names after its number is not a role here, and that stays
    true for a team that exists: `career-ops` must not gain a role called "7".
    The one exception is named below, in `orchestrator_candidates`, and the
    caller decides when it applies.
    """
    return [tab for tab in tabs
            if tab.renamed and not is_setup_tab(tab)
            and (own_tab_id is None or tab.tab_id != own_tab_id)]


def orchestrator_candidates(tabs: list[LiveTab], own_tab_id: str | None = None
                            ) -> list[LiveTab]:
    """Live sessions with no role that could take the orchestrator slot.

    The narrow exception to `role_tabs`: a tab Herdr still names after its number
    carries no role, but on a project with no `agents.json` and no role tab it is
    the only session that can hold context about the project, and the human is
    already sitting in it. Nothing here decides: with one candidate the caller
    adopts it, with several the human chooses, and a bare shell is not a session.
    """
    return [tab for tab in tabs
            if not tab.renamed and tab.claims_agent
            and (own_tab_id is None or tab.tab_id != own_tab_id)]


def _cut_by_limit(ordered: list[LiveTab], limit: int, taken: int) -> list[LiveTab]:
    """Keep the tabs that fit and name the ones a live agent loses to the limit.

    Silent truncation is the defect this exists to stop: a named tab with an
    agent that never reaches the interview is a role nobody adopts. The tabs
    excluded before the limit are not named here, because they were not cut.
    """
    room = max(0, limit - taken)
    if len(ordered) <= room:
        return ordered
    dropped = [tab for tab in ordered[room:] if tab.claims_agent]
    if dropped:
        note(f"The limit of {limit} tabs leaves out {len(dropped)} tab(s) with "
             f"an agent: {', '.join(tab.name for tab in dropped)}. Raise it with "
             f"'max_tabs' in {project.CONFIG_FILE}.")
    return ordered[:room]


def report_tabs_without_agent(tabs: list[LiveTab], own_tab_id: str | None = None,
                              seen: set[tuple[str, str | None]] | None = None
                              ) -> list[LiveTab]:
    """Name the named tabs left out only because no agent runs in them.

    A named tab whose Pi died is an exclusion a human cannot see on screen: the
    skeleton drops it, so without this the role disappears in silence. The tabs
    excluded on purpose stay quiet -- the setup marker, a bare tab Herdr named
    after its number, and the tab running the command -- because reporting them
    would train the human to ignore the message.

    It is reported once per command, not from `role_tabs`, which several callers
    share in one run: `seen` carries the tabs this command has already named, so
    a second path stays silent unless it finds a tab nobody named yet. A caller
    that reaches the report once passes nothing and always prints.
    """
    idle = [tab for tab in role_tabs(tabs, own_tab_id) if not tab.claims_agent]
    if seen is None:
        fresh = idle
    else:
        fresh = [tab for tab in idle if (tab.name, tab.tab_id) not in seen]
        seen.update((tab.name, tab.tab_id) for tab in idle)
    if fresh:
        note(f"Named tab(s) with no agent running: "
             f"{', '.join(tab.name for tab in fresh)}. They stay pending: "
             f"'torcha start' reopens each one with its role's bootstrap, and "
             f"'--replace' is the flag for a tab holding a Pi that is not that "
             f"role. Starting Pi in there by hand does not help: that Pi has no "
             f"session, so 'torcha start' counts the role as running and never "
             f"resumes it.")
    return idle


def _unique_role_key(tab: LiveTab, taken: set[str], namespace: list[str]) -> str:
    """The key this tab's role derives, kept unique against the keys already taken.

    One rule for the skeleton, the proposal and the report: the role `init` says
    it would add is the role it would write, key included, and a collision takes
    the `_2` suffix instead of stealing another role's key.
    """
    base = key = slug(role_name(tab.name, namespace))
    index = 2
    while key in taken:
        key = f"{base}_{index}"
        index += 1
    taken.add(key)
    return key


def outside_team(tabs: list[LiveTab], declared: list[dict],
                 claimed_tab_ids: set[str] | None = None,
                 own_tab_id: str | None = None) -> list[dict]:
    """Named live tabs with an agent that the declared team does not account for.

    Each entry carries the tab and the role `init` would add for it, derived by
    the same rule as the skeleton: the live name verbatim, because a
    configuration that renamed the tab would make `init` create a second tab
    instead of adopting this one, and the key the role name expresses.

    The exclusion predicate is the shared one (`role_tabs`): the setup marker, a
    tab Herdr still names after its number and the tab running the command are
    not roles. A tab the team already adopts is not outside of it either, even
    when its name differs, so the ids `init` resolved are honoured as well.

    A tab with no agent is not here: that one is `report_tabs_without_agent`'s
    subject, and describing it twice in one run would train the human to ignore
    both lines. This is a report; nothing is written.
    """
    members = [tab for tab in role_tabs(tabs, own_tab_id) if tab.claims_agent]
    if not members:
        return []
    namespace = repeated_prefixes([tab.name for tab in members])
    taken: set[str] = {"orchestrator"} | {
        str(tab.get("key")) for tab in declared
        if isinstance(tab, dict) and tab.get("key")}
    names = {normalize(str(tab.get("name") or "")) for tab in declared
             if isinstance(tab, dict)}
    ids = {identifier for identifier in (claimed_tab_ids or set()) if identifier}

    result: list[dict] = []
    for tab in members:
        if tab.tab_id in ids or normalize(tab.name) in names:
            continue
        result.append({"tab": tab,
                       "key": _unique_role_key(tab, taken, namespace),
                       "name": tab.name})
    return result


def proposal_from_live(tabs: list[LiveTab], max_tabs: int = MAX_TABS,
                       own_tab_id: str | None = None) -> list[dict[str, str]]:
    """Build a `tabs` list from the tabs a human actually created and named.

    Always starts with an orchestrator, synthesised when no tab claims the role:
    a config without one would be rejected by the loader. Named tabs with an
    agent go first, and any tab the limit leaves out is reported.
    """
    members = role_tabs(tabs, own_tab_id)
    if not members:
        return []

    main = designate_orchestrator(members)
    namespace = repeated_prefixes([tab.name for tab in members])
    rest = [tab for tab in members if tab is not main]
    ordered = [tab for tab in rest if tab.claims_agent] \
        + [tab for tab in rest if not tab.claims_agent]

    result: list[dict[str, str]] = []
    taken: set[str] = {"orchestrator"}
    if main is None:
        result.append(dict(DEFAULT_ORCHESTRATOR))
    else:
        result.append({
            "key": "orchestrator",
            "name": "Orchestrator",
            "role": main.candidate.role if main.candidate else UNDECLARED_ROLE,
        })

    for tab in _cut_by_limit(ordered, max_tabs, len(result)):
        label = role_name(tab.name, namespace)
        result.append({
            "key": _unique_role_key(tab, taken, namespace),
            "name": label,
            "role": tab.candidate.role if tab.candidate else UNDECLARED_ROLE,
        })
    return result


def skeleton_from_live(tabs: list[LiveTab], max_tabs: int = MAX_TABS,
                       own_tab_id: str | None = None) -> list[dict[str, str]]:
    """Structure for the setup interview: live names, derived keys, empty prose.

    The names are the ones on screen, not the normalised role names: the config
    has to match the live tabs verbatim or `init` would create new ones. The keys
    are derived from the role the name expresses.

    Every named tab is a role of the team, whether or not an agent is running in
    it right now: `claims_agent` answers who can be interviewed today, not who
    is on the team. A tab the human named and left on a shell is the normal
    state before the first run, and dropping it is how a freshly created tab was
    ignored; `init` offers to bring its agent up before the interview. The setup
    marker and the tab running the command are never roles.
    """
    members = role_tabs(tabs, own_tab_id)
    if not members:
        return []

    main = designate_orchestrator(members)
    rest = [tab for tab in members if tab is not main]
    ordered = ([main] if main is not None else []) + rest
    namespace = repeated_prefixes([tab.name for tab in members])

    result: list[dict[str, str]] = []
    taken: set[str] = {"orchestrator"}
    for tab in _cut_by_limit(ordered, max_tabs, 0):
        key = "orchestrator" if tab is main \
            else _unique_role_key(tab, taken, namespace)
        taken.add(key)
        result.append({"key": key, "name": tab.name,
                       "role": "", "instructions": ""})
    return result


def live_payload(candidates) -> tuple[dict, list]:
    """The `init --discover --live` payload: one workspace read, one answer per tab.

    This builds a report out of a live read (`herdr-app ls`, `terminal_folders`,
    one `hc get` per terminal), so it lives beside the reading it describes and
    not in a command: `init` (both when it plans and when it discovers) and
    `init_launch` all need it, and a command that imported it from another
    command bound the two surfaces to never change independently.
    """
    data = parse_json_output(run_app(["ls"]), "herdr-app ls")
    spaces = spaces_for_project(get_spaces(data), str(project.PROJECT_DIR),
                                terminal_folders())
    if not spaces:
        wanted = normalize(project.PROJECT_NAME)
        alike = [s for s in get_spaces(data)
                 if normalize(str(s.get("name") or "")) == wanted]
        return {"space": None, "space_id": None, "tabs": [],
                "main_session": None,
                "hint": (f"there is a space named {alike[0].get('name')!r} that "
                         f"points to {alike[0].get('folder')}" if alike else None)}, []

    space = spaces[0]
    tabs = inspect_space(space, candidates)
    main = designate_orchestrator(tabs)
    return {
        "space": space.get("name"),
        "space_id": space_id(space),
        "main_session": main.name if main else None,
        "hint": None,
        "tabs": [{
            "tab_id": tab.tab_id,
            "terminal_id": tab.terminal_id,
            "name": tab.name,
            "renamed": tab.renamed,
            "active": tab.active,
            "app": tab.app,
            "status": tab.status,
            "role": tab.candidate.key if tab.candidate else None,
            "is_main": main is not None and tab is main,
        } for tab in tabs],
    }, tabs


def inspect_space(space: dict, candidates: list[Candidate]) -> list[LiveTab]:
    tabs: list[LiveTab] = []
    for tab in tabs_of(space):
        name = tab_name(tab) or ""
        renamed = is_renamed(name)
        terminals = tab.get("terminals") or []
        terminal_id = None
        for terminal in terminals:
            if isinstance(terminal, dict) and terminal.get("terminal"):
                terminal_id = str(terminal["terminal"])
                break
        tabs.append(LiveTab(
            name=name,
            app=tab_app(tab),
            status=_status(tab),
            active=bool(tab.get("active")),
            renamed=renamed,
            candidate=match_tab(name, candidates) if renamed else None,
            tab_id=tab_id(tab),
            terminal_id=terminal_id,
        ))
    return tabs


def match_tab_entry(label: str, tabs: list[dict], claimed: set[str],
                    recorded_id: str | None = None):
    """Find the Herdr tab of a configured label: by recorded id, then name, then role.

    The identity of a role's tab is the id the registry records, not the name it
    carries: nothing torcha runs renames a tab in Herdr, so a name changed by
    hand or in `agents.json` leaves the configured name and the tab
    disagreeing. A tab whose id is the recorded one *is* that role, whatever it
    is called, and asking the name first created a second tab beside it.

    The name rules stay as the answer the record cannot give: a project with no
    registry has nothing recorded yet, and a recorded id whose tab no longer
    exists describes nothing -- that is a real case, not an error. The second
    step, by role, is why a config seeded from the live workspace with role
    names recognises a tab called "Lead" instead of creating a duplicate.

    `claimed` wins over every rule, identity included: the answer for one role
    is never the tab another role already took.
    """
    if recorded_id and recorded_id not in claimed:
        for candidate in tabs:
            if (tab_id(candidate) or "") == recorded_id:
                return candidate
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
