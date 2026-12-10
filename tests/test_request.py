# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""`torcha handoff request`: asking a tab to run the relief.

The command relieves nothing. By default it opens a new tab of the project's
space whose argv is `torcha handoff swap <role>` — the program runs directly, so
nothing is typed into a shell and nothing is identified by a name somebody can
rewrite — and it exits 0 saying which terminal runs the swap. `--tab` reuses a
tab that is already open, by typing the command into its shell, which is the only
path where the shell guard exists. Every test here is one of S1's effects, one of
S2/S2b's two ways of choosing the place, or one of S4's refusals with its own
sentence and exit code.
"""

from __future__ import annotations

import json
import os
import sys

from support import (SESSION, created_tab, live_tab, made_tabs, registry_bytes,
                     run_cli, seed_live, sent, write_registry)

ROLES = {
    "orchestrator": {"name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
                     "pane_id": "p1", "pid": 500, "session_id": SESSION},
    "worker_1": {"name": "Worker 1", "tab_id": "tb2", "terminal_id": "t2",
                 "pane_id": "p2", "pid": 501, "session_id": None},
}

RELIEF_TAB = "relief orchestrator"


def ask(project, role, tab=None):
    """The command, called the way `cli.main` calls it."""
    return project.module.handoff_command.request(role, tab=tab)


def a_team(project, extra=()):
    """Two roles in their own tabs, plus whatever tab a test wants to reuse.

    A role's tab runs a Pi (`live_tab`'s default) and a reusable one is a bare
    shell (`app=None`), which is the difference the `--tab` path has to see
    before it types anything.
    """
    write_registry(project, tabs=json.loads(json.dumps(ROLES)))
    tabs = [live_tab("tb1", "Orquestador", "t1", pid=500),
            live_tab("tb2", "Worker 1", "t2", pid=501)]
    tabs.extend(extra)
    seed_live(project, tabs)


def a_torcha_on_path(project):
    """A `torcha` in the run's own PATH, so the argv is never this machine's.

    `which("torcha")` is the rule; the fixture puts the project's `bin` first on
    PATH, so this file is what it finds — installed here or not.
    """
    binary = project.bin_dir / "torcha"
    binary.write_text("#!/bin/sh\nexit 0\n")
    binary.chmod(0o755)
    return str(binary)


# --- S2: by default, a new tab runs the swap --------------------------------


def test_request_opens_a_tab_that_runs_the_swap(project, capsys):
    """S2: one new tab, the program as argv, the project's cwd, and no focus.

    Nothing is typed into a shell and the swap runs on its own: that is the whole
    point of the default path, and the reason no target is resolved by name.
    """
    a_team(project)
    torcha = a_torcha_on_path(project)

    assert ask(project, "orchestrator") == 0

    created = made_tabs(project)
    assert len(created) == 1
    assert created[0]["name"] == RELIEF_TAB
    assert json.loads(created[0]["argv"]) == [
        torcha, "handoff", "swap", "orchestrator"]
    assert created[0]["folder"] == str(project.root)
    assert created[0]["focus"] == "false"

    terminal = created_tab(project, RELIEF_TAB)["terminals"][0]["terminal"]
    assert capsys.readouterr().out.strip() == (
        f"[torcha] orchestrator: relief requested in a new tab '{RELIEF_TAB}' "
        f"(terminal {terminal}); it runs 'torcha handoff swap orchestrator'")
    # Nothing typed, nothing closed, nothing focused.
    assert sent(project) == []
    assert [call for call in project.calls() if call[:2] == ["do", "tab.close"]] == []
    assert project.options_for("tab.select") == []


def test_request_falls_back_to_this_interpreter_without_a_torcha_on_path(
        project, monkeypatch, capsys):
    """S2: no `torcha` on PATH is this interpreter and the module, not a guess."""
    a_team(project)
    monkeypatch.setattr(project.module.handoff_command, "which", lambda name: None)

    assert ask(project, "worker_1") == 0

    assert json.loads(made_tabs(project)[0]["argv"]) == [
        sys.executable, "-m", "torcha", "handoff", "swap", "worker_1"]
    assert "relief requested in a new tab" in capsys.readouterr().out


def test_the_handoff_request_command_opens_the_tab_and_exits_zero(project):
    """T1: the subcommand the parser defines reaches that function, through main."""
    a_team(project)
    a_torcha_on_path(project)

    result = run_cli(project, "handoff", "request", "orchestrator")

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().startswith(
        "[torcha] orchestrator: relief requested in a new tab 'relief "
        "orchestrator' (terminal ")
    assert result.stdout.strip().endswith(
        "); it runs 'torcha handoff swap orchestrator'")
    assert json.loads(made_tabs(project)[0]["argv"])[1:] == [
        "handoff", "swap", "orchestrator"]
    assert sent(project) == []


def test_the_role_own_tab_is_never_touched_by_the_default_path(project):
    """S1: the tab that is about to be replaced is not the one the request uses.

    Nothing is sent to it, nothing closes it, and the registry that records it is
    not written: this verb asks, it does not relieve.
    """
    a_team(project)
    a_torcha_on_path(project)
    before = registry_bytes(project)
    role_tab = created_tab(project, "Orquestador")

    assert ask(project, "orchestrator") == 0

    assert sent(project) == []
    assert created_tab(project, "Orquestador") == role_tab
    assert registry_bytes(project) == before


# --- S2b: `--tab` reuses a tab that is already open -------------------------


def test_request_reuses_a_tab_by_its_name(project):
    """S2b: the shortcut types the command into the shell that is already there."""
    a_team(project, extra=[live_tab("tb4", "Scratch", "t4", app=None)])

    assert ask(project, "orchestrator", tab="Scratch") == 0

    assert sent(project) == [["t4", "torcha handoff swap orchestrator"]]
    assert made_tabs(project) == []


def test_request_reuses_a_tab_by_its_terminal_id(project):
    """S2b: the other spelling of `--tab`, resolved inside this project's space."""
    a_team(project, extra=[live_tab("tb4", "Scratch", "t4", app=None)])

    assert ask(project, "orchestrator", tab="t4") == 0

    assert sent(project) == [["t4", "torcha handoff swap orchestrator"]]
    assert made_tabs(project) == []


