"""How many times each command asks the workspace and herdr-core (S8).

A baseline is only worth having if it is pinned where a change shows up in the
diff. The numbers below were measured on the tree that accepted `team.py`, before
the verdict learned to read a terminal's foreground process, so T2's added cost
appears here as a reviewed change instead of an unremarked slowdown.

The rule they encode: one read of the workspace per run, and herdr-core asked
once per terminal rather than once per role.
"""

import pytest

from support import live_tab, seed_live, write_registry

ROLES = {
    "orchestrator": {"name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
                     "pane_id": "p1", "app": "pi", "pid": 500},
    "worker_1": {"name": "Worker 1", "tab_id": "tb2", "terminal_id": "t2",
                 "pane_id": "p2", "app": "pi", "pid": 501},
}


def _tally(project) -> tuple[int, int]:
    state = project.read_state()
    return len(state.get("calls", [])), len(state.get("hc_calls", []))


@pytest.fixture
def two_roles(project):
    write_registry(project, tabs=ROLES)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500),
                        live_tab("tb2", "Worker 1", "t2", pid=501)])
    return project


def _cost(project, call) -> tuple[int, int]:
    before = _tally(project)
    call()
    after = _tally(project)
    return after[0] - before[0], after[1] - before[1]


def test_status_reads_the_workspace_once_and_each_terminal_once(two_roles, capsys):
    assert _cost(two_roles, lambda: two_roles.module.status(as_json=True)) == (1, 2)
    capsys.readouterr()


def test_ls_reads_the_workspace_once_and_each_terminal_once(two_roles, capsys):
    """One `ls` for herdr-app, one `get` per terminal, and its own `hc ls`."""
    assert _cost(two_roles, lambda: two_roles.module.ls(as_json=True)) == (1, 3)
    capsys.readouterr()


def test_doctor_asks_no_workspace_state_and_lists_the_core_once(two_roles, capsys):
    assert _cost(two_roles, lambda: two_roles.module.doctor(as_json=True)) == (0, 1)
    capsys.readouterr()


def test_discover_is_offline_unless_it_is_asked_to_look(two_roles, capsys):
    assert _cost(two_roles, lambda: two_roles.module.discover()) == (0, 0)
    capsys.readouterr()


def test_start_with_nothing_to_create_reads_the_workspace_once(two_roles, capsys):
    assert _cost(two_roles, lambda: two_roles.module.start()) == (1, 2)
    capsys.readouterr()
