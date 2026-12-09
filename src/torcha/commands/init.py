# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The init command: prepare the workspace and start the Pi sessions.

Five jobs used to live in this file. Three of them now live beside it:
`init_team` decides who is in the team, what the data directory holds and which
skeleton a configuration yields; `init_adoption` adopts the Pi session that is
already open; `init_launch` owns the offers and the launches. What stays here is
the sequence that composes them, the setup interview, and the names the suite
patches on this module. Those names are the reason the file is not shorter: a
`monkeypatch.setattr(init_module, …)` aimed at a name that moved would write to
something nothing calls, and every test touching it would pass while asserting
nothing.

The `--migrate` run lives here too, because `init` is now the only command that
may run on a project whose data still lives in `.agentorch/` and the sentence
that refuses that layout has to name something that exists. It is the one run in
this file that never touches git, `herdr-app` or the interview: it copies,
verifies the copy and raises the schema, and nothing else may stop it.

The two read-only runs the command absorbed live here as well: `--discover` is
what `torcha discover` reported — the evidence, and a proposed `agents.json` —
and `--list-templates` is what `torcha templates` printed. Both return before
the first thing this file mutates, which is the whole point of a mode a human
runs to decide what to do next.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys

from .. import __version__ as VERSION
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .. import handoff, preflight
from .. import project
from .. import templates
from ..bootstrap import bootstrap_mode, pi_argv, write_bootstrap_files
from ..config import (SCHEMA_VERSION, SINGLE_ROLE_TABS, configured_max_tabs,
                      default_config, load_config, write_default_config)
from ..discovery import choose, scan
from ..errors import TorchaError
from ..git import ensure_git_repo
from ..handoff import load_handoff
from ..herdr import (extract_tab_ids, first_string, get_spaces,
                     parse_json_output, run_app, space_id, spaces_for_project,
                     tab_app, tab_id, tab_name, tabs_of, terminal_folders,
                     wait_for_apps)
# La tab que ejecuta el comando. `init --discover` necesita la misma búsqueda,
# así que vive en `live`; el nombre se queda local porque es el que la suite
# intercepta.
from ..live import (inspect_space, live_payload, match_tab_entry,
                    outside_team,
                    own_tab as _own_tab, proposal_from_live,
                    report_tabs_without_agent, role_tabs, skeleton_from_live)
from ..output import error, log, note
from ..registry import (load_registry, registry_template, save_registry,
                        timestamp, write_json_atomic)
from ..team import Foregrounds, session_to_launch
# Las ofertas de lanzamiento viven en su propio módulo: este comando las pide
# por el mismo nombre y en el mismo punto que cuando vivían aquí.
from .init_launch import (_count_word, _maybe_bring_up_agents, _planned_tabs,
                          _start_pi_now)
# La adopción de la sesión ya abierta vive en el suyo: este comando la pide por
# el mismo nombre y en el mismo punto que cuando vivía aquí.
from .init_adoption import (_adopt_open_session, _own_tab_id_from,
                            _tab_role_cell)
# Los ayudantes del equipo viven en el suyo: este comando los pide por el mismo
# nombre y en el mismo punto que cuando vivían aquí.
from .init_team import (IGNORED_ENTRIES, _missing_fields,
                        _orchestrator_refusal, _pending_keys,
                        load_config_default_executable,
                        proposed_sessions, recorded_sessions, write_ignore_file)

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


SETUP_SKILL = Path(__file__).resolve().parent.parent / "skills" / "setup" / "SKILL.md"

def ignore_file_content() -> str:
    """The exact body of `.torcha/.gitignore`: one machine-local entry per line."""
    return "".join(f"{entry}\n" for entry in IGNORED_ENTRIES)


# The fields a role carries prose in: either one being empty leaves it pending.
ROLE_FIELDS = ("role", "instructions")


