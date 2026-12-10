# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The handoff command: prepare a document, swap on it, catch a role up.

The group has one side per direction of the protocol: `prepare` asks a live agent
to write the state its successor will read and replaces nothing, `swap` asks for
that document and then replaces the session with it, `validate` checks a document
on disk, `catch-up` types one message into a live agent so it reads the newest
handoff, measures it against the repository and looks itself up in Engram, and
`request` asks a neutral tab to run the swap for a role without relieving it.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from shutil import which

from .. import project
from ..bootstrap import (BOOTSTRAP_DISABLED_REFUSAL, RECORDED_MODE_FIELD,
                         bootstrap_mode, pi_argv, write_bootstrap_files)
from ..config import load_config
from ..errors import TorchaError
from ..git import repo_head, repo_state
from ..handoff import (AUTHOR_ENV, GIT_AUTHOR_SOURCE, LOCAL_AUTHOR_SOURCE,
                       author_slug, handoff_documents, handoff_path,
                       handoff_recency, load_handoff, new_handoff, prune_consumed,
                       resolve_author, validate_handoff)
from ..herdr import (OpeningFailure, agent_state, create_tab, get_spaces,
                     open_role_tab, parse_json_output, run_app, send_text,
                     space_id, terminal_pid, wait_for_agent)
from ..live import LiveTab, inspect_space
from ..output import error, log, note
from ..registry import load_registry, save_registry
from ..team import (Foregrounds, QUEUED, runs_inside, send_to_role,
                    session_to_launch)
from .memory import MEMORY_ASK
# La edad de un handoff se dice igual aquí y en `status`: una sola redacción.
from .status import _age_seconds as handoff_age_seconds
from .status import _age_text as handoff_age_text


def _expected_project(path: Path) -> str | None:
    """The project a handoff must name, but only when it lives inside this one.

    Validating a file from somewhere else says nothing about which project it
    belongs to, and comparing against the current directory would invent an error.
    """
    try:
        path.resolve().relative_to(project.PROJECT_DIR)
    except ValueError:
        return None
    return project.PROJECT_NAME


def validate(path: str, as_json: bool = False, check_head: bool = False) -> int:
    target = Path(path)
    data = load_handoff(target)
    problems = validate_handoff(data, project_name=_expected_project(target))

    if check_head:
        head = repo_head()
        recorded = (data.get("git") or {}).get("head")
        if head is None:
            note("could not read the current commit: git.head was not checked")
        elif recorded and head != recorded:
            problems.append("the repository moved since the handoff: "
                            f"{recorded} → {head}")

    if as_json:
        print(json.dumps({"valid": not problems, "problems": problems,
                          "path": str(path)}, indent=2, ensure_ascii=False))
        return 1 if problems else 0

    if problems:
        for problem in problems:
            note(f"  {problem}")
        # The verdict is the reason the command failed, so it is the ERROR line
        # the contract promises; the problems above stay notes, as the evidence
        # that explains it.
        error(f"Invalid handoff: {len(problems)} problem(s) in {path}")
        return 1

    log(f"Valid handoff: {path}")
    return 0


# --- prepare and swap: the two intents of one protocol ---------------------

RELEVO = (
    "You are about to be relieved. Fill in the handoff at {path} with what you "
    "know and have measured. Respect the shape of every field:\n"
    "- `objective` and `current_state`: one sentence each.\n"
    "- `completed`, `in_progress`, `next_actions`, `decisions`, `blockers`: "
    "lists of strings.\n"
    "- If this session keeps a TODO list, `next_actions` is where it goes: "
    "every item still open, in the order you would do them, and "
    "`in_progress` holds the one you are on. A list that lives only in this "
    "session dies with it.\n"
    "- `files_touched`: list of OBJECTS, one per file: "
    '{{"path": "relative/path", "reason": "why you touched it"}}.\n'
    "- `engram_refs`: list of STRINGS, the Engram keys you cite.\n"
    "- `validation`: object with two lists of strings: `commands_run` and "
    "`results`.\n"
    "- `git` is measured by torcha and must not be edited.\n"
    "Do not invent state: if you have not measured it, say so. Do not change "
    "the keys or the sha."
)


NO_AUTHOR = (
    "A handoff must say who wrote it, and no author is set: use "
    f"{AUTHOR_ENV}, write \"author\" in {LOCAL_AUTHOR_SOURCE}, or set "
    f"{GIT_AUTHOR_SOURCE}. Nothing was written."
)


def _empty_author(author: str) -> str:
    """The refusal for an author that leaves no directory name once slugged."""
    return (f"The author {author!r} has no letter or digit in it, so it names no "
            f"directory: fix {AUTHOR_ENV}, \"author\" in {LOCAL_AUTHOR_SOURCE} "
            f"or {GIT_AUTHOR_SOURCE}. Nothing was written.")


