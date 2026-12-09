# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The start command: bring up the agents that are not running.

The usual reason a role has no agent is that Herdr was closed and its terminals
lost their programs. The cheap answer is to resume the same session, not to
rebuild context: a handoff is for when the context is full and someone decides to
renew, never for an accident.

So the session is never a choice here: every tab this run launches continues the
id the registry recorded, and a role with no recorded id starts a conversation
because there is nothing to resume. Replacing a conversation is
`torcha handoff run <role> --swap`, the only command that mints a session on
purpose.
"""

from __future__ import annotations

from ..bootstrap import BOOTSTRAP_DISABLED_REFUSAL
from ..config import load_config
from ..errors import TorchaError
from ..herdr import (OpeningFailure, get_spaces, open_role_tab,
                     parse_json_output, run_app, space_id, tab_id, tab_name,
                     tabs_of, terminal_pid, wait_for_agent)
from ..live import own_tab
from ..output import log, note
from ..registry import load_registry, save_registry
from ..team import Snapshot, launch_plan, session_changed


def _park_and_focus(wanted: str | None, entries: dict) -> None:
    """Park this tab at the last position and put the focus on the first.

    Called only after a run that started something. A pass the human runs to
    confirm a team that was already up must not move them around, so nothing
    here runs when nothing was started.

    `tab.move` takes an index, and the index is the number of tabs counted
    before the move, from the same listing this command already reads. A tab
    that is a role of the team is never moved: moving it would reorder the team
    instead of parking the shell, so the run says so and leaves it, and the
    focus still goes to the first tab.

    The roles are already started when this runs, so a failure here is reported
    and never changes the exit code.
    """
    # La identidad la da el terminal de este proceso; fuera de Herdr no hay ninguna.
    try:
        own = own_tab()
    except (TorchaError, OSError) as exc:
        note(f"Could not identify the tab running this command: {exc}")
        return
    own_id = tab_id(own or {})
    if not own_id:
        return
    try:
        data = parse_json_output(run_app(["ls"]), "herdr-app ls")
    except TorchaError as exc:
        note(f"Could not read the space to park this tab: {exc}")
        return
    found = next((s for s in get_spaces(data) if space_id(s) == wanted), None)
    if found is None:
        return
    sid = space_id(found)
    if sid is None:
        return
    order = [identifier for identifier in (tab_id(tab) for tab in tabs_of(found))
             if identifier]
    if not order:
        return

    roles = {str(entry.get("tab_id")): key
             for key, entry in entries.items()
             if isinstance(entry, dict) and entry.get("tab_id")}
    if own_id in roles:
        note(f"This tab runs the role '{roles[own_id]}' of the team: moving it "
             "would reorder the team, so it stays where it is.")
    elif own_id in order and order[-1] != own_id:
        position = len(order)          # Contadas antes de mover: es un índice.
        try:
            run_app(["do", "tab.move", "--id", own_id, "--index",
                     str(position)])
        except TorchaError as exc:
            note(f"Could not park this tab at the last position: {exc}")
        else:
            order = [identifier for identifier in order if identifier != own_id]
            order.append(own_id)
            log(f"This tab parked at position {position}.")

    first = order[0]
    try:
        run_app(["do", "space.select", "--id", sid])
        run_app(["do", "tab.select", "--id", first])
    except TorchaError as exc:
        note(f"Could not move the focus to the first tab: {exc}")
        return
    name = tab_name(next((tab for tab in tabs_of(found)
                          if tab_id(tab) == first), {}))
    log(f"Focus on {name or first} ({first}).")


def _find_terminal(space: dict, tab_id_value: str | None,
                   terminal_id: str | None) -> dict | None:
    tab = next((t for t in tabs_of(space) if tab_id(t) == tab_id_value), None)
    if tab is None:
        return None
    for terminal in tab.get("terminals") or []:
        if isinstance(terminal, dict) and terminal.get("terminal") == terminal_id:
            return terminal
    return None


def start(role: str | None = None, timeout: float = 60.0,
          interval: float = 1.0, replace: bool = False) -> int:
    registry = load_registry()
    config = load_config()
    data = parse_json_output(run_app(["ls"]), "herdr-app ls")
    spaces = get_spaces(data)
    # El mundo de esta pasada, construido una vez: el registro, las tabs que `ls`
    # enseña y la configuración. `launch_plan` lee de aquí la entrada del rol y
    # los foregrounds que las dos preguntas de guardia comparten; la comprobación
    # del space sigue leyendo la misma lista que ya estaba en la mano.
    snapshot = Snapshot(registry, spaces, config)
    executable = snapshot.executable
    # The foregrounds this run has read, one read per terminal: the two questions
    # asked of an existing role's terminal -- is the agent there, is it a shell --
    # share the answer instead of buying it twice. It answers nothing about a
    # terminal this run creates: a closed tab's id can be handed to the new one,
    # so the pid written to the registry is read fresh (`terminal_pid`).
    foregrounds = snapshot.foregrounds

    wanted = (registry.get("herdr") or {}).get("space_id")
    space = next((s for s in spaces if space_id(s) == wanted), None)
    if space is None:
        note(f"The space {wanted!r} in the registry no longer exists.")
        return 1

    entries = (registry.get("herdr") or {}).get("tabs") or {}
    # Ids que ya existían antes de crear nada: la tab nueva es la que aparece con
    # ese nombre y no está en este conjunto.
    known_ids = {tab_id(tab) for tab in tabs_of(space) if tab_id(tab)}

    if role is not None and role not in entries:
        note(f"There is no role {role!r} in the registry.")
        return 1

    started = skipped = failed = 0
    for key, entry in entries.items():
        if role is not None and key != role:
            continue

        terminal = entry.get("terminal_id")
        if not terminal:
            note(f"{key}: the registry has no terminal; run 'torcha init'.")
            failed += 1
            continue
        if _find_terminal(space, entry.get("tab_id"), terminal) is None:
            if not replace:
                note(f"{key}: the tab or the terminal no longer exist "
                     "(use --replace to bring it back).")
                failed += 1
                continue
            # El plan decide la sesión y el argv, y se pide solo donde su
            # respuesta se usa: un rol que ya corre no lo necesita y no abre su
            # fichero de bootstrap. El otro camino que lo pide es el de
            # reemplazar una tab cuyo agente se fue.
            plan = launch_plan(key, config, snapshot)
            if plan.stale is not None:
                note(f"{key}: {plan.stale}; run 'torcha init' to reconcile it. "
                     "Nothing was launched.")
                failed += 1
                continue
            if plan.argv is None:
                # Con `bootstrap: none` no hay argv, y una tab sin uno es un
                # shell vacío que `wait_for_agent` solo puede reportar como un
                # agente que nunca apareció.
                note(f"{key}: {BOOTSTRAP_DISABLED_REFUSAL}.")
                failed += 1
                continue
            rebuilt = open_role_tab(entry.get("name") or key, wanted,
                                    plan.argv, known_ids=known_ids, label=key)
            if rebuilt.failure is not None:
                note(f"{key}: the tab could not be recreated.")
                failed += 1
                continue
            entry.update({"tab_id": rebuilt.tab_id,
                          "terminal_id": rebuilt.terminal_id,
                          "pane_id": rebuilt.pane_id,
                          "session_id": plan.session_id})
            terminal = rebuilt.terminal_id
            if not wait_for_agent(terminal, executable, timeout, interval):
                note(f"{key}: the tab was recreated but the agent did not appear.")
                failed += 1
                save_registry(registry)
                continue
            entry.update({"pid": terminal_pid(terminal)})
            save_registry(registry)
            log(f"{key}: tab recreated ({rebuilt.tab_id}), "
                f"{'session resumed' if plan.resumed else 'new session'}")
            started += 1
            continue
        changed = session_changed(entry, foregrounds, terminal)
        if changed is None and foregrounds.runs_agent(terminal):
            log(f"{key}: already running")
            skipped += 1
            continue
        # A tab can hold a Pi that is not this role: a `pi` started by hand
        # carries no `--session-id` at all, so "an agent runs here" is not "the
        # role runs here". Nothing is closed for that (S4): closing the tab would
        # delete a live conversation to satisfy a verdict. The run reports what it
        # found and names the way back; `--replace` is the explicit choice, and
        # only then is the tab replaced.
        if changed is not None:
            if not replace:
                note(f"{key}: {changed}; the tab is left alone. Run "
                     f"'torcha start {key} --replace' to bring the role back.")
                failed += 1
                continue
        elif not foregrounds.is_shell(terminal):
            note(f"{key}: the terminal is not a shell; nothing is sent blindly.")
            failed += 1
            continue

        # El mismo plan que el camino de recrear: `start`, `init` y el relevo de
        # `handoff` tienen que contestar lo mismo sobre una sesión.
        plan = launch_plan(key, config, snapshot)
        if plan.argv is None:
            note(f"{key}: {BOOTSTRAP_DISABLED_REFUSAL}.")
            skipped += 1
            continue
        if plan.stale is not None:
            # Antes de cerrar la tab: una tab cerrada no se recupera sola.
            note(f"{key}: {plan.stale}; run 'torcha init' to reconcile it. "
                 "Nothing was launched.")
            failed += 1
            continue
        previous_tab = entry.get("tab_id")
        if not previous_tab:
            note(f"{key}: the registry has no tab; run 'torcha init'.")
            failed += 1
            continue

        # El agente ya no está, pero su tab sigue ahí con un shell: se reemplaza
        # la tab en vez de teclear el arranque, que un bash no puede ejecutar.
        rebuilt = open_role_tab(entry.get("name") or key, wanted, plan.argv,
                                previous_tab=previous_tab,
                                known_ids=known_ids, label=key)
        if rebuilt.failure == OpeningFailure.CLOSE:
            note(f"{key}: could not close tab {previous_tab}: {rebuilt.reason}")
            failed += 1
            continue
        if rebuilt.failure is not None:
            # La tab anterior ya no existe: el registro no puede seguir
            # apuntando a ella, o el próximo `start` cerraría una tab ajena.
            entry.update({"tab_id": None, "terminal_id": None, "pane_id": None,
                          "pid": None, "session_id": None})
            save_registry(registry)
            note(f"{key}: the tab was closed and the new one could not be created.")
            failed += 1
            continue
        entry.update({"tab_id": rebuilt.tab_id,
                      "terminal_id": rebuilt.terminal_id,
                      "pane_id": rebuilt.pane_id,
                      "session_id": plan.session_id})
        terminal = rebuilt.terminal_id

        if not wait_for_agent(terminal, executable, timeout, interval):
            note(f"{key}: the tab was recreated but the agent did not appear "
                 f"in {timeout:g}s.")
            failed += 1
            save_registry(registry)
            continue

        entry.update({"pid": terminal_pid(terminal)})
        save_registry(registry)
        log(f"{key}: {'resumed' if plan.resumed else 'new session'} "
            f"({plan.session_id}), pid={entry['pid']}")
        started += 1

    log(f"{started} started, {skipped} already running, {failed} with problems")
    if started:
        _park_and_focus(wanted, entries)
    return 1 if failed else 0
