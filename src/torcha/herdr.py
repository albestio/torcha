# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""Adapter for the herdr-app CLI and parser for its output."""

from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass
from shutil import which
from typing import Any, Callable

from . import project
from .errors import TorchaError
from .output import is_quiet, log, note

def run_app(args: list[str], *, allow_error: bool = False) -> str:
    command = ["herdr-app", *args]
    # A missing binary is the first thing a stranger meets, so it is named and
    # answered with the way back instead of an uncaught FileNotFoundError.
    if which("herdr-app") is None:
        raise TorchaError(
            "'herdr-app' is not on PATH, so the Herdr workspace cannot be read. "
            "Install Herdr and make sure 'herdr-app' is on PATH, then run the "
            "command again."
        )
    if not is_quiet():
        note(f"Running: {' '.join(command)}")
    result = subprocess.run(command, cwd=project.PROJECT_DIR, text=True,
                            capture_output=True, check=False)
    if result.returncode and not allow_error:
        detail = (result.stderr or result.stdout).strip()
        raise TorchaError(
            f"herdr-app returned code {result.returncode}: "
            f"{' '.join(command)}" + (f"\n{detail}" if detail else "")
        )
    return result.stdout.strip()

SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish"}


def run_hc(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["hc", *args], text=True, capture_output=True, check=False)


PIN_LABEL = "herdr.pinned"
"""The core label that marks a terminal as pinned (Herdr's `docs/labels.md`)."""


def pinned_terminals() -> list[dict[str, Any]]:
    """The pinned terminals herdr-core reports, or why it could not say.

    The pin is a label on the terminal, not a field of `herdr-app ls`, and it
    dies with the terminal, so this read is the only place the live set is
    known. It therefore fails loudly instead of answering a list it did not
    observe: an empty answer and a broken one are different facts, and the
    caller decides what an empty set means.
    """
    command = ["ls", "--label", f"{PIN_LABEL}=1", "--json"]
    try:
        result = run_hc(command)
    except FileNotFoundError as exc:
        raise TorchaError(
            "'hc' (herdr-core) is not on PATH, so the pinned terminals cannot be "
            "read. Install Herdr and make sure 'hc' is on PATH, then run the "
            "command again.") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise TorchaError(
            "herdr-core could not list the pinned terminals: "
            f"'hc {' '.join(command)}' returned code {result.returncode}."
            + (f"\n{detail}" if detail else ""))
    return _parse_pinned(result.stdout)


def _parse_pinned(output: str) -> list[dict[str, Any]]:
    """The terminal objects of one `hc ls` answer, or why it is not a listing."""
    try:
        data = json.loads(output or "")
    except json.JSONDecodeError as exc:
        raise TorchaError(
            "herdr-core answered 'hc ls --label herdr.pinned=1 --json' with "
            f"something that is not JSON: {(output or '').strip()[:300]!r}") from exc
    terminals = data.get("terminals") if isinstance(data, dict) else data
    if not isinstance(terminals, list):
        raise TorchaError(
            "The answer of 'hc ls --label herdr.pinned=1 --json' is not a list "
            f"of terminals: {(output or '').strip()[:300]!r}")
    found: list[dict[str, Any]] = []
    for terminal in terminals:
        if not isinstance(terminal, dict):
            continue
        address = terminal.get("address")
        if not isinstance(address, str) or not address.strip():
            raise TorchaError(
                "herdr-core reported a pinned terminal with no address, so it "
                f"cannot be saved: {terminal!r}")
        found.append(terminal)
    return found


def terminal_info(terminal: str) -> dict[str, Any] | None:
    """Everything herdr-core reports about one terminal, or None."""
    try:
        result = run_hc(["get", terminal])
    except FileNotFoundError:
        return None
    if result.returncode != 0:
        return None
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def foreground_process(data: dict[str, Any] | None) -> tuple[list[str], int | None]:
    """The argv and the pid of the program in the foreground, from `hc get`.

    Reading the answer is split from buying it so a caller that already holds it
    parses it without asking herdr-core again: `Snapshot` reads each terminal
    once and rules on every role against that one answer.
    """
    info = data or {}
    foreground = info.get("foreground")
    if not isinstance(foreground, dict):
        return [], None
    raw = foreground.get("argv")
    argv = [str(part) for part in raw] if isinstance(raw, list) else []
    pid = foreground.get("pid")
    return argv, (pid if isinstance(pid, int) else None)


