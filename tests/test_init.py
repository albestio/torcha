# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for `torcha init` and the setup interview it opens.

The command creates the team in Herdr; the interview is the session
that decides who is in it. The harness they share lives in
`tests/support.py` and `tests/conftest.py`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from support import (
    CAREER_OPS_ROLES,
    ENGRAM_BREW,
    ENGRAM_GO,
    ENGRAM_SETUP,
    IGNORED_IN_THE_DATA_DIRECTORY,
    MEMORY_PROMPT,
    OFFER_PROMPT,
    SESSION,
    SRC_DIR,
    TABS,
    THE_OFFER,
    add_live_tab,
    agent_less_space,
    career_ops_space,
    career_ops_space_with_a_dead_agent,
    fill_the_only_role,
    fill_the_roles,
    flat,
    live_tab,
    open_sessions_space,
    role_tab,
    run_cli,
    seed_bootstrap_file,
    seed_live,
    seeded_space,
    start_offer_run,
    team_space,
    without_prefix,
    write_agent,
    write_registry,
)
def test_init_creates_one_space_and_every_configured_tab(project):
    assert project.module.init() == 0

    state = project.read_state()
    assert len(state["spaces"]) == 1
    names = [tab["name"] for tab in state["spaces"][0]["tabs"]]
    assert names == [tab["name"] for tab in TABS]
    assert project.commands().count("space.new") == 1
    assert project.commands().count("tab.new") == 4


def test_init_starts_pi_with_its_bootstrap_file_in_every_created_tab(project):
    assert project.module.init() == 0

    for options in project.options_for("space.new") + project.options_for("tab.new"):
        argv = json.loads(options["argv"])
        assert argv[0] == "pi"
        assert argv[1] == "--skill"
        assert Path(argv[2]).is_file()          # the packaged team skill ships
        assert argv[3] == "--session-id"
        uuid.UUID(argv[4])
        reference = argv[5]
        assert reference.startswith("@.torcha/bootstrap/")
        assert (project.root / reference.lstrip("@")).is_file()


def test_init_writes_one_bootstrap_file_per_role(project):
    assert project.module.init() == 0
    for tab in TABS:
        text = project.bootstrap(tab["key"])
        assert tab["name"] in text
        assert tab["role"] in text


def test_init_renders_the_configured_mode_again_and_clears_the_record(project):
    """§2.1: `init` es el reconciliador; después de él manda `agents.json` otra vez.

    El estado que deja un relevo -- fichero en `recover`, modo grabado en la
    entrada -- se rehace desde la configuración: el fichero vuelve a `greet` y la
    marca desaparece, porque el registro se reconstruye desde la plantilla. La
    guardia de arranque acepta entonces el fichero sin que nadie la toque.
    """
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "pid": 500, "session_id": SESSION,
        "bootstrap_mode": "recover"}})
    seed_bootstrap_file(project, mode="recover")

    assert project.module.init() == 0

    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert "bootstrap_mode" not in entry
    config = project.module.load_config()
    item = next(tab for tab in config["tabs"] if tab["key"] == "orchestrator")
    assert project.bootstrap("orchestrator") == \
        project.module.bootstrap_text(item, "greet")
    snapshot = project.module.team.Snapshot(project.registry(), [], config)
    assert project.module.team.launch_plan("orchestrator", config,
                                           snapshot).stale is None


def test_init_second_run_creates_nothing_and_does_not_fail(project):
    assert project.module.init() == 0
    created = (project.commands().count("space.new"),
               project.commands().count("tab.new"))
    assert created == (1, 4)

    assert project.module.init() == 0
    assert (project.commands().count("space.new"),
            project.commands().count("tab.new")) == created
    assert len(project.read_state()["spaces"][0]["tabs"]) == len(TABS)


def test_init_focuses_only_the_first_configured_tab(project):
    assert project.module.init() == 0

    state = project.read_state()
    orchestrator = state["spaces"][0]["tabs"][0]
    selected = [options["id"] for options in project.options_for("tab.select")]
    assert selected == [orchestrator["id"]]
    spaces = [options["id"] for options in project.options_for("space.select")]
    assert spaces == [state["spaces"][0]["id"]]


def test_init_records_ids_in_the_registry(project):
    assert project.module.init() == 0

    registry = project.registry()
    assert registry["status"] == "ready"
    assert registry["error"] is None
    for tab in TABS:
        entry = registry["herdr"]["tabs"][tab["key"]]
        assert entry["tab_id"]
        assert entry["terminal_id"]
        assert entry["pane_id"]
        # `app` no longer belongs to the registry's shape: it is the claim the
        # workspace makes, and the verdict reads the foreground (S6).
        assert "app" not in entry


def test_init_waits_for_the_application_to_report_itself(project, capsys):
    project.state.write_text(json.dumps(
        {"spaces": [], "calls": [], "app_delay_default": 1}))
    project.module.time.sleep = lambda _seconds: None

    assert project.module.init() == 0

    # The report is the run's own line, not a registry entry: the registry no
    # longer records the claim. `app=pi` on stdout is `tab_app` reading the
    # listing after the wait, which is what the wait is for.
    out = capsys.readouterr().out
    assert "app=pi, pid=" in out
    assert "No application detected yet" not in out


def test_an_interview_keeps_the_focus_and_the_logs_in_this_tab(project, monkeypatch,
                                                              capsys):
    """Closing the interview's Pi must not jump away from torcha's logs."""
    (project.root / ".torcha/agents.json").unlink()
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty", lambda: True)

    def fake_interview(candidates, seen=None, say=None, fresh=False):
        (project.root / ".torcha/agents.json").write_text(json.dumps({
            "pi": {"executable": "pi", "bootstrap": "greet"},
            "tabs": [{"key": "orchestrator", "name": "Orquestador",
                      "role": "Coordinates.", "instructions": ""}]}))
        return project.module.init_module.Interview(ran=True)

    monkeypatch.setattr(project.module.init_module, "start_interview", fake_interview)

    assert project.module.init() == 0

    # La entrevista ocupó esta tab: el foco no se mueve a la del orquestador.
    assert project.options_for("space.select") == []
    assert project.options_for("tab.select") == []
    out = capsys.readouterr().out
    tid = project.registry()["herdr"]["tabs"]["orchestrator"]["tab_id"]
    assert f"Orchestrator: Orquestador ({tid})." in out
    assert "stay in this tab" in out


def test_a_configuration_with_nothing_pending_still_focuses_the_orchestrator(
        project, monkeypatch):
    """The focus is deliberate feedback for a manual run: keep it."""
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty", lambda: True)
    called = {}
    monkeypatch.setattr(project.module.init_module, "start_interview",
                        lambda candidates, seen=None, say=None:
                        called.setdefault("ran", True))

    assert project.module.init() == 0

    assert "ran" not in called
    space = project.read_state()["spaces"][0]
    selected = [options["id"] for options in project.options_for("tab.select")]
    assert selected == [space["tabs"][0]["id"]]
    assert [options["id"] for options in project.options_for("space.select")] == \
        [space["id"]]


def test_the_interview_is_decided_by_stdin_and_never_by_stdout(project, monkeypatch):
    """`torcha init | tee setup.log` still interviews (defect 5).

    The decision read both streams, so piping the log silently degraded the run
    to a single empty `orchestrator` role: the question was never asked and
    nothing said so. What may answer is stdin; stdout is only where the log goes,
    and a pipe there changes nothing a command decides.
    """
    (project.root / ".torcha/agents.json").unlink()
    project.store_credentials({"anthropic": 0})
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: False)
    asked = {}

    def fake_interview(candidates, seen=None, say=None, fresh=False):
        asked["ran"] = True
        (project.root / ".torcha/agents.json").write_text(json.dumps({
            "pi": {"executable": "pi", "bootstrap": "greet"},
            "tabs": [{"key": "orchestrator", "name": "Orquestador",
                      "role": "Coordinates.", "instructions": ""}]}))
        return project.module.init_module.Interview(ran=True)

    monkeypatch.setattr(project.module.init_module, "start_interview",
                        fake_interview)

    assert project.module.init() == 0

    assert asked.get("ran") is True


def test_the_call_up_offer_asks_when_stdout_is_a_pipe(project, monkeypatch,
                                                      capsys):
    """The offer closes tabs, so it must not be silenced by a pipe (defect 5).

    This is the second place the same decision read stdout: with the log piped
    it took the default of a question it never printed and destroyed nothing,
    while the terminal was right there to answer.
    """
    start_offer_run(project, monkeypatch, answer="1")
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: False)

    assert project.module.init() == 0

    out = without_prefix(capsys.readouterr().out)
    assert project.module.init_launch.CALL_UP_PROMPT in out
    # Y la respuesta se obedeció: la tab sin agente se cerró y se reabrió.
    assert [opts["id"] for opts in project.options_for("tab.close")]


def test_init_moves_the_orchestrator_to_the_first_position(project):
    # A space already exists with the four workers, but no orchestrator.
    workers = [dict(tab, key=tab["key"]) for tab in TABS[1:]]
    tabs = [
        {"id": f"tb{i + 2}", "name": tab["name"], "active": False, "settled": False,
         "terminals": [{"terminal": f"t{i + 2}", "pane": f"p{i + 2}",
                        "cwd": str(project.root), "app": "pi", "status": "idle"}]}
        for i, tab in enumerate(workers)
    ]
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": "proj", "folder": str(project.root),
        "active": True, "tabs": tabs,
    }], "calls": []}))

    assert project.module.init() == 0
    moves = project.options_for("tab.move")
    assert len(moves) == 1
    assert moves[0]["index"] == "1"


def test_second_run_does_not_wait_for_tabs_it_did_not_start(project):
    # Tabs that exist but never reported an application: exactly the case where
    # waiting on every configured tab would burn the whole deadline.
    tabs = [
        {"id": f"tb{i}", "name": tab["name"], "active": i == 1, "settled": False,
         "terminals": [{"terminal": f"t{i}", "pane": f"p{i}",
                        "app": None, "status": None}]}
        for i, tab in enumerate(TABS, start=1)
    ]
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": "proj", "folder": str(project.root),
        "active": True, "tabs": tabs,
    }], "calls": []}))

    assert project.module.init() == 0
    # Three reads: locate the space, re-read before creating, verify at the end.
    # Any extra read means the tool polled for tabs it never started.
    assert project.calls().count(["ls"]) == 3
    assert project.registry()["status"] == "ready"


def test_bootstrap_none_launches_pi_without_a_prompt(project):
    (project.root / ".torcha" / "agents.json").write_text(
        json.dumps({"pi": {"executable": "pi", "bootstrap": "none"}, "tabs": TABS}))

    assert project.module.init() == 0
    for options in project.options_for("space.new") + project.options_for("tab.new"):
        assert "argv" not in options


def test_bootstrap_none_does_not_await_an_application_it_never_launched(
        project, capsys):
    """Nothing is started, so nothing is awaited.

    `init` read "the mode disables the prompt" as "Pi was launched", filled the
    expected list with every tab and then printed `No application detected yet
    in: …` — a failure line for a state the configuration asked for.
    """
    (project.root / ".torcha" / "agents.json").write_text(
        json.dumps({"pi": {"executable": "pi", "bootstrap": "none"}, "tabs": TABS}))

    assert project.module.init() == 0

    captured = capsys.readouterr()
    assert "No application detected yet" not in captured.out + captured.err
    assert "no startup prompt" in captured.out


def test_bootstrap_none_never_awaits_a_tab_that_cannot_report_an_app(
        project, capsys):
    """A real `bootstrap: none` launches nothing, so no tab ever reports an app.

    The test beside this one asserts the same sentence, but its fake reports `pi`
    instantly, so the pending list is empty with or without the fix and the test
    locks nothing. This one sets the delay the fake honours: that is the state the
    trap describes, and it fails without the fix.
    """
    state = json.loads(project.state.read_text())
    state["app_delay_default"] = 50
    project.state.write_text(json.dumps(state))
    (project.root / ".torcha" / "agents.json").write_text(
        json.dumps({"pi": {"executable": "pi", "bootstrap": "none"}, "tabs": TABS}))

    assert project.module.init() == 0

    captured = capsys.readouterr()
    assert "No application detected yet" not in captured.out + captured.err
    assert "Pi started with no startup prompt" in captured.out


def test_the_setup_interview_does_not_load_the_team_skill(project, monkeypatch):
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command

        class Result:
            returncode = 0
        return Result()

    monkeypatch.setattr(project.module.init_module.subprocess, "run", fake_run)
    project.module.init_module._run_interview(Path("/tmp/x.md"), "pi")

    setup = str(project.module.init_module.SETUP_SKILL)
    assert captured["command"] == ["pi", "--skill", setup, "@/tmp/x.md"]


def test_init_writes_the_gitignore_inside_the_data_directory(project):
    """S4: the machine-local rules travel with `.torcha/`, and nothing else is ignored."""
    assert project.module.init(plain=True) == 0

    ignore = project.root / ".torcha" / ".gitignore"
    expected = "".join(f"{entry}\n" for entry in IGNORED_IN_THE_DATA_DIRECTORY)
    assert ignore.read_text() == expected
    # The shared truth and the history stay committable: a team commits those.
    assert "agents.json" not in ignore.read_text()
    assert "handoffs/" not in ignore.read_text()

    # The lines are the rules git applies, not prose in a file.
    git = shutil.which("git")
    if git is not None:
        for entry in IGNORED_IN_THE_DATA_DIRECTORY:
            ignored = subprocess.run([git, "check-ignore", "-q",
                                      f".torcha/{entry}"], cwd=project.root)
            assert ignored.returncode == 0, entry
        for entry in ("agents.json", "handoffs/"):
            kept = subprocess.run([git, "check-ignore", "-q",
                                   f".torcha/{entry}"], cwd=project.root)
            assert kept.returncode == 1, entry

    # A file that already holds exactly this content is not rewritten.
    os.utime(ignore, (1000000000, 1000000000))
    assert project.module.init(plain=True) == 0
    assert ignore.stat().st_mtime == 1000000000
    assert ignore.read_text() == expected


# --- the git precondition --------------------------------------------------


