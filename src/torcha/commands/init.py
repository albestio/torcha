"""The init command: prepare the workspace and start the Pi sessions."""

from __future__ import annotations

import json
import subprocess
import sys
import uuid

from .. import __version__ as VERSION
from dataclasses import dataclass
from pathlib import Path

from .. import preflight
from .. import project
from .. import templates
from ..bootstrap import pi_argv, write_bootstrap_files
from ..config import (SINGLE_ROLE_TABS, configured_max_tabs, default_config,
                      load_config, write_default_config)
from ..discovery import choose, role_name, scan, slug
from ..errors import TorchaError
from ..git import ensure_git_repo
from ..herdr import (extract_tab_ids, first_string, get_spaces, own_terminal,
                     parse_json_output, run_app, space_id, spaces_for_project,
                     tab_app, tab_id, tab_name, tabs_of, terminal_folders,
                     terminal_pid, wait_for_agent, wait_for_apps)
# El lanzador es el de `start`: cerrar una tab y abrirla con `--argv` es una
# operación, no una por comando. Se importa en vez de copiarse para que las dos
# rutas cierren, creen y resuelvan los ids de la misma manera.
from ..commands.start import BOOTSTRAP_DISABLED, _close_tab, _create_tab
# La tab que ejecuta el comando. `discover` necesita la misma búsqueda, así que
# vive en `live`; el nombre se queda local porque es el que la suite intercepta.
from ..live import (LiveTab, inspect_space, names_the_role,
                    orchestrator_candidates, outside_team, own_tab as _own_tab,
                    proposal_from_live, report_tabs_without_agent, role_tabs,
                    skeleton_from_live)
from ..commands.discover import live_payload
from ..output import error, log, note
from ..registry import registry_template, save_registry, timestamp, write_json_atomic

def initial_tabs(candidates,
                 seen: set[tuple[str, str | None]] | None = None
                 ) -> tuple[list[dict[str, str]], str]:
    """Decide the tabs of a brand-new agents.json, in order of evidence.

    1. Named tabs where an agent is running: the team in use, the one that will
       carry handoffs. Declared roles in files are a catalogue, not the shift.
    2. Roles the project declares in files.
    3. One orchestrator role and no workers: the team that needs no answer.

    A worker tab is never invented here. When none of the evidence above names a
    team, the run either interviews the human or writes that single role, and
    says which of the two it did.

    `seen` carries the agent-less tabs this command already named, so the note
    prints once whichever path reaches it.
    """
    try:
        data = parse_json_output(run_app(["ls"]), "herdr-app ls")
    except TorchaError:
        data = None
    if data is not None:
        spaces = spaces_for_project(get_spaces(data), str(project.PROJECT_DIR),
                                    terminal_folders())
        # La tab que ejecuta el comando es el terminal del setup, no un rol: se
        # excluye del aviso y de la propuesta, como ya hace la entrevista.
        own_tab_id = tab_id(_own_tab() or {})
        for index, space in enumerate(spaces):
            live_tabs = inspect_space(space, candidates)
            # Once per command: the loop can see more than one space.
            if index == 0:
                report_tabs_without_agent(live_tabs, own_tab_id, seen)
            tabs = proposal_from_live(live_tabs, max_tabs=configured_max_tabs(),
                                      own_tab_id=own_tab_id)
            if tabs:
                return tabs, "named live tabs"
    if candidates:
        return choose(candidates, max_tabs=configured_max_tabs()), "agents declared in the project"
    return [dict(tab) for tab in SINGLE_ROLE_TABS], "a single role (no team was chosen)"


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


SETUP_SKILL = Path(__file__).resolve().parent.parent / "skills" / "setup" / "SKILL.md"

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


def ignore_file_content() -> str:
    """The exact body of `.torcha/.gitignore`: one machine-local entry per line."""
    return "".join(f"{entry}\n" for entry in IGNORED_ENTRIES)


def write_ignore_file() -> Path | None:
    """Write `.torcha/.gitignore`, and leave it alone when it is already right.

    The rule travels with the directory instead of depending on the project's own
    ignore file, and rewriting an identical file on every run would show up as a
    change that never happened. Returns the path only when it wrote something.
    """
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


# The fields a role carries prose in: either one being empty leaves it pending.
ROLE_FIELDS = ("role", "instructions")


def _missing_fields(tab: dict) -> list[str]:
    """The fields of a role that still carry no text.

    The test is emptiness, not the wording: `initial_tabs` and `discover` write
    a `role` nobody chose and leave `instructions` empty, and such a role is as
    unfinished as one with no `role` at all.
    """
    return [field for field in ROLE_FIELDS
            if not str(tab.get(field) or "").strip()]


def _pending_keys(tabs: list) -> list[str]:
    """Keys with an empty `role` or an empty `instructions`: still to be written."""
    return [str(tab.get("key")) for tab in tabs
            if isinstance(tab, dict) and _missing_fields(tab)]