def _head_problems(path: Path) -> list[str]:
    """El sha que el handoff declara tiene que ser el que el repositorio tiene ahora.

    Un `git.head` que ya no existe desarma la comprobación que hace la sesión que
    releva al arrancar: comparar el handoff con `git rev-parse HEAD`.
    """
    recorded = (load_handoff(path).get("git") or {}).get("head")
    head = repo_head()
    if head is None:
        note("could not read the current commit: git.head was not checked")
        return []
    if recorded and recorded != head:
        return [f"the handoff declares {recorded} and the repository is at {head}"]
    return []


def _wait_for_valid(path: Path, timeout: float, interval: float,
                    agent_id: str) -> tuple[bool, list[str]]:
    """Poll until the file validates, or the deadline passes.

    An agent writes the document as it goes, so a poll can meet half a file. A
    document that cannot be read *yet* is the same answer as one that does not
    validate yet: the wait retries it, and running out of time is the timeout
    sentence the rest of the run already uses. Letting the loader's refusal out
    of here ended a run whose agent was still answering.
    """
    deadline = time.monotonic() + timeout
    while True:
        document = _read_document(path)
        if document is not None:
            problems = validate_handoff(document, project_name=project.PROJECT_NAME,
                                        agent_id=agent_id)
            if not problems:
                return True, []
            last = problems
        else:
            last = [f"the agent did not write {path}"]
        if time.monotonic() >= deadline:
            return False, last
        time.sleep(interval)


def _read_document(path: Path) -> dict | None:
    """The document on disk, or None while it is absent or still being written."""
    try:
        return load_handoff(path)
    except TorchaError:
        return None


def _empty_skeleton(path: Path, skeleton: str) -> bool:
    """Whether the file still holds exactly what this run wrote to it.

    A document the agent touched is never one of these, even when it has not
    filled a field yet: the emptiness is `skeleton`'s, byte for byte, and only
    the file the run itself wrote can be decided about here.
    """
    try:
        return path.read_text(encoding="utf-8") == skeleton
    except (OSError, UnicodeDecodeError):
        # Unreadable is not the skeleton this run wrote: a file cut inside a
        # multi-byte character is somebody else's bytes, and the decision about
        # deletion is only ever about the run's own.
        return False


def _remember(key: str, entry: dict, config: dict) -> None:
    """Ask the session that is about to die for its memory, before the handoff.

    The failing answer is a note and never an abort: the session is dying
    anyway, the handoff is what this run is here for, and refusing to close a tab
    because a prompt did not land would leave a team with no way out. Nothing is
    waited for here — the ask takes its turn behind whatever the agent is doing,
    exactly as the handoff order after it does — so the run's one timeout still
    bounds the whole wait for the document.
    """
    delivery = send_to_role(key, entry, config,
                            MEMORY_ASK.format(project=project.PROJECT_NAME))
    if delivery.drift:
        note(f"{key}: {delivery.drift}")
    if delivery.queued:
        note(f"{key}: {QUEUED}")
    if not delivery.sent:
        note(f"{key}: memory was not asked — {delivery.problem}")
        return
    log(f"{key}: memory asked before the handoff")