def test_init_refuses_to_run_outside_a_repository_without_a_terminal(
        project, tmp_path, monkeypatch):
    # Outside any repository: `tmp_path` is not inside the fixture's repo.
    plain = tmp_path / "outside"
    plain.mkdir()
    monkeypatch.setattr(project.module.paths, "PROJECT_DIR", plain)
    monkeypatch.setattr(project.module.paths, "TORCHA_DIR", plain / ".torcha")
    monkeypatch.setattr(project.module.paths, "CONFIG_FILE", plain / ".torcha" / "agents.json")
    monkeypatch.setattr(project.module.paths, "REGISTRY_FILE", plain / ".torcha" / "registry.json")
    monkeypatch.setattr(project.module.paths, "BOOTSTRAP_DIR", plain / ".torcha" / "bootstrap")
    monkeypatch.setattr(project.module.sys.stdin, "isatty", lambda: False)

    with pytest.raises(project.module.TorchaError,
                       match="is not a git repository"):
        project.module.init()

    # Nothing was created and Herdr was never called.
    assert not (plain / ".torcha").exists()
    assert project.calls() == []


def test_init_runs_the_git_check_before_touching_herdr(project):
    assert project.module.init() == 0
    calls = project.calls()
    assert calls and calls[0] == ["ls"]
    assert project.registry()["status"] == "ready"


def test_init_generates_the_config_from_declared_agents(project):
    (project.root / ".torcha/agents.json").unlink()
    write_agent(project.root / ".pi/agents/lead.md", "lead", "Orchestrates the team.")
    write_agent(project.root / ".pi/agents/builder.md", "builder", "Implements changes.")

    assert project.module.init() == 0

    config = json.loads((project.root / ".torcha/agents.json").read_text())
    assert [tab["key"] for tab in config["tabs"]] == ["orchestrator", "builder"]
    assert config["tabs"][0]["name"] == "Orchestrator"


def test_init_seeds_the_config_from_named_tabs_with_sessions_first(project):
    """The team in use beats the catalogue: named live tabs win, active first."""
    (project.root / ".torcha/agents.json").unlink()
    write_agent(project.root / ".pi/agents/catalogued.md", "catalogued",
                "Declared but not running.")
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": "proj", "folder": str(project.root), "active": True,
        "tabs": [
            {"id": "tb1", "name": "Orchestrator", "active": True,
             "terminals": [{"terminal": "t1", "pane": "p1",
                            "cwd": str(project.root), "app": "pi",
                            "status": "idle"}]},
            {"id": "tb2", "name": "Builder", "active": False,
             "terminals": [{"terminal": "t2", "pane": "p2",
                            "cwd": str(project.root), "app": "pi",
                            "status": "working"}]},
            {"id": "tb3", "name": "Idle", "active": False,
             "terminals": [{"terminal": "t3", "pane": "p3",
                            "cwd": str(project.root), "app": None,
                            "status": None}]},
        ],
    }], "calls": []}))

    assert project.module.init() == 0

    config = json.loads((project.root / ".torcha/agents.json").read_text())
    assert [tab["name"] for tab in config["tabs"]] == ["Orchestrator", "Builder", "Idle"]
    # Nothing was created: the named live tabs were reused.
    assert project.commands().count("tab.new") == 0


def test_init_reuses_a_live_orchestrator_named_lead(project):
    """Role names in the config must not duplicate a live tab called "Lead"."""
    (project.root / ".torcha/agents.json").unlink()
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": "proj", "folder": str(project.root), "active": True,
        "tabs": [{"id": "tb1", "name": "Lead", "active": True,
                  "terminals": [{"terminal": "t1", "pane": "p1",
                                 "cwd": str(project.root), "app": "pi",
                                 "status": "idle"}]}],
    }], "calls": []}))

    assert project.module.init() == 0

    config = json.loads((project.root / ".torcha/agents.json").read_text())
    assert config["tabs"][0]["name"] == "Orchestrator"
    assert project.commands().count("tab.new") == 0
    assert project.commands().count("space.new") == 0


# --- the tab a role already has, found by identity --------------------------

# The smallest team that can show one role's own tab: a coordinator, as the
# loader requires, and the worker the drift is about.
SMALL_TEAM = [
    {"key": "orchestrator", "name": "Orquestador", "role": "Coordina.",
     "instructions": "- Reparte el trabajo."},
    {"key": "worker_1", "name": "Worker 1", "role": "Investiga.",
     "instructions": "- Investiga y reporta."},
]


def small_team(project):
    """Write `agents.json` for the smallest team one changed name can divide."""
    (project.root / ".torcha/agents.json").write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "tabs": SMALL_TEAM}))


def space_of_this_project(project, tabs):
    """The live space of this project, holding exactly these tabs.

    The folder is the project's own: a space under another folder is a fresh
    workspace to `init`, and a test about matching a role's tab must not measure
    that instead.
    """
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": project.root.name, "folder": str(project.root),
        "active": True, "tabs": tabs}], "calls": []}))


def recorded_role(tab_id_value, name, terminal, pid=None):
    """A registry entry that records which tab a role lives in."""
    return {"name": name, "tab_id": tab_id_value, "terminal_id": terminal,
            "pane_id": "p-" + terminal, "pid": pid, "session_id": None}


def test_init_reuses_the_tab_a_rename_left_under_the_old_name(project):
    """The registry records a tab's identity: a name change must not duplicate it.

    Nothing torcha runs renames a tab in Herdr any more: the name lives in
    `agents.json` and a human changes it there, or in Herdr by hand. The
    configured name is then not the one on screen, and matching by it alone
    missed the tab and created a second one beside it, for a role that already
    had its own. The recorded id is what answers instead.
    """
    small_team(project)
    write_registry(project, tabs={
        "orchestrator": recorded_role("tb-01", "Orquestador", "t-01", 500),
        "worker_1": recorded_role("tb-02", "Renamed", "t-02", 501)})
    folder = str(project.root)
    space_of_this_project(project, [role_tab(1, "Orquestador", folder),
                                    role_tab(2, "Renamed", folder)])

    assert project.module.init(plain=True) == 0

    assert project.options_for("tab.new") == []
    assert project.registry()["herdr"]["tabs"]["worker_1"]["tab_id"] == "tb-02"


def test_init_falls_back_to_the_name_when_the_recorded_tab_is_gone(project):
    """An id whose tab no longer exists is a fact, not an error: the name decides."""
    small_team(project)
    write_registry(project, tabs={
        "orchestrator": recorded_role("tb-01", "Orquestador", "t-01", 500),
        "worker_1": recorded_role("tb-gone", "Worker 1", "t-gone", 501)})
    folder = str(project.root)
    space_of_this_project(project, [role_tab(1, "Orquestador", folder),
                                    role_tab(2, "Worker 1", folder)])

    assert project.module.init(plain=True) == 0

    assert project.options_for("tab.new") == []
    assert project.registry()["herdr"]["tabs"]["worker_1"]["tab_id"] == "tb-02"


def test_a_recorded_tab_id_another_role_claimed_is_not_stolen(project):
    """`claimed` wins over identity: one tab is never two roles' answer."""
    small_team(project)
    write_registry(project, tabs={
        "orchestrator": recorded_role("tb-01", "Orquestador", "t-01", 500),
        # El registro del worker apunta a la tab del orquestador: una identidad
        # ya tomada no puede servir para el segundo rol.
        "worker_1": recorded_role("tb-01", "Worker 1", "t-01", 500)})
    folder = str(project.root)
    space_of_this_project(project, [role_tab(1, "Orquestador", folder),
                                    role_tab(2, "Worker 1", folder)])

    assert project.module.init(plain=True) == 0

    assert project.options_for("tab.new") == []
    tabs = project.registry()["herdr"]["tabs"]
    assert tabs["orchestrator"]["tab_id"] == "tb-01"
    assert tabs["worker_1"]["tab_id"] == "tb-02"


def test_a_project_with_no_registry_matches_tabs_by_name_as_before(project):
    """A fresh project has no identity to offer: the name rules still decide."""
    folder = str(project.root)
    space_of_this_project(project, [role_tab(1, "Orquestador", folder)])

    assert project.module.init(plain=True) == 0

    assert [opts["name"] for opts in project.options_for("tab.new")] == \
        ["Worker 1", "Worker 2", "Worker 3", "Worker 4"]
    assert project.registry()["herdr"]["tabs"]["orchestrator"]["tab_id"] == \
        "tb-01"


def test_created_tabs_record_their_session_id_and_adopted_ones_do_not(project):
    project.state.write_text(json.dumps({"spaces": [
        seeded_space("sp01", "proj", "/wrong", str(project.root), "t01")],
        "calls": []}))

    assert project.module.init() == 0

    tabs = project.registry()["herdr"]["tabs"]
    assert tabs["orchestrator"]["session_id"] is None      # adoptada, no creada
    worker = tabs["worker_1"]["session_id"]
    uuid.UUID(worker)                                      # es un uuid
    argv = json.loads(project.options_for("tab.new")[0]["argv"])
    # el mismo que se lanzó
    assert argv[argv.index("--session-id") + 1] == worker


def test_init_records_the_pid_of_each_terminal(project):
    assert project.module.init() == 0

    pids = [project.registry()["herdr"]["tabs"][tab["key"]]["pid"] for tab in TABS]
    assert all(isinstance(pid, int) for pid in pids)
    assert len(set(pids)) == len(pids)


def test_a_tab_without_an_agent_records_no_pid(project):
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": "proj", "folder": str(project.root), "active": True,
        "tabs": [{"id": "tb1", "name": "Orquestador", "active": True,
                  "terminals": [{"terminal": "t1", "pane": "p1",
                                 "cwd": str(project.root), "app": None,
                                 "status": None, "pid": 4242}]}],
    }], "calls": []}))

    assert project.module.init() == 0

    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert "app" not in entry
    assert entry["pid"] is None


def test_a_pid_is_recorded_only_when_the_foreground_runs_the_executable(project):
    """T2's rule, not the claim: the recorded pid follows the foreground.

    A tab can report `app: pi` over a shell, which is exactly what tabcabin
    showed. The claim used to decide whether a pid was worth recording; now the
    predicate the verdict uses decides, so a claim with no agent behind it
    records no pid.
    """
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": "proj", "folder": str(project.root), "active": True,
        "tabs": [{"id": "tb1", "name": "Orquestador", "active": True,
                  "terminals": [{"terminal": "t1", "pane": "p1",
                                 "cwd": str(project.root), "app": "pi",
                                 "status": None, "pid": 4242,
                                 "fg_argv": ["/usr/bin/bash"]}]}],
    }], "calls": []}))

    assert project.module.init() == 0

    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["terminal_id"] == "t1"
    assert entry["pid"] is None


# --- guided init: the interview runs as a child -----------------------------


def test_the_interview_prompt_carries_the_skeleton_keys(project):
    # Contract lint on the artefact: it proves the prompt says this, not that an
    # agent reads it and follows it. Do not count it as behavioural coverage.
    skeleton = [{"key": "orchestrator", "name": "Orquestador"},
                {"key": "revisor", "name": "Revisor"}]
    payload = {"space": "proj", "tabs": [
        {"tab_id": "tb1", "terminal_id": "t1", "name": "Revisor",
         "app": "pi", "status": "done"},
        {"tab_id": "tb2", "terminal_id": "t2", "name": "Orquestador",
         "app": "pi", "status": "idle"},
    ]}
    text = project.module.init_module._interview_prompt(skeleton, payload)
    assert "`orchestrator`" in text and "`revisor`" in text
    assert "`tb2`" in text and "`t2`" in text
    assert "Do not touch keys, names or order" in text
    # El procedimiento ya no vive aquí: vive en la skill.
    assert "intercom list-cwd" not in text


def test_the_interview_prompt_covers_only_the_pending_roles(project, monkeypatch):
    """career-ops: one empty role among five written ones must be the whole list."""
    (project.root / ".torcha/agents.json").write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "tabs": [{"key": "orchestrator", "name": "Orquestador",
                  "role": "Coordinates the team.", "instructions": "- a"},
                 {"key": "coach", "name": "Coach",
                  "role": "", "instructions": ""}]}))
    folder = str(project.root)
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": "proj", "folder": folder, "active": True,
        "tabs": [role_tab(1, "Orquestador", folder),
                 role_tab(2, "Coach", folder)]}], "calls": []}))
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)

    project.module.init_module.start_interview([])

    text = (project.root / ".torcha/interview.md").read_text()
    # El sujeto de la entrevista es la única role pendiente, y se dice cuál es.
    assert "The interview covers only these roles, which are still empty: `coach`." \
        in text
    assert "already written by their agents" in text
    assert "touch or rewrite them" in text
    # Y no se afirma que todas estén vacías, porque no lo están.
    assert "Every `role` and `instructions` is empty" not in text


def test_a_role_is_pending_while_either_field_is_empty(project):
    """S13: `initial_tabs` and `init --discover` leave `role` set and `instructions` empty."""
    (project.root / ".torcha/agents.json").write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "tabs": [{"key": "orchestrator", "name": "Orquestador",
                  "role": "Not declared in the repository; describe it.",
                  "instructions": ""},
                 {"key": "coach", "name": "Coach",
                  "role": "Coaches the team.", "instructions": "- a"},
                 {"key": "auditor", "name": "Auditor",
                  "role": "Audits the work."}]}))

    pending = project.module.init_module.unfilled_roles()

    # El texto del placeholder no decide nada: decide que falte un campo.
    assert pending == ["orchestrator", "auditor"]
    # Y `init` la trata como pendiente: no aplica una configuración a medias.
    assert project.module.init(plain=True) == 1


def test_the_interview_names_the_field_a_pending_role_still_needs(project):
    """A role with `role` written is asked for its instructions, not for itself."""
    skeleton = [
        {"key": "orchestrator", "name": "Orquestador",
         "role": "Coordinates the team.", "instructions": "- a"},
        {"key": "coach", "name": "Coach",
         "role": "Coaches the team.", "instructions": ""},
    ]
    payload = {"space": "proj", "tabs": []}

    text = project.module.init_module._interview_prompt(skeleton, payload)

    assert "The interview covers only these roles, which are still empty: `coach`." \
        in text
    # Se dice qué campo falta, y no se pide describir desde cero una role escrita.
    assert "- `coach`: `instructions` is empty; `role` is filled and must not " \
        "be rewritten." in text
    assert "`coach`: `role` and `instructions` are both empty" not in text
    # La role pendiente no se anuncia como escrita; la escrita sigue protegida.
    assert "Every `role` and `instructions` is empty" not in text
    assert "already written by their agents" in text