def argv_is_shell(argv: list[str]) -> bool:
    """True when that argv is an interactive shell."""
    return bool(argv) and os.path.basename(argv[0]) in SHELLS


def argv_runs(argv: list[str], executable: str) -> bool:
    """True when that argv is the configured executable."""
    if not argv:
        return False
    return os.path.basename(argv[0]) == os.path.basename(executable)


def foreground_argv(terminal: str) -> list[str]:
    """The argv of the program in the terminal's foreground, read now.

    A read, not a decision: what the argv means is answered once, by the domain
    (`team.Foregrounds`), which asks this question through a memo instead of
    buying a fresh answer per question. This stays for the callers that must poll
    a changing world (`wait_for_agent`), where a memo would answer the first read
    for ever.
    """
    return foreground_process(terminal_info(terminal))[0]


def terminal_pid(terminal: str) -> int | None:
    """The PID of the program running in a terminal, via herdr-core.

    `herdr-app` cannot report it. Returns None when herdr-core is unavailable or
    the terminal has no foreground program: the registry stays useful without it,
    so this never fails the command.
    """
    return foreground_process(terminal_info(terminal))[1]


def osc_state(data: dict[str, Any] | None) -> str | None:
    """What the program reports over OSC 7501: working, done, idle, blocked.

    Reading the answer is split from buying it, like `foreground_process`: a
    caller that already holds one `hc get` (`team.Foregrounds`) asks this about
    that answer instead of paying for a second one.
    """
    status = (data or {}).get("status")
    if not isinstance(status, dict):
        return None
    state = status.get("state")
    return state if isinstance(state, str) else None


def agent_state(terminal: str) -> str | None:
    """What the program reports over OSC 7501: working, done, idle, blocked."""
    return osc_state(terminal_info(terminal))


def wait_for_agent(terminal: str, executable: str, timeout: float = 60.0,
                   interval: float = 1.0,
                   progress: Callable[[float], None] | None = None) -> bool:
    """Wait until the terminal's foreground is the configured agent.

    The same rule the verdict uses -- the executable in the terminal's
    foreground (`argv_runs`, which `team.foreground_state` asks too), read the
    other way: a wait is about a world that is changing, so it buys a fresh read
    per attempt, where the memo that keeps a team affordable would answer the
    first read for ever. Polling is a strategy, not a second truth: a caller that
    has to decide about a tab that already exists asks `team.foreground_state`
    and never this.

    `progress` is told the seconds waited, once per attempt that is going to
    wait again, and decides nothing: it is where a live view draws the role it is
    waiting for. A caller that passes nothing gets exactly the wait this always
    was.
    """
    started = time.monotonic()
    deadline = started + timeout
    while True:
        if argv_runs(foreground_argv(terminal), executable):
            return True
        if time.monotonic() >= deadline:
            return False
        if progress is not None:
            progress(time.monotonic() - started)
        time.sleep(interval)


def send_text(terminal: str, text: str) -> bool:
    try:
        result = run_hc(["send", terminal, text])
    except FileNotFoundError:
        return False
    return result.returncode == 0


def parse_json_output(output: str, operation: str) -> Any:
    # Algunas versiones pueden añadir mensajes antes/después del objeto JSON.
    decoder = json.JSONDecoder()
    for index, char in enumerate(output):
        if char not in "[{":
            continue
        try:
            value, _ = decoder.raw_decode(output[index:])
            return value
        except json.JSONDecodeError:
            continue
    raise TorchaError(
        f"Could not parse the output of '{operation}' as JSON. "
        f"Output received:\n{output[:3000]}"
    )

def first_string(obj: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = obj.get(key)
        if isinstance(value, str) and value:
            return value
    return None

def objects_with_key(value: Any, wanted: str):
    """Recorre el árbol JSON y devuelve objetos cuyo campo coincide."""
    if isinstance(value, dict):
        if wanted in value:
            yield value
        for child in value.values():
            yield from objects_with_key(child, wanted)
    elif isinstance(value, list):
        for child in value:
            yield from objects_with_key(child, wanted)

def get_spaces(ls_data: Any) -> list[dict[str, Any]]:
    if isinstance(ls_data, dict):
        for obj in objects_with_key(ls_data, "spaces"):
            spaces = obj.get("spaces")
            if isinstance(spaces, list):
                return [x for x in spaces if isinstance(x, dict)]
    # Formato alternativo: el array raíz contiene los spaces.
    if isinstance(ls_data, list):
        return [x for x in ls_data if isinstance(x, dict)
                and any(k in x for k in ("tabs", "folder", "path"))]
    raise TorchaError(
        "The output of 'herdr-app ls' does not contain a recognisable list of spaces. "
        "The output was saved to .torcha/last-ls.json."
    )

def space_id(space: dict[str, Any]) -> str | None:
    return first_string(space, "id", "space_id", "space")


def _parent_pid(pid: int) -> int | None:
    result = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], text=True,
                            capture_output=True, check=False)
    if result.returncode != 0:
        return None
    try:
        return int(result.stdout.strip())
    except ValueError:
        return None