def _prepare(key: str, entry: dict, config: dict, timeout: float,
             interval: float, author: str,
             memory: bool = False) -> tuple[Path | None, list[str]]:
    terminal = entry.get("terminal_id")
    if not terminal:
        return None, ["the registry has no terminal; run 'torcha init'"]
    executable = config["pi"]["executable"]
    # One read for the two questions this refusal asks of the same terminal: is
    # the agent there, and is that terminal the one running this command.
    foregrounds = Foregrounds(executable)
    if not foregrounds.runs_agent(terminal):
        return None, ["no agent is running in that terminal"]
    if runs_inside(foregrounds, terminal):
        return None, ["that terminal is the one running this command"]

    state = repo_state()
    if not state["head"]:
        return None, ["the project has no commits: no sha can be stated"]

    if not entry.get("session_id"):
        note(f"{key}: the registry has no session_id; the handoff will leave "
             "it as 'unknown' and it will not be possible to check that this "
             "session wrote it.")
    document = new_handoff(
        agent_id=key, role=entry.get("name") or key,
        source_pi_session_id=entry.get("session_id") or "unknown",
        objective="", current_state="",
        git_branch=state["branch"], git_head=state["head"],
        git_status_summary=state["status_summary"], author=author)
    path = handoff_path(key, document["handoff_id"], author)
    path.parent.mkdir(parents=True, exist_ok=True)
    skeleton = json.dumps(document, indent=2, ensure_ascii=False)
    path.write_text(skeleton, encoding="utf-8")
    # Retention: this pair keeps the newest `max_handoffs` consumed documents, and
    # every file that goes is named. The document just written is `prepared`, so
    # it never counts here and is never a candidate.
    removed = prune_consumed(key, author, config["max_handoffs"])
    if removed:
        names = ", ".join(item.name for item in removed)
        log(f"{key}: pruned {len(removed)} consumed "
            f"handoff{'s' if len(removed) != 1 else ''} beyond the "
            f"{config['max_handoffs']} newest for author {author}: {names}")

    state = agent_state(terminal)
    if state == "working":
        note(f"{key}: the agent is working; the notice queues behind its current "
             f"turn, so it may take longer than {timeout:g}s.")

    # La última oportunidad de la sesión que se va: primero la memoria, después
    # el relevo, y solo entonces la espera. No pueden ir en un mensaje, porque la
    # memoria prohíbe tocar ficheros y el relevo ordena rellenar uno. `prepare` no
    # la pide: nada se cierra, así que no hay última oportunidad de nada.
    if memory:
        _remember(key, entry, config)

    if not send_text(terminal, RELEVO.format(path=path)):
        return None, [f"herdr-core did not accept the send to terminal {terminal}"]

    ok, problems = _wait_for_valid(path, timeout, interval, key)
    if ok:
        return path, _head_problems(path)
    written = _read_document(path)
    if written is None or not written.get("objective"):
        timeout_problem = (f"the agent did not get to write it in {timeout:g}s"
                           + (" (it was working)" if state == "working" else ""))
        # The document this run wrote and the agent never touched is removed: a
        # `prepared` skeleton with nothing in it is not a handoff, and leaving it
        # on disk makes `status` report it as the role's newest one for ever. A
        # run that wrote nothing leaves nothing. The decision is made only about
        # the bytes this run wrote — a file the agent touched is never deleted,
        # and neither is one that cannot be read now.
        if written is not None and _empty_skeleton(path, skeleton):
            try:
                path.unlink()
            except OSError:
                pass
            else:
                timeout_problem += ", so the empty document was removed"
        return path, [timeout_problem]
    return path, problems


def _swap(key: str, entry: dict, config: dict, registry: dict, timeout: float,
          interval: float, path: Path | None, consume: bool = True) -> list[str]:
    terminal = entry.get("terminal_id")
    if not terminal:
        return ["the registry has no terminal"]
    # The pid is read here, before a swap that replaces the terminal: the guard
    # asks about the terminal being closed, never about the one it opens.
    foregrounds = Foregrounds(config["pi"]["executable"])
    if runs_inside(foregrounds, terminal):
        return ["that terminal is the one running this command"]
    previous_tab = entry.get("tab_id")
    if not previous_tab:
        return ["the registry has no tab"]
    space = (registry.get("herdr") or {}).get("space_id")
    if not space:
        return ["the registry has no space_id"]

    # Nunca cerrar a un agente a mitad de un turno: cerrar la tab interrumpiría
    # una herramienta en vuelo en vez de relevar la sesión.
    deadline = time.monotonic() + timeout
    while agent_state(terminal) == "working":
        if time.monotonic() >= deadline:
            return ["the agent is still working; it is not closed by force"]
        time.sleep(interval)

    item = next((tab for tab in config.get("tabs") or [] if tab.get("key") == key), None)
    if item is None:
        return [f"{key} is no longer in agents.json"]
    if bootstrap_mode(config) == "none":
        return [BOOTSTRAP_DISABLED_REFUSAL]
    # Un relevo arranca siempre en `recover`: el handoff recién validado es el
    # estado que la sesión nueva hereda, y con `greet` no llegaría a leerlo.
    #
    # El modo se escribe también en la entrada del registro, no solo en el
    # fichero, porque el fichero y `agents.json` discrepan a propósito y el
    # siguiente arranque no puede adivinar cuál de los dos manda para este rol
    # (`team._stale_bootstrap`). Va en la misma escritura que los ids: lo que el
    # relevo cambió, el relevo lo deja dicho. `init` lo borra al reconstruir el
    # registro, porque es el que vuelve a renderizar desde la configuración.
    write_bootstrap_files([item], "recover")
    entry[RECORDED_MODE_FIELD] = "recover"
    log(f"{key}: bootstrap rendered in 'recover' mode for the successor")
    # A swap exists to replace the conversation, so it asks the one session rule
    # for a new one instead of minting an id beside it: `fresh=True` is the rule's
    # own word for "start another", and a second way to make an id is how the
    # session policy drifts.
    session_id = session_to_launch(None, fresh=True).session_id
    # No hay `argv` nulo que tratar aquí: `pi_argv` devuelve None solo con el modo
    # `none`, y esa es la condición que acaba de devolver el rechazo.
    argv = pi_argv(config, item, session_id)

    # El relevo no teclea nada en un shell: cierra la tab y abre otra con
    # `--argv`. `hc send` envuelve el texto que escribe en `<hc from="…">…</hc>`,
    # que un bash recibe literal y muere con "syntax error near unexpected
    # token"; `--argv` es un array JSON y nunca pasa por bash.
    #
    # La composición (qué space, qué nombre, cerrar antes o no, crear el space si
    # falta, y los ids o el motivo del fallo) vive en `herdr.open_role_tab`, que
    # es el camino que `start`, `resume` y la oferta de `init` comparten. Aquí se
    # pide `strict`, que es lo que el relevo necesita y un arranque no: los ids
    # que `ls` enseña y nunca el eco de `tab.new`, y el motivo del fallo, porque
    # cada uno deja el registro de una forma distinta.
    name = entry.get("name") or key
    opened = open_role_tab(name, space, argv, previous_tab=previous_tab,
                           strict=True)
    if opened.failure == OpeningFailure.CLOSE:
        # La tab sigue ahí: no se toca nada, porque nada ha cambiado.
        return [f"could not close tab {previous_tab}: {opened.reason}"]
    if opened.failure == OpeningFailure.CREATE:
        entry.update({"tab_id": None, "terminal_id": None, "pane_id": None,
                      "pid": None, "session_id": None})
        return ["the tab was closed and the new one could not be created: "
                f"{opened.reason}"]
    if opened.failure == OpeningFailure.NOT_LISTED:
        entry.update({"tab_id": None, "terminal_id": None, "pane_id": None,
                      "pid": None, "session_id": None})
        return [f"tab '{name}' does not appear after the swap"
                + (f" (no application: {', '.join(opened.pending)})"
                   if opened.pending else "")]
    # Los ids son los que `ls` enseña: `tab.new` devuelve un id, pero es `ls` el
    # que dice qué terminal y qué pane lleva dentro.
    entry.update({"tab_id": opened.tab_id,
                  "terminal_id": opened.terminal_id,
                  "pane_id": opened.pane_id})
    new_terminal = opened.terminal_id
    if not new_terminal:
        return [f"tab '{name}' declares no terminal"]

    if not wait_for_agent(new_terminal, config["pi"]["executable"], timeout, interval):
        entry.update({"pid": None, "session_id": None})
        return [f"the agent did not appear in the new tab '{name}'"]

    entry.update({"pid": terminal_pid(new_terminal), "session_id": session_id})
    # Un documento reutilizado se deja tal cual: la sesión nueva lee el que se le
    # dio, y reescribirlo —aunque solo fuese el estado— es lo que `--use-existing`
    # existe para evitar.
    if path is not None and consume:
        try:
            document = load_handoff(path)
            document["status"] = "consumed"
            path.write_text(json.dumps(document, indent=2, ensure_ascii=False),
                            encoding="utf-8")
        except TorchaError:
            pass
    return []