def test_a_written_team_needs_no_interview_and_a_seed_keeps_its_wording(
        project, monkeypatch):
    """S13 leaves both ends alone: nothing pending, and a first-time seed."""
    (project.root / ".torcha/agents.json").write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "tabs": [{"key": "orchestrator", "name": "Orquestador",
                  "role": "Coordinates the team.", "instructions": "- a"},
                 {"key": "coach", "name": "Coach",
                  "role": "Coaches the team.", "instructions": "- b"}]}))
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty", lambda: True)
    called = {}
    monkeypatch.setattr(project.module.init_module, "start_interview",
                        lambda candidates, seen=None, say=None:
                        called.setdefault("ran", True))

    assert project.module.init_module.unfilled_roles() == []
    assert project.module.init() == 0
    assert "ran" not in called

    seed = [{"key": "orchestrator", "name": "Orquestador",
             "role": "", "instructions": ""},
            {"key": "revisor", "name": "Revisor",
             "role": "", "instructions": ""}]
    text = project.module.init_module._interview_prompt(
        seed, {"space": "proj", "tabs": []})

    assert "Every `role` and `instructions` is empty. Fill them from what each " \
        "agent" in text
    assert "What is still empty, per role:" not in text


def test_a_first_time_seed_keeps_the_original_interview_wording(project):
    skeleton = [{"key": "orchestrator", "name": "Orquestador", "role": ""},
                {"key": "revisor", "name": "Revisor", "role": ""}]
    payload = {"space": "proj", "tabs": []}

    text = project.module.init_module._interview_prompt(skeleton, payload)

    assert "Every `role` and `instructions` is empty. Fill them from what each \
agent" in text
    assert "already written by their agents" not in text





def test_run_interview_loads_the_packaged_skill(project, monkeypatch):
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command

        class Result:
            returncode = 0
        return Result()

    monkeypatch.setattr(project.module.init_module.subprocess, "run", fake_run)
    project.module.init_module._run_interview(Path("/tmp/x.md"), "pi")

    assert "--skill" in captured["command"]
    assert any(str(part).endswith("setup/SKILL.md")
               for part in captured["command"])


def test_start_interview_writes_the_skeleton_before_launching(project, monkeypatch):
    (project.root / ".torcha/agents.json").unlink()
    project.state.write_text(json.dumps({"spaces": [
        seeded_space("sp01", "proj", "/wrong", str(project.root), "t01")],
        "calls": []}))
    # `start_interview` comprueba que el ejecutable existe: sin este stub el
    # test depende de que `pi` esté instalado en la máquina que lo ejecuta.
    monkeypatch.setattr(shutil, "which", lambda exe: f"/usr/bin/{exe}")
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)

    report = project.module.init_module.start_interview([])

    # La entrevista sí tomó esta tab, pero no rellenó ninguna role.
    assert report.ran is True
    assert report.pending == ("orchestrator",)
    config = json.loads((project.root / ".torcha/agents.json").read_text())
    assert config["tabs"][0]["key"] == "orchestrator"
    assert config["tabs"][0]["name"] == "Orquestador"
    assert config["tabs"][0]["role"] == ""


def test_an_unfinished_interview_blocks_init(project):
    (project.root / ".torcha/agents.json").write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "tabs": [{"key": "orchestrator", "name": "Orquestador",
                  "role": "", "instructions": ""}]}))

    assert project.module.init(plain=True) == 1


def test_init_opens_the_interview_when_live_tabs_exist(project, monkeypatch):
    (project.root / ".torcha/agents.json").unlink()
    project.state.write_text(json.dumps({"spaces": [
        seeded_space("sp01", "proj", "/wrong", str(project.root), "t01")],
        "calls": []}))
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty", lambda: True)

    called = {}

    def fake_interview(candidates, seen=None, say=None, fresh=False):
        called["ran"] = True
        (project.root / ".torcha/agents.json").write_text(json.dumps({
            "pi": {"executable": "pi", "bootstrap": "greet"},
            "tabs": [{"key": "orchestrator", "name": "Orquestador",
                      "role": "Coordinates from the interview."}]}))
        return project.module.init_module.Interview(ran=True)

    monkeypatch.setattr(project.module.init_module, "start_interview", fake_interview)

    assert project.module.init() == 0
    assert called.get("ran") is True
    config = json.loads((project.root / ".torcha/agents.json").read_text())
    assert config["tabs"][0]["role"] == "Coordinates from the interview."


def test_init_skips_the_interview_with_plain(project, monkeypatch):
    (project.root / ".torcha/agents.json").unlink()
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: True)
    called = {}
    monkeypatch.setattr(project.module.init_module, "start_interview",
                        lambda candidates, seen=None, say=None:
                        called.setdefault("ran", True))

    assert project.module.init(plain=True) == 0
    assert "ran" not in called
    assert (project.root / ".torcha/agents.json").exists()


def test_init_skips_the_interview_without_a_tty(project, monkeypatch):
    (project.root / ".torcha/agents.json").unlink()
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: False)
    called = {}
    monkeypatch.setattr(project.module.init_module, "start_interview",
                        lambda candidates, seen=None, say=None:
                        called.setdefault("ran", True))

    assert project.module.init() == 0
    assert "ran" not in called


def test_a_new_project_interviews_instead_of_writing_a_team(project, monkeypatch):
    """S1: no agents.json means an interview, never a team chosen by torcha."""
    (project.root / ".torcha/agents.json").unlink()
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty", lambda: True)
    called = {}

    def fake_interview(candidates, seen=None, say=None, fresh=False):
        called["ran"] = True
        return project.module.init_module.Interview(ran=True)

    monkeypatch.setattr(project.module.init_module, "start_interview", fake_interview)

    assert project.module.init() == 0
    assert called.get("ran") is True
    # La entrevista no escribió equipo: el run no inventa workers por su cuenta.
    config = json.loads((project.root / ".torcha/agents.json").read_text())
    assert [tab["key"] for tab in config["tabs"]] == ["orchestrator"]
    assert project.options_for("tab.new") == []


def test_a_new_project_announces_the_team_nobody_chose(project, capsys):
    """S1: the fallback is stated, so no team appears without a reason."""
    (project.root / ".torcha/agents.json").unlink()

    assert project.module.init(plain=True) == 0

    out = capsys.readouterr().out
    assert "a single role (no team was chosen)" in out
    assert "Worker" not in out


def test_the_greenfield_interview_hands_the_team_to_the_session(project, monkeypatch):
    """The interview opens with no skeleton at all: that is its whole job here."""
    (project.root / ".torcha/agents.json").unlink()
    monkeypatch.setattr(shutil, "which", lambda exe: f"/usr/bin/{exe}")
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)

    report = project.module.init_module.start_interview([])

    assert report.ran is True
    assert not (project.root / ".torcha/agents.json").exists()
    text = (project.root / ".torcha/interview.md").read_text()
    assert "does not exist yet: this session decides" in text


def test_the_greenfield_interview_lists_each_template_with_its_role_count(
        project, monkeypatch):
    """S2: the name and how many tabs carry roles, read from the file itself."""
    (project.root / ".torcha/agents.json").unlink()
    monkeypatch.setattr(shutil, "which", lambda exe: f"/usr/bin/{exe}")
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)

    project.module.init_module.start_interview([])

    text = (project.root / ".torcha/interview.md").read_text()
    shipped = project.module.templates.load("software-team")
    assert f"| software-team | {len(shipped['tabs'])} |" in text
    assert str(project.module.templates.TEMPLATES_DIR) in text
    # El header que la sesión escribe sale de la configuración, no de su memoria.
    assert '"max_tabs": 10' in text
    assert '"max_handoffs": 5' in text


def test_the_greenfield_interview_offers_one_role_or_several_tabs(project,
                                                                  monkeypatch):
    """S6: both shapes are named, with the single one spelled out."""
    (project.root / ".torcha/agents.json").unlink()
    monkeypatch.setattr(shutil, "which", lambda exe: f"/usr/bin/{exe}")
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)

    project.module.init_module.start_interview([])

    text = (project.root / ".torcha/interview.md").read_text()
    assert "| several roles | one per role |" in text
    assert "| one role | `orchestrator` alone |" in text
    assert "coordination and handoffs, no workers" in text


def test_init_asks_before_starting_pi_in_the_tabs_it_creates(project, monkeypatch,
                                                             capsys):
    """S3: the sessions are an option, not something that happens to the human."""
    project.answers[:] = ["2"]
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty", lambda: True)

    assert project.module.init() == 0

    out = capsys.readouterr().out
    assert "Five tabs are about to be created" in out
    assert "1) Start Pi in them now (default)" in out
    assert "Create them without Pi" in out
    assert "Run 'torcha start' to open their sessions." in out
    assert project.options_for("space.new")[0].get("argv") is None
    assert [opts.get("argv") for opts in project.options_for("tab.new")] == [None] * 4
    assert project.registry()["herdr"]["tabs"]["orchestrator"]["session_id"] is None


def test_enter_starts_pi_in_the_tabs_it_creates(project, monkeypatch):
    """The default answer builds the working team, and it is still an answer."""
    project.answers.clear()
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty", lambda: True)

    assert project.module.init() == 0

    assert "argv" in project.options_for("space.new")[0]
    assert all("argv" in opts for opts in project.options_for("tab.new"))


def test_plain_init_never_asks_about_starting_pi(project, monkeypatch, capsys):
    """S3: `--plain` means "do not ask"; it cannot open the start-Pi question."""
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty", lambda: True)
    project.answers[:] = ["2"]

    assert project.module.init(plain=True) == 0

    out = capsys.readouterr().out
    assert "are about to be created" not in out
    assert project.answers == ["2"]
    assert all("argv" in opts for opts in project.options_for("tab.new"))


def test_the_start_pi_offer_covers_a_recovered_space(project, monkeypatch, capsys):
    """S3: in a space `init` recovers, the offer names the tabs it will create."""
    project.state.write_text(json.dumps({"spaces": [
        seeded_space("sp01", "proj", str(project.root), str(project.root), "t01")],
        "calls": []}))
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty", lambda: True)
    project.answers[:] = ["2"]

    assert project.module.init() == 0

    out = capsys.readouterr().out
    assert "Four tabs are about to be created" in out
    assert [o.get("argv") for o in project.options_for("tab.new")] == [None] * 4
    assert project.registry()["herdr"]["tabs"]["worker_1"]["session_id"] is None


def test_a_closed_stdin_does_not_abort_the_start_offer(project, monkeypatch):
    """S3: a terminal that answers EOF is not an error; the run keeps exit 0."""
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty", lambda: True)

    def eof():
        raise EOFError()

    monkeypatch.setattr(project.module.preflight, "ask", eof)

    assert project.module.init() == 0


def test_a_closed_stdin_does_not_abort_the_call_up_offer(project, monkeypatch,
                                                         capsys):
    """The offer that restarts agents: Ctrl-D means "later", not an abort."""
    (project.root / ".torcha/agents.json").write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "tabs": [{"key": "orchestrator", "name": "Orquestador", "role": "",
                  "instructions": ""}]}))
    project.state.write_text(json.dumps({"spaces": [
        seeded_space("sp01", "proj", str(project.root), str(project.root),
                     "t01", app=None)], "calls": []}))
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr(shutil, "which", lambda exe: f"/usr/bin/{exe}")
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)

    def eof():
        raise EOFError()

    monkeypatch.setattr(project.module.preflight, "ask", eof)

    # La entrevista no rellena la role: el run se niega a aplicar, que es el
    # camino documentado. Lo que se comprueba es que llega ahí en vez de morir
    # con la excepción del terminal cerrado.
    assert project.module.init() == 1
    assert "One tab is named but has no agent running" in capsys.readouterr().out
    assert "close" not in project.commands()


def test_a_closed_stdin_does_not_abort_the_memory_offer(project, monkeypatch):
    """The Engram offer: Ctrl-D is Manual, not an empty error and exit 1."""
    project.mcp_file.unlink()
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty", lambda: True)

    def eof():
        raise EOFError()

    monkeypatch.setattr(project.module.preflight, "ask", eof)

    assert project.module.init() == 0


def test_a_failed_interview_refuses_to_apply(project, monkeypatch):
    (project.root / ".torcha/agents.json").unlink()
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty", lambda: True)

    def fake_interview(candidates, seen=None, say=None, fresh=False):
        (project.root / ".torcha/agents.json").write_text(json.dumps({
            "pi": {"executable": "pi", "bootstrap": "greet"},
            "tabs": [{"key": "orchestrator", "name": "Orquestador",
                      "role": "", "instructions": ""}]}))
        return project.module.init_module.Interview(
            ran=True, pending=("orchestrator",))

    monkeypatch.setattr(project.module.init_module, "start_interview", fake_interview)

    assert project.module.init() == 1
    assert project.registry if False else True


def test_init_warns_when_launched_inside_a_team_tab(project, monkeypatch, capsys):
    (project.root / ".torcha/agents.json").unlink()
    project.state.write_text(json.dumps({"spaces": [
        seeded_space("sp01", "proj", "/wrong", str(project.root), "t01")],
        "calls": []}))
    monkeypatch.setattr(project.module.init_module, "_own_tab",
                        lambda: {"id": "tb-sp01", "name": "Orquestador"})
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)

    project.module.init_module.start_interview([])

    assert "with the same label" in capsys.readouterr().err


def test_a_loose_tab_in_the_space_is_not_a_team_tab(project, monkeypatch, capsys):
    """La tab desde la que se lanza init no es un rol: no avisa y se renombra."""
    (project.root / ".torcha/agents.json").unlink()
    project.state.write_text(json.dumps({"spaces": [
        seeded_space("sp01", "proj", "/wrong", str(project.root), "t01")],
        "calls": []}))
    monkeypatch.setattr(project.module.init_module, "_own_tab",
                        lambda: {"id": "tb-loose", "name": "6"})
    # `start_interview` comprueba que el ejecutable existe: sin este stub el
    # test depende de que `pi` esté instalado en la máquina que lo ejecuta.
    monkeypatch.setattr(shutil, "which", lambda exe: f"/usr/bin/{exe}")
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)

    project.module.init_module.start_interview([])

    assert "with the same label" not in capsys.readouterr().err
    renames = project.options_for("tab.rename")
    assert renames and renames[0]["id"] == "tb-loose"
    assert renames[0]["name"] == "Torcha"


# --- session ids collected by the interview ---------------------------------