# The parent chain of this process, and the terminal it runs in, are one answer
# about one tree: the pids above us do not change while a command runs, and the
# terminal is found by looking for one of them. Both used to be bought with a
# fresh process every time `own_terminal` was asked -- `live.own_tab` and `init`
# ask it several times in one run -- so the answer is remembered here, in this
# module's globals.
#
# Why that is one run and not longer: the globals are the memory of the process
# running the command, and a command is exactly one process (`python -m
# torcha`). Nothing is written to disk, to the environment or to any file the
# next command could read, so the next run starts with an empty module and asks
# the tree again: a value that outlived the run would report a workspace that
# has moved. `test_a_new_run_asks_the_tree_again` holds that boundary.
#
# Only an answer is remembered. A question nobody answered -- `ps` failed, or
# herdr-core did not list its terminals -- is asked again on the next call,
# because the failure may be the temporary thing the next attempt does not meet.
_ancestors: frozenset[int] | None = None
_ancestors_broken = False

_UNKNOWN = object()
_own_terminal_answer: str | None | object = _UNKNOWN


def ancestor_pids() -> set[int]:
    """This process and every parent up to init.

    Answered once per run: the chain cannot change while the command runs, so a
    second walk would spend one `ps` per ancestor to reach the same set.
    """
    global _ancestors, _ancestors_broken
    if _ancestors is not None:
        return set(_ancestors)
    pids: set[int] = set()
    pid = os.getpid()
    while pid and pid > 1 and pid not in pids:
        pids.add(pid)
        parent = _parent_pid(pid)
        if parent is None:
            # Incomplete: not remembered, so the next call may finish the walk.
            _ancestors_broken = True
            return pids
        pid = parent
    _ancestors = frozenset(pids)
    _ancestors_broken = False
    return set(pids)


def own_terminal() -> str | None:
    """The terminal this process runs in, if it can be identified.

    herdr-core reports no pid in `ls`, so candidates are narrowed by cwd first and
    only those are asked for their foreground pid.

    Answered once per run: same tree, same workspace, so the listing and the
    foreground pid of every candidate would be bought a process at a time to
    reach the same answer.
    """
    global _own_terminal_answer
    if _own_terminal_answer is not _UNKNOWN:
        return (_own_terminal_answer
                if isinstance(_own_terminal_answer, str) else None)
    ancestors = ancestor_pids()
    try:
        result = run_hc(["ls"])
    except FileNotFoundError:
        return None
    if result.returncode != 0:
        return None
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    terminals = data.get("terminals") if isinstance(data, dict) else None
    if not isinstance(terminals, list):
        return None
    here = str(project.PROJECT_DIR)
    found: str | None = None
    for terminal in terminals:
        if not isinstance(terminal, dict) or terminal.get("cwd") != here:
            continue
        address = terminal.get("address")
        if isinstance(address, str) and terminal_pid(address) in ancestors:
            found = address
            break
    # An answer, even when it is "none of these": the listing was read. Unless
    # the walk that narrowed the candidates broke part-way — then the "none" is
    # a consequence of the failure, and remembering it would freeze one bad `ps`
    # into the whole run (L8).
    if not _ancestors_broken:
        _own_terminal_answer = found
    return found


def tab_of_terminal(terminal_id: str) -> dict[str, Any] | None:
    """The tab holding that terminal, from a fresh listing."""
    data = parse_json_output(run_app(["ls"]), "herdr-app ls")
    for space in get_spaces(data):
        for tab in tabs_of(space):
            for terminal in tab.get("terminals") or []:
                if isinstance(terminal, dict) and terminal.get("terminal") == terminal_id:
                    return tab
    return None