def _prepared_documents(key: str) -> list[Path]:
    """The prepared handoffs for a role that validate, newest first.

    The role directory is searched at any depth: an author writes one level
    deeper, and the documents written before that sit flat in it.
    """
    newest_first = sorted(handoff_documents(key), key=handoff_recency,
                          reverse=True)
    eligible: list[Path] = []
    for path in newest_first:
        try:
            data = load_handoff(path)
        except TorchaError:
            continue
        if data.get("status") != "prepared":
            continue
        if not validate_handoff(data, project_name=project.PROJECT_NAME, agent_id=key):
            eligible.append(path)
    return eligible


def _usable_handoff(key: str) -> tuple[Path | None, list[tuple[Path, list[str]]]]:
    """The newest handoff of a role that is `prepared` and whose head still holds.

    One policy for both callers that read this directory. A document is usable
    when it is `prepared`, validates, and the commit it declares is still the
    repository's; the newest usable one wins, and a newer document is only passed
    over because of its head. Those come back with the sentence that refuses them,
    newest first, so a caller can name both what it passed over and what it used.
    """
    usable: Path | None = None
    passed_over: list[tuple[Path, list[str]]] = []
    for path in _prepared_documents(key):
        problems = _head_problems(path)
        if problems:
            passed_over.append((path, problems))
        else:
            usable = path
            break
    return usable, passed_over


def _passed_over(skipped: list[tuple[Path, list[str]]]) -> str:
    """The documents a lookup went past, each named with the one reason it did."""
    return "".join(f"; it passed over {path.name} — {'; '.join(problems)}"
                   for path, problems in skipped)


def _refusals(skipped: list[tuple[Path, list[str]]]) -> str:
    """One document, one verdict: its name and the sentence that refuses it."""
    return "; ".join(f"{path.name}: {'; '.join(problems)}"
                     for path, problems in skipped)