def test_the_interview_session_ids_reach_an_adopted_tab(project):
    """A tab init creates gets its own id; one it adopts gets the interviewed one."""
    sid = "11111111-1111-4111-8111-111111111111"
    proposals = project.root / ".torcha" / "proposals"
    proposals.mkdir(parents=True)
    (proposals / "sessions.json").write_text(json.dumps({"orchestrator": sid}))
    project.state.write_text(json.dumps({"spaces": [
        seeded_space("sp01", "proj", "/wrong", str(project.root), "t01")],
        "calls": []}))

    assert project.module.init(plain=True) == 0

    tabs = project.registry()["herdr"]["tabs"]
    assert tabs["orchestrator"]["session_id"] == sid        # adoptada
    assert tabs["worker_1"]["session_id"] != sid            # creada por init


def test_a_created_tab_keeps_its_own_session_id(project):
    sid = "22222222-2222-4222-8222-222222222222"
    proposals = project.root / ".torcha" / "proposals"
    proposals.mkdir(parents=True)
    (proposals / "sessions.json").write_text(json.dumps({"worker_1": sid}))
    project.state.write_text(json.dumps({"spaces": [], "calls": []}))

    assert project.module.init(plain=True) == 0
    assert project.registry()["herdr"]["tabs"]["worker_1"]["session_id"] != sid


def test_ids_written_during_the_interview_are_read_afterwards(project, monkeypatch):
    """The proposals file does not exist until the interview writes it."""
    sid = "33333333-3333-4333-8333-333333333333"
    (project.root / ".torcha/agents.json").unlink()
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty", lambda: True)

    def fake_interview(candidates, seen=None, say=None, fresh=False):
        (project.root / ".torcha/agents.json").write_text(json.dumps({
            "pi": {"executable": "pi", "bootstrap": "greet"},
            "tabs": [{"key": "orchestrator", "name": "Orquestador",
                      "role": "Coordinates.", "instructions": ""}]}))
        proposals = project.root / ".torcha" / "proposals"
        proposals.mkdir(parents=True, exist_ok=True)
        (proposals / "sessions.json").write_text(json.dumps({"orchestrator": sid}))
        return project.module.init_module.Interview(ran=True)

    monkeypatch.setattr(project.module.init_module, "start_interview", fake_interview)
    project.state.write_text(json.dumps({"spaces": [
        seeded_space("sp01", "proj", "/wrong", str(project.root), "t01")],
        "calls": []}))

    assert project.module.init() == 0
    assert project.registry()["herdr"]["tabs"]["orchestrator"]["session_id"] == sid


def test_an_invalid_session_id_is_ignored_not_used(project):
    proposals = project.root / ".torcha" / "proposals"
    proposals.mkdir(parents=True)
    (proposals / "sessions.json").write_text(json.dumps({"orchestrator": "no-soy-un-uuid"}))
    project.state.write_text(json.dumps({"spaces": [
        seeded_space("sp01", "proj", "/wrong", str(project.root), "t01")],
        "calls": []}))

    assert project.module.init(plain=True) == 0
    assert project.registry()["herdr"]["tabs"]["orchestrator"]["session_id"] is None


def test_the_skill_asks_for_the_session_id(project):
    text = project.module.init_module.SETUP_SKILL.read_text(encoding="utf-8")
    assert "PI_SESSION_ID" in text
    assert "proposals/sessions.json" in text
    assert "an invented id would make `torcha start` resume" in text


# --- naming the setup tab ---------------------------------------------------


def test_the_setup_tab_is_renamed_when_it_is_not_a_team_tab(project):
    seed_live(project, [live_tab("tb-team", "Orquestador", "t01", pid=500)])

    project.module.init_module._mark_setup_tab(
        {"id": "tb-setup", "name": "1"}, {"tb-team"})

    renames = project.options_for("tab.rename")
    assert renames and renames[0]["id"] == "tb-setup"
    assert renames[0]["name"] == "Torcha"


def test_a_team_tab_is_never_renamed(project):
    seed_live(project, [live_tab("tb-team", "Orquestador", "t01", pid=500)])

    project.module.init_module._mark_setup_tab(
        {"id": "tb-team", "name": "Orquestador"}, {"tb-team"})

    assert project.options_for("tab.rename") == []


def test_an_unidentifiable_terminal_is_left_alone(project):
    seed_live(project, [])
    project.module.init_module._mark_setup_tab(None, set())
    assert project.options_for("tab.rename") == []


def test_the_old_setup_tab_name_is_still_the_setup_tab(project):
    """Un tab `Agentorch` que dejó una entrevista anterior sigue sin ser un rol."""
    live = project.module.live

    def tab(name):
        return live.LiveTab(name=name, app="pi", status=None, active=False,
                            renamed=True, candidate=None)

    assert live.is_setup_tab(tab("Torcha"))
    assert live.is_setup_tab(tab("Agentorch"))
    assert live.role_tabs([tab("Agentorch")]) == []
    assert [item.name for item in live.role_tabs([tab("Agentorch"), tab("Worker 1")])] \
        == ["Worker 1"]


# --- language rules in the setup skill -------------------------------------


def test_the_setup_skill_separates_artifact_and_conversation_language(project):
    text = project.module.init_module.SETUP_SKILL.read_text(encoding="utf-8")
    assert "Artifacts are English" in text
    assert "the human's language" in text
    # La comprobación pedida: el idioma de los agentes decide el de la charla.
    assert "What the agents answered in" in text
    assert "before your first message to the human" in text


def test_the_skill_sample_question_is_not_in_spanish(project):
    text = project.module.init_module.SETUP_SKILL.read_text(encoding="utf-8")
    assert "Soy el asistente de configuración" not in text
    assert "translated into the language of the conversation" in text


# --- which space belongs to the project -------------------------------------


def test_init_matches_by_terminal_cwd_not_by_the_folder_field(project):
    """The real case: a space claims this folder but its terminal is elsewhere."""
    project.state.write_text(json.dumps({"spaces": [
        seeded_space("sp01", "other", str(project.root), "/somewhere/else", "t01"),
        seeded_space("sp02", "proj", "/wrong/folder", str(project.root), "t02"),
    ], "calls": []}))

    assert project.module.init() == 0
    assert project.commands().count("space.new") == 0
    assert project.registry()["herdr"]["space_id"] == "sp02"


def test_init_ignores_a_space_whose_folder_matches_but_terminals_do_not(project):
    project.state.write_text(json.dumps({"spaces": [
        seeded_space("sp01", "other", str(project.root), "/somewhere/else", "t01"),
    ], "calls": []}))

    assert project.module.init() == 0
    assert project.commands().count("space.new") == 1


def test_init_accepts_a_terminal_inside_the_project(project):
    sub = project.root / "pkg"
    sub.mkdir()
    project.state.write_text(json.dumps({"spaces": [
        seeded_space("sp01", "proj", "/wrong", str(sub), "t01"),
    ], "calls": []}))

    assert project.module.init() == 0
    assert project.commands().count("space.new") == 0
    assert project.registry()["herdr"]["space_id"] == "sp01"


def test_an_exact_match_wins_over_a_subfolder_match(project):
    sub = project.root / "pkg"
    sub.mkdir()
    project.state.write_text(json.dumps({"spaces": [
        seeded_space("sp01", "sub", "/wrong", str(sub), "t01"),
        seeded_space("sp02", "exact", "/wrong", str(project.root), "t02"),
    ], "calls": []}))

    assert project.module.init() == 0
    assert project.registry()["herdr"]["space_id"] == "sp02"


def test_init_fails_when_herdr_core_is_missing(project, monkeypatch):
    """No herdr-core means no reliable folder, so it refuses instead of guessing."""
    monkeypatch.setattr(project.module.herdr, "which",
                        lambda name: None if name == "hc" else "/usr/bin/" + name)
    with pytest.raises(project.module.TorchaError, match="herdr-core"):
        project.module.herdr.terminal_folders()


def test_init_reports_a_missing_herdr_core(project, monkeypatch):
    monkeypatch.setattr(project.module.herdr, "which",
                        lambda name: None if name == "hc" else "/usr/bin/" + name)
    project.state.write_text(json.dumps({"spaces": [], "calls": []}))

    assert project.module.init() == 1
    assert project.commands().count("space.new") == 0


def test_init_starts_the_core_and_retries_when_it_does_not_answer(project):
    project.state.write_text(json.dumps({
        "spaces": [seeded_space("sp01", "proj", "/wrong", str(project.root), "t01")],
        "calls": [], "hc_down": True,
    }))

    assert project.module.init() == 0

    calls = project.read_state().get("hc_calls", [])
    assert ["server", "start"] in calls
    assert project.registry()["herdr"]["space_id"] == "sp01"


def test_init_reports_when_the_core_cannot_be_started(project):
    project.state.write_text(json.dumps({
        "spaces": [], "calls": [], "hc_down": True, "hc_start_fails": True,
    }))

    assert project.module.init() == 1
    assert project.commands().count("space.new") == 0


def test_a_space_without_live_terminals_does_not_match(project):
    """A space whose terminals are gone cannot be placed, so it is not adopted."""
    space = seeded_space("sp01", "proj", str(project.root), None, "t01", app=None)
    project.state.write_text(json.dumps({"spaces": [space], "calls": []}))

    assert project.module.init() == 0
    assert project.commands().count("space.new") == 1


def test_a_failed_init_keeps_the_previous_registry(project):
    registry_file = project.root / ".torcha" / "registry.json"
    registry_file.write_text(json.dumps({"herdr": {"space_id": "sp-old"}}))
    project.state.write_text(json.dumps({"spaces": [
        seeded_space("sp01", "a", str(project.root), str(project.root), "t01"),
        seeded_space("sp02", "b", str(project.root), str(project.root), "t02"),
    ], "calls": []}))

    assert project.module.init() == 1
    assert json.loads(registry_file.read_text())["herdr"]["space_id"] == "sp-old"


# --- the team limit and the tabs that are not roles -------------------------


def test_the_skeleton_lists_every_named_role_and_never_the_setup_tab(project, monkeypatch):
    """career-ops: six named roles with an agent, the setup tab and an unused "7"."""
    (project.root / ".torcha/agents.json").unlink()
    project.state.write_text(json.dumps(
        {"spaces": [career_ops_space(str(project.root))], "calls": []}))
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)

    project.module.init_module.start_interview([])

    tabs = json.loads((project.root / ".torcha/agents.json").read_text())["tabs"]
    assert [tab["name"] for tab in tabs] == CAREER_OPS_ROLES
    assert tabs[0]["key"] == "orchestrator"
    assert tabs[-1]["key"] == "coach"


def test_the_proposal_lists_every_named_role_and_never_the_setup_tab(project, capsys):
    project.state.write_text(json.dumps(
        {"spaces": [career_ops_space(str(project.root))], "calls": []}))

    assert project.module.init(discover=True, live=True) == 0

    proposed = json.loads(capsys.readouterr().out)["tabs"]
    assert [tab["name"] for tab in proposed] == \
        ["Orchestrator"] + CAREER_OPS_ROLES[1:]
    assert "Torcha" not in [tab["name"] for tab in proposed]


def test_the_tab_running_the_interview_is_never_a_role(project, monkeypatch):
    (project.root / ".torcha/agents.json").unlink()
    folder = str(project.root)
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": "proj", "folder": folder, "active": True,
        "tabs": [role_tab(1, "Senior Orchestrator", folder),
                 role_tab(2, "Scout", folder),
                 role_tab(3, "Scratch", folder)]}], "calls": []}))
    monkeypatch.setattr(project.module.init_module, "_own_tab",
                        lambda: {"id": "tb-03", "name": "Scratch"})
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)

    project.module.init_module.start_interview([])

    tabs = json.loads((project.root / ".torcha/agents.json").read_text())["tabs"]
    assert [tab["name"] for tab in tabs] == ["Senior Orchestrator", "Scout"]


def test_the_skeleton_takes_every_named_tab_with_or_without_an_agent(project):
    """The team is what is on screen; `claims_agent` decides who can be asked."""
    folder = str(project.root)
    space = {"id": "sp01", "name": "proj", "folder": folder, "active": True,
             "tabs": [role_tab(1, "Senior Orchestrator", folder),
                      role_tab(2, "Scout", folder),
                      role_tab(3, "Paused", folder, app=None)]}
    live = project.module.live

    skeleton = live.skeleton_from_live(live.inspect_space(space, []))

    assert [tab["name"] for tab in skeleton] == [
        "Senior Orchestrator", "Scout", "Paused"]


def test_the_default_limit_is_ten_and_the_tabs_it_cuts_are_named(project, capsys):
    roles = CAREER_OPS_ROLES + ["Reviewer", "Tester", "Archivist",
                                "Deployer", "Recruiter", "Analyst"]
    live = project.module.live

    skeleton = live.skeleton_from_live(
        live.inspect_space(career_ops_space(str(project.root), roles), []))

    err = capsys.readouterr().err
    assert [tab["name"] for tab in skeleton] == roles[:10]
    assert "Recruiter" in err and "Analyst" in err
    # Las que se quedan dentro no se nombran: solo se avisa de las recortadas.
    assert "Coach" not in err


def test_the_configured_max_tabs_is_used_and_only_the_cut_tabs_are_named(project, capsys):
    project.state.write_text(json.dumps(
        {"spaces": [career_ops_space(str(project.root))], "calls": []}))
    (project.root / ".torcha/agents.json").write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "max_tabs": 3, "tabs": TABS}))

    assert project.module.init(discover=True, live=True) == 0

    captured = capsys.readouterr()
    assert [tab["name"] for tab in json.loads(captured.out)["tabs"]] == \
        ["Orchestrator", "Scout", "Communicator"]
    cut = next(line for line in captured.err.splitlines() if "leaves out" in line)
    assert "Auditor" in cut and "Coach" in cut
    # La tab de setup queda excluida, no recortada: no se nombra.
    assert "Torcha" not in cut


def test_the_skeleton_keeps_the_live_names_with_the_orchestrator_first(project):
    folder = str(project.root)
    space = {"id": "sp01", "name": "proj", "folder": folder, "active": True,
             "tabs": [role_tab(1, "Scout", folder),
                      role_tab(2, "Senior Orchestrator", folder),
                      role_tab(9, "9", folder)]}
    live = project.module.live

    skeleton = live.skeleton_from_live(live.inspect_space(space, []))

    assert [tab["name"] for tab in skeleton] == ["Senior Orchestrator", "Scout"]
    assert [tab["key"] for tab in skeleton] == ["orchestrator", "scout"]
    assert [tab["role"] for tab in skeleton] == ["", ""]