def pid_is_ancestor(pid: int | None) -> bool:
    """Whether this process is a descendant of the program with that pid.

    The one ancestry rule, over a pid somebody else read: `runs_inside` buys that
    pid itself, and the domain asks the same question through the answer it
    already holds (`team.runs_inside`), so the decision and the read stay apart.
    """
    return pid is not None and pid in ancestor_pids()


def runs_inside(terminal: str) -> bool:
    """Whether this process is a descendant of the program in that terminal.

    Replacing a session from inside that same session kills the executor halfway
    through the swap, leaving a terminal with no agent and no way to report it.
    """
    return pid_is_ancestor(terminal_pid(terminal))


def _parse_terminal_index(output: str) -> dict[str, str] | None:
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        return None
    terminals = data.get("terminals") if isinstance(data, dict) else None
    if not isinstance(terminals, list):
        return None
    folders: dict[str, str] = {}
    for terminal in terminals:
        if not isinstance(terminal, dict):
            continue
        address, cwd = terminal.get("address"), terminal.get("cwd")
        if isinstance(address, str) and isinstance(cwd, str) and cwd:
            folders[address] = cwd
    return folders


def core_report() -> tuple[bool, str]:
    """Whether herdr-core answers, and what it reports. Never starts it.

    A diagnostic reports; it does not fix. Starting the core is `init`'s job.
    """
    result = subprocess.run(["hc", "ls"], text=True, capture_output=True, check=False)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        return False, "does not answer" + (f": {detail}" if detail else "")
    index = _parse_terminal_index(result.stdout)
    if index is None:
        return False, "answered something that is not a list of terminals"
    return True, f"{len(index)} live terminal(s)"


def live_terminals() -> set[str] | None:
    """The addresses herdr-core reports now, or None when it did not answer.

    A read for the commands that have to ask "is this address still a
    terminal" about a record they hold (`resume` does, because a pin that died
    and was recreated is a different address). It never starts the core and
    never fails: a question nobody answered is not evidence that the terminals
    are gone, so the caller says nothing instead of warning from a silence.
    """
    try:
        result = run_hc(["ls"])
    except FileNotFoundError:
        return None
    if result.returncode != 0:
        return None
    index = _parse_terminal_index(result.stdout)
    return set(index) if index is not None else None


def terminal_folders() -> dict[str, str]:
    """address -> cwd of every live terminal, from herdr-core.

    `herdr-app ls` reports a space's `folder`, but its own type definition says
    that is *where its new terminals start*, not where its terminals are: it is
    inherited from whichever terminal was focused at creation, so it often names
    another project. The cwd is the only reliable answer and only herdr-core has
    it, so this raises instead of guessing.

    Starts the core once when it does not answer: a stopped core is the usual
    reason, and `hc server start` is the documented way back.
    """
    if which("hc") is None:
        raise TorchaError("'hc' (herdr-core) is not on PATH.")

    result = subprocess.run(["hc", "ls"], text=True, capture_output=True, check=False)
    if result.returncode == 0:
        index = _parse_terminal_index(result.stdout)
        if index is not None:
            return index

    note("herdr-core does not answer; trying to start it…")
    start = subprocess.run(["hc", "server", "start"], text=True,
                           capture_output=True, check=False)
    if start.returncode != 0:
        detail = (start.stderr or start.stdout).strip()
        raise TorchaError("herdr-core does not answer and could not be started."
                             + (f"\n{detail}" if detail else ""))

    result = subprocess.run(["hc", "ls"], text=True, capture_output=True, check=False)
    index = _parse_terminal_index(result.stdout) if result.returncode == 0 else None
    if index is None:
        detail = (result.stderr or result.stdout).strip()
        raise TorchaError("herdr-core started but does not answer 'hc ls'."
                             + (f"\n{detail}" if detail else ""))
    note(f"herdr-core started: {len(index)} live terminal(s).")
    return index


def _inside(path: str, project: str) -> bool:
    return path.startswith(project.rstrip(os.sep) + os.sep)


def space_match(space: dict[str, Any], project_dir: str,
                folders: dict[str, str]) -> str | None:
    """How a space relates to the project: "exact", "inside" or None.

    Judged only by where its live terminals work. A space whose terminals are all
    gone cannot be placed, and is treated as not this project's: adopting a
    stale space of unknown origin is worse than creating a fresh one.
    """
    inside = False
    for tab in tabs_of(space):
        for terminal in tab.get("terminals") or []:
            if not isinstance(terminal, dict):
                continue
            cwd = folders.get(terminal.get("terminal") or "")
            if not cwd:
                continue
            if cwd == project_dir:
                return "exact"
            if _inside(cwd, project_dir):
                inside = True
    return "inside" if inside else None