def _handoff_notice(handed_off: list[tuple[str, Path]], relieve: bool) -> str:
    """What the orchestrator is told: which role, which document, and what is true.

    A rule, not a report: the role, the document and what to do with it. Nothing
    the command has not measured goes in here — no sha, no counts, no paragraph.
    The premise changes with the intent: a `swap` really did replace the session,
    so "handed off" is true there; a `prepare` left that session alive in its tab,
    so telling the orchestrator to continue from the document would be false.
    """
    if not relieve:
        if len(handed_off) == 1:
            key, path = handed_off[0]
            return (f"{key} prepared a handoff: read {path} for its state — the "
                    "session still holds the role, and nothing was replaced.")
        documents = ", ".join(f"{key} ({path})" for key, path in handed_off)
        return (f"These roles prepared handoffs: {documents}. Read them for their "
                "state — every session still holds its role, and nothing was "
                "replaced.")
    if len(handed_off) == 1:
        key, path = handed_off[0]
        return f"{key} handed off: read {path} and continue from there."
    documents = ", ".join(f"{key} ({path})" for key, path in handed_off)
    return (f"These roles handed off: {documents}. Read their handoffs and "
            "continue from there.")


def _end_in_the_orchestrator(entries: dict, config: dict, registry: dict,
                             handed_off: list[tuple[str, Path]],
                             relieve: bool) -> None:
    """Tell the orchestrator a handoff happened and leave the focus in its tab.

    The notice is gated on a live Pi in that terminal and never goes to the
    terminal running this command, the two guards `_prepare` already uses: what
    must be true is that there is an agent there to read it. The focus is for the
    human, so it moves whatever the terminal holds. Neither one decides the exit
    code: a handoff that finished does not become a failed command because a
    message did not land, so a refusal is said on stderr and nothing else.
    """
    orchestrator = entries.get("orchestrator") or {}
    terminal = orchestrator.get("terminal_id")
    # `runs_agent` compares the program in the foreground with the configured
    # executable: if someone configures a shell as `pi.executable`, a bash would
    # pass for an agent and the notice would be typed inside it, which is exactly
    # what `hc send` does not forgive. `is_shell` is the second question, and the
    # three answers come out of one read of that one terminal.
    foregrounds = Foregrounds(config["pi"]["executable"])
    if terminal and foregrounds.runs_agent(terminal) \
            and not runs_inside(foregrounds, terminal) \
            and not foregrounds.is_shell(terminal):
        if not send_text(terminal, _handoff_notice(handed_off, relieve)):
            note("the orchestrator was not told: herdr-core did not accept the "
                 f"send to terminal {terminal}")

    space = (registry.get("herdr") or {}).get("space_id")
    tab = orchestrator.get("tab_id")
    if not space or not tab:
        note("the focus did not move to the orchestrator: the registry has no "
             "space_id or tab_id for its tab")
        return
    try:
        run_app(["do", "space.select", "--id", space])
        run_app(["do", "tab.select", "--id", tab])
    except TorchaError as exc:
        note(f"the focus did not move to the orchestrator: {exc}")


def prepare(role: str | None = None, all_roles: bool = False,
            timeout: float = 300.0, interval: float = 1.0,
            force: bool = False) -> int:
    """Ask the targeted agents for their handoffs and replace nothing.

    This is the writing half of the protocol on its own: the document is created,
    the agent is asked to fill it, the result is validated and the file is left
    `prepared` for whoever swaps later. No tab is closed or opened, no session id
    is minted and no memory is asked for — nothing is dying, so there is no last
    opportunity to write down anything. A role that already has a valid prepared
    handoff is skipped unless `force` asks for a fresh one.
    """
    return _handoff(role=role, all_roles=all_roles, timeout=timeout,
                    interval=interval, force=force, relieve=False)


def swap(role: str | None = None, all_roles: bool = False,
         timeout: float = 300.0, interval: float = 1.0,
         use_existing: bool = False) -> int:
    """Ask the targeted agents for a new handoff, then replace their sessions.

    The common case of the protocol: the memory is asked first, then the document,
    and a document that validates closes the tab, opens it again with a new session
    id and the `recover` bootstrap, and is marked `consumed`. `use_existing` swaps
    with the newest prepared handoff already on disk instead of asking for another
    one; nothing waits on that path, so the memory is not asked either — the tab
    closes in the same breath and the answer would die with it.
    """
    return _handoff(role=role, all_roles=all_roles, timeout=timeout,
                    interval=interval, use_existing=use_existing, relieve=True)