def test_the_request_through_a_tab_prints_where_it_was_asked(project, capsys):
    """S1: the run says which terminal it asked, and exits 0."""
    a_team(project, extra=[live_tab("tb4", "Scratch", "t4", app=None)])

    assert ask(project, "worker_1", tab="Scratch") == 0

    assert capsys.readouterr().out.strip() == (
        "[torcha] worker_1: relief requested in tab 'Scratch' (terminal t4); "
        "it runs 'torcha handoff swap worker_1'")
    assert sent(project) == [["t4", "torcha handoff swap worker_1"]]


# --- S4: every refusal, by name and with exit 1 -----------------------------


def test_request_refuses_a_role_that_is_not_in_the_registry(project, capsys):
    """S4: the key is validated against the registry, and the ones it has are named."""
    a_team(project)

    assert ask(project, "ghost") == 1

    assert capsys.readouterr().err.strip() == (
        "[torcha] ERROR: There is no role 'ghost' in the registry. "
        "Available: orchestrator, worker_1")
    assert sent(project) == []
    assert made_tabs(project) == []


def test_request_refuses_a_role_from_the_command_line_with_exit_one(project):
    """S4: the exit code a script sees, through the parser and main()."""
    a_team(project)

    result = run_cli(project, "handoff", "request", "ghost")

    assert result.returncode == 1
    assert result.stdout == ""
    assert "There is no role 'ghost' in the registry" in result.stderr
    assert sent(project) == []
    assert made_tabs(project) == []


def test_request_refuses_a_tab_that_is_not_in_this_space(project, capsys):
    """S4: `--tab` resolves against this project's space and nowhere else."""
    a_team(project)

    assert ask(project, "orchestrator", tab="Nowhere") == 1

    assert capsys.readouterr().err.strip().endswith(
        "[torcha] ERROR: There is no tab 'Nowhere' in this space (sp01): "
        "--tab takes a tab name, a tab id or the id of the tab's terminal.")
    assert sent(project) == []
    assert made_tabs(project) == []


def test_request_refuses_the_role_own_tab(project, capsys):
    """S4: the tab that is about to be replaced is never the one asked."""
    a_team(project)

    assert ask(project, "orchestrator", tab="Orquestador") == 1

    err = capsys.readouterr().err
    assert ("[torcha] ERROR: The tab 'Orquestador' is the one the role "
            "'orchestrator' runs in" in err)
    assert sent(project) == []
    assert project.commands() == []


def test_request_refuses_the_terminal_that_runs_the_command(project, capsys):
    """S4: the target cannot be the shell that is waiting for this run."""
    a_team(project, extra=[live_tab("tb4", "Scratch", "t4", app=None,
                                    pid=os.getpid())])

    assert ask(project, "orchestrator", tab="Scratch") == 1

    err = capsys.readouterr().err
    assert ("[torcha] ERROR: The tab 'Scratch' is the terminal running this "
            "command" in err)
    assert sent(project) == []