def test_init_refuses_a_skeleton_with_no_orchestrator_first(project, monkeypatch,
                                                            capsys):
    """Sin orquestador primero el fichero se escribiría y el loader lo rechazaría."""
    (project.root / ".torcha" / "agents.json").unlink()
    folder = str(project.root)
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": "proj", "folder": folder, "active": True,
        "tabs": [role_tab(1, "Senior Orchestrator", folder),
                 role_tab(2, "Scout", folder),
                 role_tab(3, "Auditor", folder)]}], "calls": []}))
    # La única tab que nombra el rol coordinador es la que ejecuta el comando.
    monkeypatch.setattr(project.module.init_module, "_own_tab",
                        lambda: {"id": "tb-01", "name": "Senior Orchestrator"})
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)

    assert project.module.init() == 1

    err = capsys.readouterr().err
    assert "orchestrator" in err
    assert "The tab running this command cannot be a role" in err
    assert "a tab that is not part of the team" in err
    assert not (project.root / ".torcha" / "agents.json").exists()


# --- the session that is already open (S7, S8) ------------------------------


def test_a_new_project_adopts_the_only_open_session_as_the_orchestrator(
        project, monkeypatch):
    """S7: the empty Pi session the human already had becomes the orchestrator."""
    (project.root / ".torcha/agents.json").unlink()
    folder = str(project.root)
    project.state.write_text(json.dumps({"spaces": [
        open_sessions_space(folder, ["1", "2"])], "calls": []}))
    # La tab desde la que se lanza init y la sesión vacía que ya estaba abierta.
    monkeypatch.setattr(project.module.init_module, "_own_tab",
                        lambda: {"id": "tb-01", "name": "1"})
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)
    monkeypatch.setattr(shutil, "which", lambda exe: f"/usr/bin/{exe}")
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        fill_the_only_role(project))

    assert project.module.init() == 0

    renames = {(opts["id"], opts["name"])
               for opts in project.options_for("tab.rename")}
    # La sesión abierta adoptó el nombre que la configuración declara, y la tab
    # desde la que se lanzó init sigue siendo la del setup.
    assert ("tb-02", "Orchestrator") in renames
    assert ("tb-01", "Orchestrator") not in renames
    # Y no se abrió ninguna tab al lado: la sesión abierta ya era el orquestador.
    assert project.options_for("tab.new") == []
    assert project.options_for("space.new") == []
    config = json.loads((project.root / ".torcha/agents.json").read_text())
    assert [tab["key"] for tab in config["tabs"]] == ["orchestrator"]
    assert config["tabs"][0]["name"] == "Orchestrator"
    assert config["tabs"][0]["role"] == "Coordinates from the open session."
    # La entrevista recibió la tab adoptada con el id que tiene ya renombrada.
    text = (project.root / ".torcha/interview.md").read_text()
    assert "| `orchestrator` | Orchestrator | `tb-02` |" in text


def test_a_session_with_no_role_only_ever_becomes_the_orchestrator(
        project, monkeypatch):
    """S7 is narrow: the open session is not promoted to a declared role either."""
    (project.root / ".torcha/agents.json").unlink()
    write_agent(project.root / ".pi/agents/scout.md", "job-scout",
                "Indexes sources.")
    folder = str(project.root)
    project.state.write_text(json.dumps({"spaces": [
        open_sessions_space(folder, ["1"])], "calls": []}))
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)
    monkeypatch.setattr(shutil, "which", lambda exe: f"/usr/bin/{exe}")
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        fill_the_only_role(project))

    assert project.module.init() == 0

    assert [opts["name"] for opts in project.options_for("tab.rename")] == \
        ["Orchestrator"]
    config = json.loads((project.root / ".torcha/agents.json").read_text())
    # Ni `job_scout` ni `worker_1`: la única role que la sesión abierta puede
    # ocupar es la que coordina.
    assert [tab["key"] for tab in config["tabs"]] == ["orchestrator"]
    assert project.options_for("tab.new") == []


def test_an_open_session_that_cannot_be_renamed_stays_out_of_the_team(
        project, monkeypatch, capsys):
    """Sin renombrar, la configuración y la tab no dirían lo mismo: no se adopta."""
    (project.root / ".torcha/agents.json").unlink()
    folder = str(project.root)
    project.state.write_text(json.dumps({"spaces": [
        open_sessions_space(folder, ["1"])], "calls": []}))
    monkeypatch.setattr(shutil, "which", lambda exe: f"/usr/bin/{exe}")
    real = project.module.init_module.run_app

    def failing(argv):
        if argv[:2] == ["do", "tab.rename"]:
            raise project.module.TorchaError("herdr-app failed")
        return real(argv)

    monkeypatch.setattr(project.module.init_module, "run_app", failing)
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)

    report = project.module.init_module.start_interview([])

    # La entrevista sigue decidiendo el equipo; nadie se adopta a medias.
    assert report.ran is True
    assert not (project.root / ".torcha/agents.json").exists()
    err = capsys.readouterr().err
    assert "Could not rename the open session in tab tb-01" in err
    assert "stays out of the team" in err
    assert "does not exist yet: this session decides" in \
        (project.root / ".torcha/interview.md").read_text()


def test_several_open_sessions_are_listed_and_the_human_decides(project, monkeypatch,
                                                                capsys):
    """S8: more than one session and no role means the human chooses, torcha not."""
    (project.root / ".torcha/agents.json").unlink()
    folder = str(project.root)
    project.state.write_text(json.dumps({"spaces": [
        open_sessions_space(folder, ["1", "2", "3"])], "calls": []}))
    monkeypatch.setattr(project.module.init_module, "_own_tab",
                        lambda: {"id": "tb-01", "name": "1"})
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)
    monkeypatch.setattr(shutil, "which", lambda exe: f"/usr/bin/{exe}")
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)

    assert project.module.init() == 0

    # Ninguna se adopta en silencio: la entrevista es la que decide.
    renames = {(opts["id"], opts["name"])
               for opts in project.options_for("tab.rename")}
    assert "Orchestrator" not in {name for _id, name in renames}
    assert "Adopted the open session" not in capsys.readouterr().out
    text = (project.root / ".torcha/interview.md").read_text()
    # Las dos candidatas, con su tab_id, y la decisión en manos del humano.
    assert "Two sessions are open with no role: `tb-02`, `tb-03`." in text
    assert "The human decides which one becomes the orchestrator." in text
    # La tab que ejecuta el comando no es una candidata y se dice cuál es.
    assert "this command's tab" in text
    assert "`tb-01`, `tb-02`" not in text


def test_a_project_with_no_open_session_adopts_nothing(project, monkeypatch, capsys):
    """Zero candidates: a bare shell is a tab, not a session to adopt."""
    (project.root / ".torcha/agents.json").unlink()
    folder = str(project.root)
    project.state.write_text(json.dumps({"spaces": [
        open_sessions_space(folder, ["1"], apps=[None])], "calls": []}))
    monkeypatch.setattr(project.module.init_module, "_own_tab",
                        lambda: {"id": "tb-01", "name": "1"})
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)
    monkeypatch.setattr(shutil, "which", lambda exe: f"/usr/bin/{exe}")
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)

    assert project.module.init() == 0

    assert "Orchestrator" not in {opts["name"]
                                  for opts in project.options_for("tab.rename")}
    assert "Adopted the open session" not in capsys.readouterr().out
    text = (project.root / ".torcha/interview.md").read_text()
    # Sigue siendo la sesión de la entrevista la que decide el equipo entero.
    assert "does not exist yet: this session decides" in text
    assert "sessions are open with no role" not in text


def test_a_numeric_tab_is_not_a_role_in_a_team_that_already_exists(
        project, monkeypatch, capsys):
    """S1/S7 stay narrow: Herdr's own "2" is not a role in an existing team."""
    folder = str(project.root)
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": "proj", "folder": folder, "active": True,
        "tabs": [role_tab(1, "Orquestador", folder),
                 role_tab(2, "Worker 1", folder),
                 role_tab(3, "2", folder)]}], "calls": []}))

    assert project.module.init(plain=True) == 0

    # No se renombró ni se añadió: la tab sin nombre se queda fuera del equipo.
    assert project.options_for("tab.rename") == []
    config = json.loads((project.root / ".torcha/agents.json").read_text())
    assert [tab["key"] for tab in config["tabs"]] == \
        [tab["key"] for tab in TABS]
    assert "tb-03" not in json.dumps(project.registry())
    # Y `init --discover` tampoco empieza a proponerla.
    capsys.readouterr()
    assert project.module.init(discover=True, live=True) == 0
    proposed = json.loads(capsys.readouterr().out)["tabs"]
    assert "2" not in [tab["name"] for tab in proposed]


def test_plain_init_never_adopts_the_open_session(project, monkeypatch):
    """L9: a run that cannot ask keeps what `--plain` documents."""
    (project.root / ".torcha/agents.json").unlink()
    folder = str(project.root)
    project.state.write_text(json.dumps({"spaces": [
        open_sessions_space(folder, ["1"])], "calls": []}))
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)

    assert project.module.init(plain=True) == 0

    assert project.options_for("tab.rename") == []
    assert [opts["name"] for opts in project.options_for("tab.new")] == \
        ["Orchestrator"]
    config = json.loads((project.root / ".torcha/agents.json").read_text())
    assert [tab["key"] for tab in config["tabs"]] == ["orchestrator"]
    assert config["tabs"][0]["role"] == ""


def test_only_the_named_tab_without_an_agent_is_reported(
        project, monkeypatch, capsys):
    """The setup marker, an unnamed tab and the caller's own tab stay silent.

    All of them are also agent-less, on purpose: a tab that does run an agent is
    never idle, so it would stay silent even if the exclusions were gone.
    """
    (project.root / ".torcha/agents.json").unlink()
    folder = str(project.root)
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": "proj", "folder": folder, "active": True,
        "tabs": [role_tab(1, "Senior Orchestrator", folder),
                 role_tab(2, "Coach", folder, app=None),
                 role_tab(3, "Torcha", folder, app=None),
                 role_tab(4, "7", folder, app=None),
                 role_tab(5, "Scratch", folder, app=None)]}], "calls": []}))
    monkeypatch.setattr(project.module.init_module, "_own_tab",
                        lambda: {"id": "tb-05", "name": "Scratch"})
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)

    project.module.init_module.start_interview([])

    reported = [line for line in capsys.readouterr().err.splitlines()
                if "no agent running" in line]
    assert len(reported) == 1
    assert "Coach" in reported[0]
    for silent in ("Torcha", "7", "Scratch"):
        assert silent not in reported[0]


def test_the_agent_less_note_names_the_command_that_repairs_it(
        project, monkeypatch, capsys):
    """A hand-started Pi in a role's tab is a state no plain command repairs.

    The note used to offer "start Pi in that tab by hand" first. A Pi started
    that way carries no --session-id and no bootstrap file, so it is not the
    role: plain `start` sees an agent and does nothing, and `init` records the
    tab as recovered. Only `--replace` brings the role back.
    """
    folder = str(project.root)
    project.state.write_text(json.dumps({
        "spaces": [career_ops_space_with_a_dead_agent(folder)], "calls": []}))
    (project.root / ".torcha/agents.json").unlink()

    project.module.init_module.initial_tabs([])

    note = capsys.readouterr().err
    assert "--replace" in note
    assert "by hand does not help" in note
    assert "start Pi in that tab by hand" not in note


def test_init_reports_a_named_tab_without_an_agent_on_both_paths(
        project, monkeypatch, capsys):
    folder = str(project.root)
    project.state.write_text(json.dumps({
        "spaces": [career_ops_space_with_a_dead_agent(folder)], "calls": []}))
    config = project.root / ".torcha/agents.json"

    # The fallback, which proposes from the live tabs without an interview.
    config.unlink()
    tabs, origin = project.module.init_module.initial_tabs([])
    assert origin == "named live tabs"
    fallback = capsys.readouterr().err
    assert "no agent running" in fallback and "Coach" in fallback

    # The interview path, which builds the skeleton.
    config.unlink(missing_ok=True)
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)
    project.module.init_module.start_interview([])
    interview = capsys.readouterr().err
    assert "no agent running" in interview and "Coach" in interview


def test_one_init_prints_the_agent_less_note_once(project, monkeypatch, capsys):
    """Every named tab is agent-less: the offer reports them once, and the
    interview that follows does not repeat the same list."""
    (project.root / ".torcha/agents.json").unlink()
    project.state.write_text(json.dumps({
        "spaces": [agent_less_space(str(project.root))], "calls": []}))
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module, "_own_tab", lambda: None)
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: fill_the_roles(project) or 0)

    assert project.module.init() == 0

    reported = [line for line in capsys.readouterr().err.splitlines()
                if "no agent running" in line]
    assert len(reported) == 1
    assert "Coach" in reported[0]


# --- the named tabs without an agent: propose them, then start them ---------


def test_init_offers_once_to_start_pi_in_the_tabs_without_an_agent(
        project, monkeypatch, capsys):
    """One question, its default to skip, and the tabs untouched when skipped."""
    start_offer_run(project, monkeypatch)

    assert project.module.init() == 0          # an empty answer is "later"

    out = without_prefix(capsys.readouterr().out)
    assert THE_OFFER in out
    assert out.count("Choose 1 start / 2 later") == 1
    # The setup marker, the numeric default and the caller's own tab are not in
    # the proposal, and nothing is closed when the offer is declined.
    for silent in ("Torcha", "7", "Scratch"):
        assert f", {silent}" not in out
    assert project.options_for("tab.close") == []
    assert project.options_for("tab.new") == []