def _handoff(role: str | None, all_roles: bool, timeout: float, interval: float,
             relieve: bool, force: bool = False,
             use_existing: bool = False) -> int:
    """The one loop both intents run: one document per role, swapped or not."""
    registry = load_registry()
    config = load_config()
    entries = (registry.get("herdr") or {}).get("tabs") or {}

    if all_roles and role is not None:
        error("Use one role or --all, not both.")
        return 1
    if not all_roles and role is None:
        error(f"Tell me which role. Available: {', '.join(entries)}")
        return 1
    if role is not None and role not in entries:
        error(f"There is no role {role!r} in the registry.")
        return 1

    targets = list(entries.items()) if all_roles else [(role, entries[role])]
    # Resolved once, but only needed to write: reusing a document on disk is
    # reading, and reading never needs an author.
    author = resolve_author()
    stated = False
    failed = 0
    # Los roles que relevaron en esta ejecución y el documento de cada uno. El
    # aviso y el foco son uno por ejecución, no por rol, y se dan al final: con
    # --all el último rol taparía a los demás, y una ejecución que aún trabaja no
    # tiene por qué mover la vista del humano.
    handed_off: list[tuple[str, Path]] = []
    for key, entry in targets:
        path: Path | None = None
        if use_existing:
            # La pregunta del salto, preguntada aquí: qué documento sirve. La
            # respuesta es una sola (`_usable_handoff`) y lo que cambia es el
            # desenlace — aquí se reutiliza el documento, allí se salta el rol.
            candidate, skipped = _usable_handoff(key)
            if candidate is None and skipped:
                error(f"{key}: cannot reuse a handoff on disk — "
                      f"{_refusals(skipped)}. Ask for a new handoff: swap "
                      "without --use-existing.")
                failed += 1
                if all_roles:
                    note("Stopping here: the other roles were not touched.")
                    break
                continue
            if candidate is None:
                note(f"{key}: no valid prepared handoff on disk; falling back to "
                     "asking the agent")
            else:
                document = load_handoff(candidate)
                age = handoff_age_text(handoff_age_seconds(candidate, document))
                log(f"{key}: reusing the handoff written {age} "
                    f"({candidate.name}){_passed_over(skipped)}; the agent was "
                    "not asked for another one")
                path = candidate
        if path is None:
            # Un relevo siempre vuelve a pedir: se está a punto de perder la
            # sesión, así que el handoff tiene que ser de ahora, no de hace horas.
            # `prepare` sí salta un rol que ya tiene uno válido, porque nada se
            # pierde al saltarlo.
            if not force and not relieve:
                done, skipped = _usable_handoff(key)
                if done is not None:
                    log(f"{key}: it already had a valid handoff "
                        f"({done.name}){_passed_over(skipped)}; skipped")
                    continue
                if skipped:
                    # El mismo veredicto que `--use-existing` imprime para el
                    # mismo documento: lo que cambia es lo que se hace después.
                    note(f"{key}: no usable handoff on disk — "
                         f"{_refusals(skipped)}; asking the agent for a new one")
            refusal = None
            if author is None:
                refusal = NO_AUTHOR
            elif not author_slug(author[0]):
                refusal = _empty_author(author[0])
            if refusal is not None:
                error(refusal)
                failed += 1
                if all_roles:
                    note("Stopping here: the other roles were not touched.")
                    break
                continue
            # Which of the three sources answered is stated, not implied: a team
            # needs to know whether the name came from this run or from git.
            if not stated:
                log(f"author: {author[0]} (from {author[1]})")
                stated = True
            path, problems = _prepare(key, entry, config, timeout, interval,
                                      author[0], memory=relieve)
            if problems:
                error(f"{key}: invalid handoff — {'; '.join(problems)}")
                failed += 1
                if all_roles:
                    note("Stopping here: the other roles were not touched.")
                    break
                continue
            log(f"{key}: handoff written and validated ({path.name})")
        if path is not None:
            handed_off.append((key, path))
        if not relieve:
            continue
        errors = _swap(key, entry, config, registry, timeout, interval, path,
                       # Un documento reutilizado también queda gastado: si no,
                       # un segundo `--use-existing` relevaría otra vez con él.
                       consume=True)
        if errors:
            error(f"{key}: valid handoff, but the swap failed — {'; '.join(errors)}")
            failed += 1
            if all_roles:
                break
        else:
            save_registry(registry)
            log(f"{key}: session replaced, pid={entry['pid']}")

    if handed_off:
        _end_in_the_orchestrator(entries, config, registry, handed_off, relieve)

    if relieve or failed:
        save_registry(registry)
    return 1 if failed else 0


# --- catch-up: the read side of the protocol -------------------------------

# Escrito para una sesión que ya está en marcha y a mitad de una conversación:
# no reinicia, no relee el proyecto entero y no pide un handoff. El árbol de
# trabajo manda sobre el documento, y el handoff es lo primero que se relee.
# Cada fuente que puede faltar trae su propia salida: un handoff que no existe
# y un Engram vacío se declaran y se continúa, en vez de pedir una comparación
# que no se puede hacer.
CATCH_UP = (
    "Catch up with the project as it is now. You are {name} (`{key}`), a member "
    "of the torcha team for the project `{project}`. You are already running "
    "in this session: do not restart it, do not ask for instructions and do not "
    "re-read the whole project — check only what you need to trust the state "
    "below.\n"
    "- Read your newest handoff: the newest file anywhere under "
    "`.torcha/handoffs/{key}/`, at any depth (one directory per author), "
    "by modification time. That file is the state your previous session left. "
    "If there is none, say so and continue.\n"
    "- Compare its `git.head` with `git rev-parse HEAD`, and if HEAD moved, "
    "re-measure what the handoff claims and say what changed. Where the document "
    "and the repository disagree, the tree is the source of truth, never the "
    "document.\n"
    "- Look your role up in Engram: `mem_search` for the project and your role, "
    "then `mem_get_observation` on the best hit and read it in full; a snippet "
    "is not enough. If there is nothing, say so and continue.\n"
    "- Answer in your own tab with what is done, what is pending and anything "
    "the repository contradicts. Do not write a handoff and do not start work "
    "on your own."
)