def spaces_for_project(spaces: list[dict[str, Any]], project_dir: str,
                       folders: dict[str, str]) -> list[dict[str, Any]]:
    """The spaces of a project: exact matches win, subfolders only as a fallback."""
    exact: list[dict[str, Any]] = []
    inside: list[dict[str, Any]] = []
    for space in spaces:
        kind = space_match(space, project_dir, folders)
        if kind == "exact":
            exact.append(space)
        elif kind == "inside":
            inside.append(space)
    return exact or inside

def tabs_of(space: dict[str, Any]) -> list[dict[str, Any]]:
    tabs = space.get("tabs")
    if isinstance(tabs, list):
        return [t for t in tabs if isinstance(t, dict)]
    return []

def tab_name(tab: dict[str, Any]) -> str | None:
    return first_string(tab, "name", "label", "title")

def tab_id(tab: dict[str, Any]) -> str | None:
    return first_string(tab, "id", "tab_id")

def extract_tab_ids(tab: dict[str, Any]) -> dict[str, str | None]:
    pane = terminal = None
    # Algunas versiones exponen pane_id directamente; otras usan panes[].id.
    for obj in objects_with_key(tab, "pane_id"):
        value = obj.get("pane_id")
        if isinstance(value, str) and value:
            pane = value
            break
    if pane is None:
        for obj in objects_with_key(tab, "panes"):
            values = obj.get("panes")
            if isinstance(values, list):
                for item in values:
                    if isinstance(item, dict):
                        pane = first_string(item, "pane_id", "id")
                        if pane:
                            break
            if pane:
                break
    if pane is None:
        for obj in objects_with_key(tab, "terminals"):
            values = obj.get("terminals")
            if isinstance(values, list):
                for item in values:
                    if isinstance(item, dict):
                        pane = first_string(item, "pane", "pane_id")
                        if pane:
                            break
            if pane:
                break
    for obj in objects_with_key(tab, "terminal_id"):
        value = obj.get("terminal_id")
        if isinstance(value, str) and value:
            terminal = value
            break
    if terminal is None:
        for obj in objects_with_key(tab, "terminal"):
            value = obj.get("terminal")
            if isinstance(value, str) and value:
                terminal = value
            elif isinstance(value, dict):
                terminal = first_string(value, "terminal_id", "id")
            if terminal:
                break
    if terminal is None:
        for obj in objects_with_key(tab, "terminals"):
            values = obj.get("terminals")
            if isinstance(values, list):
                for item in values:
                    if isinstance(item, dict):
                        terminal = first_string(item, "terminal_id", "id")
                        if terminal:
                            break
            if terminal:
                break
    return {"terminal_id": terminal, "pane_id": pane}

def tab_app(tab: dict[str, Any]) -> str | None:
    """Aplicación que Herdr detecta en el terminal de la tab (p. ej. "pi")."""
    for obj in objects_with_key(tab, "terminals"):
        values = obj.get("terminals")
        if isinstance(values, list):
            for item in values:
                if isinstance(item, dict):
                    app = first_string(item, "app")
                    if app:
                        return app
    return None

def wait_for_apps(space: str, names: list[str], timeout: float = 20.0,
                  interval: float = 2.0) -> tuple[dict[str, Any], list[str]]:
    """Espera a que Herdr detecte una aplicación en cada tab esperada.

    Herdr descubre la aplicación por los informes OSC 7501 del programa, así que
    justo después de crear una tab el campo `app` todavía es nulo.
    """
    deadline = time.monotonic() + timeout
    while True:
        data = parse_json_output(run_app(["ls"]), "herdr-app ls")
        found = next((s for s in get_spaces(data) if space_id(s) == space), None)
        if found is None:
            raise TorchaError(
                f"Could not verify space {space} after creating the tabs.")
        tabs = {(tab_name(t) or "").casefold(): t for t in tabs_of(found)}
        pending = [n for n in names if not tab_app(tabs.get(n.casefold(), {}))]
        if not pending or time.monotonic() >= deadline:
            return found, pending
        if not is_quiet():
            # En stdout, como siempre: quien lo lee es un pipe, y ahí no hay
            # vista que romper. Con la vista en pantalla esta línea se calla.
            log(f"Waiting for Pi to start: "
                f"{len(names) - len(pending)}/{len(names)}")
        time.sleep(interval)