def test_choosing_start_closes_and_reopens_each_named_tab_without_an_agent(
        project, monkeypatch, capsys):
    """The existing primitive, per tab, and a failure that does not abort."""
    start_offer_run(project, monkeypatch, answer="1")
    state = project.read_state()
    state["tab_new_fail_name"] = "Tester"      # one tab that refuses to open
    project.state.write_text(json.dumps(state))

    assert project.module.init() == 0

    captured = capsys.readouterr()
    assert [opts["id"] for opts in project.options_for("tab.close")] == \
        ["tb-02", "tb-03", "tb-04"]
    # The setup marker, Herdr's numeric default and the caller stay untouched.
    assert "tb-05" not in [opts["id"] for opts in project.options_for("tab.close")]
    assert "tb-06" not in [opts["id"] for opts in project.options_for("tab.close")]
    assert "tb-07" not in [opts["id"] for opts in project.options_for("tab.close")]
    created = project.options_for("tab.new")
    assert [opts["name"] for opts in created[:3]] == [
        "Junior", "Tester", "Senior"]

    # A fresh session id per role, in the argv of its own tab, and the registry
    # keeps the ids the listing reported and not the tab that was closed. Fresh
    # here is the rule applied to an empty record -- no registry exists yet --
    # and not a default that ignores what was recorded.
    sessions = {}
    for opts in created[:3]:
        argv = json.loads(opts["argv"])
        session = argv[argv.index("--session-id") + 1]
        uuid.UUID(session)
        sessions[opts["name"]] = session
    assert len(set(sessions.values())) == 3
    entries = project.registry()["herdr"]["tabs"]
    assert entries["junior"]["session_id"] == sessions["Junior"]
    assert entries["senior"]["session_id"] == sessions["Senior"]
    assert entries["junior"]["tab_id"] != "tb-02"
    assert entries["senior"]["tab_id"] != "tb-04"
    # The launch waits for the agent in the terminal the listing reported.
    hc_calls = project.read_state().get("hc_calls") or []
    assert ["get", entries["junior"]["terminal_id"]] in hc_calls
    assert ["get", entries["senior"]["terminal_id"]] in hc_calls

    # Per-tab report, and the failure is a message, not a change of exit code.
    out = without_prefix(captured.out)
    assert f"Junior: Pi started in a new tab ({entries['junior']['tab_id']})." \
        in out
    assert f"Senior: Pi started in a new tab ({entries['senior']['tab_id']})." \
        in out
    assert "Tester: the tab was closed and the new one could not be created." \
        in captured.err


# --- the offer closes what the verdict says, not what the claim says --------


def _foreground(tab: dict, argv: list[str]) -> dict:
    """The process in that terminal's foreground, kept apart from the claim.

    `app` is what the workspace says over OSC 7501 and `fg_argv` is what the
    program in the foreground actually is (see `FAKE_HC`): a test says the two
    apart on purpose, and the default derivation keeps every other fixture
    meaning what it meant.
    """
    tab["terminals"][0]["fg_argv"] = list(argv)
    return tab


def _interactive(project, monkeypatch) -> None:
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)


def test_a_claim_of_pi_over_a_shell_is_not_closed_by_the_offer(
        project, monkeypatch, capsys):
    """One tab, two answers, and the process decides which one closes (S1).

    `app` is the workspace's claim (`tabcabin` reported `pi` over a `/usr/bin/bash`)
    and the foreground is the process. This offer closes tabs, so it asks the
    process: a claim that no foreground backs is reported, never acted on, and
    the human reads why the tab stays where it is instead of finding it gone.
    """
    folder = str(project.root)
    claimed = _foreground(role_tab(2, "Junior", folder), ["/usr/bin/bash"])
    space = {"id": "sp01", "name": "proj", "folder": folder, "active": True,
             "tabs": [role_tab(1, "Senior Orchestrator", folder),
                      claimed,
                      role_tab(3, "Tester", folder, app=None)]}
    project.state.write_text(json.dumps({"spaces": [space], "calls": []}))
    (project.root / ".torcha/agents.json").unlink()
    _interactive(project, monkeypatch)
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: fill_the_roles(project) or 0)
    project.answers[:] = ["1"]

    assert project.module.init() == 0

    # Only the tab whose two answers agree that no role runs there is closed.
    assert [opts["id"] for opts in project.options_for("tab.close")] == ["tb-03"]
    out = without_prefix(capsys.readouterr().out)
    why = [line for line in out.splitlines()
           if "Junior" in line and "left alone" in line]
    assert len(why) == 1, out
    assert "'pi'" in why[0]          # what the workspace claimed
    assert "shell" in why[0]          # what the foreground showed instead


def test_a_foreground_running_the_executable_keeps_the_tab_alive(
        project, monkeypatch, capsys):
    """Absence of a session id, or another one, is not a dead role (S2).

    `start` leaves a tab alone when its foreground runs the configured
    executable: a `pi` started by hand carries no `--session-id` and the argv
    then says nothing about which conversation it holds. This offer closed
    exactly that tab, so it decided the opposite of `start`. It now asks the
    same question, and the two tabs here are the two states it must not close.
    """
    folder, recorded = str(project.root), SESSION
    other = "77777777-7777-4777-8777-777777777777"
    entry = {"name": "Orquestador", "tab_id": "tb-01", "terminal_id": "t-01",
             "pane_id": "p-01", "app": None, "pid": None, "session_id": recorded}
    write_registry(project, tabs={
        "orchestrator": entry,
        "worker_1": dict(entry, name="Worker 1", tab_id="tb-02",
                         terminal_id="t-02", pane_id="p-02")})
    (project.root / ".torcha/agents.json").write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "tabs": [dict(TABS[0], role="", instructions=""),
                 dict(TABS[1], role="", instructions="")]}))
    space = {"id": "sp01", "name": "proj", "folder": folder, "active": True,
             "tabs": [_foreground(role_tab(1, "Orquestador", folder, app=None),
                                   ["pi"]),
                      _foreground(role_tab(2, "Worker 1", folder, app=None),
                                  ["pi", "--session-id", other])]}
    project.state.write_text(json.dumps({"spaces": [space], "calls": []}))
    _interactive(project, monkeypatch)
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: fill_the_roles(project) or 0)
    project.answers[:] = ["1"]

    assert project.module.init() == 0

    assert project.options_for("tab.close") == []
    out = without_prefix(capsys.readouterr().out)
    # There is nothing to offer, so there is no question: the two tabs are named
    # with the evidence that keeps them, not closed and not called pending.
    assert "Choose 1 start / 2 later" not in out
    assert "no agent running" not in out
    hand_started = [line for line in out.splitlines() if "Orquestador:" in line]
    assert hand_started and "left alone" in hand_started[0]
    moved = [line for line in out.splitlines() if "Worker 1:" in line]
    assert moved and "the session changed" in moved[0]


def test_the_reporting_loops_still_answer_from_the_claim(project, capsys):
    """The claim is a report, and `proposal_from_live` is a report (S1, preserve).

    The offer decides, so it pays for the process; the proposal and the note
    about named tabs with no agent running only say what the workspace says, and
    they say exactly what they said before the verdict reached the offer. Neither
    buys a read of any terminal, and the order of the proposal is the claim's.
    """
    folder = str(project.root)
    space = {"id": "sp01", "name": "proj", "folder": folder, "active": True,
             "tabs": [role_tab(1, "Senior Orchestrator", folder),
                      _foreground(role_tab(2, "Junior", folder),
                                  ["/usr/bin/bash"]),
                      role_tab(3, "Tester", folder, app=None)]}
    project.state.write_text(json.dumps({"spaces": [space], "calls": []}))
    live = project.module.live
    tabs = live.inspect_space(space, [])

    assert [tab["name"] for tab in live.proposal_from_live(tabs)] == [
        "Orchestrator", "Junior", "Tester"]
    assert [tab.name for tab in live.report_tabs_without_agent(tabs)] == [
        "Tester"]
    assert project.read_state().get("hc_calls") in (None, [])
    assert "Named tab(s) with no agent running: Tester." \
        in capsys.readouterr().err


JUNIOR_SESSION = "44444444-4444-4444-8444-444444444444"


def agent_less_roles_with_a_recorded_session(project, monkeypatch):
    """The offer's shape, with one role whose conversation the registry recorded.

    `init` rebuilds the registry from a template on every run, so the ids of the
    previous run are the only thing it could resume and the only thing it throws
    away. Junior has one, Tester has a null and Senior has no entry at all: the
    three cases of the rule in one run.
    """
    start_offer_run(project, monkeypatch, answer="1")
    write_registry(project, tabs={
        "junior": {"name": "Junior", "tab_id": "tb-02",
                   "terminal_id": "t-02", "pane_id": "p-02", "app": None,
                   "pid": None, "session_id": JUNIOR_SESSION},
        "tester": {"name": "Tester", "tab_id": "tb-03",
                   "terminal_id": "t-03", "pane_id": "p-03", "app": None,
                   "pid": None, "session_id": None},
    })


def launched_sessions(project) -> dict[str, str]:
    """The session id each reopened tab was launched with, by tab name."""
    found = {}
    for opts in project.options_for("tab.new"):
        argv = json.loads(opts["argv"])
        found[opts["name"]] = argv[argv.index("--session-id") + 1]
    return found


def test_reopening_a_named_tab_resumes_the_session_the_registry_recorded(
        project, monkeypatch):
    """The human's rule (L15): a recorded session is the one `init` reopens.

    The tab is closed and reopened with `tab.new --argv`, so the conversation
    survives as long as the argv carries the id the registry already holds.
    """
    agent_less_roles_with_a_recorded_session(project, monkeypatch)

    assert project.module.init() == 0

    assert launched_sessions(project)["Junior"] == JUNIOR_SESSION


def test_a_role_with_no_recorded_session_is_reopened_with_a_new_one(
        project, monkeypatch):
    """The rule's third case is its definition: nothing recorded, nothing to
    resume. Tester holds a null and Senior has no entry, and both get a new id
    instead of being refused or sharing one."""
    agent_less_roles_with_a_recorded_session(project, monkeypatch)

    assert project.module.init() == 0

    launched = launched_sessions(project)
    uuid.UUID(launched["Tester"])
    uuid.UUID(launched["Senior"])
    assert launched["Tester"] != JUNIOR_SESSION
    assert len({launched["Tester"], launched["Senior"], JUNIOR_SESSION}) == 3
    entries = project.registry()["herdr"]["tabs"]
    assert entries["tester"]["session_id"] == launched["Tester"]
    assert entries["senior"]["session_id"] == launched["Senior"]


def test_init_fresh_reopens_every_tab_with_a_new_conversation(
        project, monkeypatch):
    """`--fresh` is the escape hatch, and it is symmetric with `start --fresh`:
    it overrides the recorded id instead of only applying where none exists."""
    agent_less_roles_with_a_recorded_session(project, monkeypatch)

    assert project.module.init(fresh=True) == 0

    launched = launched_sessions(project)
    assert launched["Junior"] != JUNIOR_SESSION
    uuid.UUID(launched["Junior"])
    assert len(set(launched.values())) == 3
    assert project.registry()["herdr"]["tabs"]["junior"]["session_id"] == \
        launched["Junior"]


def test_creating_a_missing_tab_resumes_the_recorded_session(project):
    """The rule covers the other two launches of the command as well: a role
    whose tab is gone is reopened, and its conversation is not a casualty of the
    tab having been closed."""
    write_registry(project, tabs={"worker_1": {
        "name": "Worker 1", "tab_id": "tb-gone", "terminal_id": "t-gone",
        "pane_id": "p-gone", "app": None, "pid": None,
        "session_id": JUNIOR_SESSION}})
    project.state.write_text(json.dumps({"spaces": [
        seeded_space("sp01", "proj", "/wrong", str(project.root), "t01")],
        "calls": []}))

    assert project.module.init() == 0

    created = {opts["name"]: opts for opts in project.options_for("tab.new")}
    argv = json.loads(created["Worker 1"]["argv"])
    assert argv[argv.index("--session-id") + 1] == JUNIOR_SESSION
    assert project.registry()["herdr"]["tabs"]["worker_1"]["session_id"] == \
        JUNIOR_SESSION


def test_the_cli_reaches_init_fresh(project):
    """`--fresh` is reachable from a terminal, not only from Python.

    The same workspace as the resume test below and the opposite answer: the
    argv of the tab it creates carries an id of its own instead of the one the
    registry recorded, which is what tells the flag apart from a parser that
    accepts it and drops it.
    """
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb-gone", "terminal_id": "t-gone",
        "pane_id": "p-gone", "app": None, "pid": None,
        "session_id": JUNIOR_SESSION}})
    project.state.write_text(json.dumps({"spaces": [], "calls": []}))

    result = run_cli(project, "init", "--plain", "--fresh")

    assert result.returncode == 0, result.stderr
    space_new = next(call for call in project.calls()
                     if call[:2] == ["do", "space.new"])
    argv = json.loads(space_new[space_new.index("--argv") + 1])
    launched = argv[argv.index("--session-id") + 1]
    uuid.UUID(launched)
    assert launched != JUNIOR_SESSION
    assert project.registry()["herdr"]["tabs"]["orchestrator"]["session_id"] \
        == launched


def test_creating_the_space_resumes_the_recorded_session(project):
    """A space that no longer exists is rebuilt, and the rule is the same one:
    the registry recorded the orchestrator's conversation, so it comes back."""
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb-gone", "terminal_id": "t-gone",
        "pane_id": "p-gone", "app": None, "pid": None,
        "session_id": JUNIOR_SESSION}})
    project.state.write_text(json.dumps({"spaces": [], "calls": []}))

    assert project.module.init() == 0

    argv = json.loads(project.options_for("space.new")[0]["argv"])
    assert argv[argv.index("--session-id") + 1] == JUNIOR_SESSION
    assert project.registry()["herdr"]["tabs"]["orchestrator"]["session_id"] \
        == JUNIOR_SESSION


def test_the_init_launch_borrows_no_helper_from_another_command(project):
    """T3b: `init` reaches the launch path, never `start`'s private helpers.

    A command that imports another command's helpers ties the two runs together:
    neither can change without the other. The launch path is in `init_launch`, so
    the names it holds come from the layer that owns them (`herdr`), and the tab
    is opened by `herdr.open_role_tab`, the composition `start`, `resume` and
    the relevo use too.
    """
    launch = project.module.init_launch
    borrowed = {name: value for name, value in vars(launch).items()
                if getattr(value, "__module__", None) == "torcha.commands.start"}

    assert borrowed == {}
    assert launch.open_role_tab is project.module.herdr.open_role_tab


def test_the_interview_asks_the_tabs_the_run_just_started(
        project, monkeypatch, capsys):
    """After they are up the skeleton holds them, so the interview asks them,
    with the tab ids the re-read listing reports."""
    start_offer_run(project, monkeypatch, answer="1")

    assert project.module.init() == 0

    prompt = (project.root / ".torcha/interview.md").read_text(encoding="utf-8")
    entries = project.registry()["herdr"]["tabs"]
    for name, key in (("Junior", "junior"), ("Tester", "tester"),
                      ("Senior", "senior")):
        entry = entries[key]
        row = (f"| `{key}` | {name} | `{entry['tab_id']}` | "
               f"`{entry['terminal_id']}` | pi | working |")
        assert row in prompt, row