def unfilled_roles() -> list[str]:
    """Keys with an empty `role` or an empty `instructions`. Reads the raw file:

    load_config() falls back to the name, which would hide an unfinished
    interview.
    """
    if not project.CONFIG_FILE.exists():
        return []
    try:
        data = json.loads(project.CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    tabs = data.get("tabs") if isinstance(data, dict) else None
    if not isinstance(tabs, list):
        return []
    return _pending_keys(tabs)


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


# --- bringing the named tabs to life --------------------------------------

# The same wait `start` gives an agent, kept in module constants so a run and a
# test can shorten it without a second launcher.
AGENT_TIMEOUT = 60.0
AGENT_INTERVAL = 1.0

CALL_UP_PROMPT = "Choose 1 start / 2 later (default 2 later): "

_START_CHOICES = ("1", "start")

_COUNT_WORDS = {2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six",
                7: "Seven", 8: "Eight", 9: "Nine", 10: "Ten"}


def _count_word(count: int) -> str:
    return _COUNT_WORDS.get(count, str(count))


def call_up_offer(names: list[str]) -> str:
    """The menu that offers to start Pi in the named tabs that have no agent.

    The list is one sentence and not one line per tab, because the header has to
    stay readable above a two-line option. Option 2 is the default, and its text
    says what it means: the tabs are not touched and the roles stay pending.
    """
    if len(names) == 1:
        subject = f"One tab is named but has no agent running: {names[0]}."
    else:
        subject = (f"{_count_word(len(names))} tabs are named but have no "
                   f"agent running: {', '.join(names)}.")
    first = "  1) Start Pi in them now (recommended)"
    return "\n".join([
        subject,
        "",
        f"{first}   closes each tab and reopens it with the",
        " " * (len(first) + 3) + "role's bootstrap; the tab id changes",
        "  2) Later - do not touch them; they stay pending",
        "",
    ])


def _interactive() -> bool:
    """Whether this run may ask the human: the same test `init` makes."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def _idle_roles(skeleton: list[dict], live_tabs: list[LiveTab],
                own_tab_id: str | None) -> list[tuple[dict, LiveTab]]:
    """The skeleton roles whose named tab is open with no agent in it.

    `role_tabs` is the one predicate for who is a role, so the setup marker, a
    tab Herdr still names after its number and the caller's own tab reach
    neither the proposal nor the launch. The pairing is by live name, because
    the skeleton copies the live name verbatim: a configured name that no tab on
    screen carries is not a tab this run may close.
    """
    idle = {tab.name: tab for tab in role_tabs(live_tabs, own_tab_id)
            if not tab.has_agent}
    return [(item, idle[item["name"]]) for item in skeleton
            if item.get("name") in idle]


def _start_agents(idle: list[tuple[dict, LiveTab]], payload: dict,
                  config: dict, say=log) -> dict[str, str]:
    """Close and reopen each idle tab with Pi, one report per tab.

    A tab that fails is reported and the run goes on with the next one: one
    broken tab does not make the team worse, and it never changes the exit code
    of a run that otherwise succeeded. The ids the registry keeps are the ones
    the listing reports after the reopen, never the closed tab's.
    """
    space = payload.get("space_id")
    known_ids = {tab["tab_id"] for tab in payload.get("tabs") or []
                 if tab.get("tab_id")}
    executable = config["pi"]["executable"]
    mode = config["pi"]["bootstrap"]

    launched: dict[str, str] = {}
    for item, tab in idle:
        name = item.get("name") or item["key"]
        if not space:
            note(f"{name}: there is no Herdr space to open the tab in.")
            continue
        if not tab.tab_id:
            note(f"{name}: Herdr reports no tab id for it; nothing was touched.")
            continue
        session_id = str(uuid.uuid4())
        argv = pi_argv(config, item, session_id)
        if argv is None:
            # Cerrar la tab sin nada que abrir la dejaría perdida.
            note(f"{name}: {BOOTSTRAP_DISABLED}.")
            continue
        # `pi` reads the file, not the mode: the launch needs it on disk now.
        write_bootstrap_files([item], mode)
        try:
            _close_tab(tab.tab_id)
            created = _create_tab(item["key"], item, config, space, argv,
                                  session_id, known_ids)
        except TorchaError as exc:
            note(f"{name}: could not be started: {exc}")
            continue
        if created is None:
            note(f"{name}: the tab was closed and the new one could not be "
                 f"created.")
            continue
        if not wait_for_agent(created["terminal_id"], executable,
                              AGENT_TIMEOUT, AGENT_INTERVAL):
            note(f"{name}: the tab was recreated but the agent did not appear "
                 f"in {AGENT_TIMEOUT:g}s.")
            continue
        launched[item["key"]] = session_id
        say(f"{name}: Pi started in a new tab ({created['tab_id']}).")
    return launched


def _maybe_bring_up_agents(candidates, skeleton: list[dict],
                           live_tabs: list[LiveTab], payload: dict,
                           own_tab_id: str | None,
                           seen: set[tuple[str, str | None]] | None,
                           say=log
                           ) -> tuple[dict[str, str], dict, list[LiveTab]]:
    """Offer once to start Pi in the named tabs that have no agent, and do it.

    Returns the sessions started and the listing re-read afterwards, so the
    interview carries the new tab ids: reopening changes the id of the tab and
    the setup session joins its agents by that id. A run whose terminal cannot
    be asked, a human who answers "later" and a project with no startup prompt
    all leave the roles pending and print the way forward instead.
    """
    idle = _idle_roles(skeleton, live_tabs, own_tab_id)
    # La configuración se lee una vez, y solo si el humano puede ser preguntado:
    # el modo decide si hay algo que arrancar.
    config = load_config() if idle and _interactive() else None
    if config is not None and config["pi"]["bootstrap"] != "none":
        say(call_up_offer([item.get("name") or item["key"]
                           for item, _tab in idle]))
        say(CALL_UP_PROMPT)
        if preflight.read_answer().strip().casefold() in _START_CHOICES:
            launched = _start_agents(idle, payload, config, say)
            # Los ids cambiaron con las tabs: `ls` dice a quién preguntar.
            payload, live_tabs = live_payload(candidates)
            report_tabs_without_agent(live_tabs, own_tab_id, seen)
            return launched, payload, live_tabs
    report_tabs_without_agent(live_tabs, own_tab_id, seen)
    return {}, payload, live_tabs


START_PI_PROMPT = "Choose 1 start / 2 leave them for later (default 1 start): "


def start_offer(names: list[str]) -> str:
    """The menu that offers to open the sessions of tabs this run will create.

    Asked before the tabs exist, because the answer decides whether each one is
    created with its Pi already running. Deferring is a real option and not a
    retry: `torcha start` opens the session later.
    """
    if len(names) == 1:
        subject = f"One tab is about to be created: {names[0]}."
        options = ["  1) Start Pi in it now (default)",
                   "  2) Create it without Pi; 'torcha start' opens its session "
                   "later"]
    else:
        subject = (f"{_count_word(len(names))} tabs are about to be created: "
                   f"{', '.join(names)}.")
        options = ["  1) Start Pi in them now (default)",
                   "  2) Create them without Pi; 'torcha start' opens their "
                   "sessions later"]
    return "\n".join([subject, "", *options, ""])


def _planned_tabs(tabs_config: list[dict], current_tabs: list[dict],
                  has_space: bool) -> list[dict]:
    """The configured tabs this run will create, mirroring the creation loop.

    The `claimed` set is rebuilt instead of shared with the loop: asking about a
    count needs a pure answer, and the loop keeps its own.
    """
    planned: list[dict] = []
    claimed: set[str] = set()
    for index, item in enumerate(tabs_config):
        found = match_tab_entry(item["name"], current_tabs, claimed)
        if found is not None:
            claimed.add(tab_id(found) or "")
            continue
        if index == 0 and not has_space:
            continue
        planned.append(item)
    return planned


def _start_pi_now(names: list[str], config: dict, say=log,
                  plain: bool = False) -> bool:
    """Whether to launch Pi in the tabs about to be created.

    An interactive run asks, and Enter starts them: the human has just decided
    the team, and a tab with no session is a half-built team. `--plain` means
    "do not ask" like every other question of this command, so a run that cannot
    or must not ask keeps the documented meaning of the flag: materialise,
    sessions included. `bootstrap: none` has nothing to start.
    """
    if (not names or plain or config["pi"]["bootstrap"] == "none"
            or not _interactive()):
        return True
    say(start_offer(names))
    say(START_PI_PROMPT)
    answer = preflight.read_answer().strip().casefold()
    return answer in _START_CHOICES or not answer


@dataclass(frozen=True)
class Interview:
    """What the setup session did in the pane this run put it in.

    `ran` is reported by the interview itself, not inferred by the caller from
    the fact that it was asked for: while a Pi session holds that pane the focus
    belongs to it, so `init` must not move the view away when it exits.
    `refused` is the reason nothing was written, when the skeleton this command
    was about to write could not be accepted.
    """

    ran: bool = False
    pending: tuple[str, ...] = ()
    refused: str | None = None
    # The sessions this run started itself, keyed by role: the registry records
    # them even when the interview did not hear the agent's own id.
    launched: tuple[tuple[str, str], ...] = ()


def _empty_fields_line(key: str, tab: dict) -> str:
    """What one pending role still needs, field by field, and what not to touch."""
    missing = _missing_fields(tab)
    if len(missing) == len(ROLE_FIELDS):
        return f"- `{key}`: `role` and `instructions` are both empty."
    if missing == ["role"]:
        return (f"- `{key}`: `role` is empty; `instructions` is filled and must "
                "not be rewritten.")
    return (f"- `{key}`: `instructions` is empty; `role` is filled and must not "
            "be rewritten.")


def _tab_role_cell(entry: dict, own_tab_id: str | None) -> str:
    """What the listing says about one tab: its role, or why it carries none."""
    if own_tab_id and entry.get("tab_id") == own_tab_id:
        return "this command's tab"
    return str(entry.get("role") or "no role")


def _interview_prompt(skeleton: list[dict[str, str]], payload: dict,
                      pending: list[str] | None = None,
                      own_tab_id: str | None = None) -> str:
    """The project-specific data; the procedure lives in the setup skill."""
    live = {tab.get("name"): tab for tab in payload.get("tabs") or []}
    space = payload.get("space")
    where = f"space `{space}`" if space else "no space yet"
    lines = [
        f"# Torcha setup — {project.PROJECT_NAME}",
        "",
        f"Project: `{project.PROJECT_DIR}` · {where}.",
        "",
    ]
    if not project.CONFIG_FILE.exists():
        # Un proyecto sin configuración no tiene esqueleto que rellenar: esta
        # sesión es la que decide el equipo, y por eso no hay tabla de roles que
        # numerar. Las tabs que ya están abiertas sí se listan: una sesión sin
        # rol es la que puede tener contexto del proyecto, y con varias el humano
        # es quien elige cuál coordina.
        lines += [
            f"`{project.CONFIG_FILE}` does not exist yet: this session decides",
            "the team and writes it, following the setup skill.",
            "",
        ]
        sessions = list(payload.get("tabs") or [])
        if sessions:
            lines += [
                "## The sessions already open in this space",
                "",
                "| tab_id | terminal | tab | app | role |",
                "| --- | --- | --- | --- | --- |",
            ]
            for entry in sessions:
                lines.append(
                    f"| `{entry.get('tab_id') or '?'}` | "
                    f"`{entry.get('terminal_id') or '?'}` | "
                    f"{entry.get('name') or '?'} | "
                    f"{entry.get('app') or '—'} | "
                    f"{_tab_role_cell(entry, own_tab_id)} |")
            lines.append("")
            candidates = [entry for entry in sessions
                          if not entry.get("renamed") and entry.get("app")
                          and entry.get("tab_id") != own_tab_id]
            if len(candidates) > 1:
                listed = ", ".join(f"`{entry.get('tab_id')}`"
                                   for entry in candidates)
                lines += [
                    f"{_count_word(len(candidates))} sessions are open with no "
                    f"role: {listed}.",
                    "The human decides which one becomes the orchestrator. Ask, "
                    "then rename",
                    "the chosen tab so the next run adopts it instead of "
                    "opening another:",
                    f"`herdr-app do tab.rename --id <tab_id> --name "
                    f"{SINGLE_ROLE_TABS[0]['name']}`.",
                    "",
                ]
        lines += [
            "## The two shapes a team can have",
            "",
            "| shape | tabs | what it is for |",
            "| --- | --- | --- |",
            "| several roles | one per role | the work divides, and each role "
            "hands off to the next |",
            "| one role | `orchestrator` alone | coordination and handoffs, no "
            "workers |",
            "",
            "## Teams already packaged",
            "",
            "| template | roles | file |",
            "| --- | --- | --- |",
        ]
        available = templates.available()
        for item in available:
            lines.append(f"| {item['name']} | {item['tabs']} | `{item['path']}` |")
        if not available:
            lines.append("| — | 0 | no template ships with this torcha |")
        lines += [
            "",
            "A template file is data: the `tabs` of a template are what"
            " `agents.json`",
            "carries. Its `name` and `description` belong to the catalogue, not to",
            "the project.",
            "",
            "## The file this session writes",
            "",
            "Create it with this header, then fill `tabs` in order:",
            "",
            "```json",
            json.dumps(default_config([]), indent=2),
            "```",
            "",
        ]
        return "\n".join(lines)
    lines += [
        f"`{project.CONFIG_FILE}` already exists with these tabs, in this order:",
        "",
        "| key | name | tab_id | terminal | app | state |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for tab in skeleton:
        entry = live.get(tab["name"], {})
        lines.append(f"| `{tab['key']}` | {tab['name']} | "
                     f"`{entry.get('tab_id') or '?'}` | "
                     f"`{entry.get('terminal_id') or '?'}` | "
                     f"{entry.get('app') or '—'} | {entry.get('status') or '—'} |")
    pending_keys = _pending_keys(skeleton) if pending is None else list(pending)
    listed = ", ".join(f"`{key}`" for key in pending_keys) or "none"
    by_key = {str(tab.get("key")): tab for tab in skeleton}
    written = [key for key, tab in by_key.items() if not _missing_fields(tab)]
    # Un primer sembrado es el único caso en que todo está vacío: el aviso de
    # campos vacíos solo se sostiene entonces.
    seed = all(len(_missing_fields(tab)) == len(ROLE_FIELDS) for tab in skeleton)
    lines += [""]
    if seed:
        lines += [
            "Every `role` and `instructions` is empty. Fill them from what each agent",
            "tells you, following the setup skill. Do not touch keys, names or order.",
        ]
    else:
        # Parte del equipo ya está escrito: la entrevista es solo sobre lo que
        # falta, campo por campo, y las roles que ya escribió su agente no se tocan.
        lines.append("The interview covers only these roles, which are still "
                     f"empty: {listed}.")
        if written:
            lines += [
                "The other roles in the table are already written by their agents:",
                "do not touch or rewrite them.",
            ]
        lines += ["What is still empty, per role:"]
        lines += [_empty_fields_line(key, by_key.get(key, {}))
                  for key in pending_keys]
        lines += [
            "Fill only the fields named as empty, from what each of those agents",
            "tells you, following the setup skill. Do not touch keys, names or order.",
        ]
    lines.append("")
    return "\n".join(lines)


def _own_tab_id_from(tabs: list[dict]) -> str | None:
    """The tab this command runs in, resolved against the listing already read.

    Asking Herdr for another listing here would be a poll, not a measurement: the
    run has just reconciled the workspace, and this is that same state. The
    terminal is the identity; a run outside Herdr has none and nothing is
    excluded.
    """
    try:
        terminal = own_terminal()
    except OSError:
        # A report never gets to fail a run that has already finished.
        return None
    if not terminal:
        return None
    for tab in tabs:
        for item in tab.get("terminals") or []:
            if isinstance(item, dict) and item.get("terminal") == terminal:
                return tab_id(tab)
    return None


def _mark_setup_tab(tab: dict | None, team_tab_ids: set[str], say=log) -> None:
    """Name the tab running the interview, so it is findable while debugging.

    Never a team tab: renaming one would destroy the role's name, which is what
    lets torcha adopt it later.
    """
    if tab is None:
        return
    identifier = tab_id(tab)
    if not identifier or identifier in team_tab_ids:
        return
    if tab_name(tab) == "Torcha":
        return
    try:
        run_app(["do", "tab.rename", "--id", identifier, "--name", "Torcha"])
        say("Tab renamed to 'Torcha' so it can be identified while debugging.")
    except TorchaError as exc:
        note(f"Could not rename the interview tab: {exc}")


def _adopt_open_session(live_tabs: list[LiveTab], own_tab_id: str | None,
                        say=log) -> list[dict[str, str]]:
    """The skeleton of a project whose only open session becomes the orchestrator.

    `role_tabs` keeps its meaning for a team that exists: a tab Herdr still names
    after its number is not a role. A project with no `agents.json` and no role
    tab is the named exception -- that session is the only thing that can hold
    context about the project -- and it takes the coordinating slot only.

    The tab is renamed to the name the configuration declares, so the config and
    the tab agree, this run recovers that tab instead of opening another, and the
    next `init` adopts it by name like any other role. One candidate is adopted
    without asking; with several the interview puts them in front of the human,
    and nothing is adopted here.
    """
    candidates = orchestrator_candidates(live_tabs, own_tab_id)
    if len(candidates) != 1:
        return []
    tab = candidates[0]
    if not tab.tab_id:
        return []
    adopted = dict(SINGLE_ROLE_TABS[0])
    try:
        run_app(["do", "tab.rename", "--id", tab.tab_id,
                 "--name", adopted["name"]])
    except TorchaError as exc:
        # Sin el renombrado la configuración y la tab no dirían lo mismo, y el
        # siguiente `init` abriría otra: mejor dejar el equipo a la entrevista.
        note(f"Could not rename the open session in tab {tab.tab_id}: {exc}. "
             "It stays out of the team.")
        return []
    say(f"Adopted the open session in {tab.tab_id} as the orchestrator.")
    return [adopted]


def _run_interview(path: Path, executable: str) -> int:
    """Run the setup session in this same terminal, as a child.

    The procedure and the conventions travel in the setup skill, loaded from this
    package: nothing has to exist in the target project for it to work.
    """
    command = [executable]
    if SETUP_SKILL.is_file():
        command += ["--skill", str(SETUP_SKILL)]
    command.append(f"@{path}")
    return subprocess.run(command, cwd=project.PROJECT_DIR, check=False).returncode


def start_interview(candidates,
                    seen: set[tuple[str, str | None]] | None = None,
                    say=log) -> Interview:
    """Hand the setup to a Pi session. The report says whether it took this pane.

    `say` is the voice of the run that asked for the interview: with `--json` it
    is stderr, so stdout carries the machine-readable object and nothing else.
    """
    payload, live_tabs = live_payload(candidates)
    # Sin tabs en pantalla la entrevista sigue teniendo sentido: es la que decide
    # el equipo de un proyecto nuevo. Devolver aquí en silencio era justo el
    # agujero que dejaba a `init` escribiendo un equipo de workers por su cuenta.
    # Solo las tabs que son roles. Una tab suelta del space (la que el usuario
    # abre para lanzar init) no lo es, y tratarla como tal impedía renombrarla.
    team_tab_ids = {tab.tab_id for tab in role_tabs(live_tabs) if tab.tab_id}
    # La tab que ejecuta init tampoco es un rol: es el terminal del setup, así
    # que se identifica antes de decidir el esqueleto y se queda fuera de él.
    own_tab = _own_tab()
    own_tab_id = tab_id(own_tab) if own_tab else None

    if own_tab_id and own_tab_id in team_tab_ids:
        note("You are launching init in a team role's tab: the interview "
             "will occupy one pane of that tab and there will be two sessions "
             "with the same label. Better to run it from a tab that is not "
             "part of the team.")

    directory = project.TORCHA_DIR
    directory.mkdir(parents=True, exist_ok=True)
    if not project.CONFIG_FILE.exists():
        tabs = skeleton_from_live(live_tabs, max_tabs=configured_max_tabs(),
                                  own_tab_id=own_tab_id)
        if not tabs:
            # Sin tabs con rol y con una sola sesión abierta sin rol, esa sesión
            # es el orquestador: es la única que puede tener contexto del
            # proyecto, y abrir otra al lado la deja huérfana.
            tabs = _adopt_open_session(live_tabs, own_tab_id, say)
            if tabs:
                # El nombre y el estado de la tab cambiaron: la entrevista
                # necesita el listado de ahora para escribir su tab_id.
                payload, live_tabs = live_payload(candidates)
        # Sin tabs con rol no hay esqueleto que escribir, pero sí entrevista: la
        # sesión de setup es la que decide el equipo. Callar aquí es lo que hacía
        # que `init` materializase un equipo de workers que nadie eligió.
        if tabs:
            # Antes de escribir nada: un agents.json que el loader rechaza solo
            # mueve el fallo unas líneas más abajo, después de dejar el fichero.
            refusal = _orchestrator_refusal(tabs)
            if refusal is not None:
                return Interview(refused=refusal)
            write_default_config(tabs)
            say(f"Configuration skeleton created: {project.CONFIG_FILE}")
    skeleton_tabs = []
    if project.CONFIG_FILE.exists():
        skeleton_tabs = json.loads(
            project.CONFIG_FILE.read_text(encoding="utf-8")).get("tabs") or []
    pending = _pending_keys(skeleton_tabs)
    # Se avisa siempre que este comando ya ha leído el workspace: con la config
    # escrita no lo hacía nadie, y una tab cuyo Pi murió es justo la que el humano
    # no ve. `seen` evita que otra ruta lo repita. Cuando el humano acepta
    # arrancarlos, el aviso sobra: lo que se lee es la lista nueva.
    launched, payload, live_tabs = _maybe_bring_up_agents(
        candidates, skeleton_tabs, live_tabs, payload, own_tab_id, seen, say)
    path = directory / "interview.md"
    path.write_text(_interview_prompt(skeleton_tabs, payload, pending,
                                      own_tab_id),
                    encoding="utf-8")
    executable = "pi"
    try:
        executable = load_config_default_executable()
    except TorchaError:
        pass
    from shutil import which
    if which(executable) is None:
        note(f"'{executable}' is not on PATH: the interview cannot be opened.")
        return Interview(pending=tuple(pending))

    # Las tabs cambiaron de id con el arranque: el conjunto que protege la tab
    # del setup se lee otra vez, no se hereda del estado anterior.
    team_tab_ids = {tab.tab_id for tab in role_tabs(live_tabs) if tab.tab_id}
    _mark_setup_tab(own_tab, team_tab_ids, say)

    say(f"Opening the setup interview with {executable}…")
    code = _run_interview(path, executable)
    pending = unfilled_roles()
    if pending:
        note(f"The interview closed (code {code}) without filling in: "
             f"{', '.join(pending)}")
    return Interview(ran=True, pending=tuple(pending),
                     launched=tuple(launched.items()))


def load_config_default_executable() -> str:
    """The configured pi executable without requiring a full config."""
    try:
        return json.loads(project.CONFIG_FILE.read_text(encoding="utf-8")) \
            .get("pi", {}).get("executable", "pi")
    except (OSError, json.JSONDecodeError, AttributeError):
        return "pi"


def init(plain: bool = False, as_json: bool = False) -> int:
    # With `--json` stdout carries one object and nothing else, so this run's
    # narration goes to stderr through `say`.
    def say(message: str) -> None:
        (note if as_json else log)(message)

    say(f"Torcha v{VERSION}")
    say(f"Project: {project.PROJECT_NAME}")
    say(f"Directory: {project.PROJECT_DIR}")

    # Precondición más barata primero: sin repositorio no se escribe nada, no se
    # crea ningún space y no se arranca ningún agente.
    ensure_git_repo()
    # Before anything writes machine-local state — a failed run leaves a registry
    # and a `last-ls.json` behind — the directory says what of it is not committed.
    written_ignore = write_ignore_file()
    if written_ignore is not None:
        say(f"Machine-local state ignored: {written_ignore}")

    from shutil import which
    if which("herdr-app") is None:
        raise TorchaError("'herdr-app' is not on PATH.")
    candidates = scan(project.PROJECT_DIR, scope="project")
    # Un solo aviso por comando: la entrevista y el fallback comparten lo ya
    # dicho, así que la nota de las tabs sin agente se imprime una vez.
    seen: set[tuple[str, str | None]] = set()
    interviewed_sessions = proposed_sessions()
    interviewed = Interview()
    pending = unfilled_roles()
    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    # Se resuelven antes de entregar la terminal: una sesión de Pi sin proveedor
    # listo no puede responder, y abrirla dejaría las roles vacías sin decir
    # por qué. Resolver también decide si la oferta del puente tiene sentido.
    # `--plain` significa no interactuar: tampoco se resuelven credenciales ni se
    # ofrece instalar nada. Si se ofreciera, el flag dejaría de cumplir su nombre.
    credentials = preflight.resolve() if (interactive and not plain) else None
    wants_interview = ((not project.CONFIG_FILE.exists() or pending)
                       and not plain and interactive)
    if wants_interview and credentials is not None:
        if credentials.usable:
            interviewed = start_interview(candidates, seen, say=say)
            if interviewed.refused:
                error(interviewed.refused)
                return 1
            pending = list(interviewed.pending)
            # La entrevista acaba de escribir las propuestas: hay que releerlas.
            interviewed_sessions = proposed_sessions()
        else:
            note(preflight.no_interview_message(credentials))
    if credentials is not None:
        # Dos preguntas distintas: la memoria que los prompts necesitan y, si
        # falta el proveedor, el puente de Claude Code. La memoria se ofrece
        # siempre que Pi no declare Engram, porque un proveedor listo no le da
        # al agente ninguna herramienta.
        preflight.maybe_offer_memory(preflight.memory(), say=say)
        # Se pregunta cuando de verdad falta un proveedor y el proyecto parece
        # de Claude Code; el resto de las condiciones las decide `preflight`.
        preflight.maybe_offer_install(credentials, say=say)

    if not project.CONFIG_FILE.exists():
        tabs, origin = initial_tabs(candidates, seen)
        write_default_config(tabs)
        say(f"Configuration created from {origin}: {project.CONFIG_FILE}")
    elif pending:
        note(f"The interview left unfilled: {', '.join(pending)}. "
             "Nothing was applied; run 'torcha init' again.")
        return 1
    else:
        say(f"Configuration ready: {project.CONFIG_FILE}")
    config = load_config()
    tabs_config = config["tabs"]
    project.TORCHA_DIR.mkdir(parents=True, exist_ok=True)
    registry = registry_template(tabs_config)
    persisted = False
    created_session: dict[str, str] = dict(interviewed.launched)

    try:
        mode = config["pi"]["bootstrap"]
        if mode == "none":
            say("Bootstrap disabled (pi.bootstrap=none): Pi starts with no prompt.")
        else:
            write_bootstrap_files(tabs_config, mode)
            say(f"Startup prompts prepared in {project.BOOTSTRAP_DIR} (mode {mode})")
        # 1. Inspeccionar la ventana en ejecución y localizar el space por carpeta.
        say("Looking up existing spaces in Herdr...")
        ls_output = run_app(["ls"])
        try:
            ls_data = parse_json_output(ls_output, "herdr-app ls")
        except TorchaError:
            write_json_atomic(project.TORCHA_DIR / "last-ls.json",
                              {"stdout": ls_output, "saved_at": timestamp()})
            raise
        spaces = get_spaces(ls_data)
        matches = spaces_for_project(spaces, str(project.PROJECT_DIR),
                                     terminal_folders())

        if len(matches) > 1:
            ids = [space_id(s) for s in matches]
            raise TorchaError(
                f"There are several spaces associated with {project.PROJECT_DIR}: {ids}. "
                "None was modified; resolve the duplicate by hand."
            )

        start_pi = True
        if matches:
            space = matches[0]
            sid = space_id(space)
            if not sid:
                raise TorchaError("The project's space was found, but its ID could not be extracted.")
            say(f"Existing space recovered: {sid}")
            # Un espacio que ya existe puede tener tabs nombradas cuyo agente murió:
            # con la configuración ya escrita nadie las menciona, y son justo las
            # que el humano no ve. Se reutiliza el `ls` que este comando ya leyó,
            # así que avisar no cuesta ningún probe; `seen` evita que otra ruta lo
            # repita en la misma ejecución.
            live_tabs = inspect_space(space, candidates)
            report_tabs_without_agent(live_tabs, None, seen)
            # El nombre de la tab se pone aquí también, no solo cuando hay
            # entrevista: si el comando reconcilia sin preguntar nada, la tab
            # seguía llamándose como Herdr la nombró y no había forma de
            # identificarla. `_mark_setup_tab` no toca tabs de equipo y no
            # repite el renombrado.
            own = _own_tab()
            team_ids = {tab.tab_id for tab in role_tabs(live_tabs) if tab.tab_id}
            _mark_setup_tab(own, team_ids, say)
        else:
            # 2. Crear el space con la primera tab (Orquestador).
            start_pi = _start_pi_now([item["name"] for item in tabs_config],
                                     config, say, plain)
            say("No space is associated with this folder. Creating one...")
            space_args = [
                "do", "space.new", "--name", project.PROJECT_NAME,
                "--folder", str(project.PROJECT_DIR),
                "--tab", tabs_config[0]["name"],
                "--focus", "true",
            ]
            session_id = str(uuid.uuid4())
            argv = pi_argv(config, tabs_config[0], session_id) if start_pi else None
            if argv:
                created_session[tabs_config[0]["key"]] = session_id
                space_args += ["--argv", json.dumps(argv)]
            output = run_app(space_args)
            created = parse_json_output(output, "space.new")
            sid = first_string(created, "space", "space_id", "id")
            if not sid:
                raise TorchaError(f"space.new did not return a space ID: {output}")
            say(f"Space created: {sid}")

        registry["herdr"]["space_id"] = sid
        save_registry(registry)
        persisted = True

        # 3. Releer el estado antes de crear tabs para evitar duplicados.
        ls_data = parse_json_output(run_app(["ls"]), "herdr-app ls")
        current_spaces = get_spaces(ls_data)
        current = next((s for s in current_spaces if space_id(s) == sid), None)
        if current is None:
            raise TorchaError(f"Space {sid} does not appear in the second 'ls'.")
        current_tabs = tabs_of(current)
        claimed: set[str] = set()
        if matches:
            start_pi = _start_pi_now(
                [item["name"] for item in
                 _planned_tabs(tabs_config, current_tabs, True)], config, say, plain)

        # 4. Crear solo las tabs ausentes, arrancando Pi en cada una.
        created: list[str] = []
        for index, item in enumerate(tabs_config):
            key, name = item["key"], item["name"]
            found = match_tab_entry(name, current_tabs, claimed)
            if found is not None:
                claimed.add(tab_id(found) or "")
                say(f"Existing tab recovered: {name}")
                continue
            # La primera tab se crea junto con el space.new.
            if index == 0 and not matches:
                continue
            say(f"Creating tab: {name}")
            tab_args = [
                "do", "tab.new", "--name", name, "--space", sid,
                "--folder", str(project.PROJECT_DIR), "--focus", "false",
            ]
            session_id = str(uuid.uuid4())
            argv = pi_argv(config, item, session_id) if start_pi else None
            if argv:
                created_session[key] = session_id
                tab_args += ["--argv", json.dumps(argv)]
            parse_json_output(run_app(tab_args), f"tab.new ({name})")
            created.append(key)

        # 5. Obtener IDs definitivos (tab, terminal y pane) desde ls, esperando
        #    solo a las tabs en las que se acaba de arrancar Pi.
        created_tabs = list(created)
        if not matches:
            created_tabs.insert(0, tabs_config[0]["key"])
        started = list(created_tabs) if start_pi else []
        expected = [t["name"] for t in tabs_config if t["key"] in started]
        final_space, pending = wait_for_apps(sid, expected)
        final_tabs = tabs_of(final_space)
        if pending:
            say(f"No application detected yet in: {', '.join(pending)}")

        claimed = set()
        for item in tabs_config:
            name, key = item["name"], item["key"]
            tab = match_tab_entry(name, final_tabs, claimed)
            if tab is None:
                raise TorchaError(f"Tab '{name}' does not appear in Herdr's final state.")
            claimed.add(tab_id(tab) or "")
            tid = tab_id(tab)
            ids = extract_tab_ids(tab)
            if not tid:
                raise TorchaError(f"Could not recover tab_id for '{name}'.")
            app = tab_app(tab)
            # Only an agent has a pid worth recording: on a bare shell the
            # foreground pid is the shell itself and identifies no role.
            pid = terminal_pid(ids["terminal_id"]) if app and ids["terminal_id"] else None
            registry["herdr"]["tabs"][key].update({
                "tab_id": tid,
                "terminal_id": ids["terminal_id"],
                "pane_id": ids["pane_id"],
                "app": app,
                "pid": pid,
                "session_id": created_session.get(key) or interviewed_sessions.get(key),
            })
            save_registry(registry)
            say(f"{name}: tab={tid}, terminal={ids['terminal_id']}, "
                f"pane={ids['pane_id']}, app={app}, pid={pid}")

        # 6. Dejar el foco en la primera tab configurada (tabs[0]) y devolverla a
        #    la posición 1 si Herdr la hubiera recreado al final. Salvo que esta
        #    ejecución haya abierto la entrevista: esa tab es la que el humano
        #    está mirando, y al cerrar su Pi quiere seguir leyendo estos logs.
        orchestrator = tabs_config[0]
        orchestrator_tab = registry["herdr"]["tabs"][orchestrator["key"]]["tab_id"]
        ordered = [tab_id(t) for t in tabs_of(final_space)]
        if orchestrator_tab in ordered and ordered.index(orchestrator_tab) != 0:
            position = ordered.index(orchestrator_tab) + 1
            run_app(["do", "tab.move", "--id", orchestrator_tab, "--index", "1"])
            say(f"Orchestrator moved from position {position} to 1")
        if interviewed.ran:
            say(f"Orchestrator: {orchestrator['name']} ({orchestrator_tab}).")
            say("The logs of this run stay in this tab: the focus is not moved "
                "after the interview.")
        else:
            run_app(["do", "space.select", "--id", sid])
            run_app(["do", "tab.select", "--id", orchestrator_tab])
            say(f"Focus on {orchestrator['name']} ({orchestrator_tab})")

        registry["status"] = "ready"
        registry["error"] = None
        save_registry(registry)
        say("Initialisation and reconciliation complete.")
        say(f"Tabs verified: {len(tabs_config)}")
        say(f"Registry: {project.REGISTRY_FILE}")
        if config["pi"]["bootstrap"] == "none":
            say("Pi started with no startup prompt (pi.bootstrap=none).")
        elif started:
            say(f"Pi started in {len(started)} tab(s): {', '.join(started)}")
        elif created_tabs and not start_pi:
            say(f"Tabs created without Pi: {', '.join(created_tabs)}. "
                "Run 'torcha start' to open their sessions.")
        else:
            say("No new tab: no Pi session was started.")

        # 7. Nombrar las tabs que la configuración no declara, con el rol que se
        #    les daría. Es un informe y no una adopción: `agents.json` sólo cambia
        #    por mano del humano (L22).
        outside = outside_team(inspect_space(final_space, candidates), tabs_config,
                               claimed, _own_tab_id_from(final_tabs))
        if as_json:
            print(json.dumps({
                "space_id": sid,
                "outside_team": [{
                    "name": item["tab"].name,
                    "tab_id": item["tab"].tab_id,
                    "terminal_id": item["tab"].terminal_id,
                    "app": item["tab"].app,
                    "suggested_role": {"key": item["key"],
                                       "name": item["name"]},
                } for item in outside],
            }, indent=2, ensure_ascii=False))
        elif outside:
            say("Live tab(s) outside the team: " + "; ".join(
                f"{item['tab'].name} would add role '{item['key']}' "
                f"(name '{item['name']}')" for item in outside)
                + f". Nothing was written: edit {project.CONFIG_FILE} by hand "
                  "to add them.")
        return 0

    except Exception as exc:
        registry["status"] = "partial"
        registry["error"] = str(exc)
        # Only overwrite a previous registry once this run got far enough to have
        # something worth recording. A failure before that must not erase it.
        if persisted:
            save_registry(registry)
        error(str(exc))
        error(f"See the diagnosis and the registry in: {project.TORCHA_DIR}")
        return 1