class TabNotClosed(TorchaError):
    """`tab.close` refused: the old tab is still there and nothing was opened.

    A `TorchaError` like any other, and a name for the fact that `create_tab`
    has to keep apart from "closed it and could not open another": the two
    lead to different registries, because a tab that was never closed still
    holds the session the role had.
    """


def _reported_tab(space: str, name: str, known_ids: set[str] | None, *,
                  await_app: bool = True) -> tuple[dict[str, Any] | None, list[str]]:
    """The tab `ls` reports under that name, and the tabs it showed without an app.

    One selection for both creation paths, because the rule is one: neither the
    echo of `tab.new` nor the name alone is enough -- the echo can lie and two
    tabs of a space can share a name -- so the new tab is the one `ls` shows
    with that name and that was not there before.
    """
    if await_app:
        final_space, pending = wait_for_apps(space, [name])
    else:
        # Un programa que no es un agente no anuncia nada por OSC 7501, así que
        # esperar su anuncio es esperar el plazo entero de `wait_for_apps` a que
        # ocurra algo que nunca ocurre. Se lee el mundo una vez y se dice lo que
        # hay: la tab existe, y si no se anuncia como aplicación se declara.
        data = parse_json_output(run_app(["ls"]), "herdr-app ls")
        final_space = next((s for s in get_spaces(data)
                            if space_id(s) == space), None)
        shown = {(tab_name(t) or "").casefold(): t
                 for t in (tabs_of(final_space) if final_space else [])}
        pending = ([] if tab_app(shown.get(name.casefold(), {}))
                   else [name])
    named = [t for t in (tabs_of(final_space) if final_space else [])
             if (tab_name(t) or "") == name]
    fresh = [t for t in named
             if not known_ids or (tab_id(t) or "") not in known_ids]
    return (fresh or named or [None])[0], pending


def create_space(name: str, tab: str, argv: list[str] | None, *,
                 known_ids: set[str] | None = None) -> dict[str, Any] | None:
    """Create a space holding one tab that runs `argv`, and report what `ls` shows.

    The mechanical half of `init`'s first step, for the caller that has to bring
    a project back into a workspace that no longer has its space: `resume`
    reaches it through `open_role_tab`, which is the one composition of a launch.
    The screen is created *with* the tab that has to run, so no empty tab is left
    behind and no tab ever has to be closed to make room for one.

    It decides nothing: which prompt and which session are `team.launch_plan`'s,
    exactly as for `create_tab`, which is the primitive for a tab inside a space
    that already exists. Nothing is returned when the space or its tab cannot be
    verified in `ls`: a caller that cannot read the world gets no invented ids.
    """
    args = ["do", "space.new", "--name", name,
            "--folder", str(project.PROJECT_DIR),
            "--tab", tab, "--focus", "false"]
    if argv:
        args += ["--argv", json.dumps(argv)]
    try:
        created = parse_json_output(run_app(args), f"space.new ({tab})")
    except TorchaError:
        return None
    identifier = first_string(created, "space", "space_id", "id")
    if not identifier:
        return None
    try:
        listed, _pending = _reported_tab(identifier, tab, known_ids)
    except TorchaError:
        return None
    if listed is None:
        return None
    ids = extract_tab_ids(listed)
    result = {"space_id": identifier, "tab_id": tab_id(listed),
              "terminal_id": ids["terminal_id"], "pane_id": ids["pane_id"]}
    if not result["tab_id"] or not result["terminal_id"]:
        return None
    return result