def test_no_offer_when_every_named_tab_already_runs_an_agent(
        project, monkeypatch, capsys):
    """A full team is asked nothing extra: the offer belongs to the idle tabs."""
    (project.root / ".torcha/agents.json").unlink()
    project.state.write_text(json.dumps({
        "spaces": [career_ops_space(str(project.root))], "calls": []}))
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: fill_the_roles(project) or 0)

    assert project.module.init() == 0

    out = without_prefix(capsys.readouterr().out)
    assert "Choose 1 start / 2 later" not in out
    assert project.options_for("tab.close") == []
    assert project.options_for("tab.new") == []


@pytest.mark.parametrize("interactive", [True, False])
def test_skipping_the_launch_leaves_the_roles_pending_with_the_way_forward(
        project, monkeypatch, capsys, interactive):
    """A skip and a terminal that cannot be asked say the same thing."""
    start_offer_run(project, monkeypatch, caller=False)
    if not interactive:
        monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                            lambda: False)

    assert project.module.init() == 0

    captured = capsys.readouterr()
    reported = [line for line in captured.err.splitlines()
                if "no agent running" in line]
    assert len(reported) == 1
    assert "Junior" in reported[0]
    # El aviso ya no receta `--replace`: una tab en un bash vacío la reabre un
    # `torcha start` pelado, y la bandera solo se nombra para el caso que la
    # necesita (un Pi en la tab que no es ese rol). El resto de la frase sigue
    # siendo la vía de arreglo.
    assert "'torcha start' reopens" in reported[0]
    # The note used to add "or run 'torcha init' again so the interview asks
    # them". That is unsatisfiable in the state that prints it: the reconcile
    # path prints this note only when the team is complete, and a complete team
    # opens no interview, so the next run asks nothing. `torcha start` is the
    # command in the sentence that repairs the role.
    assert "torcha init' again" not in reported[0]
    assert project.options_for("tab.close") == []
    assert project.options_for("tab.new") == []
    if not interactive:
        assert "Choose 1 start / 2 later" not in without_prefix(captured.out)


def test_the_tab_running_the_command_is_never_reported_or_proposed(
        project, capsys):
    """A named shell tab that runs the command is the setup terminal, not a role.

    `start_interview` already excludes it; the report and the proposal have to
    agree, or `discover --live` warns about the pane the human is typing in and
    the fallback proposes it as a role.
    """
    folder = str(project.root)
    own = role_tab(2, "Scratch", folder, app=None)
    # The pane this process runs in: herdr-core reports it with our own pid, so
    # `own_terminal` finds it without any test-only seam.
    own["terminals"][0]["pid"] = os.getpid()
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": "proj", "folder": folder, "active": True,
        "tabs": [role_tab(1, "Senior Orchestrator", folder), own]}],
        "calls": []}))

    # `init --discover --live`: neither a warning nor a proposal for the own tab.
    assert project.module.init(discover=True, live=True) == 0
    captured = capsys.readouterr()
    assert "no agent running" not in captured.err
    assert [tab["name"] for tab in json.loads(captured.out)["tabs"]] == \
        ["Orchestrator"]

    # The fallback in `init`: the own tab is not a role there either.
    (project.root / ".torcha/agents.json").unlink()
    tabs, origin = project.module.init_module.initial_tabs([])
    assert origin == "named live tabs"
    assert [tab["name"] for tab in tabs] == ["Orchestrator"]
    assert "no agent running" not in capsys.readouterr().err


# --- the tabs the configuration does not declare (S20) ----------------------


def test_init_names_the_live_tabs_outside_the_team_and_the_role_it_would_add(
        project, capsys):
    """S20: the command that reconciles the team says what the team leaves out."""
    space = team_space(str(project.root))
    add_live_tab(space, "Coach")
    add_live_tab(space, "Auditor")
    project.state.write_text(json.dumps({"spaces": [space], "calls": []}))

    assert project.module.init() == 0

    out = capsys.readouterr().out
    reported = [line for line in out.splitlines() if "outside the team" in line]
    assert len(reported) == 1                    # one line, not one line per tab
    line = reported[0]
    for name, key in (("Coach", "coach"), ("Auditor", "auditor")):
        assert f"{name} would add role '{key}'" in line
        assert f"name '{name}'" in line
    # After the run's summary, and never about a tab the team declares.
    assert out.index(line) > out.index("Tabs verified:")
    for declared in ("Orquestador", "Worker 1", "Worker 4"):
        assert declared not in line


def test_the_report_of_tabs_outside_the_team_writes_nothing(project, capsys):
    """A report, not an adoption: the configuration is the human's to edit."""
    space = team_space(str(project.root))
    add_live_tab(space, "Coach")
    project.state.write_text(json.dumps({"spaces": [space], "calls": []}))
    config = project.root / ".torcha/agents.json"
    before = config.read_bytes()

    assert project.module.init() == 0

    assert "outside the team" in capsys.readouterr().out    # it did report
    assert config.read_bytes() == before                    # byte for byte
    assert project.commands().count("tab.new") == 0         # no tab for Coach
    entries = project.registry()["herdr"]["tabs"]
    assert set(entries) == {tab["key"] for tab in TABS}     # no role recorded
    selected = [options["id"] for options in project.options_for("tab.select")]
    assert selected == [entries["orchestrator"]["tab_id"]]  # focus unmoved


def test_the_report_never_names_a_tab_without_an_agent(project, capsys):
    """A named tab with no agent is `report_tabs_without_agent`'s subject."""
    space = team_space(str(project.root))
    add_live_tab(space, "Coach")
    add_live_tab(space, "Idle", app=None)
    project.state.write_text(json.dumps({"spaces": [space], "calls": []}))

    assert project.module.init() == 0

    captured = capsys.readouterr()
    line = next(line for line in captured.out.splitlines()
                if "outside the team" in line)
    assert line.count("would add role") == 1
    assert "Coach would add role 'coach'" in line
    assert "Idle" not in captured.out


def test_the_two_reports_partition_the_live_tabs(project, capsys):
    """One predicate, two subjects: with an agent (outside the team) or without."""
    folder = str(project.root)
    space = team_space(folder)
    caller = add_live_tab(space, "Scratch")
    caller["terminals"][0]["pid"] = os.getpid()
    add_live_tab(space, "Coach")
    add_live_tab(space, "Idle", app=None)
    add_live_tab(space, "Torcha")
    add_live_tab(space, "7")
    own_id = caller["id"]
    tabs = project.module.live.inspect_space(space, [])

    outside = {item["tab"].name for item in
               project.module.live.outside_team(tabs, TABS, set(), own_id)}
    idle = {tab.name for tab in project.module.live.report_tabs_without_agent(
        tabs, own_id)}

    assert outside == {"Coach"}
    assert idle == {"Idle"}
    assert outside.isdisjoint(idle)


def test_the_report_skips_the_setup_tab_the_numeric_tab_and_the_caller(
        project, capsys):
    """The tabs excluded on purpose stay out of it, as everywhere else."""
    space = team_space(str(project.root))
    add_live_tab(space, "Torcha")            # the setup marker
    add_live_tab(space, "7")                    # Herdr's own default name
    caller = add_live_tab(space, "Scratch")      # this command's own tab
    caller["terminals"][0]["pid"] = os.getpid()
    add_live_tab(space, "Coach")
    project.state.write_text(json.dumps({"spaces": [space], "calls": []}))

    assert project.module.init() == 0

    line = next(line for line in capsys.readouterr().out.splitlines()
                if "outside the team" in line)
    assert line.count("would add role") == 1
    assert "Coach would add role 'coach'" in line
    for silent in ("Torcha", "Scratch", "7 would add"):
        assert silent not in line


def test_init_json_carries_the_tabs_outside_the_team(project, capsys):
    space = team_space(str(project.root))
    add_live_tab(space, "Coach")
    project.state.write_text(json.dumps({"spaces": [space], "calls": []}))

    assert project.module.init(as_json=True) == 0

    captured = capsys.readouterr()
    payload = json.loads(captured.out)           # stdout holds the object alone
    assert payload["space_id"] == "sp01"
    assert payload["outside_team"] == [{
        "name": "Coach", "tab_id": "tb-06", "terminal_id": "t-06",
        "app": "pi",
        "suggested_role": {"key": "coach", "name": "Coach"}}]
    # The human line is not printed as well: the object carries the list.
    assert "outside the team" not in captured.out
    # This run's narration moves to stderr, so stdout stays machine-readable.
    assert "Initialisation and reconciliation complete." in captured.err


def test_init_json_keeps_stdout_for_the_object_during_an_interview(
        project, monkeypatch, capsys):
    """The interview's narration moves to stderr too: stdout stays parseable."""
    (project.root / ".torcha/agents.json").unlink()
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty", lambda: True)
    project.state.write_text(json.dumps({"spaces": [], "calls": []}))

    def fake_interview(candidates, seen=None, say=None, fresh=False):
        (project.root / ".torcha/agents.json").write_text(json.dumps({
            "pi": {"executable": "pi", "bootstrap": "greet"}, "tabs": TABS}))
        return project.module.init_module.Interview(ran=True)

    monkeypatch.setattr(project.module.init_module, "start_interview", fake_interview)

    assert project.module.init(as_json=True) == 0

    captured = capsys.readouterr()
    assert json.loads(captured.out)["outside_team"] == []
    assert "Initialisation and reconciliation complete." in captured.err


def test_init_accepts_the_json_flag_from_the_command_line(project):
    space = team_space(str(project.root))
    add_live_tab(space, "Coach")
    project.state.write_text(json.dumps({"spaces": [space], "calls": []}))
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(SRC_DIR), env.get("PYTHONPATH", "")]).rstrip(os.pathsep)

    result = subprocess.run(
        [sys.executable, "-m", "torcha", "init", "--json", "--plain",
         "--project", str(project.root)],
        cwd=project.root, env=env, capture_output=True, text=True)

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert [item["suggested_role"]["key"] for item in payload["outside_team"]] \
        == ["coach"]


def test_a_workspace_inside_the_team_says_nothing_extra(project, capsys):
    space = team_space(str(project.root))
    project.state.write_text(json.dumps({"spaces": [space], "calls": []}))

    assert project.module.init() == 0
    assert "outside the team" not in capsys.readouterr().out


def test_the_only_team_nobody_chose_is_a_single_role(project):
    """S5: no worker tab is ever the default; one role is the whole fallback."""
    tabs = project.module.config.SINGLE_ROLE_TABS
    assert [tab["key"] for tab in tabs] == ["orchestrator"]
    assert tabs[0]["name"] == "Orchestrator"
    # An empty role is what makes the next interview report it as pending.
    assert tabs[0]["role"] == ""
    assert project.module.discovery.DEFAULT_ORCHESTRATOR["name"] == "Orchestrator"


def test_the_interview_header_prints_the_schema_version(project, monkeypatch):
    """S1: the header the setup session copies carries it too, from the constants."""
    (project.root / ".torcha" / "agents.json").unlink()
    monkeypatch.setattr(shutil, "which", lambda exe: f"/usr/bin/{exe}")
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: 0)

    project.module.init_module.start_interview([])

    text = (project.root / ".torcha" / "interview.md").read_text()
    header = json.loads(text.split("```json")[1].split("```")[0])
    assert header["schema"] == 1
    # The rest of the header still comes from the same place: nothing typed twice.
    assert header["max_tabs"] == 10
    assert header["max_handoffs"] == 5
    assert header["tabs"] == []


def test_init_still_works_in_a_project_with_neither_directory(project):
    (project.root / ".torcha").rename(project.root / "saved-config")

    result = run_cli(project, "init", "--plain")

    assert result.returncode == 0, result.stderr
    assert (project.root / ".torcha" / "agents.json").exists()
    assert not (project.root / ".agentorch").exists()


def test_init_reports_a_named_tab_without_an_agent_even_with_the_config_written(
        project, capsys):
    """Con la config completa no hay entrevista: era la ruta que callaba."""
    (project.root / ".torcha").mkdir(parents=True, exist_ok=True)
    (project.root / ".torcha/agents.json").write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "tabs": [{"key": "orchestrator", "name": "Orquestador",
                  "role": "Coordinates.", "instructions": "Do not push."}],
    }))
    # El space tiene que emparejar por carpeta, o `init` crea uno nuevo y nunca
    # llega al camino de reconciliación que este test describe.
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": "proj", "folder": str(project.root), "active": True,
        "tabs": [
            {"id": "tb1", "name": "Orquestador", "active": True,
             "terminals": [{"terminal": "t1", "pane": "p1",
                            "cwd": str(project.root), "app": "pi",
                            "status": "idle", "pid": 500}]},
            {"id": "tb2", "name": "Extra", "active": False,
             "terminals": [{"terminal": "t2", "pane": "p2",
                            "cwd": str(project.root), "app": None,
                            "status": None, "pid": None}]},
        ]}], "calls": []}))

    assert project.module.init(plain=True) == 0

    reported = [line for line in capsys.readouterr().err.splitlines()
                if "no agent running" in line]
    assert len(reported) == 1
    assert "Extra" in reported[0]


def test_init_names_its_own_tab_even_when_there_is_nothing_to_interview(
        project, monkeypatch, capsys):
    """La tab desde la que se ejecuta queda identificable aunque no haya entrevista.

    Antes solo se renombraba cuando había roles que preguntar, así que un `init`
    que solo reconcilia dejaba la tab con el nombre que Herdr le dio.
    """
    (project.root / ".torcha").mkdir(parents=True, exist_ok=True)
    (project.root / ".torcha/agents.json").write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "tabs": [{"key": "orchestrator", "name": "Orquestador",
                  "role": "Coordinates.", "instructions": "Do not push."}],
    }))
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": "proj", "folder": str(project.root), "active": True,
        "tabs": [
            {"id": "tb1", "name": "Orquestador", "active": True,
             "terminals": [{"terminal": "t1", "pane": "p1",
                            "cwd": str(project.root), "app": "pi",
                            "status": "idle", "pid": 500}]},
            {"id": "tb-own", "name": "7", "active": False,
             "terminals": [{"terminal": "t2", "pane": "p2",
                            "cwd": str(project.root), "app": None,
                            "status": None, "pid": None}]},
        ]}], "calls": []}))
    monkeypatch.setattr(project.module.init_module, "_own_tab",
                        lambda: {"id": "tb-own", "name": "7"})

    assert project.module.init(plain=True) == 0

    renames = project.options_for("tab.rename")
    assert [(opts["id"], opts["name"]) for opts in renames] == [("tb-own", "Torcha")]
    assert "Torcha" in capsys.readouterr().out