def _label(role: str, entry: dict, config: dict) -> str:
    """The role's human name: agents.json first, the registry next, the key last."""
    item = next((tab for tab in config.get("tabs") or []
                 if isinstance(tab, dict) and tab.get("key") == role), None)
    for candidate in ((item or {}).get("name"), entry.get("name"), role):
        if isinstance(candidate, str) and candidate.strip():
            return candidate
    return role


def catch_up(role: str) -> int:
    """Send the catch-up message to a role's live agent and return.

    Nothing else is touched: the tab is not created, closed or focused, the
    session id stays the same, the registry is not written and no handoff is
    opened. Refusals send nothing, and so does a target whose terminal is no
    longer in that role's tab. The four guards in front of the send are
    `team.send_to_role`'s, so they are the same ones `torcha memory` applies and
    a refusal reads the same in both verbs.
    """
    registry = load_registry()
    config = load_config()
    entries = (registry.get("herdr") or {}).get("tabs") or {}

    if role not in entries:
        error(f"There is no role {role!r} in the registry. "
              f"Available: {', '.join(entries)}")
        return 1
    entry = entries[role]
    text = CATCH_UP.format(project=project.PROJECT_NAME, key=role,
                           name=_label(role, entry, config))
    delivery = send_to_role(role, entry, config, text)
    if delivery.drift:
        note(f"{role}: {delivery.drift}")
    # A mitad de turno el mensaje se queda en cola: decirlo así, y no como si el
    # agente ya hubiera contestado, es la misma advertencia que hace `run`.
    if delivery.queued:
        note(f"{role}: {QUEUED}")
    if not delivery.sent:
        error(f"{role}: {delivery.problem}")
        return 1

    where = ("queued behind its current turn" if delivery.queued
             else "sent to its running session")
    log(f"{role}: catch-up message {where} "
        f"(no tab, no session id and no handoff touched)")
    return 0


# --- request: ask a neutral tab to run the relief --------------------------

# Lo único que se teclea en una pestaña que ya existe; el rol es lo único que
# varía. La cadena es fija a propósito: la skill no compone comandos de `hc`
# (L2), así que no hay forma de que pida el relevo de otro rol ni invente una
# variante. En el camino por defecto no se teclea nada: la pestaña nueva corre
# el programa directamente (S2).
REQUEST_COMMAND = "torcha handoff swap {role}"


def _torcha_executable() -> list[str]:
    """El programa que corre el relevo: el del PATH, o este intérprete.

    `which` es la única fuente de verdad sobre dónde está `torcha`: una ruta
    deducida del paquete sería una segunda respuesta, y un `pipx` o un
    `uv tool` la dejarían mintiendo. El respaldo es este intérprete y el módulo,
    que es exactamente lo que corre cuando el script de consola no está en PATH.
    """
    found = which("torcha")
    return [found] if found else [sys.executable, "-m", "torcha"]


def _space_tabs(registry: dict) -> list[LiveTab]:
    """The tabs of the space the registry records, from one live read.

    The target is a tab of *this* project's space and nothing else: another
    space's shell is somebody else's work. A registry with no `space_id`, or a
    workspace that no longer lists that space, describes no tab at all — the
    empty answer the `--tab` refusal already has a sentence for.
    """
    recorded = (registry.get("herdr") or {}).get("space_id")
    if not recorded:
        return []
    data = parse_json_output(run_app(["ls"]), "herdr-app ls")
    space = next((candidate for candidate in get_spaces(data)
                  if space_id(candidate) == recorded), None)
    return inspect_space(space, []) if space is not None else []


def _named_tab(tabs: list[LiveTab], wanted: str) -> LiveTab | None:
    """The tab `--tab` names: a tab name, a tab id or one of its terminal ids.

    A name is compared casefolded because a human types what is on screen; the
    ids are compared exactly, because an id is an identity and not a label. The
    name of a space is never part of this comparison (L4): what a space points
    to and where its tabs run are different facts.
    """
    for tab in tabs:
        if tab.name.casefold() == wanted.casefold() or tab.tab_id == wanted:
            return tab
    return next((tab for tab in tabs if tab.terminal_id == wanted), None)