def create_tab(name: str, space: str, argv: list[str] | None, *,
               previous_tab: str | None = None,
               known_ids: set[str] | None = None,
               label: str | None = None,
               strict: bool = False,
               await_app: bool = True) -> dict[str, Any] | None:
    """Replace a tab with one that runs `argv`, and report the ids `ls` shows.

    The mechanical sequence and nothing else: close `previous_tab` when there is
    one, open the new tab with `--argv`, re-read `ls`, return the ids. What the
    argv means -- which prompt, which session -- is decided elsewhere
    (`team.launch_plan`), and where the ids are written is the caller's; this
    knows no role, no mode, no config and no registry.

    No se teclea un programa en un shell: `hc send` envuelve el texto en
    `<hc from="…">…</hc>`, que un bash recibe literal y muere con "syntax error
    near unexpected token"; `--argv` es un array JSON y nunca pasa por bash.

    Dos fallos, y el llamante tiene que poder distinguirlos: una tab que no se
    puede cerrar levanta `TabNotClosed` (un `TorchaError`) y sigue ahí, mientras
    que una tab que no se puede crear después del cierre devuelve None. No es el
    mismo hecho no haber cerrado nada que haber cerrado una tab para nada, y el
    registro dice cosas distintas de cada uno.

    `label` solo nombra la operación en el mensaje de error; no decide nada.

    `await_app` es `False` para un programa que no se anuncia por OSC 7501 -- el
    propio `torcha`, sin ir más lejos--: sin él, la creación espera el plazo
    entero de `wait_for_apps` a un anuncio que ese programa nunca hará.

    `strict` es para el llamante que no puede seguir con una suposición (el
    relevo de `handoff`), y cambia tres cosas: los ids salen de `ls` y nunca del
    eco de `tab.new`; un `tab.new` que falla vuelve en `error` en vez de
    convertirse en None, para que se pueda decir por qué; y la respuesta dice
    `listed` — si `ls` enseñó la tab — y `pending`, las tabs que enseñó sin
    aplicación. Un espacio que no se puede verificar sigue levantando
    `TorchaError`: quien no puede leer el mundo no recibe un mundo inventado.
    """
    if previous_tab is not None:
        try:
            run_app(["do", "tab.close", "--id", previous_tab,
                     "--confirmed", "true"])
        except TorchaError as exc:
            raise TabNotClosed(str(exc)) from exc

    args = ["do", "tab.new", "--name", name, "--space", space,
            "--folder", str(project.PROJECT_DIR), "--focus", "false"]
    if argv:
        args += ["--argv", json.dumps(argv)]
    try:
        created = parse_json_output(run_app(args), f"tab.new ({label or name})")
    except TorchaError as exc:
        # El llamante decide qué hacer: aquí ya no hay tab que devolver.
        return _tab_report(None, [], error=str(exc)) if strict else None

    # Ni el eco ni el nombre bastan por separado: el eco puede mentir y dos tabs
    # del space pueden llamarse igual. La tab nueva es la que `ls` enseña con
    # ese nombre y no estaba antes de crearla; los ids que se guardan son los de
    # `ls`, porque el eco no dice qué pane quedó dentro. La selección vive en
    # `_reported_tab`, que `create_space` comparte.
    try:
        tab, pending = _reported_tab(space, name, known_ids, await_app=await_app)
    except TorchaError:
        if strict:
            raise
        tab, pending = None, []
    if strict:
        return _tab_report(tab, pending)
    if tab is not None:
        ids = extract_tab_ids(tab)
        identifier, terminal = tab_id(tab), ids["terminal_id"]
        pane = ids["pane_id"]
    else:
        identifier = first_string(created, "tab", "tab_id", "id")
        terminal = first_string(created, "terminal", "terminal_id")
        pane = None
    if not identifier or not terminal:
        return None
    return {"tab_id": identifier, "terminal_id": terminal, "pane_id": pane}


def _tab_report(tab: dict[str, Any] | None, pending: list[str],
                error: str | None = None) -> dict[str, Any]:
    """What a `strict` caller is told: the ids `ls` showed, and why none.

    No echo stands in for a listing here: `listed` is the question "did `ls`
    show this tab", and a caller that has to say why it has no tab needs that
    answer as a fact, not as an id that looks like one.
    """
    ids = extract_tab_ids(tab) if tab is not None else {}
    return {"tab_id": tab_id(tab) if tab is not None else None,
            "terminal_id": ids.get("terminal_id"),
            "pane_id": ids.get("pane_id"),
            "listed": tab is not None,
            "pending": list(pending),
            "error": error}


class OpeningFailure:
    """The three ways opening a role's tab comes to nothing. They are not one.

    `CLOSE` is a recorded tab that refused to close: it is still there, and it
    still holds the conversation the registry recorded, so nothing was opened
    and nothing has changed. `CREATE` is a close that worked -- or never
    happened, because there was no tab to close -- with no tab after it: the
    role has none now, and a registry left pointing at the old one describes a
    tab that is gone. `NOT_LISTED` is the `strict` caller's third fact: `tab.new`
    answered, and the listing that came after it does not show the tab.

    These names are the contract, like `team.RoleState`'s: they are what the
    callers branch on, and an accident that flattens two of them into "it failed"
    is exactly the drift this one path exists to end.
    """

    CLOSE = "close"
    CREATE = "create"
    NOT_LISTED = "not listed"


