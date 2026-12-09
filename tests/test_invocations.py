# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""How many times each command asks the workspace and herdr-core (S8).

A baseline is only worth having if it is pinned where a change shows up in the
diff. The numbers below were measured on `e0abd19`, the tree that accepted
`team.py` and pinned them, and they did not move when T2 made the verdict read
the terminal's foreground: the pid was already read from herdr-core, and the
foreground rides the same answer. A cost that came out of a shared memo is a
reviewed fact, not an unremarked slowdown.

The rule they encode: one read of the workspace per run, and herdr-core asked
once per terminal rather than once per role.

One command had no row here because its decision bought nothing: the offer
`init` makes before the interview read `app`, the workspace's claim, and closed
tabs on it, so it paid no `hc get` and reached the opposite verdict `torcha
start` reaches about the same tab. Its row is the last test: the decision now
buys the verdict, and it pays one read per named role tab.
"""

import json

import pytest

from support import (TABS, declare, live_tab, notice_sends, role_tab, seed_live,
                     team_registry, write_registry)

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
    """Two roles the configuration declares, the registry records and Herdr runs.

    `agents.json` declares them, so the merged view reports them and nothing
    else: a cost measured on a project whose file declared five roles while the
    registry recorded two would be a cost measured on a disagreement.
    """
    declare(project, *ROLES)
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


def test_doctor_asks_no_workspace_state_and_lists_the_core_once(two_roles, capsys):
    assert _cost(two_roles, lambda: two_roles.module.doctor(as_json=True)) == (0, 1)
    capsys.readouterr()


def test_init_discover_is_offline_unless_it_is_asked_to_look(two_roles, capsys):
    assert _cost(two_roles, lambda: two_roles.module.init(discover=True)) == (0, 0)
    capsys.readouterr()


def test_start_with_nothing_to_create_reads_the_workspace_once(two_roles, capsys):
    assert _cost(two_roles, lambda: two_roles.module.start()) == (1, 2)
    capsys.readouterr()


def _get_calls(project) -> list[str]:
    """The terminals herdr-core was asked about, in the order it was asked."""
    return [call[1] for call in project.read_state().get("hc_calls", [])
            if call[:1] == ["get"]]


def test_the_verdict_pays_one_get_per_terminal_and_never_per_role(two_roles,
                                                                 capsys):
    """Two roles in two terminals: two reads, not one per `role_state` (T2).

    The verdict needs the terminal's foreground and the pid inside it, and both
    come out of the same `hc get`; the snapshot's memo is what keeps a team of
    eight from costing eight times what one role costs.
    """
    assert two_roles.module.status(as_json=True) == 0
    capsys.readouterr()

    assert _get_calls(two_roles) == ["t1", "t2"]


def test_the_orchestrator_notice_reads_its_terminal_once(project, monkeypatch,
                                                         capsys):
    """Three questions about one terminal, one `hc get` for the three.

    The notice is gated on the orchestrator's terminal running the configured
    executable, not being this command's own terminal and not being a shell.
    Each question used to buy its own read, so one run paid three for one answer;
    with the memo the terminal is read once.
    """
    team_registry(project)
    notice_sends(project, monkeypatch)

    assert project.module.handoff_command.prepare(role="worker_1",
                                                  timeout=0.2,
                                                  interval=0.01) == 0
    capsys.readouterr()

    # The worker's terminal is read twice -- its foreground, which answers both
    # the "is the agent there" and the "is it this command's own terminal"
    # questions, then the OSC state that the handoff order reports -- and the
    # orchestrator's once, for all three questions the notice asks about it.
    # Before this collapse the same run read t2 three times and t1 three times.
    assert _get_calls(project) == ["t2", "t2", "t1"]
    assert _get_calls(project).count("t1") == 1


def test_the_catch_up_pays_the_guard_and_the_send(two_roles, capsys):
    """`handoff catch-up` costs what `recover` cost: reading a live terminal.

    One read of the workspace, for the tab the registry records for the role:
    a terminal running the right executable is not enough when the id was reused
    and now carries another role's tab. The guard asks two questions of that one
    terminal -- is the configured agent in its foreground, is it the terminal
    running this command -- and the run's memo answers both from one `hc get`.
    The OSC state that decides whether the message queues is read separately,
    because a send in flight is not decided by an answer taken before the
    previous turn ended. Then the send itself. Nothing is created or moved.
    """
    assert _cost(two_roles,
                 lambda: two_roles.module.catch_up("orchestrator")) == (1, 3)

    assert _get_calls(two_roles) == ["t1", "t1"]
    capsys.readouterr()


def test_the_call_up_decision_pays_one_get_per_role_tab(project):
    """The offer's decision, measured: one `hc get` per role tab and no more.

    Before this change the offer decided from the workspace's claim and read no
    terminal at all: this fixture paid zero `hc get` to decide which of its two
    tabs to close, and then destroyed whichever tab claimed nothing. The claim is
    not the verdict, so the decision buys the verdict, and the price is one read
    per named role tab -- the shape `status` already has (one per terminal, never
    one per role, never one per tab offered).

    The tab that *claims* an agent is read too: without that read the run cannot
    tell a tab that is really running from one whose claim covers a bare shell,
    and telling those two apart is the whole point of asking.
    """
    folder = str(project.root)
    config = {"pi": {"executable": "pi", "bootstrap": "greet"},
              "tabs": [dict(TABS[0], role="", instructions=""),
                       dict(TABS[1], role="", instructions="")]}
    (project.root / ".torcha/agents.json").write_text(json.dumps(config))
    space = {"id": "sp01", "name": "proj", "folder": folder, "active": True,
             "tabs": [role_tab(1, "Orquestador", folder),
                      role_tab(2, "Worker 1", folder, app=None)]}
    project.state.write_text(json.dumps({"spaces": [space], "calls": []}))
    tabs = project.module.live.inspect_space(space, [])

    closable = project.module.init_launch._closable_roles(
        config["tabs"], tabs, None, config)

    # One tab is closeable, and both were read: the offered one for the decision,
    # the claimed one so the claim could be contradicted.
    assert [item["key"] for item, _tab in closable] == ["worker_1"]
    assert _get_calls(project) == ["t-01", "t-02"]