def _relief_tab(role: str, space: str | None, tabs: list[LiveTab]
                ) -> tuple[str, str | None, str | None]:
    """La pestaña nueva que corre el relevo: su nombre, su terminal y su fallo.

    Se crea con `create_tab`, que es la primitiva de todo arranque: pone el
    `--folder` del proyecto y `--focus false`, así que el relevo corre con el cwd
    correcto y sin robar el foco, y los ids que vuelven son los que `ls` enseña.
    `known_ids` son las pestañas que ya estaban ahí: sin ellas, una petición
    anterior con el mismo nombre se confundiría con la de ahora.

    No se espera a que ocurra nada: la pestaña corre `handoff swap` por su cuenta
    y este verbo ya ha hecho lo suyo diciendo en qué terminal lo ha pedido.
    """
    if not space:
        return "", None, ("The registry has no space_id, so there is no space to "
                          "open the relief tab in: run 'torcha init'.")
    name = f"relief {role}"
    argv = _torcha_executable() + ["handoff", "swap", role]
    created = create_tab(name, space, argv,
                         known_ids={tab.tab_id for tab in tabs if tab.tab_id},
                         label=f"handoff request {role}", strict=True,
                         await_app=False)
    if created["error"]:
        return name, None, (f"The relief tab {name!r} could not be opened: "
                            f"{created['error']}")
    if not created["listed"] or not created["terminal_id"]:
        return name, None, (f"The relief tab {name!r} does not appear after it "
                            f"was created.")
    return name, created["terminal_id"], None


def request(role: str, tab: str | None = None) -> int:
    """Ask a tab to run the swap for a role, and relieve nothing.

    It exists because a swap cannot be launched from the tab it is about to
    replace: a session asks *somewhere else* and returns, and the relief happens
    afterwards, in its own tab, with the memory ask and `RELEVO` it can answer.

    By default the place it asks is a new tab of this project's space whose argv
    is `torcha handoff swap <role>`: the program runs directly, nothing is typed
    into a shell, and no target is identified by a name somebody can rewrite or
    by a tab that happens to have a shell. `--tab` is the shortcut for reusing a
    tab that is already open, and only there is text typed — so only there must
    the foreground be an interactive shell, because `hc send` writes into
    whatever program is in front.

    Every guard is decided before anything is created or typed, and each one
    returns 1 with its own sentence. No tab is closed, opened or focused on the
    `--tab` path, and the registry is read and never written: this verb asks, it
    does not relieve.
    """
    registry = load_registry()
    config = load_config()
    entries = (registry.get("herdr") or {}).get("tabs") or {}

    if role not in entries:
        error(f"There is no role {role!r} in the registry. "
              f"Available: {', '.join(entries)}")
        return 1
    entry = entries[role]
    space = (registry.get("herdr") or {}).get("space_id")
    tabs = _space_tabs(registry)

    if tab is None:
        name, terminal, problem = _relief_tab(role, space, tabs)
        if problem is not None:
            error(problem)
            return 1
        log(f"{role}: relief requested in a new tab {name!r} (terminal "
            f"{terminal}); it runs 'torcha handoff swap {role}'")
        return 0

    target = _named_tab(tabs, tab)
    if target is None:
        error(f"There is no tab {tab!r} in this space"
              + (f" ({space})" if space else "")
              + ": --tab takes a tab name, a tab id or the id of the tab's "
                "terminal.")
        return 1

    name = target.name or target.tab_id or ""
    own = (entry.get("tab_id") and entry["tab_id"] == target.tab_id) \
        or (entry.get("terminal_id") and entry["terminal_id"] == target.terminal_id)
    if own:
        error(f"The tab {name!r} is the one the role {role!r} runs in: a tab "
              f"cannot ask for its own relief. Run 'torcha handoff swap {role}' "
              f"from another tab.")
        return 1
    terminal = target.terminal_id
    if not terminal:
        error(f"The tab {name!r} declares no terminal, so there is nothing to "
              f"type into. Run 'torcha handoff swap {role}' from another "
              f"terminal.")
        return 1

    foregrounds = Foregrounds(config["pi"]["executable"])
    if runs_inside(foregrounds, terminal):
        error(f"The tab {name!r} is the terminal running this command: the "
              f"command would be typed into the shell that is waiting for it. "
              f"Run 'torcha handoff swap {role}' from another terminal.")
        return 1
    argv = foregrounds.argv(terminal)
    if not foregrounds.is_shell(terminal):
        runs = (f"its foreground runs {os.path.basename(argv[0])!r}" if argv
                else "its foreground could not be read")
        error(f"The tab {name!r} is not a shell: {runs}. 'hc send' would paste "
              f"the command as a prompt to that agent instead of running it. "
              f"Name an idle shell with '--tab', or drop the flag to have torcha "
              f"open a tab of its own.")
        return 1

    if not send_text(terminal, REQUEST_COMMAND.format(role=role)):
        error(f"herdr-core did not accept the send to terminal {terminal}")
        return 1
    log(f"{role}: relief requested in tab {name!r} (terminal {terminal}); it "
        f"runs 'torcha handoff swap {role}'")
    return 0