@dataclass(frozen=True)
class Opening:
    """What opening one role's tab came to: the ids it has, or why it has none.

    The shape every launch needs, so no caller composes its own answer out of a
    dict, a `None` and an exception. `space_id` is set only when the space was
    created for this tab (`resume` gets a lost space back this way) and is the
    only id a caller has to write down: the rest live on the role's entry.
    `reason` carries the message the failure came with -- the close's error or
    `tab.new`'s -- and `pending` the tabs the listing showed without an
    application, both only where there is one to carry.
    """

    tab_id: str | None = None
    terminal_id: str | None = None
    pane_id: str | None = None
    space_id: str | None = None
    failure: str | None = None
    reason: str | None = None
    pending: tuple[str, ...] = ()


def open_role_tab(name: str, space: str | None, argv: list[str] | None, *,
                  space_name: str | None = None,
                  previous_tab: str | None = None,
                  known_ids: set[str] | None = None,
                  label: str | None = None,
                  strict: bool = False) -> Opening:
    """Open the tab one role's launch needs, wherever its space is.

    The one composition of the two primitives: which space the tab goes in -- or
    the fact that the project's space is gone, and then the space is created
    *with* the tab already in it, so no empty tab is left behind and none has to
    be closed to make room -- the recorded tab that has to be released first,
    and the ids every caller records afterwards. `start` (both of its paths),
    `restore`, `handoff swap` and `init`'s call-up offer ask this; five copies
    of these decisions is how `init` came to close a tab `start` refuses to
    touch.

    `argv` is the plan's (`team.launch_plan` decided the prompt and the session)
    and `None` means the mode leaves nothing to launch: a tab is opened with no
    `--argv`, which is the bare shell a later `torcha start` fills. `space_name`
    is the name a created space gets, and it is required exactly when `space` is
    `None`; `previous_tab` is the recorded tab to close, and it only exists when
    the space does, because a recorded tab cannot outlive the space it lives in.

    A failure is returned and never invented into a success, and the three keep
    apart (`OpeningFailure`), because each one leaves the registry describing a
    different world. Only `TabNotClosed` is turned into one: it is the only
    error `create_tab` raises when it is not `strict`, and the `strict` caller's
    unreadable listing keeps rising, because a caller that cannot see the world
    is never handed an invented one.

    `init` is the caller that does not fit, and this is the reason: it creates
    the project's space and its first tab in *one* `space.new` with
    `--focus true`, it never closes a tab (a role whose tab exists is matched
    and skipped), and it reads the workspace once at the end for the whole team
    instead of once per tab. Coming through here would buy a listing per tab --
    `create_tab` re-reads the world to report ids -- and those invocation counts
    are pinned (`tests/test_invocations.py`) precisely because an unmeasured
    launch path is how the five copies drifted. Its own sequence stays where it
    is, written out, with that difference named at the loop that does it.
    """
    if space is None:
        # Un space que falta no se crea vacío para luego cerrar su tab: nace con
        # la tab que hay que lanzar dentro (`create_space`, que es para esto).
        if not space_name:
            raise TorchaError(
                f"a tab for {name!r} with no space needs the name the new space "
                "gets; nothing was created.")
        created = create_space(space_name, name, argv, known_ids=known_ids)
        if created is None:
            return Opening(failure=OpeningFailure.CREATE)
        return Opening(tab_id=created["tab_id"],
                       terminal_id=created["terminal_id"],
                       pane_id=created["pane_id"],
                       space_id=created["space_id"])

    try:
        created = create_tab(name, space, argv, previous_tab=previous_tab,
                             known_ids=known_ids, label=label, strict=strict)
    except TabNotClosed as exc:
        return Opening(failure=OpeningFailure.CLOSE, reason=str(exc))
    if strict:
        if created["error"]:
            return Opening(failure=OpeningFailure.CREATE,
                           reason=created["error"])
        if not created["listed"]:
            return Opening(failure=OpeningFailure.NOT_LISTED,
                           pending=tuple(created["pending"]))
        return Opening(tab_id=created["tab_id"],
                       terminal_id=created["terminal_id"],
                       pane_id=created["pane_id"],
                       pending=tuple(created["pending"]))
    if created is None:
        return Opening(failure=OpeningFailure.CREATE)
    return Opening(tab_id=created["tab_id"], terminal_id=created["terminal_id"],
                   pane_id=created["pane_id"])