def test_init_never_renames_a_team_tab(project, monkeypatch):
    """Renombrar una tab de equipo destruiría el nombre con el que se adopta."""
    (project.root / ".torcha").mkdir(parents=True, exist_ok=True)
    (project.root / ".torcha/agents.json").write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "tabs": [{"key": "orchestrator", "name": "Orquestador",
                  "role": "Coordinates.", "instructions": "Do not push."}],
    }))
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": "proj", "folder": str(project.root), "active": True,
        "tabs": [{"id": "tb1", "name": "Orquestador", "active": True,
                  "terminals": [{"terminal": "t1", "pane": "p1",
                                 "cwd": str(project.root), "app": "pi",
                                 "status": "idle", "pid": 500}]}],
    }], "calls": []}))
    monkeypatch.setattr(project.module.init_module, "_own_tab",
                        lambda: {"id": "tb1", "name": "Orquestador"})

    assert project.module.init(plain=True) == 0

    assert project.options_for("tab.rename") == []


def test_init_does_not_open_an_interview_it_cannot_run(project, monkeypatch,
                                                       capsys):
    """S2: credentials are resolved before the terminal changes hands.

    With pending roles nothing is opened and the run stops where it always did;
    without a configuration the run still writes one and continues.
    """
    project.forget_credentials()
    (project.root / ".torcha/agents.json").write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "tabs": [{"key": "orchestrator", "name": "Orquestador",
                  "role": "", "instructions": ""}]}))
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)
    entered = []
    monkeypatch.setattr(project.module.init_module, "start_interview",
                        lambda candidates, seen=None, say=None:
                        entered.append("interview"))
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, executable: entered.append("pi"))

    assert project.module.init() == 1
    assert entered == []
    err = capsys.readouterr().err
    assert "not opened" in flat(err)
    assert "pi auth login <provider>" in flat(err)
    assert "ANTHROPIC_API_KEY" in flat(err)
    assert "continue" in flat(err)
    pending = json.loads((project.root / ".torcha/agents.json").read_text())
    assert pending["tabs"][0]["key"] == "orchestrator"
    assert pending["tabs"][0]["role"] == ""

    # No configuration yet: the interview is still not opened, and the run goes
    # on to write one.
    (project.root / ".torcha/agents.json").unlink()
    assert project.module.init() == 0
    err = capsys.readouterr().err
    assert "not opened" in flat(err)
    assert "pi auth login <provider>" in flat(err)
    written = json.loads((project.root / ".torcha/agents.json").read_text())
    assert written["tabs"][0]["key"] == "orchestrator"
    assert project.registry()["status"] == "ready"


def test_init_offers_the_bridge_only_under_its_conditions(project, monkeypatch,
                                                          capsys):
    """S3: the offer, its exact wording, its default and its conditions."""
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)
    project.forget_credentials()
    project.claude_dir.mkdir()

    def run_init(answers=()):
        project.answers[:] = list(answers)
        capsys.readouterr()
        assert project.module.init() == 0
        return flat(capsys.readouterr().out)

    # Manual: the command, both scopes with their consequence, and no install.
    text = run_init(["3"])
    assert ("No Pi provider is ready, and this project looks like it uses "
            "Claude Code.") in text
    assert ("The bridge below lets Pi use your Claude subscription by routing "
            "requests through the Claude Code CLI.") in text
    assert "It counts against your Claude quota and is experimental." in text
    assert ("You can install it now, or print the command and run it "
            "yourself.") in text
    assert "1) Local - install now for this project only: .pi/settings.json" in text
    assert ("Pi loads it after you grant project trust for this directory."
            in text)
    assert ("2) Global - install now for every project: "
            "~/.pi/agent/settings.json") in text
    assert ("No trust step, and it changes your personal Pi configuration."
            in text)
    assert "3) Manual - install nothing; print the command and carry on." in text
    assert OFFER_PROMPT in text
    assert ("For this project: pi install -l "
            "https://github.com/earendil-works/pi-claude-code") in text
    assert ("For every project: pi install "
            "https://github.com/earendil-works/pi-claude-code") in text
    assert ("`-l` writes .pi/settings.json here and loads after project trust; "
            "the other form writes ~/.pi/agent/settings.json and affects every "
            "project.") in text
    assert [call for call in project.preflight_calls
            if call[:2] == ["pi", "install"]] == []
    assert not project.local_settings.exists()
    assert not project.global_settings.exists()

    # The names are accepted too, and an empty answer is the default: Manual.
    text = run_init(["Global", "1", "local"])   # only the first answer is read
    assert OFFER_PROMPT in text
    assert project.global_settings.exists()
    assert not project.local_settings.exists()
    project.global_settings.unlink()

    text = run_init([])
    assert OFFER_PROMPT in text
    assert "For this project: pi install -l" in text
    assert not project.local_settings.exists()

    # An answer nobody recognises is asked once more, then means Manual.
    text = run_init(["later", "whenever"])
    assert text.count(OFFER_PROMPT) == 2
    assert "'later' is not one of the three options: asking once more." in text
    assert "No option was chosen: nothing is installed." in text
    assert not project.local_settings.exists()

    # A terminal that is not interactive is never asked.
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: False)
    assert OFFER_PROMPT not in run_init(["1"])
    assert not project.local_settings.exists()
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)

    # A ready provider is not offered an install.
    project.store_credentials({"anthropic": 0})
    assert OFFER_PROMPT not in run_init(["1"])
    assert not project.local_settings.exists()

    # Nor is a machine with no `pi` to install with...
    project.forget_credentials()
    project.absent_binaries.add("pi")
    assert OFFER_PROMPT not in run_init(["1"])
    project.absent_binaries.discard("pi")

    # ...nor one that does not look like Claude Code...
    project.claude_dir.rmdir()
    assert OFFER_PROMPT not in run_init(["1"])
    assert not project.local_settings.exists()

    # ...nor a project that already declares the bridge.
    project.claude_dir.mkdir()
    assert OFFER_PROMPT in run_init(["3"])
    project.local_settings.parent.mkdir(parents=True, exist_ok=True)
    project.local_settings.write_text(json.dumps(
        {"packages": ["github.com/earendil-works/pi-claude-code"]}))
    assert OFFER_PROMPT not in run_init(["2"])
    assert not project.global_settings.exists()


def test_init_installs_only_what_the_settings_file_shows(project, monkeypatch,
                                                         capsys):
    """S4: the scope written and its caveat, never a claim it works."""
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)
    project.claude_dir.mkdir()

    def run_init(answer):
        project.forget_credentials()
        project.answers[:] = [answer]
        capsys.readouterr()
        assert project.module.init() == 0
        return flat(capsys.readouterr().out)

    # Global: the file that scope writes, its caveat, and no promise.
    text = run_init("2")
    assert project.preflight_calls[-1] == [
        "pi", "install", "https://github.com/earendil-works/pi-claude-code"]
    assert str(project.global_settings) in text
    assert "github.com/earendil-works/pi-claude-code" in text
    assert "affects every project" in text
    assert "Whether the provider works is not knowable from here" in text
    assert "/claude-code-status" in text
    # Nothing after the install claims the provider is up; the one "ready" left
    # is the offer's own "No Pi provider is ready".
    claims = text.replace("No Pi provider is ready,", "")
    for claim in ("installed successfully", "is working", "is ready"):
        assert claim not in claims
    project.global_settings.unlink()

    # Local: the project file, and the trust step that still has to happen.
    text = run_init("1")
    assert project.preflight_calls[-1] == [
        "pi", "install", "-l", "https://github.com/earendil-works/pi-claude-code"]
    assert ".pi/settings.json" in text
    assert "grant project trust for this directory" in text
    assert "/claude-code-status" in text
    assert "affects every project" not in text
    assert project.local_settings.exists()

    # A refused install warns, writes nothing, and the run stays intact.
    project.local_settings.unlink()
    project.pi_install = 1
    text = run_init("1")
    assert "The install failed (exit 1)" in text
    assert "the package could not be installed" in text
    assert "the run continues" in text
    assert not project.local_settings.exists()
    assert project.registry()["status"] == "ready"

    # A finished install that wrote no declaration is reported as nothing.
    project.pi_install = 0
    project.pi_install_settings = {"packages": ["something-else"]}
    text = run_init("2")
    assert "does not declare" in text
    assert "nothing is claimed" in text
    assert project.registry()["status"] == "ready"


def test_plain_init_does_not_offer_anything(project, monkeypatch, capsys):
    """`--plain` no interactúa: ni preflight, ni menú, ni install.

    El selector es una pregunta; un flag que significa "no preguntes" no puede
    acabar abriendo una.
    """
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)
    project.forget_credentials()
    project.claude_dir.mkdir()
    project.answers[:] = ["1"]

    assert project.module.init(plain=True) == 0

    out = flat(capsys.readouterr().out)
    assert "Local  - install now" not in out
    assert "pi install" not in out
    assert project.pi_install == 0          # un contador, no una lista
    assert project.preflight_calls == []


def test_init_offers_the_memory_setup_only_when_pi_is_not_wired(
        project, monkeypatch, capsys):
    """S2: the offer, its exact wording, its default and when it is not shown."""
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)

    def run_init(answers=(), plain=False):
        project.answers[:] = list(answers)
        capsys.readouterr()
        assert project.module.init(plain=plain) == 0
        return flat(capsys.readouterr().out)

    def installed_commands():
        return [call for call in project.preflight_calls
                if call[:2] != ["pi", "auth"]]

    # Wired: never asked, even with an answer waiting and brew on PATH.
    project.fake_binaries["brew"] = "/opt/homebrew/bin/brew"
    text = run_init(["1"])
    assert MEMORY_PROMPT not in text
    assert installed_commands() == []

    # Not wired, and no brew: the offer and its default, without option 2.
    project.mcp_file.unlink()
    project.fake_binaries.clear()
    text = run_init(["3"])
    assert ("No memory system is wired into Pi. The team's prompts ask the agent "
            "for Engram (mem_search); without it, nothing survives between "
            "sessions.") in text
    assert "1) Setup Engram for Pi (recommended) engram setup pi" in text
    assert "3) Manual - install nothing; print every option and carry on" in text
    assert "2) Install Engram" not in text
    assert MEMORY_PROMPT in text
    assert installed_commands() == []
    # Manual prints every option, so the choice survives this run.
    assert "brew install gentleman-programming/tap/engram" in text
    assert ENGRAM_GO in text
    assert "engram setup pi" in text

    # With brew on PATH, option 2 appears with its command on the next line.
    project.fake_binaries["brew"] = "/opt/homebrew/bin/brew"
    text = run_init(["3"])
    assert ("2) Install Engram with Homebrew, then set it up brew install "
            "gentleman-programming/tap/engram 3) Manual - install nothing; "
            "print every option and carry on") in text

    # The words are accepted too.
    project.fake_binaries.clear()
    text = run_init(["manual"])
    assert MEMORY_PROMPT in text
    assert installed_commands() == []

    # An answer nobody recognises is asked once more, then means Manual.
    text = run_init(["later", "whenever"])
    assert text.count(MEMORY_PROMPT) == 2
    assert "'later' is not one of the three options: asking once more." in text
    assert "No option was chosen: Engram was not set up." in text
    assert installed_commands() == []

    # A terminal that is not interactive is never asked.
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: False)
    assert MEMORY_PROMPT not in run_init(["1"])
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)

    # Nor with `--plain`: a flag that means "do not ask" cannot open a question.
    assert MEMORY_PROMPT not in run_init(["1"], plain=True)
    assert installed_commands() == []


def test_init_never_downloads_a_release_binary_itself(project, monkeypatch,
                                                      capsys):
    """S3: the guide publishes no checksums, so only verifying tools are used."""
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)
    project.mcp_file.unlink()
    project.fake_binaries["brew"] = "/opt/homebrew/bin/brew"

    def run_init(answers=()):
        project.answers[:] = list(answers)
        capsys.readouterr()
        assert project.module.init() == 0
        return flat(capsys.readouterr().out)

    # Manual prints what a human can run: package managers, never an archive.
    text = run_init(["3"])
    assert "brew install gentleman-programming/tap/engram" in text
    assert ENGRAM_GO in text
    for download in ("curl", "wget", ".tar.gz", "tar -", "https://"):
        assert download not in text

    # Homebrew, then the wiring: the two commands, in order, and nothing else.
    run_init(["2"])
    assert [call for call in project.preflight_calls
            if call[:2] != ["pi", "auth"]] == [ENGRAM_BREW, ENGRAM_SETUP]
    ran = " ".join(" ".join(call) for call in project.preflight_calls)
    for download in ("curl", "wget", "http"):
        assert download not in ran


def test_init_reports_the_declaration_it_read_back(project, monkeypatch,
                                                   capsys):
    """S4: the file, read again, and never a claim that memory works."""
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)
    project.mcp_file.unlink()

    def run_init(answers=()):
        project.answers[:] = list(answers)
        capsys.readouterr()
        assert project.module.init() == 0
        return flat(capsys.readouterr().out)

    text = run_init(["1"])
    assert project.preflight_calls[-1] == ENGRAM_SETUP
    assert project.mcp_file.exists()
    assert str(project.mcp_file) in text
    assert "'engram'" in text
    assert "engram ps" in text
    assert "Whether memory works is not knowable from here" in text
    # What is left after the honest sentence claims nothing about the result.
    claims = text.replace("Whether memory works is not knowable from here", "")
    for claim in ("memory works", "is working", "installed successfully",
                  "memory is ready", "is ready"):
        assert claim not in claims

    # Setup finished and declared nothing: the file is the only evidence.
    project.mcp_file.unlink()
    project.engram_declaration = {"mcpServers": {"other": {"command": "other"}}}
    text = run_init(["1"])
    assert "does not mention Engram" in text
    assert "nothing is claimed" in text
    assert "engram ps" not in text
    assert "engram" not in project.mcp_file.read_text(encoding="utf-8").casefold()

    # A refused setup warns, claims nothing, and the run stays intact.
    project.mcp_file.unlink()
    project.engram_declaration = {"mcpServers": {"engram": {"command": "engram"}}}
    project.engram_setup = 1
    text = run_init(["1"])
    assert "The Engram setup failed (exit 1)" in text
    assert "the integration could not be written" in text
    assert "the run continues" in text
    assert not project.mcp_file.exists()
    assert project.registry()["status"] == "ready"