def test_request_refuses_a_target_that_is_not_a_shell(project, capsys):
    """S3: a Pi in the target would read the command as a prompt, not run it."""
    a_team(project, extra=[live_tab("tb4", "Worker 2", "t4", pid=502)])

    assert ask(project, "orchestrator", tab="Worker 2") == 1

    err = capsys.readouterr().err
    assert ("[torcha] ERROR: The tab 'Worker 2' is not a shell: its foreground "
            "runs 'pi'" in err)
    assert "would paste the command as a prompt to that agent" in err
    assert sent(project) == []


def test_request_refuses_a_target_whose_foreground_cannot_be_read(project, capsys):
    """S3: an unread foreground is not a shell either -- nothing is typed into it."""
    a_team(project, extra=[live_tab("tb4", "Scratch", "t4", app=None, fg=[])])

    assert ask(project, "orchestrator", tab="Scratch") == 1

    err = capsys.readouterr().err
    assert ("[torcha] ERROR: The tab 'Scratch' is not a shell: its foreground "
            "could not be read" in err)
    assert sent(project) == []


def test_request_refuses_a_send_herdr_core_does_not_accept(project, capsys):
    """S4: a send the core refuses is a failure, never a silent success."""
    a_team(project, extra=[live_tab("tb4", "Scratch", "t4", app=None)])
    state = project.read_state()
    state["hc_send_fails"] = True
    project.state.write_text(json.dumps(state))

    assert ask(project, "orchestrator", tab="Scratch") == 1

    captured = capsys.readouterr()
    assert ("[torcha] ERROR: herdr-core did not accept the send to terminal t4"
            in captured.err)
    assert "relief requested" not in captured.out
    assert sent(project) == []


def test_request_refuses_a_registry_with_no_space(project, capsys):
    """S2: no space to open the tab in, said by name instead of guessed."""
    write_registry(project, space=None, tabs=json.loads(json.dumps(ROLES)))

    assert ask(project, "orchestrator") == 1

    err = capsys.readouterr().err
    assert ("[torcha] ERROR: The registry has no space_id, so there is no space "
            "to open the relief tab in: run 'torcha init'." in err)
    assert made_tabs(project) == []


def test_request_refuses_a_tab_that_could_not_be_opened(project, capsys):
    """S2: herdr refusing `tab.new` is a failure with its reason, not a success."""
    a_team(project)
    a_torcha_on_path(project)
    state = project.read_state()
    state["tab_new_fail_name"] = RELIEF_TAB
    project.state.write_text(json.dumps(state))

    assert ask(project, "orchestrator") == 1

    captured = capsys.readouterr()
    assert ("[torcha] ERROR: The relief tab 'relief orchestrator' could not be "
            "opened" in captured.err)
    assert "relief requested" not in captured.out


# --- S5: one role only ------------------------------------------------------


def test_request_has_no_all_flag(project):
    """S5: two commands pasted into one shell arrive while the first is running."""
    a_team(project)

    result = run_cli(project, "handoff", "request", "orchestrator", "--all")

    assert result.returncode == 2
    assert "--all" in result.stderr
    assert sent(project) == []
    assert made_tabs(project) == []


def test_request_needs_a_role(project):
    """S5: the role is the positional, so argparse refuses its absence."""
    a_team(project)

    result = run_cli(project, "handoff", "request")

    assert result.returncode == 2
    assert "role" in result.stderr
    assert made_tabs(project) == []


def test_the_relief_tab_is_not_awaited_as_an_app(project, monkeypatch):
    """S2: `torcha` no anuncia OSC 7501, así que esperar su anuncio no llega.

    `create_tab` resuelve la pestaña nueva esperando a que `ls` la vea con una
    aplicación, y eso vale para `pi`. Un `torcha` no se anuncia, así que sin
    `await_app=False` la petición se pasaría el plazo entero del bucle antes de
    responder. El test fija el efecto, no el reloj: con el espera pinchado para
    devolver vacío, la petición sigue saliendo con 0, lo que sólo es posible si
    no lo llamó.
    """
    import torcha.herdr as herdr

    a_team(project)
    a_torcha_on_path(project)
    polled = []
    monkeypatch.setattr(herdr, "wait_for_apps",
                        lambda *args, **kwargs: polled.append(args) or ({}, []))

    assert ask(project, "orchestrator") == 0

    assert polled == []
    assert made_tabs(project), "la pestaña se abrió igualmente"