def recorded_tab_ids() -> dict[str, str]:
    """The tab id the registry on disk records for each role, when it records one.

    This is the identity a tab is matched by before its name: nothing torcha
    runs renames a tab in Herdr, so a name changed by hand or in `agents.json`
    leaves the two disagreeing, and only this record still says which tab that
    role lives in.

    It is read before this run writes its own registry template, for the same
    reason `recorded_sessions` is. A registry that cannot be read is not a
    refusal: reconciling a workspace in that state is what `init` is for, and the
    answer is "nothing was recorded", so the name rules decide as they always did.
    """
    try:
        registry = load_registry()
    except TorchaError:
        return {}
    entries = ((registry.get("herdr") or {}).get("tabs")
               if isinstance(registry, dict) else None)
    if not isinstance(entries, dict):
        return {}
    recorded = {}
    for key, entry in entries.items():
        value = entry.get("tab_id") if isinstance(entry, dict) else None
        if isinstance(value, str) and value:
            recorded[str(key)] = value
    return recorded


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
                    say=log, fresh: bool = False) -> Interview:
    """Hand the setup to a Pi session. The report says whether it took this pane.

    `say` is the voice of the run that asked for the interview: with `--json` it
    is stderr, so stdout carries the machine-readable object and nothing else.
    `fresh` reaches the tabs the run offers to reopen, so `--fresh` means one
    thing for every launch of the command.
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
        candidates, skeleton_tabs, live_tabs, payload, own_tab_id, seen, say,
        fresh)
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


LIVE_ONLY_WITH_DISCOVER = (
    "'--live' is only read with '--discover', where it adds the tabs open in "
    "Herdr to the report."
)


def init(plain: bool = False, as_json: bool = False,
         fresh: bool = False, migrate: bool = False,
         discover: bool = False, live: bool = False,
         template: str | None = None, list_templates: bool = False) -> int:
    # The conflict check comes before the read-only runs, and not one line after:
    # a pair this run cannot honour is refused by name whatever else was asked
    # for. Asked after them, the two entries were unreachable code and
    # `init --migrate --discover` printed a proposal, migrated nothing and said
    # nothing.
    #
    # `--migrate` is the one run allowed on a project whose data still lives in
    # `.agentorch/`, and it only copies, verifies and raises the schema. Nothing
    # below this point — git, `herdr-app`, the interview — may stop it: it is the
    # only way out of that layout.
    if migrate:
        # The same rule `--live` follows: a flag this run cannot honour is
        # refused by name, never ignored. `--migrate` copies and verifies and
        # nothing else, so a request to interview, adopt, template, list or
        # discover in the same run has no meaning and silently dropping it would
        # leave the human believing it happened.
        ignored = [name for name, given in (
            ("--plain", plain), ("--fresh", fresh), ("--discover", discover),
            ("--live", live), ("--list-templates", list_templates),
            ("--template", template is not None)) if given]
        if ignored:
            raise TorchaError(
                f"'--migrate' copies and verifies the old layout and does nothing "
                f"else, so {', '.join(ignored)} cannot be honoured in the same "
                f"run. Nothing was changed.")
        return migrate_layout(as_json=as_json)
    # The read-only runs come before anything that writes, and that ordering is
    # the feature: a report that created a repository, a `.gitignore`, a space or
    # a tab would not be a report, and these are the modes a human runs to decide
    # what to do next.
    if discover:
        return discover_run(live=live, as_json=as_json)
    if list_templates:
        # `--live` modifies the report and nothing else, and the catalogue is not
        # that report: accepted in silence here it would be a flag that changes
        # nothing and says nothing.
        if live:
            raise TorchaError(f"{LIVE_ONLY_WITH_DISCOVER} '--list-templates' "
                              f"lists the templates this torcha ships and reads "
                              f"nothing else. Nothing was changed.")
        return templates_listing(as_json=as_json)
    if live:
        raise TorchaError(f"{LIVE_ONLY_WITH_DISCOVER} Nothing was changed.")
    # With `--json` stdout carries one object and nothing else, so this run's
    # narration goes to stderr through `say`.
    def say(message: str) -> None:
        (note if as_json else log)(message)

    # `--template` is the answer the interview would have asked for, so its name
    # is resolved before the first line of narration, before git and before any
    # file: an unknown one is refused there, naming the templates this torcha
    # ships, and the run leaves nothing behind. Neither flag overwrites a team
    # that already exists: `agents.json` is the human's file, and a run that
    # replaced it would destroy the roles somebody wrote.
    template_tabs: list[dict[str, str]] | None = None
    if template is not None:
        if project.CONFIG_FILE.exists():
            raise TorchaError(
                f"{project.CONFIG_FILE} already exists: '--template {template}' "
                f"does not overwrite a team. Edit the file by hand, or remove "
                f"it and run the same command again.")
        template_tabs = [dict(tab) for tab in templates.load(template)["tabs"]]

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
    # Lo que decide si se puede preguntar es la entrada: la respuesta se lee de
    # stdin. Mirar también stdout convertía `torcha init | tee setup.log` en un
    # run que no pregunta nada y escribe un `orchestrator` vacío sin decirlo.
    interactive = sys.stdin.isatty()
    # Se resuelven antes de entregar la terminal: una sesión de Pi sin proveedor
    # listo no puede responder, y abrirla dejaría las roles vacías sin decir
    # por qué. Resolver también decide si la oferta del puente tiene sentido.
    # `--plain` significa no interactuar: tampoco se resuelven credenciales ni se
    # ofrece instalar nada. Si se ofreciera, el flag dejaría de cumplir su nombre.
    credentials = preflight.resolve() if (interactive and not plain) else None
    wants_interview = ((not project.CONFIG_FILE.exists() or pending)
                       and not plain and interactive
                       and template_tabs is None)
    if wants_interview and credentials is not None:
        if credentials.usable:
            interviewed = start_interview(candidates, seen, say=say, fresh=fresh)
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
        if template_tabs is not None:
            # A template is data, and its `tabs` are what `agents.json` carries,
            # verbatim: the same rule the setup skill gave the interview, said
            # once, here, for the flag that names the template.
            write_default_config(template_tabs)
            say(f"Configuration created from the template {template!r}: "
                f"{project.CONFIG_FILE}")
        else:
            tabs, origin = initial_tabs(candidates, seen)
            write_default_config(tabs)
            say(f"Configuration created from {origin}: {project.CONFIG_FILE}")
    elif pending:
        error(f"The interview left unfilled: {', '.join(pending)}. "
              "Nothing was applied; run 'torcha init' again.")
        return 1
    else:
        say(f"Configuration ready: {project.CONFIG_FILE}")
    config = load_config()
    tabs_config = config["tabs"]
    project.TORCHA_DIR.mkdir(parents=True, exist_ok=True)
    # Las sesiones que el registro ya tenía se leen antes de que este run escriba
    # su plantilla encima: son lo único que puede reanudar, y el registro que
    # viene se construye desde cero.
    recorded = recorded_sessions()
    # La identidad de cada tab, por la misma razón y en el mismo punto: la
    # plantilla de este run sustituye el fichero, y lo que el registro anterior
    # decía de cada rol es lo único que puede reconocer una tab renombrada.
    recorded_ids = recorded_tab_ids()
    # La plantilla no lleva `bootstrap_mode`: este run acaba de renderizar cada
    # fichero con el modo configurado, así que la configuración vuelve a ser la
    # verdad para todos los roles y el registro que dejó un relevo ya no manda
    # (`team._stale_bootstrap`). Es la forma de borrar la marca, y por eso no hay
    # un segundo paso que se pueda olvidar.
    registry = registry_template(tabs_config)
    persisted = False
    created_session: dict[str, str] = dict(interviewed.launched)

    try:
        mode = bootstrap_mode(config)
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
            # The tab running this command is not a role: passing the id here
            # keeps the report from naming the pane the human is typing in, which
            # is what every other caller of this function does.
            own = _own_tab()
            report_tabs_without_agent(live_tabs, tab_id(own or {}), seen)
            # El nombre de la tab se pone aquí también, no solo cuando hay
            # entrevista: si el comando reconcilia sin preguntar nada, la tab
            # seguía llamándose como Herdr la nombró y no había forma de
            # identificarla. `_mark_setup_tab` no toca tabs de equipo y no
            # repite el renombrado.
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
            # La sesión de la primera tab sale de la misma regla que todas: si
            # el registro la tenía, se reanuda.
            session_id = session_to_launch(recorded.get(tabs_config[0]["key"]),
                                           fresh=fresh).session_id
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
                 _planned_tabs(tabs_config, current_tabs, True, recorded_ids)],
                config, say, plain)

        # 4. Crear solo las tabs ausentes, arrancando Pi en cada una.
        #
        # Esta secuencia no pasa por `herdr.open_role_tab`, el camino que `start`,
        # `resume`, `handoff --swap` y la oferta de este comando comparten, y la
        # diferencia es real, no un descuido: aquí el space y su primera tab
        # nacen en un solo `space.new` con `--focus true` (paso 2), ninguna tab se
        # cierra -- un rol cuya tab ya existe se empareja y se salta --, y el
        # mundo se lee una vez al final para todo el equipo en vez de una vez por
        # tab. Un camino común tendría que releer `ls` por tab para devolver los
        # ids que este bucle no usa, y ese peaje es justo lo que fijan
        # `tests/test_invocations.py`: la deriva de no medirlo es cómo `init`
        # llegó a cerrar tabs que `start` se niega a tocar.
        created: list[str] = []
        for index, item in enumerate(tabs_config):
            key, name = item["key"], item["name"]
            found = match_tab_entry(name, current_tabs, claimed,
                                    recorded_ids.get(key))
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
            session_id = session_to_launch(recorded.get(key),
                                           fresh=fresh).session_id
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
        # La regla del veredicto (T2), aplicada al pid que este run escribe: un
        # pid se registra cuando el primer plano del terminal ejecuta el binario
        # configurado, no cuando `ls` afirma que hay una aplicación. En un shell
        # desnudo el pid del primer plano es el del propio shell y no identifica
        # ningún rol.
        foregrounds = Foregrounds(config["pi"]["executable"])
        for item in tabs_config:
            name, key = item["name"], item["key"]
            tab = match_tab_entry(name, final_tabs, claimed,
                                  recorded_ids.get(key))
            if tab is None:
                raise TorchaError(f"Tab '{name}' does not appear in Herdr's final state.")
            claimed.add(tab_id(tab) or "")
            tid = tab_id(tab)
            ids = extract_tab_ids(tab)
            if not tid:
                raise TorchaError(f"Could not recover tab_id for '{name}'.")
            app = tab_app(tab)
            terminal = ids["terminal_id"]
            pid = foregrounds.pid(terminal) if foregrounds.runs_agent(terminal) else None
            registry["herdr"]["tabs"][key].update({
                "tab_id": tid,
                "terminal_id": ids["terminal_id"],
                "pane_id": ids["pane_id"],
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
        if bootstrap_mode(config) == "none":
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


# --- `init --discover` and `init --list-templates`: the read-only runs ------
#
# Both are what a command used to be: `torcha discover` and `torcha templates`.
# They live here because they are what `init` reports, and because they run
# before `init` touches anything: the evidence and the proposal come first, and
# the run that writes is a different run.


def _report_live(payload: dict) -> None:
    """The live half of the report: the space, its tabs and the main session."""
    if payload["space"] is None:
        note("There is no Herdr space for this project"
             + (f"; {payload['hint']}." if payload.get("hint") else "."))
        return
    note(f"Space {payload['space_id']} · {len(payload['tabs'])} tab(s)")
    for tab in payload["tabs"]:
        marks = []
        if tab["is_main"]:
            marks.append("main")
        if tab["active"]:
            marks.append("active")
        if tab["renamed"]:
            marks.append("renamed")
        if tab["app"]:
            marks.append(f"agent={tab['app']}")
        if tab["status"]:
            marks.append(tab["status"])
        note(f"  {tab['name']:<26} {', '.join(marks) or '—':<40} "
             f"→ {tab['role'] or 'no role detected'}")
    note(f"Main session: {payload['main_session'] or 'not identified'}")


def discover_run(live: bool = False, as_json: bool = False) -> int:
    """What the project declares and, with `live`, what the workspace runs.

    This is the only surface an agent should read: it wraps `herdr-app` and `hc`
    and scopes everything to the project, so nothing from another workspace can
    leak into an answer -- the raw listings span every space on the machine, and
    mixing them is how a role from one project ends up attributed to another.

    It reads files, and with `live` it reads the workspace once. It writes
    nothing: no `last-ls.json`, no `.torcha/`, no space, no tab, no interview.
    """
    candidates = scan(project.PROJECT_DIR)
    payload: dict = {"project": {"name": project.PROJECT_NAME,
                                 "path": str(project.PROJECT_DIR)},
                     "live": None, "candidates": [], "proposed": None}

    live_tabs: list = []
    own_tab_id: str | None = None
    if live:
        payload["live"], live_tabs = live_payload(candidates)
        # La tab desde la que se ejecuta el comando es el terminal del humano, no
        # un rol: ni se avisa de ella ni se propone como rol.
        own_tab_id = tab_id(_own_tab() or {})
        if not as_json:
            _report_live(payload["live"])

    if candidates:
        payload["candidates"] = [{
            "key": candidate.key, "name": candidate.name,
            "role": candidate.role, "source": candidate.source,
            "scope": candidate.scope, "path": candidate.path,
        } for candidate in candidates]

    if live_tabs:
        # The proposal is built for the human here: say which named tabs have no
        # agent, instead of letting them pass unnoticed.
        report_tabs_without_agent(live_tabs, own_tab_id)
    proposal = proposal_from_live(live_tabs, max_tabs=configured_max_tabs(),
                                  own_tab_id=own_tab_id) \
        if live_tabs else []
    if proposal:
        if not as_json:
            note(f"Proposal from the {len(proposal)} tabs open in Herdr.")
    elif candidates:
        declared = [c for c in candidates if c.scope == "project"]
        if not as_json:
            note(f"Candidates found: {len(candidates)}")
            if declared:
                note(f"Proposal from the {len(declared)} agents "
                     f"declared in the project.")
            else:
                note("The project declares no agents: the proposal uses your "
                     "user configuration.")
        proposal = choose(declared or candidates, max_tabs=configured_max_tabs())

    if proposal:
        payload["proposed"] = {"pi": {"executable": "pi", "bootstrap": "greet"},
                               "tabs": proposal}

    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    if payload["proposed"]:
        print(json.dumps(payload["proposed"], indent=2, ensure_ascii=False))
        return 0

    note("There is nothing to propose a team from yet.")
    return 0


def templates_listing(as_json: bool = False) -> int:
    """The team shapes torcha ships with, as the catalogue lists them.

    It reads the packaged files and nothing else: not the project, not Herdr. A
    package with no usable template is a failure, because an empty catalogue and
    a broken one are different facts.
    """
    found = templates.available()
    if not found:
        error("No templates are available.")
        return 1

    if as_json:
        print(json.dumps({"templates": found}, indent=2, ensure_ascii=False))
        return 0

    width = max(len(item["name"]) for item in found)
    for item in found:
        log(f"  {item['name']:<{width}}  {item['tabs']} role(s)  "
            f"{item['description']}")
    return 0


# --- `init --migrate`: the way out of the old layout ------------------------

CONFIG_NAME = "agents.json"
REGISTRY_NAME = "registry.json"
HANDOFFS_DIR = "handoffs"


def _migrate_1_to_1() -> None:
    """Version 1 is the shape this tool writes: read it again, rewrite nothing.

    A migration may rewrite the schema fields and nothing else (L6), and there is
    nothing to rewrite here. The step exists so the next change to the format has
    a version to arrive from, a place to land and a test that runs it (L4).
    """


MIGRATIONS: dict[int, tuple[int, Callable[[], None]]] = {
    SCHEMA_VERSION: (SCHEMA_VERSION, _migrate_1_to_1),
}
"""Schema version -> the version it upgrades to, and the step that does it."""


def _files(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*") if path.is_file())


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _verify(source: Path, copy: Path) -> list[str]:
    """Check the copy against its source and return the copied relative names."""
    original = _files(source)
    copied = _files(copy)
    if len(original) != len(copied):
        raise TorchaError(
            f"The copy is incomplete: {source} has {len(original)} file(s) and "
            f"{copy} has {len(copied)}.")
    for path in original:
        relative = _relative(source, path)
        target = copy / relative
        if not target.is_file() or target.read_bytes() != path.read_bytes():
            raise TorchaError(
                f"The copy is wrong: {target} does not match {path}.")
    return [_relative(source, path) for path in original]


def _read_back(copy: Path) -> list[str]:
    """Read through the loaders the tool depends on, when the copy carries them."""
    checked = []
    if (copy / CONFIG_NAME).exists():
        load_config()
        checked.append(CONFIG_NAME)
    if (copy / REGISTRY_NAME).exists():
        load_registry()
        checked.append(REGISTRY_NAME)
    return checked


def _handoff_documents() -> list[Path]:
    """Every handoff document of the project, at any depth under its directory.

    Only `*.json`: the role directory holds the documents this tool writes, and a
    migration must never decide that something else there is one of them.
    """
    root = project.TORCHA_DIR / HANDOFFS_DIR
    if not root.is_dir():
        return []
    return sorted(path for path in root.rglob("*.json") if path.is_file())


def upgrade_schema(say: Callable[[str], None]) -> None:
    """Raise the project's schema one version at a time, and verify the result.

    The version comes from the loader, so one this torcha does not know is
    refused by name before anything is written. The result is then read back the
    same way: "migrated" is what the loaders say, not what a step claims.
    """
    if not project.CONFIG_FILE.exists():
        say(f"No {CONFIG_NAME} in {project.TORCHA_DIR}: no schema to upgrade.")
        return
    start = load_config()["schema"]
    version, target = start, start
    applied: list[tuple[int, int]] = []
    while version in MIGRATIONS:
        target, step = MIGRATIONS[version]
        step()
        applied.append((version, target))
        if target == version:
            break
        if len(applied) > len(MIGRATIONS):
            raise TorchaError(
                f"The migration from schema {start} does not end: "
                f"{' -> '.join(str(source) for source, _next in applied)}.")
        version = target
    if not applied:
        raise TorchaError(
            f"agents.json is at schema {start}, and there is no migration from "
            f"it: this torcha knows {sorted(MIGRATIONS)}.")

    documents = _handoff_documents()
    version_now = load_config()["schema"]
    if version_now != target:
        raise TorchaError(
            f"The migration from schema {start} was expected to leave "
            f"{CONFIG_NAME} at schema {target}, and it reads {version_now}.")
    # Un fichero sin versión no es un handoff: el formato empieza por ese campo, y
    # una migración no puede decidir que algo ajeno bajo `handoffs/` es un
    # documento suyo. Se deja intacto, se dice y se sigue: `init --migrate` es la
    # única salida de un proyecto en el layout viejo, así que no puede quedarse
    # cerrada por basura que no escribió.
    not_handoffs: list[str] = []
    readable = 0
    for path in documents:
        try:
            data = load_handoff(path)
        except TorchaError:
            not_handoffs.append(f"{path}: not readable as a handoff document")
            continue
        if not isinstance(data, dict) or "schema_version" not in data:
            not_handoffs.append(f"{path}: no schema_version, so not a handoff")
            continue
        # Un documento con versión sí es un handoff: si declara una que este
        # torcha no lee, se nombra y no se sigue.
        handoff.schema_version_of(data)
        readable += 1

    steps = " -> ".join(str(source) for source, _next in applied) + f" -> {target}"
    if all(source == next_version for source, next_version in applied):
        say(f"Schema {steps}: the shape this torcha writes, nothing to rewrite.")
    else:
        say(f"Schema {steps}: upgraded.")
    verified = f"{CONFIG_NAME} read back at schema {version_now}"
    if documents:
        verified += f", {readable} handoff document(s) read back"
    say(f"Verified the schema: {verified}.")
    for line in not_handoffs:
        say(f"Left alone, not a handoff document: {line}")


def migrate_layout(as_json: bool = False) -> int:
    """Copy the old data directory, verify the copy and raise the schema.

    The rename moved the data directory from `.agentorch/` to `.torcha/`. An
    adopted project still holds the old one, so this run copies it, verifies the
    copy and leaves the original in place: nothing is moved, nothing is deleted,
    and nothing migrates on its own. The copy is only trusted after the file
    count matches, every copied file is byte-identical and the agents
    configuration and the registry read back through the loaders the rest of the
    tool uses.

    It runs before anything else `init` does, and it is the only run the layout
    gate lets through (see `project.require_current_layout`): a project in the
    old layout has no other way out, so no interviewer, no `herdr-app` and no git
    check may stand in front of it.
    """
    # With `--json` stdout carries one object and nothing else. This run prints
    # no payload at all, so every line it narrates goes to stderr instead.
    def say(message: str) -> None:
        (note if as_json else log)(message)

    legacy, current = project.legacy_dir(), project.TORCHA_DIR
    if legacy.exists() and current.exists():
        raise TorchaError(
            f"Both {legacy} and {current} exist: refusing to guess which one is "
            f"current. Remove one of them by hand and run 'torcha init "
            f"--migrate' again.")
    if not legacy.exists():
        say(f"Nothing to migrate: {legacy} does not exist and {current} is "
            f"already the project's data directory.")
    else:
        if not legacy.is_dir():
            raise TorchaError(f"The old data path is not a directory: {legacy}")
        shutil.copytree(legacy, current)
        names = _verify(legacy, current)
        checked = _read_back(current)

        say(f"Copied {len(names)} file(s) from {legacy} to {current}:")
        for name in names:
            say(f"  {name}")
        verified = f"{len(names)} file(s)"
        if checked:
            verified += f", with {', '.join(checked)} read back"
        say(f"Verified the copy: {verified}.")
        say(f"The original is still in place, unchanged: {legacy}.")

    upgrade_schema(say)
    return 0
