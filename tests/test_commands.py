# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for the torcha commands, `init` excepted.

`status`, `start`, `handoff catch-up`, `doctor` and `handoff`: each one is
exercised as a command,
through what it prints, sends, writes and exits with. The files and
formats those commands read stay in `tests/test_torcha.py`; the harness
they all share lives in `tests/support.py` and `tests/conftest.py`.
"""

from __future__ import annotations

import io
import json
import os
import re
import socket
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

import pytest

import torcha.cli as cli_module

from support import (
    FOREIGN_ID,
    HEAD,
    MOVED,
    SESSION,
    SRC_DIR,
    TABS,
    a_space_without_the_role,
    abandoned_commit,
    career_ops_space_with_a_dead_agent,
    catch_up_registry,
    catch_up_text,
    commit_empty,
    consumed_series,
    created_tab,
    declare,
    fill_on_send,
    force_glob_order,
    handoff_asks,
    handoff_documents_on_disk,
    handoff_registry,
    iso_ago,
    live_space,
    live_tab,
    local_author_file,
    status_live_tabs,
    status_registry_tabs,
    status_rows,
    made_tabs,
    make_old_layout,
    nested_handoff,
    no_author_anywhere,
    notice_sends,
    one_role,
    other_project,
    parking_space,
    parsers_from_the_cli,
    pinned_repository,
    presence_block,
    record_sends,
    registry_bytes,
    render_bootstrap,
    repo_head_now,
    reusable_handoff,
    run_cli,
    seed_bootstrap_file,
    seed_live,
    select_calls,
    sent,
    silence_role,
    snapshot_tree,
    start_registry,
    status_roles,
    status_space,
    team_registry,
    valid_handoff,
    without_binaries,
    without_prefix,
    write_agent,
    write_registry,
    write_status_handoff,
    write_transcript,
    written_snapshot,
)


# --- status -----------------------------------------------------------------


def test_status_reports_an_alive_role(project, capsys):
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "app": "pi", "pid": 500}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])

    declare(project, "orchestrator")
    assert project.module.status(as_json=True) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["roles"][0]["state"] == "alive"
    assert payload["summary"] == {"total": 1, "declared": 1, "adopted": 1,
                                  "alive": 1, "diverged": False}


def test_status_reports_a_down_role_without_failing(project, capsys):
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "app": None, "pid": None}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])

    declare(project, "orchestrator")
    assert project.module.status(as_json=True) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["roles"][0]["state"] == "down"
    assert payload["summary"]["alive"] == 0


def test_a_registry_that_still_carries_the_app_claim_is_used_as_before(project,
                                                                      capsys):
    """No migration: an older registry loads and rules exactly like a new one.

    `app` left the schema, and nothing reads it, so a file that still carries it
    -- written by the torcha that recorded the claim -- is not a different kind
    of registry. The two runs below differ only in that key, and the second one
    carries a claim that would be wrong if anything believed it: same verdict,
    same detail, same exit code.
    """
    entry = {"name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
             "pane_id": "p1", "pid": 500}
    write_registry(project, tabs={"orchestrator": dict(entry)})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])

    declare(project, "orchestrator")
    assert project.module.status(as_json=True) == 0
    without_the_claim = json.loads(capsys.readouterr().out)

    write_registry(project, tabs={"orchestrator": {**entry, "app": "claude"}})
    assert project.module.status(as_json=True) == 0
    with_the_claim = json.loads(capsys.readouterr().out)

    assert with_the_claim == without_the_claim
    assert with_the_claim["roles"][0]["state"] == "alive"


def test_status_does_not_trust_the_app_the_workspace_claims(project, capsys):
    """tabcabin, 2026-12-02: `ls` claimed `app: pi` over a bash, and it read alive.

    `app` is what the workspace says about a tab; the program in the terminal's
    foreground is what the tab is. The porteador tab reported `app: pi` while
    `/usr/bin/bash` had the foreground, and `status` called that role alive.
    """
    write_registry(project, tabs={"orchestrator": {
        "name": "Porteador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "app": "pi", "pid": 500}})
    seed_live(project, [live_tab("tb1", "Porteador", "t1", pid=500,
                                 fg=["/usr/bin/bash"])])

    declare(project, "orchestrator")
    assert project.module.status(as_json=True) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["roles"][0]["state"] == "down"
    assert payload["roles"][0]["detail"] == "no agent (shell)"
    assert payload["summary"] == {"total": 1, "declared": 1, "adopted": 1,
                                  "alive": 0, "diverged": False}


def test_status_does_not_rule_when_the_core_cannot_name_the_foreground(
        project, capsys):
    """`hc` down: the terminal exists, so the role is neither missing nor alive.

    The workspace still reports the tab and the registry still points at it. The
    one thing that decides the verdict is the foreground program, and nobody can
    name it, so the honest state is `unknown` instead of a guessed `down`.
    """
    write_registry(project, tabs={"orchestrator": {
        "name": "Porteador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "app": "pi", "pid": 500}})
    seed_live(project, [live_tab("tb1", "Porteador", "t1", pid=500)])
    state = project.read_state()
    state["hc_down"] = True
    project.state.write_text(json.dumps(state))

    declare(project, "orchestrator")
    assert project.module.status(as_json=True) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["roles"][0]["state"] == "unknown"
    assert payload["roles"][0]["detail"] == "the foreground process could not be read"
    assert payload["summary"] == {"total": 1, "declared": 1, "adopted": 1,
                                  "alive": 0, "diverged": False}


def test_status_reports_another_program_as_no_agent(project, capsys):
    """A foreground that is neither the executable nor a shell is still no agent.

    The detail names the program instead of calling every non-agent tab a shell.
    """
    write_registry(project, tabs={"orchestrator": {
        "name": "Porteador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "app": "pi", "pid": 500}})
    seed_live(project, [live_tab("tb1", "Porteador", "t1", pid=500,
                                 fg=["/usr/bin/vim"])])

    declare(project, "orchestrator")
    assert project.module.status(as_json=True) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["roles"][0]["state"] == "down"
    assert payload["roles"][0]["detail"] == "no agent (vim)"


def test_status_keeps_working_without_a_configuration(project, capsys):
    """The verdict reads the executable, so `status` must not start needing a file.

    `status` rules on the registry alone; a project whose `agents.json` is gone
    still gets a verdict, taken against the default executable.
    """
    (project.root / ".torcha/agents.json").unlink()
    write_registry(project, tabs={"orchestrator": {
        "name": "Porteador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "app": "pi", "pid": 500}})
    seed_live(project, [live_tab("tb1", "Porteador", "t1", pid=500)])

    assert project.module.status(as_json=True) == 0

    assert json.loads(capsys.readouterr().out)["roles"][0]["state"] == "alive"


def test_status_refuses_a_configuration_it_cannot_read(project):
    """An executable nobody can read is refused, not guessed at."""
    write_registry(project, tabs={"orchestrator": {
        "name": "Porteador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "app": "pi", "pid": 500}})
    seed_live(project, [live_tab("tb1", "Porteador", "t1", pid=500)])
    (project.root / ".torcha/agents.json").write_text("{not json")

    with pytest.raises(project.module.TorchaError, match="Could not read"):
        project.module.status()


def test_status_rules_with_the_configured_executable(project, capsys):
    """S4: one role, one verdict, whatever `pi.executable` configures.

    The verdict is taken against the executable `agents.json` configures, read
    from the same file the command now compares the registry with: a second
    reader with another default would call the same live role alive and down.
    """
    (project.root / ".torcha/agents.json").write_text(json.dumps({
        "pi": {"executable": "claude", "bootstrap": "greet"},
        "tabs": [{"key": "orchestrator", "name": "Porteador",
                  "role": "Coordina.", "instructions": ""}]}))
    write_registry(project, tabs={"orchestrator": {
        "name": "Porteador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "app": "claude", "pid": 500}})
    seed_live(project, [live_tab("tb1", "Porteador", "t1", app="claude",
                                 pid=500, fg=["claude"])])

    assert project.module.status(as_json=True) == 0
    status_role = json.loads(capsys.readouterr().out)["roles"][0]

    assert status_role["state"] == "alive"
    assert status_role["detail"] == "pid 500"


def test_status_reports_a_tab_that_no_longer_exists(project, capsys):
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "app": "pi", "pid": 500}})
    seed_live(project, [live_tab("tb2", "Other", "t2", pid=500)])

    assert project.module.status(as_json=True) == 1

    payload = json.loads(capsys.readouterr().out)
    assert payload["roles"][0]["state"] == "missing"
    assert "the tab" in payload["roles"][0]["detail"]
    assert payload["summary"]["diverged"] is True


def test_status_reports_a_terminal_that_no_longer_exists(project, capsys):
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "app": "pi", "pid": 500}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t9", pid=500)])

    assert project.module.status(as_json=True) == 1

    payload = json.loads(capsys.readouterr().out)
    assert payload["roles"][0]["state"] == "missing"
    assert "the terminal" in payload["roles"][0]["detail"]


def test_status_reports_a_replaced_session(project, capsys):
    """The pid is the second reason for `moved`, and it survives on its own."""
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "app": "pi", "pid": 500,
        "session_id": SESSION}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=777,
                                 session=SESSION)])

    assert project.module.status(as_json=True) == 1

    payload = json.loads(capsys.readouterr().out)
    assert payload["roles"][0]["state"] == "moved"
    assert payload["roles"][0]["detail"] == "the pid changed: 500 → 777"


def test_alive_needs_the_recorded_session_and_not_only_the_executable(project,
                                                                     capsys):
    """S2: a role is alive when the foreground runs the recorded conversation.

    The argv is the one torcha launches, `--session-id` included, because that
    is what makes the running conversation readable from the same `hc get` the
    verdict already pays for.
    """
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "pid": 500, "session_id": SESSION}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500,
                                 fg=["pi", "--skill", "/team/SKILL.md",
                                     "--session-id", SESSION,
                                     "@.torcha/bootstrap/orchestrator.md"])])

    declare(project, "orchestrator")
    assert project.module.status(as_json=True) == 0

    role = status_roles(capsys)[0]
    assert role["state"] == "alive"
    assert role["detail"] == "pid 500"


def test_the_session_flag_is_read_in_the_spelling_pi_accepts(project, capsys):
    """A real tab ran `pi --session <id>`, and the verdict called it unreadable.

    `hc get t9y` on this machine showed `["pi","--session","01a232fd-…","--skill",…]`:
    the recorded conversation, spelled without `-id`. Torcha writes
    `--session-id`, but Pi accepts both, so a parser that knew one spelling
    refused to resume a tab that was already on the right session.
    """
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "pid": 500, "session_id": SESSION}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500,
                                 fg=["pi", "--session", SESSION])])

    declare(project, "orchestrator")
    assert project.module.status(as_json=True) == 0

    role = status_roles(capsys)[0]
    assert (role["state"], role["detail"]) == ("alive", "pid 500")


def test_the_session_is_read_in_either_spelling_and_never_invented(project,
                                                                  capsys):
    """`--session-id=<id>` counts as the id; a flag where an id belongs counts as
    no id at all, which is evidence of nothing rather than of another conversation.

    The verdict reads the argv the program was given, and a command line is not
    always the one torcha wrote.
    """
    write_registry(project, tabs={
        "orchestrator": {"name": "Orquestador", "tab_id": "tb1",
                         "terminal_id": "t1", "pane_id": "p1", "pid": 500,
                         "session_id": SESSION},
        "worker_1": {"name": "Worker 1", "tab_id": "tb2", "terminal_id": "t2",
                     "pane_id": "p2", "pid": 501, "session_id": SESSION}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500,
                                 fg=["pi", f"--session-id={SESSION}"]),
                        live_tab("tb2", "Worker 1", "t2", pid=501,
                                 fg=["pi", "--session-id", "--verbose"])])

    # Both roles are on the recorded conversation as far as anything can tell,
    # so nothing diverges and the command succeeds.
    declare(project, "orchestrator", "worker_1")
    assert project.module.status(as_json=True) == 0

    roles = status_roles(capsys)
    assert (roles[0]["state"], roles[0]["detail"]) == ("alive", "pid 500")
    # An id that is not there says nothing about which conversation runs: a Pi
    # resumed by hand looks exactly like this and may well be on the recorded
    # session. Claiming otherwise called a healthy role broken.
    assert (roles[1]["state"], roles[1]["detail"]) == ("alive", "pid 501")


def test_a_pi_running_another_session_is_moved_naming_both(project, capsys):
    """S3: a different conversation in the role's tab is `moved`, not `alive`."""
    other = "01a21214-4e63-7118-9a50-74009be0c4b9"
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "pid": 500, "session_id": SESSION}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500,
                                 session=other)])

    assert project.module.status(as_json=True) == 1

    role = status_roles(capsys)[0]
    assert role["state"] == "moved"
    assert role["detail"] == f"the session changed: {SESSION} → {other}"


def test_a_pi_started_by_hand_is_not_accused_of_another_conversation(
        project, capsys):
    """A `pi` typed by hand carries no `--session-id`, and that proves nothing.

    This test used to assert the opposite, on the reading that a hand-started Pi
    is running some other conversation. A real case in career-ops disproved it:
    the human started Pi by hand **and resumed the role's session inside it**, so
    the tab held exactly the recorded conversation while its argv carried no id.
    The argv says how a program was started, never which conversation it holds, so
    an absent id is no evidence and only an id that is there can be compared.
    """
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "pid": 500, "session_id": SESSION}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500,
                                 fg=["pi"])])

    declare(project, "orchestrator")
    assert project.module.status(as_json=True) == 0

    role = status_roles(capsys)[0]
    assert (role["state"], role["detail"]) == ("alive", "pid 500")


def test_nothing_recorded_leaves_the_executable_as_the_only_evidence(
        project, capsys):
    """No recorded session, nothing to compare: the legacy entry, as before.

    A registry written before sessions were recorded cannot say which
    conversation a role should be running, so whatever Pi runs in its tab is the
    role. This is the rule applied to an empty record, not a hole in it.
    """
    write_registry(project, tabs={
        "orchestrator": {"name": "Orquestador", "tab_id": "tb1",
                         "terminal_id": "t1", "pane_id": "p1", "pid": 500,
                         "session_id": None},
        "worker_1": {"name": "Worker 1", "tab_id": "tb2", "terminal_id": "t2",
                     "pane_id": "p2", "pid": 501, "session_id": None}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500,
                                 fg=["pi"]),
                        live_tab("tb2", "Worker 1", "t2", pid=501,
                                 session="01a21214-4e63-7118")])

    declare(project, "orchestrator", "worker_1")
    assert project.module.status(as_json=True) == 0

    roles = status_roles(capsys)
    assert [role["state"] for role in roles] == ["alive", "alive"]


def test_moved_names_the_session_when_the_pid_changed_too(project, capsys):
    """Two differences at once: one sentence, and it says which one it found."""
    other = "01a21214-4e63-7118-9a50-74009be0c4b9"
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "pid": 500, "session_id": SESSION}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=777,
                                 session=other)])

    assert project.module.status(as_json=True) == 1

    role = status_roles(capsys)[0]
    assert role["state"] == "moved"
    assert role["detail"] == f"the session changed: {SESSION} → {other}"


def test_a_shell_in_a_role_tab_stays_down_whatever_was_recorded(project, capsys):
    """No agent in front: `down`, and the session is not compared at all."""
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "pid": 500, "session_id": SESSION}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])

    declare(project, "orchestrator")
    assert project.module.status(as_json=True) == 0

    role = status_roles(capsys)[0]
    assert role["state"] == "down"
    assert role["detail"] == "no agent (shell)"


def test_status_notes_a_renamed_tab_without_failing(project, capsys):
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "app": "pi", "pid": 500}})
    seed_live(project, [live_tab("tb1", "Orchestrator", "t1", pid=500)])

    declare(project, "orchestrator")
    assert project.module.status(as_json=True) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["roles"][0]["state"] == "alive"
    assert "renamed" in payload["roles"][0]["detail"]


def test_status_needs_a_registry(project):
    (project.root / ".torcha" / "registry.json").unlink(missing_ok=True)
    seed_live(project, [])

    with pytest.raises(project.module.TorchaError, match="registry"):
        project.module.status()


# --- status: the detail that decides a handoff -------------------------------


def test_status_reports_the_age_and_the_head_of_the_newest_handoff(project, capsys):
    one_role(project)
    head = commit_empty(project, "the head the agent recorded")
    write_status_handoff(project, "orchestrator", head,
                         created_at=iso_ago(days=3),
                         handoff_id="11111111-1111-4111-8111-111111111111")
    newest = write_status_handoff(project, "orchestrator", head,
                                  created_at=iso_ago(hours=2),
                                  handoff_id="22222222-2222-4222-8222-222222222222")

    declare(project, "orchestrator")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert head[:7] in out
    assert "2h ago" in out                      # la antigüedad del más nuevo
    assert "3d ago" not in out                  # el anterior no se cuela

    assert project.module.status(as_json=True) == 0
    handoff = status_roles(capsys)[0]["handoff"]
    assert handoff["present"] is True
    assert handoff["handoff_id"] == "22222222-2222-4222-8222-222222222222"
    assert handoff["path"] == str(newest)
    assert handoff["head"] == head
    assert 7200 <= handoff["age_seconds"] < 7400


def test_status_says_a_role_has_no_handoff_on_its_own_line(project, capsys):
    """Un rol sin handoff no se omite: lo dice, y no hace fallar el comando."""
    write_registry(project, tabs={
        "orchestrator": {"name": "Orquestador", "tab_id": "tb1",
                         "terminal_id": "t1", "pane_id": "p1", "app": "pi",
                         "pid": 500},
        "worker_1": {"name": "Worker 1", "tab_id": "tb2", "terminal_id": "t2",
                     "pane_id": "p2", "app": "pi", "pid": 501}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500),
                        live_tab("tb2", "Worker 1", "t2", pid=501)])

    declare(project, "orchestrator", "worker_1")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    said = [line for line in out.splitlines() if "no handoff:" in line]
    assert len(said) == 2                       # una por rol, ninguna omitida
    assert sum("nothing to compare: there is no handoff" in line
               for line in out.splitlines()) == 2

    assert project.module.status(as_json=True) == 0
    roles = status_roles(capsys)
    assert [role["handoff"]["present"] for role in roles] == [False, False]
    assert all(role["drift"]["commits"] is None for role in roles)
    assert all("no handoff" in role["drift"]["detail"] for role in roles)


def test_status_measures_how_far_the_repository_moved(project, capsys):
    # El estado de torcha no ensucia el árbol: es lo que un proyecto real
    # hace, y este repo hace, para que `status` hable del trabajo, no de su store.
    (project.root / ".git" / "info" / "exclude").write_text(".torcha/\n")

    one_role(project)
    head = commit_empty(project, "the handoff point")
    write_status_handoff(project, "orchestrator", head)
    commit_empty(project, "one")
    commit_empty(project, "two")

    declare(project, "orchestrator")
    assert project.module.status(as_json=True) == 0
    drift = status_roles(capsys)[0]["drift"]
    assert drift["commits"] == 2
    assert drift["ancestor"] is True
    assert drift["dirty"] is False
    assert drift["dirty_files"] == 0

    (project.root / "notes.txt").write_text("work in progress\n")

    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert "2 commit(s)" in out
    assert "1 uncommitted file(s)" in out

    assert project.module.status(as_json=True) == 0
    drift = status_roles(capsys)[0]["drift"]
    assert drift["commits"] == 2
    assert drift["dirty"] is True
    assert drift["dirty_files"] == 1


def test_status_says_a_rewritten_branch_instead_of_inventing_a_count(project, capsys):
    one_role(project)
    write_status_handoff(project, "orchestrator", abandoned_commit(project))

    declare(project, "orchestrator")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert "not an ancestor" in out
    assert "rebased or rewritten" in out

    assert project.module.status(as_json=True) == 0
    drift = status_roles(capsys)[0]["drift"]
    assert drift["ancestor"] is False
    assert drift["commits"] is None             # no se inventa una cuenta


def test_status_reports_the_tokens_of_the_last_turn(project, pi_agent, capsys):
    session = "01a1f453-0174-7369-9a3a-111111111111"
    one_role(project, session_id=session)
    path = write_transcript(pi_agent, session)

    declare(project, "orchestrator")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert "176,283 tokens on the last turn" in out
    assert "model test-model" in out
    assert "no percentage" in out               # Pi no dijo ninguno
    assert "%" not in out                      # ni se divide por una ventana

    assert project.module.status(as_json=True) == 0
    usage = status_roles(capsys)[0]["usage"]
    assert usage["total_tokens"] == 176283
    assert usage["model"] == "test-model"
    assert usage["transcript"] == str(path)
    assert usage["context_window"] is None
    assert usage["percent"] is None


def test_status_says_how_much_of_the_last_turn_was_cache_re_read(
        project, pi_agent, capsys):
    """865k parecían ocupación: 861k eran caché releída, y la línea lo dice."""
    session = SESSION
    one_role(project, session_id=session)
    write_transcript(pi_agent, session, model="deepseek-v4.1-flash",
                     total=865487, cache_read=861184)
    (pi_agent / "models-store.json").write_text(json.dumps({
        "opencode-go": {"models": [
            {"id": "deepseek-v4.1-flash", "contextWindow": 1000000}]}}))

    declare(project, "orchestrator")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert "865,487 tokens on the last turn" in out
    assert "861,184 of them cache re-read" in out
    assert "model deepseek-v4.1-flash" in out
    assert "%" not in out                      # el catálogo no es una ocupación
    assert "1,000,000" not in out               # la ventana no entra en la frase

    assert project.module.status(as_json=True) == 0
    usage = status_roles(capsys)[0]["usage"]
    assert usage["total_tokens"] == 865487
    assert usage["percent"] is None


def test_a_catalogue_window_is_a_size_not_a_percentage(project, pi_agent, capsys):
    """La ventana del catálogo queda como tamaño: no se divide por ella."""
    session = "01a1f453-0174-7369-9a3a-222222222222"
    one_role(project, session_id=session)
    write_transcript(pi_agent, session)
    (pi_agent / "models.json").write_text(json.dumps({"providers": {"local": {
        "models": [{"id": "test-model", "contextWindow": 200000}]}}}))

    declare(project, "orchestrator")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert "176,283 tokens on the last turn" in out
    assert "%" not in out
    assert "200,000" not in out

    assert project.module.status(as_json=True) == 0
    usage = status_roles(capsys)[0]["usage"]
    assert usage["context_window"] == 200000    # el tamaño sigue disponible
    assert usage["percent"] is None


def test_a_stated_window_without_a_stated_percentage_is_not_divided(
        project, pi_agent, capsys):
    """Pi dijo la ventana y ningún porcentaje: se nombra la ventana, no se divide."""
    session = SESSION
    one_role(project, session_id=session)
    write_transcript(pi_agent, session, model="deepseek-v4.1-flash",
                     total=473271, presence=presence_block(contextWindow=1000000))

    declare(project, "orchestrator")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert "window 1,000,000 tokens as Pi states it" in out
    assert "no percentage stated by Pi" in out
    assert "%" not in out

    assert project.module.status(as_json=True) == 0
    usage = status_roles(capsys)[0]["usage"]
    assert usage["context_window"] == 1000000
    assert usage["percent"] is None


def test_status_prefers_the_percentage_the_transcript_states(
        project, pi_agent, capsys):
    """Pi ya calculó el porcentaje: se usa el suyo, no el que sale de dividir."""
    session = SESSION
    one_role(project, session_id=session)
    write_transcript(
        pi_agent, session, model="deepseek-v4.1-flash", total=176283,
        presence=[presence_block(contextPct=23, contextTokens=230365,
                                 contextWindow=1000000),
                  presence_block(contextPct=47, contextTokens=473271,
                                 contextWindow=1000000)])

    declare(project, "orchestrator")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert "176,283 tokens" in out
    assert "model deepseek-v4.1-flash" in out
    assert "about 47% of a 1,000,000-token window" in out
    assert "18%" not in out                    # no se recalcula lo que Pi dijo
    assert "23%" not in out                    # la última presencia manda
    assert "no percentage" not in out

    assert project.module.status(as_json=True) == 0
    usage = status_roles(capsys)[0]["usage"]
    assert usage["total_tokens"] == 176283
    assert usage["model"] == "deepseek-v4.1-flash"
    assert usage["percent"] == 47
    assert usage["context_window"] == 1000000


@pytest.mark.parametrize("shape", ["details", "from"])
def test_status_reads_the_presence_record_wherever_the_line_puts_it(
        project, pi_agent, capsys, shape):
    session = SESSION
    one_role(project, session_id=session)
    write_transcript(pi_agent, session,
                     presence=presence_block(contextPct=6, contextTokens=61390,
                                             contextWindow=1000000),
                     presence_shape=shape)

    declare(project, "orchestrator")
    assert project.module.status(as_json=True) == 0
    usage = status_roles(capsys)[0]["usage"]
    assert usage["percent"] == 6
    assert usage["context_window"] == 1000000


def test_status_ignores_a_presence_block_of_another_session(
        project, pi_agent, capsys):
    """Un transcript guarda bloques de otras sesiones (los mete intercom): el
    ajeno no presta ni su porcentaje ni su ventana a este rol."""
    one_role(project, session_id=SESSION)
    write_transcript(
        pi_agent, SESSION, model="deepseek-v4.1-flash", total=473271,
        presence=presence_block(id=FOREIGN_ID, contextPct=6,
                                contextTokens=61390, contextWindow=200000))
    (pi_agent / "models-store.json").write_text(json.dumps({
        "opencode-go": {"models": [
            {"id": "deepseek-v4.1-flash", "contextWindow": 1000000}]}}))

    declare(project, "orchestrator")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert "473,271 tokens on the last turn" in out
    assert "%" not in out                     # no se toma el ajeno ni se divide
    assert "6%" not in out                     # el porcentaje del bloque ajeno
    assert "200,000" not in out                 # ni la ventana del bloque ajeno
    assert "1,000,000" not in out               # ni la del catálogo, como ocupación

    assert project.module.status(as_json=True) == 0
    usage = status_roles(capsys)[0]["usage"]
    assert usage["total_tokens"] == 473271
    assert usage["context_window"] == 1000000
    assert usage["percent"] is None


def test_status_trusts_the_transcript_window_over_the_catalogue(
        project, pi_agent, capsys):
    """La ventana que Pi declara gana a la del catálogo, que puede ser vieja."""
    session = SESSION
    one_role(project, session_id=session)
    write_transcript(pi_agent, session, model="deepseek-v4.1-flash",
                     presence=presence_block(contextPct=6, contextTokens=61390,
                                             contextWindow=1000000))
    (pi_agent / "models-store.json").write_text(json.dumps({
        "opencode-go": {"models": [
            {"id": "deepseek-v4.1-flash", "contextWindow": 200000}]}}))

    declare(project, "orchestrator")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert "about 6% of a 1,000,000-token window" in out
    assert "200,000" not in out


def test_status_falls_back_to_the_model_store_outside_the_providers_block(
        project, pi_agent, capsys):
    """models-store.json guarda cada proveedor en la raíz, no bajo `providers`."""
    session = "01a1f453-0174-7369-9a3a-666666666666"
    one_role(project, session_id=session)
    write_transcript(pi_agent, session, model="deepseek-v4.1-flash", total=473271)
    (pi_agent / "models-store.json").write_text(json.dumps({
        "groq": {"models": [{"id": "other-model", "contextWindow": 32000}]},
        "opencode-go": {"lastModified": "2026-11-20T00:00:00Z", "models": [
            {"id": "another-model", "contextWindow": 65536},
            {"id": "deepseek-v4.1-flash", "contextWindow": 1000000}]}}))

    declare(project, "orchestrator")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert "473,271 tokens on the last turn" in out
    assert "%" not in out
    assert "32,000" not in out

    assert project.module.status(as_json=True) == 0
    usage = status_roles(capsys)[0]["usage"]
    assert usage["context_window"] == 1000000
    assert usage["percent"] is None


def test_status_prefers_the_store_over_the_hand_written_model_file(
        project, pi_agent, capsys):
    """El catálogo que Pi resolvió va antes que un models.json escrito a mano."""
    session = "01a1f453-0174-7369-9a3a-777777777777"
    one_role(project, session_id=session)
    write_transcript(pi_agent, session)
    (pi_agent / "models-store.json").write_text(json.dumps({"local": {
        "models": [{"id": "test-model", "contextWindow": 400000}]}}))
    (pi_agent / "models.json").write_text(json.dumps({"providers": {"local": {
        "models": [{"id": "test-model", "contextWindow": 200000}]}}}))

    declare(project, "orchestrator")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert "176,283 tokens on the last turn" in out
    assert "%" not in out
    assert "200,000" not in out

    assert project.module.status(as_json=True) == 0
    usage = status_roles(capsys)[0]["usage"]
    assert usage["context_window"] == 400000   # el store gana al models.json
    assert usage["percent"] is None


@pytest.mark.parametrize("window", [0, -1, "1000000", True, 2.5])
def test_a_catalogue_window_that_is_not_a_positive_integer_is_ignored(
        project, pi_agent, capsys, window):
    """Una ventana mal escrita no es un número que imprimir: se degrada."""
    session = "01a1f453-0174-7369-9a3a-888888888888"
    one_role(project, session_id=session)
    write_transcript(pi_agent, session)
    (pi_agent / "models-store.json").write_text(json.dumps({"local": {
        "models": [{"id": "test-model", "contextWindow": window}]}}))

    declare(project, "orchestrator")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert "no percentage stated by Pi" in out

    assert project.module.status(as_json=True) == 0
    usage = status_roles(capsys)[0]["usage"]
    assert usage["context_window"] is None
    assert usage["percent"] is None


def test_status_states_a_percentage_the_transcript_gives_without_a_window(
        project, pi_agent, capsys):
    """El porcentaje que Pi dijo se muestra aunque no diga el tamaño."""
    session = SESSION
    one_role(project, session_id=session)
    write_transcript(pi_agent, session,
                     presence=presence_block(contextPct=6, contextTokens=61390))

    declare(project, "orchestrator")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert "about 6% of its context window" in out
    assert "the window size is unknown" in out
    assert "no percentage" not in out

    assert project.module.status(as_json=True) == 0
    usage = status_roles(capsys)[0]["usage"]
    assert usage["percent"] == 6
    assert usage["context_window"] is None


def test_the_tokens_degrade_per_role_not_per_command(project, pi_agent, capsys):
    """Un rol sin transcripción no se lleva por delante los números de otro."""
    known = SESSION
    absent = "01a1f453-0174-7369-9a3a-bbbbbbbbbbbb"
    write_registry(project, tabs={
        "orchestrator": {"name": "Orquestador", "tab_id": "tb1",
                         "terminal_id": "t1", "pane_id": "p1", "app": "pi",
                         "pid": 500, "session_id": known},
        "worker_1": {"name": "Worker 1", "tab_id": "tb2",
                     "terminal_id": "t2", "pane_id": "p2", "app": "pi",
                     "pid": 501, "session_id": absent}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500,
                                 session=known),
                        live_tab("tb2", "Worker 1", "t2", pid=501,
                                 session=absent)])
    write_transcript(pi_agent, known, model="deepseek-v4.1-flash", total=473271,
                     presence=presence_block(contextPct=47, contextTokens=473271,
                                             contextWindow=1000000))

    declare(project, "orchestrator", "worker_1")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert "about 47% of a 1,000,000-token window" in out
    assert f"no transcript for session {absent.split('-')[0][:8]}" in out

    assert project.module.status(as_json=True) == 0
    roles = status_roles(capsys)
    assert roles[0]["usage"]["percent"] == 47
    assert "no transcript" in roles[1]["usage"]["detail"]
    assert roles[1]["usage"]["percent"] is None


def test_status_says_which_source_is_missing_for_the_tokens(project, pi_agent, capsys):
    """Sin session id, sin transcripción y sin store: se dice, no se falla."""
    known = "11111111-2222-4333-8444-555555555555"
    write_registry(project, tabs={
        "orchestrator": {"name": "Orquestador", "tab_id": "tb1",
                         "terminal_id": "t1", "pane_id": "p1", "app": "pi",
                         "pid": 500, "session_id": known},
        "worker_1": {"name": "Worker 1", "tab_id": "tb2", "terminal_id": "t2",
                     "pane_id": "p2", "app": "pi", "pid": 501,
                     "session_id": None}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500,
                                 session=known),
                        live_tab("tb2", "Worker 1", "t2", pid=501)])

    declare(project, "orchestrator", "worker_1")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert "no transcript" in out
    assert "no session id" in out

    assert project.module.status(as_json=True) == 0
    roles = status_roles(capsys)
    assert roles[0]["usage"]["total_tokens"] is None
    assert "no transcript" in roles[0]["usage"]["detail"]
    assert "no session id" in roles[1]["usage"]["detail"]


def test_a_missing_session_store_does_not_fail_the_command(
        project, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / "nowhere"))
    monkeypatch.delenv("PI_SESSION_FILE", raising=False)
    one_role(project, session_id="11111111-2222-4333-8444-666666666666")

    declare(project, "orchestrator")
    assert project.module.status(as_json=True) == 0
    usage = status_roles(capsys)[0]["usage"]
    assert usage["total_tokens"] is None
    assert "no transcript" in usage["detail"]


def test_an_unreadable_handoff_does_not_fail_the_command(project, capsys):
    one_role(project)
    directory = project.root / ".torcha" / "handoffs" / "orchestrator"
    directory.mkdir(parents=True)
    (directory / "broken.json").write_text("{not json")

    declare(project, "orchestrator")
    assert project.module.status() == 0
    out = capsys.readouterr().out
    assert "could not be read" in out

    assert project.module.status(as_json=True) == 0
    handoff = status_roles(capsys)[0]["handoff"]
    assert handoff["present"] is True
    assert handoff["head"] is None


def test_status_keeps_its_contract_with_the_new_detail(project, capsys):
    """Los estados, la divergencia y el código de salida no cambian."""
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "app": "pi", "pid": 500}})
    seed_live(project, [live_tab("tb2", "Other", "t2", pid=500)])

    declare(project, "orchestrator")
    assert project.module.status(as_json=True) == 1
    payload = json.loads(capsys.readouterr().out)
    assert {"registry", "roles", "summary"} <= set(payload)
    assert set(payload) == {"registry", "space", "roles", "undeclared", "summary"}
    assert payload["summary"] == {"total": 1, "declared": 1, "adopted": 1,
                                  "alive": 0, "diverged": True}
    assert payload["roles"][0]["state"] == "missing"
    assert {"role", "name", "state", "detail"} <= set(payload["roles"][0])

    assert project.module.status() == 1
    out = capsys.readouterr().out
    assert "  orchestrator  missing" in out
    assert "0 of 1 role(s) alive" in out


def test_the_handoff_validate_command_names_the_version_that_arrived(project):
    path = project.root / "handoff-v3.json"
    path.write_text(json.dumps(valid_handoff(schema_version=3)))

    result = run_cli(project, "handoff", "validate", "handoff-v3.json")

    assert result.returncode == 1, result.stdout
    assert ("schema_version 3 is not one this torcha reads: it reads schema 1"
            in result.stderr)
    assert "Traceback" not in result.stderr


def test_the_project_field_is_only_checked_inside_the_project(project, tmp_path):
    inside = project.root / ".torcha" / "handoffs" / "orchestrator"
    inside.mkdir(parents=True)
    wrong = inside / "h.json"
    wrong.write_text(json.dumps(valid_handoff(project="other")))

    assert project.module.handoff_command.validate(str(wrong)) == 1

    outside = tmp_path / "h.json"
    outside.write_text(json.dumps(valid_handoff(project="other")))
    assert project.module.handoff_command.validate(str(outside)) == 0


def test_the_command_validates_a_file(project, tmp_path):
    path = tmp_path / "handoff.json"
    path.write_text(json.dumps(valid_handoff()))
    assert project.module.handoff_command.validate(str(path)) == 0

    path.write_text(json.dumps(valid_handoff(status="done")))
    assert project.module.handoff_command.validate(str(path)) == 1


def test_check_head_says_when_it_cannot_verify(project, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(project.module.handoff_command, "repo_head", lambda: None)
    path = tmp_path / "handoff.json"
    path.write_text(json.dumps(valid_handoff()))

    assert project.module.handoff_command.validate(str(path), check_head=True) == 0
    assert "could not read the current commit" in capsys.readouterr().err


def test_check_head_reports_a_moved_repository(project, tmp_path, monkeypatch):
    monkeypatch.setattr(project.module.handoff_command, "repo_head",
                        lambda: "b" * 40)
    path = tmp_path / "handoff.json"
    path.write_text(json.dumps(valid_handoff()))

    assert project.module.handoff_command.validate(str(path)) == 0
    assert project.module.handoff_command.validate(str(path), check_head=True) == 1


# --- start: resume, do not rebuild -----------------------------------------


def test_start_resumes_the_registry_session(project):
    start_registry(project)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])

    assert project.module.start(timeout=0.5, interval=0.01) == 0

    assert "hc_sent" not in project.read_state()          # no se teclea nada
    assert [opts["id"] for opts in project.options_for("tab.close")] == ["tb1"]
    created = project.options_for("tab.new")
    assert created and created[0]["name"] == "Orquestador"
    assert created[0]["space"] == "sp01"
    assert created[0]["folder"] == str(project.root)
    assert created[0]["focus"] == "false"
    assert "--skill" in created[0]["argv"]      # la skill del equipo, siempre
    assert "--session-id" in created[0]["argv"]
    assert SESSION in created[0]["argv"]
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["session_id"] == SESSION
    assert entry["pid"] == created_tab(project, "Orquestador")["terminals"][0]["pid"]


def test_fresh_is_no_longer_an_option_on_start(project):
    """`--fresh` decides a session's birth, and `start` never births one.

    A flag a command cannot honour should not exist on it: a role that is
    already running holds the recorded conversation in its tab, and `start`
    leaves it alone. Minting a session on purpose is `handoff swap`'s job
    and `init`'s, so the parser refuses the spelling here before `--project` is
    applied: nothing is read, closed, created or recorded.
    """
    start_registry(project)
    seed_bootstrap_file(project)
    project.state.write_text(json.dumps(
        {"spaces": [a_space_without_the_role(project)], "calls": []}))
    before = project.registry()

    result = run_cli(project, "start", "--fresh")

    assert result.returncode == 2, result.stdout
    assert result.stdout == ""
    assert "--fresh" in result.stderr
    assert "Traceback" not in result.stderr
    assert project.options_for("tab.new") == []
    assert project.options_for("tab.close") == []
    assert project.registry() == before
    assert project.read_state()["calls"] == []


def test_start_skips_a_tab_that_already_runs_the_agent(project, capsys):
    """The recorded conversation is in the tab: nothing to do, nothing to close."""
    start_registry(project)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500,
                                 session=SESSION)])

    assert project.module.start(timeout=0.5, interval=0.01) == 0
    assert "hc_sent" not in project.read_state()
    assert "already running" in capsys.readouterr().out
    assert project.options_for("tab.close") == []
    assert project.options_for("tab.new") == []


def test_start_leaves_alone_a_tab_another_pi_session_occupies(project, capsys):
    """S4: a rule never deletes a conversation; the human is told the way back.

    The career-ops case: the role's tab holds a Pi, and that Pi is not the
    conversation the registry recorded. Closing the tab would delete live work
    to satisfy a verdict, so `start` reports what it found and stops.
    """
    other = "01a21214-4e63-7118-9a50-74009be0c4b9"
    start_registry(project, pid=500)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=777,
                                 session=other)])
    before = registry_bytes(project)

    assert project.module.start(timeout=0.2, interval=0.01) == 1

    err = capsys.readouterr().err
    assert f"the session changed: {SESSION} → {other}" in err
    assert "torcha start orchestrator --replace" in err
    assert project.options_for("tab.close") == []      # la tab no se toca
    assert project.options_for("tab.new") == []
    assert registry_bytes(project) == before
    assert "hc_sent" not in project.read_state()


def test_start_leaves_a_hand_started_pi_alone_and_calls_it_running(
        project, capsys):
    """A bare `pi` in the role's tab: left alone, and not accused of anything.

    This test used to require the leave-alone message and exit 1, on the reading
    that a hand-started Pi must be another conversation. career-ops disproved it:
    the human started Pi by hand and resumed the role's own session inside it, so
    the argv carries no id while the tab holds exactly the right conversation.
    With no id there is nothing to compare, so `start` does what it did before —
    it skips the tab — and the explicit `--replace` path stays available.
    """
    start_registry(project, pid=500)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=777,
                                 fg=["pi"])])

    assert project.module.start(timeout=0.2, interval=0.01) == 0

    captured = capsys.readouterr()
    assert "already running" in captured.out
    assert "the session changed" not in captured.out + captured.err
    assert project.options_for("tab.close") == []
    assert project.options_for("tab.new") == []


def test_start_replace_is_the_explicit_way_to_take_the_tab_back(project, capsys):
    """S4: `--replace` is the human's choice, so it still closes and reopens.

    The replacement resumes the recorded session: the tab that was holding a
    stranger comes back as the role's conversation, not as a third one.
    """
    other = "01a21214-4e63-7118-9a50-74009be0c4b9"
    start_registry(project, pid=500)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=777,
                                 session=other)])

    assert project.module.start(timeout=0.2, interval=0.01, replace=True) == 0

    assert [opts["id"] for opts in project.options_for("tab.close")] == ["tb1"]
    created = project.options_for("tab.new")
    assert created and SESSION in created[0]["argv"]
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["session_id"] == SESSION
    assert entry["terminal_id"] != "t1"
    assert "resumed" in capsys.readouterr().out


def test_start_refuses_to_type_into_something_that_is_not_a_shell(project):
    start_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None,
                                 pid=77) | {}])
    state = project.read_state()
    state["spaces"][0]["tabs"][0]["terminals"][0]["fg_argv"] = ["vim"]
    project.state.write_text(json.dumps(state))

    assert project.module.start(timeout=0.5, interval=0.01) == 1
    assert "hc_sent" not in project.read_state()
    assert project.options_for("tab.close") == []      # no se cierra a ciegas


def test_one_start_brings_back_every_shell_tab_of_the_team(project, capsys):
    """Several role tabs in a shell come back in ONE run, not one run per role.

    This is the shape a workspace has after a restart: every named tab is there,
    none of them has an agent. The run visits every registered role, closes the
    tab that only holds a shell and opens it again on the session the registry
    recorded, with no flag at all. Measured in the field on five roles; pinned
    here on three so the answer stops depending on a measurement.
    """
    roles = [("orchestrator", "Orquestador", "tb1", "t1", "sess-one"),
             ("revisor", "Revisor", "tb2", "t2", "sess-two"),
             ("auditor", "Auditor Senior", "tb3", "t3", "sess-three")]
    (project.root / ".torcha/agents.json").write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "tabs": [{"key": key, "name": name, "role": "A role.",
                  "instructions": ""}
                 for key, name, _tab, _term, _sess in roles]}))
    write_registry(project, tabs={
        key: {"name": name, "tab_id": tab, "terminal_id": term,
              "pane_id": "p" + term, "app": None, "pid": None,
              "session_id": sess}
        for key, name, tab, term, sess in roles})
    for key, *_rest in roles:
        seed_bootstrap_file(project, key)
    seed_live(project, [live_tab(tab, name, term, app=None)
                        for _key, name, tab, term, _sess in roles])

    assert project.module.start(timeout=2.0, interval=0.01) == 0

    captured = capsys.readouterr()
    for _key, _name, _tab, _term, sess in roles:
        assert f"resumed ({sess})" in captured.out
    assert "the team: 3 started, 0 already running, 0 with problems" \
        in captured.out
    # El rastro `Running:` va a stderr en toda tirada que hable con Herdr; lo que
    # no puede aparecer es una negativa.
    assert "ERROR:" not in captured.err


def test_start_with_nothing_adopted_names_the_command_that_does_it(project,
                                                                  capsys):
    """An empty registry is a refusal with a way out, never a silent zero.

    `start` answered `0 started, 0 already running, 0 with problems` and exited
    0 on a project whose team was never adopted, and when the registry named a
    space Herdr no longer had it blamed the space for a registry that holds
    nothing. Silence reads as success: the registry question comes first.
    """
    write_registry(project, tabs={}, space="sp-ghost")

    assert project.module.start(timeout=0.2, interval=0.01) == 1

    err = capsys.readouterr().err
    assert "run 'torcha init' to adopt the team" in err
    assert "Nothing was started" in err
    assert "no longer exists" not in err


def test_a_single_role_run_counts_that_role_and_not_the_team(project, capsys):
    """The summary names its subject: the team, or the one role that was asked."""
    start_registry(project)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])

    assert project.module.start(role="orchestrator", timeout=1.0,
                                interval=0.01) == 0

    assert "role 'orchestrator': 1 started" in capsys.readouterr().out


ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


class Terminal(io.StringIO):
    """The stdout of a run in a terminal: `isatty` is the whole difference."""

    def isatty(self) -> bool:
        return True


def test_a_terminal_run_shows_the_team_view_and_not_the_engine_trace(
        project, monkeypatch):
    """S1/S2: a terminal gets the roster in place, and Herdr's trace is opt-in.

    The run finds the role's tab holding nothing but a shell and brings it back
    on the session the registry recorded, so the view has to show the row going
    from pending to reopened. Neither `Running: herdr-app …` nor a wait poll may
    reach that stream: they are `--verbose`'s.
    """
    start_registry(project)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])
    terminal = Terminal()
    monkeypatch.setattr(sys, "stdout", terminal)

    assert project.module.start(timeout=0.5, interval=0.01) == 0

    drawn = ANSI.sub("", terminal.getvalue())
    assert drawn.splitlines()[0] == "torcha start · proj"
    assert "○ orchestrator  Orquestador  pending" in drawn
    assert ("✓ orchestrator  Orquestador  reopened · resumed 11111111"
            in drawn)
    assert ("the team: 1 started, 0 already running, 0 with problems"
            in drawn)
    assert "Running: herdr-app" not in drawn
    assert "Waiting for Pi to start" not in drawn


def test_a_failed_row_writes_its_whole_reason_after_the_frame(project, monkeypatch,
                                                             capsys):
    """The row says which role failed; the sentence that says how to fix it follows.

    A `failed:` row cuts its reason with `…` at 80 columns, and a note in the
    middle of a redraw would desynchronise the frame — so the reason is written
    once the frame is closed, whole, instead of never.
    """
    start_registry(project)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None, pid=77)])
    state = project.read_state()
    state["spaces"][0]["tabs"][0]["terminals"][0]["fg_argv"] = ["vim"]
    project.state.write_text(json.dumps(state))
    terminal = Terminal()
    monkeypatch.setattr(sys, "stdout", terminal)

    assert project.module.start(timeout=0.5, interval=0.01) == 1

    assert "✗ orchestrator" in ANSI.sub("", terminal.getvalue())
    assert ("orchestrator: the terminal is not a shell; nothing is sent blindly"
            in capsys.readouterr().err)


def test_a_pipe_gets_exactly_the_lines_the_run_printed_before(project, capsys):
    """S3: no terminal means today's lines, byte for byte, and no escape.

    Two roles that already run the session the registry recorded: the run has
    nothing to do, so this is the whole of its stdout. The lines are the ones
    the command printed before the view existed -- one per role, then the count
    -- and no header, no glyph and no cursor escape is added to them.
    """
    write_registry(project, tabs={
        "orchestrator": {"name": "Orquestador", "tab_id": "tb1",
                         "terminal_id": "t1", "pane_id": "p1", "app": "pi",
                         "pid": 500, "session_id": SESSION},
        "worker_1": {"name": "Worker 1", "tab_id": "tb2",
                     "terminal_id": "t2", "pane_id": "p2", "app": "pi",
                     "pid": 501,
                     "session_id": "22222222-2222-4222-8222-222222222222"},
    })
    seed_live(project, [
        live_tab("tb1", "Orquestador", "t1", pid=500, session=SESSION),
        live_tab("tb2", "Worker 1", "t2", pid=501,
                 session="22222222-2222-4222-8222-222222222222")])

    assert project.module.start(timeout=0.2, interval=0.01) == 0

    captured = capsys.readouterr()
    assert captured.out == (
        "[torcha] orchestrator: already running\n"
        "[torcha] worker_1: already running\n"
        "[torcha] the team: 0 started, 2 already running, 0 with problems\n")
    assert "\x1b" not in captured.out


def test_a_pipe_keeps_the_engine_trace_it_always_printed(project, capsys):
    """S3: without a terminal the trace is still there, and where it always was.

    `start` is the only command whose stream the view replaces, and only while it
    is drawing: a pipe sees one `Running: herdr-app …` per call on stderr and one
    `Waiting for Pi to start: …` per poll on stdout, exactly as before.
    """
    start_registry(project)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])

    assert project.module.start(timeout=0.5, interval=0.01) == 0

    captured = capsys.readouterr()
    assert "[torcha] Running: herdr-app ls" in captured.err
    assert "[torcha] orchestrator: resumed (11111111-1111-4111-8111-" \
        "111111111111), pid=" in captured.out
    assert "\x1b" not in captured.out


def test_verbose_trades_the_view_for_the_lines_and_the_trace(project, monkeypatch,
                                                            capsys):
    """`--verbose` in a terminal: the trace and the lines, and no frame at all.

    The two outputs cannot share a terminal -- a `Running: …` line landing in the
    middle of a redraw desynchronises the geometry -- so asking for the detail is
    asking for the shape the command had before the view existed.
    """
    start_registry(project)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])
    terminal = Terminal()
    monkeypatch.setattr(sys, "stdout", terminal)

    assert project.module.start(timeout=0.5, interval=0.01, verbose=True) == 0

    out = terminal.getvalue()
    assert "[torcha] Running: herdr-app ls" in capsys.readouterr().err
    assert "\x1b" not in out
    assert "[torcha] orchestrator: " in out      # la línea, no una fila


def test_the_quiet_switch_is_one_run_and_not_the_process(project, monkeypatch,
                                                       capsys):
    """The silence belongs to the frame: the next run gets its trace back."""
    start_registry(project)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])

    assert project.module.start(timeout=0.5, interval=0.01) == 0   # pipe
    assert "[torcha] Running: herdr-app" in capsys.readouterr().err

    monkeypatch.setattr(sys, "stdout", Terminal())
    assert project.module.start(timeout=0.5, interval=0.01) == 0   # terminal
    assert "[torcha] Running: herdr-app" not in capsys.readouterr().err

    pipe = io.StringIO()                # otra vez sin TTY, y sin ruido real
    monkeypatch.setattr(sys, "stdout", pipe)
    assert project.module.start(timeout=0.5, interval=0.01) == 0   # pipe again
    assert "[torcha] Running: herdr-app" in capsys.readouterr().err
    assert "[torcha] the team:" in pipe.getvalue()


def test_the_cli_wires_verbose_to_the_run(project):
    """The flag is on `start`'s parser and reaches the command, one way only."""
    start_registry(project)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])

    verbose = run_cli(project, "start", "--verbose")
    assert verbose.returncode == 0, verbose.stderr
    assert "[torcha] Running: herdr-app ls" in verbose.stderr
    assert "\x1b" not in verbose.stdout          # un pipe no recibe la vista


def test_the_parser_hands_the_flag_to_the_command(project, monkeypatch):
    """The hop the flag makes: `main()` passes `verbose=True` to `start`.

    The piped CLI run cannot prove this hop -- a pipe is not live with or without
    the flag, so the trace appears either way -- so the command is stubbed and its
    keyword arguments are read instead.
    """
    seen: dict = {}
    monkeypatch.setattr(cli_module, "start", lambda **kwargs: seen.update(kwargs) or 0)
    monkeypatch.setattr(sys, "argv", ["torcha", "start", "--verbose"])

    assert cli_module.main() == 0

    assert seen["verbose"] is True


def test_a_piped_cli_run_keeps_the_trace_and_gets_no_frame(project):
    """A pipe is not a terminal: the driver reads the lines it always read."""
    start_registry(project)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])

    result = run_cli(project, "start")

    assert result.returncode == 0, result.stderr
    assert "Running: herdr-app" in result.stderr
    assert "\x1b" not in result.stdout
    assert ("the team: 1 started, 0 already running, 0 with problems"
            in result.stdout)


def test_start_reads_the_pid_of_the_terminal_it_created(project):
    """The pid written after a create is read, never remembered.

    The two guard questions about an existing terminal share one memoised read.
    A closed tab's id can be handed to the tab that replaces it, so a pid taken
    from that memo would be the pid of the terminal the close removed, and the
    registry would then describe a role nobody is running.
    """
    start_registry(project, tab_id="tb002", terminal_id="t002",
                   pane_id="p002")
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb002", "Orquestador", "t002", app=None,
                                 pid=900)])
    state = project.read_state()
    # The fake names the next tab `002`, which is the id the closed one had.
    state["next_number"] = 1
    project.state.write_text(json.dumps(state))

    assert project.module.start(timeout=0.5, interval=0.01) == 0

    created = project.read_state()["spaces"][0]["tabs"][0]["terminals"][0]
    assert created["terminal"] == "t002"
    recorded = project.registry()["herdr"]["tabs"]["orchestrator"]["pid"]
    assert recorded == created["pid"]
    assert recorded != 900


def test_start_reports_a_closed_tab_and_offers_replace(project, capsys):
    start_registry(project)
    project.state.write_text(json.dumps(
        {"spaces": [a_space_without_the_role(project)], "calls": []}))

    assert project.module.start(timeout=0.2, interval=0.01) == 1
    assert "--replace" in capsys.readouterr().err


def test_start_replace_resumes_the_old_session(project, capsys):
    """Un cierre por error debe devolver la conversación, no empezar otra."""
    start_registry(project)
    seed_bootstrap_file(project)
    project.state.write_text(json.dumps(
        {"spaces": [a_space_without_the_role(project)], "calls": []}))

    assert project.module.start(timeout=0.2, interval=0.01, replace=True) == 0

    created = project.options_for("tab.new")
    assert created and created[0]["name"] == "Orquestador"
    assert SESSION in created[0]["argv"]
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["session_id"] == SESSION
    assert entry["terminal_id"] != "t1"          # el terminal es nuevo
    new_pid = created_tab(project, "Orquestador")["terminals"][0]["pid"]
    assert entry["pid"] == new_pid               # el pid de la tab creada
    assert entry["pid"] != 9000                  # ni el del arranque tecleado
    assert "resumed" in capsys.readouterr().out


def test_start_replace_starts_a_new_session_when_none_was_recorded(project):
    """Sin sesión registrada no hay nada que resumir: la nueva es la única.

    Es el otro lado de la regla única, y el camino que `--fresh` ya no puede
    pedir: la sesión la decide lo que el registro grabó, no una bandera.
    """
    start_registry(project, session_id=None)
    seed_bootstrap_file(project)
    project.state.write_text(json.dumps(
        {"spaces": [a_space_without_the_role(project)], "calls": []}))

    assert project.module.start(timeout=0.2, interval=0.01, replace=True) == 0
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["session_id"] is not None
    assert entry["session_id"] != SESSION
    uuid.UUID(entry["session_id"])


def test_start_replace_reports_a_new_session_when_none_was_recorded(project,
                                                                   capsys):
    start_registry(project, session_id=None)
    seed_bootstrap_file(project)
    project.state.write_text(json.dumps(
        {"spaces": [a_space_without_the_role(project)], "calls": []}))

    assert project.module.start(timeout=0.2, interval=0.01, replace=True) == 0
    out = capsys.readouterr().out
    assert "new session" in out
    assert "resumed" not in out


def test_start_replace_takes_the_ids_from_ls_not_from_the_echo(project):
    """El id que devuelve `tab.new` no es la verdad; manda `herdr-app ls`."""
    start_registry(project)
    seed_bootstrap_file(project)
    project.state.write_text(json.dumps(
        {"spaces": [a_space_without_the_role(project)], "calls": [],
         "tab_new_echo": {"tab": "tb-other", "terminal": "t09"}}))

    assert project.module.start(timeout=0.2, interval=0.01, replace=True) == 0

    fresh_tab = created_tab(project, "Orquestador")
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["tab_id"] == fresh_tab["id"]
    assert entry["terminal_id"] == fresh_tab["terminals"][0]["terminal"]
    assert entry["tab_id"] != "tb-other"
    assert entry["terminal_id"] != "t09"


def test_start_replace_reports_a_tab_it_could_not_open(project, capsys):
    """Un `tab.new` que falla no se lleva el registro por delante.

    En este camino no había nada que cerrar -- la tab del rol ya no existía --,
    así que el intento falla sin haber tocado el registro, y el rol sigue donde
    el humano lo dejó.
    """
    start_registry(project)
    seed_bootstrap_file(project)
    project.state.write_text(json.dumps(
        {"spaces": [a_space_without_the_role(project)], "calls": [],
         "tab_new_fail_name": "Orquestador"}))
    before = project.registry()

    assert project.module.start(timeout=0.2, interval=0.01, replace=True) == 1

    assert "orchestrator: the tab could not be recreated." \
        in capsys.readouterr().err
    assert project.registry()["herdr"]["tabs"] == before["herdr"]["tabs"]


def test_start_replace_names_a_close_it_could_not_do(project, monkeypatch,
                                                     capsys):
    """Cerrar y abrir son dos hechos: si el cierre falla, la tab sigue ahí."""
    start_registry(project)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])
    module = sys.modules[project.module.herdr.__name__]
    real = module.run_app

    def explode(args):
        if args[:2] == ["do", "tab.close"]:
            raise project.module.TorchaError("boom")
        return real(args)

    monkeypatch.setattr(module, "run_app", explode)

    assert project.module.start(timeout=0.2, interval=0.01) == 1

    assert "orchestrator: could not close tab tb1: boom" \
        in capsys.readouterr().err
    assert project.options_for("tab.new") == []
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert (entry["tab_id"], entry["terminal_id"]) == ("tb1", "t1")


def test_start_replace_clears_the_entry_when_the_new_tab_cannot_be_opened(
        project, capsys):
    """La tab se cerró y no hay otra: el registro no puede seguir apuntando a ella."""
    start_registry(project)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])
    state = project.read_state()
    state["tab_new_fail_name"] = "Orquestador"
    project.state.write_text(json.dumps(state))

    assert project.module.start(timeout=0.2, interval=0.01) == 1

    assert ("orchestrator: the tab was closed and the new one could not be "
            "created.") in capsys.readouterr().err
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["tab_id"] is None
    assert entry["terminal_id"] is None
    assert entry["session_id"] is None


def test_start_skips_a_role_with_the_bootstrap_disabled(project, capsys):
    """A role that is not launched is counted as skipped, not as already running.

    The row already said `skipped · bootstrap is disabled`, and the count below
    it called the same role "already running": the summary reported a role as up
    when nothing was running it.
    """
    (project.root / ".torcha" / "agents.json").write_text(
        json.dumps({"pi": {"executable": "pi", "bootstrap": "none"},
                    "tabs": TABS}))
    start_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])

    assert project.module.start(timeout=0.5, interval=0.01) == 0

    assert "hc_sent" not in project.read_state()
    assert project.options_for("tab.close") == []
    assert project.options_for("tab.new") == []
    out = capsys.readouterr().out
    assert ("the team: 0 started, 0 already running, 0 with problems, 1 skipped"
            in out)


def test_start_replace_refuses_a_role_with_the_bootstrap_disabled(
        project, capsys):
    """Con `bootstrap: none` no hay argv: una tab sin `--argv` es un shell vacío."""
    (project.root / ".torcha" / "agents.json").write_text(
        json.dumps({"pi": {"executable": "pi", "bootstrap": "none"},
                    "tabs": TABS}))
    start_registry(project)
    registry_before = project.registry()
    project.state.write_text(json.dumps(
        {"spaces": [a_space_without_the_role(project)], "calls": []}))

    assert project.module.start(timeout=0.2, interval=0.01, replace=True) == 1

    assert "bootstrap is disabled in agents.json" in capsys.readouterr().err
    assert project.options_for("tab.new") == []       # no se crea nada
    assert project.registry() == registry_before      # el registro no cambia


def test_start_refuses_a_stale_bootstrap_file_and_launches_nothing(project, capsys):
    """S16: the file wins. Editing agents.json does not rewrite the prompt."""
    start_registry(project)
    # El prompt en disco se escribió para `recover`, pero la config dice `greet`.
    path = seed_bootstrap_file(project, mode="recover")
    before = path.read_text()
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])

    assert project.module.start(timeout=0.5, interval=0.01) == 1

    error = capsys.readouterr().err
    assert ".torcha/bootstrap/orchestrator.md" in error   # nombra el fichero
    assert "recover" in error                                 # el modo que tiene
    assert "greet" in error                                   # el que se configuró
    assert "torcha init" in error                          # cómo reconciliarlo
    assert project.options_for("tab.close") == []             # no se cierra nada
    assert project.options_for("tab.new") == []               # ni se lanza nada
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["tab_id"] == "tb1" and entry["terminal_id"] == "t1"
    assert entry["session_id"] == SESSION
    assert path.read_text() == before                         # no se sobrescribe


def test_start_replace_refuses_a_missing_bootstrap_file(project, capsys):
    """S16: a role with no prompt on disk cannot be launched either."""
    start_registry(project)
    project.state.write_text(json.dumps(
        {"spaces": [a_space_without_the_role(project)], "calls": []}))

    assert project.module.start(timeout=0.2, interval=0.01, replace=True) == 1

    error = capsys.readouterr().err
    assert ".torcha/bootstrap/orchestrator.md" in error
    assert "torcha init" in error
    assert project.options_for("tab.new") == []
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["tab_id"] == "tb1" and entry["terminal_id"] == "t1"


def test_start_refuses_a_role_that_is_no_longer_declared(project, capsys):
    """S16: outside `agents.json` there is no rendered prompt to verify."""
    write_registry(project, tabs={"ghost": {
        "name": "Ghost", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "app": None, "pid": None, "session_id": SESSION}})
    seed_bootstrap_file(project, "orchestrator")
    seed_live(project, [live_tab("tb1", "Ghost", "t1", app=None)])

    assert project.module.start(timeout=0.5, interval=0.01) == 1

    error = capsys.readouterr().err
    assert "no longer in agents.json" in error
    assert "torcha init" in error
    assert project.options_for("tab.close") == []
    assert project.options_for("tab.new") == []


def test_start_does_not_read_the_prompt_of_a_role_that_already_runs(
        project, monkeypatch):
    """Ningún rol que ya corre abre su prompt, y la pasada no lanza nada."""
    seed_bootstrap_file(project)
    seed_bootstrap_file(project, "worker_1")
    write_registry(project, tabs={
        "orchestrator": {"name": "Orquestador", "tab_id": "tb1",
                         "terminal_id": "t1", "pane_id": "p1",
                         "app": "pi", "pid": 500, "session_id": SESSION},
        "worker_1": {"name": "Worker 1", "tab_id": "tb2",
                     "terminal_id": "t2", "pane_id": "p2",
                     "app": "pi", "pid": 501, "session_id": SESSION},
    })
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500,
                                 session=SESSION),
                        live_tab("tb2", "Worker 1", "t2", pid=501,
                                 session=SESSION)])
    module = sys.modules[project.module.team.__name__]
    real = module.bootstrap_disagreement
    read = []

    def record(*args):
        read.append(args[0])
        return real(*args)

    monkeypatch.setattr(module, "bootstrap_disagreement", record)

    assert project.module.start(timeout=0.5, interval=0.01) == 0

    assert read == []          # dos roles vivos: ni un prompt abierto
    assert "hc_sent" not in project.read_state()


def test_start_does_not_compare_bootstrap_files_when_the_mode_is_none(project, capsys):
    """S16: with `none` pi is never launched, so no file is read."""
    (project.root / ".torcha" / "agents.json").write_text(
        json.dumps({"pi": {"executable": "pi", "bootstrap": "none"},
                    "tabs": TABS}))
    start_registry(project)
    # Un fichero que quedó de un modo anterior no puede impedir nada: no se lee.
    seed_bootstrap_file(project, "orchestrator", mode="recover")
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])

    assert project.module.start(timeout=0.5, interval=0.01) == 0

    error = capsys.readouterr().err
    assert "bootstrap is disabled in agents.json" in error
    assert "does not exist" not in error
    assert project.options_for("tab.close") == []
    assert project.options_for("tab.new") == []


def test_start_only_touches_the_named_role(project):
    seed_bootstrap_file(project, "worker_1")
    write_registry(project, tabs={
        "orchestrator": {"name": "Orquestador", "tab_id": "tb1",
                         "terminal_id": "t1", "pane_id": "p1", "app": None,
                         "pid": None, "session_id": SESSION},
        "worker_1": {"name": "Worker 1", "tab_id": "tb2", "terminal_id": "t2",
                     "pane_id": "p2", "app": None, "pid": None,
                     "session_id": SESSION},
    })
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None),
                        live_tab("tb2", "Worker 1", "t2", app=None)])

    assert project.module.start(role="worker_1", timeout=0.5, interval=0.01) == 0

    assert "hc_sent" not in project.read_state()
    assert [opts["id"] for opts in project.options_for("tab.close")] == ["tb2"]
    assert [opts["name"] for opts in project.options_for("tab.new")] == ["Worker 1"]


# --- herdr.create_tab: the one mechanical tab creation ----------------------


def test_create_tab_closes_opens_and_takes_the_ids_from_ls(project):
    """Close, `tab.new --argv`, re-read `ls`: the ids are the ones `ls` shows."""
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])

    created = project.module.herdr.create_tab(
        "Orquestador", "sp01", ["pi", "--session-id", SESSION],
        previous_tab="tb1")

    assert [call[:2] for call in project.calls()] == [
        ["do", "tab.close"], ["do", "tab.new"], ["ls"]]
    assert project.options_for("tab.close")[0]["id"] == "tb1"
    assert json.loads(project.options_for("tab.new")[0]["argv"]) == [
        "pi", "--session-id", SESSION]
    live = created_tab(project, "Orquestador")
    assert created == {"tab_id": live["id"],
                       "terminal_id": live["terminals"][0]["terminal"],
                       "pane_id": live["terminals"][0]["pane"]}
    assert created["tab_id"] != "tb1"        # la tab cerrada ya no está


def test_create_tab_does_not_open_a_tab_it_could_not_close(project, monkeypatch):
    """A close that fails leaves the old tab there, and raises instead of
    reporting a creation: the two facts lead to different registries."""
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])
    module = sys.modules[project.module.herdr.__name__]
    real = module.run_app

    def explode(args):
        if args[:2] == ["do", "tab.close"]:
            raise project.module.TorchaError("boom")
        return real(args)

    monkeypatch.setattr(module, "run_app", explode)

    with pytest.raises(project.module.TorchaError):
        project.module.herdr.create_tab("Orquestador", "sp01", ["pi"],
                                        previous_tab="tb1")

    assert project.options_for("tab.new") == []


def test_create_tab_reports_nothing_created_after_a_close_that_worked(project):
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])
    state = project.read_state()
    state["tab_new_fail_name"] = "Orquestador"
    project.state.write_text(json.dumps(state))

    assert project.module.herdr.create_tab(
        "Orquestador", "sp01", ["pi"], previous_tab="tb1") is None
    assert [opts["id"] for opts in project.options_for("tab.close")] == ["tb1"]


def test_create_tab_strict_says_why_no_tab_was_created(project):
    """`strict` no colapsa el fallo: quien no puede seguir con una suposición
    recibe la razón, no solo el hecho (T3c)."""
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])
    state = project.read_state()
    state["tab_new_fail_name"] = "Orquestador"
    project.state.write_text(json.dumps(state))

    reported = project.module.herdr.create_tab(
        "Orquestador", "sp01", ["pi"], previous_tab="tb1", strict=True)

    assert reported["listed"] is False
    assert (reported["tab_id"], reported["terminal_id"]) == (None, None)
    assert "cannot open the tab" in reported["error"]
    # Nada que devolver y nada abierto: la tab cerrada ya no está.
    assert [opts["id"] for opts in project.options_for("tab.close")] == ["tb1"]


def test_create_tab_strict_takes_the_ids_from_the_listing_and_waits_for_the_app(
        project, monkeypatch):
    """El eco de `tab.new` no sustituye a `ls`, y `strict` dice qué se midió.

    `app_delay` retrasa un `ls` el informe de la aplicación, que es la razón por
    la que la secuencia espera en vez de dar por buena la primera lectura.
    """
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])
    state = project.read_state()
    state["app_delay_default"] = 1
    state["tab_new_echo"] = {"tab": "tb-other", "terminal": "t09"}
    project.state.write_text(json.dumps(state))
    monkeypatch.setattr(project.module.time, "sleep", lambda _seconds: None)

    reported = project.module.herdr.create_tab(
        "Orquestador", "sp01", ["pi"], previous_tab="tb1", strict=True)

    live = created_tab(project, "Orquestador")
    assert reported == {"tab_id": live["id"],
                        "terminal_id": live["terminals"][0]["terminal"],
                        "pane_id": live["terminals"][0]["pane"],
                        "listed": True, "pending": [], "error": None}
    assert project.calls().count(["ls"]) == 2


# --- herdr.open_role_tab: the one composition every launch shares -----------


def test_open_role_tab_is_the_path_the_four_launching_commands_share(project):
    """Un camino, no cinco copias: los cuatro llamantes abren su tab aquí.

    `start`, `resume`, el relevo y la oferta de `init` deciden por su cuenta el
    argv y qué hacer con el registro, pero la composición -- qué space, qué
    nombre, cerrar la tab grabada o no, crear el space cuando falta, y qué se
    devuelve -- es una sola. `init` no está en la lista y su motivo está escrito
    donde crea sus tabs: crea el space y la primera tab en un solo `space.new`,
    no cierra ninguna tab y lee el mundo una vez al final.
    """
    module = project.module
    for command in (sys.modules["torcha.commands.start"],
                    module.restore_module, module.handoff_command,
                    module.init_launch):
        assert command.open_role_tab is module.herdr.open_role_tab


def test_open_role_tab_returns_the_ids_a_launch_records(project):
    """La forma que todos los llamantes necesitan, y nada más."""
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])

    opened = project.module.herdr.open_role_tab(
        "Orquestador", "sp01", ["pi", "--session-id", SESSION],
        previous_tab="tb1", known_ids={"tb1"})

    live = created_tab(project, "Orquestador")
    assert (opened.tab_id, opened.terminal_id, opened.pane_id) == (
        live["id"], live["terminals"][0]["terminal"],
        live["terminals"][0]["pane"])
    # El space no se creó: ya estaba, así que no hay id nuevo que registrar.
    assert opened.space_id is None
    assert opened.failure is None


def test_open_role_tab_gets_a_missing_space_back_with_the_tab_in_it(project):
    """Un space que falta se crea con la tab dentro: ni vacío ni una tab de más."""
    project.state.write_text(json.dumps({"spaces": [], "calls": []}))

    opened = project.module.herdr.open_role_tab(
        "Orquestador", None, ["pi"], space_name="proj")

    assert opened.failure is None
    assert opened.space_id and opened.tab_id and opened.terminal_id
    made = project.options_for("space.new")
    assert len(made) == 1
    assert (made[0]["name"], made[0]["tab"]) == ("proj", "Orquestador")
    assert project.options_for("tab.close") == []


def test_open_role_tab_takes_the_close_and_the_creation_apart(project,
                                                              monkeypatch):
    """Las tres cosas que el relevo necesitaba distinguir siguen siendo tres.

    Un cierre que falla deja la tab -- y la conversación que guarda -- donde
    estaba; una creación que falla después del cierre deja el rol sin tab; y una
    tab que `ls` no enseña es un tercer hecho. Colapsarlos en "no se pudo" es lo
    que hacía que cinco llamantes escribieran cinco frases sobre el mismo
    accidente, y que el registro dijera cosas distintas sin que nadie lo notara.
    """
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])
    herdr = project.module.herdr
    module = sys.modules[herdr.__name__]
    real = module.run_app

    def explode_close(args):
        if args[:2] == ["do", "tab.close"]:
            raise project.module.TorchaError("boom")
        return real(args)

    monkeypatch.setattr(module, "run_app", explode_close)
    closed = herdr.open_role_tab("Orquestador", "sp01", ["pi"],
                                 previous_tab="tb1", strict=True)
    monkeypatch.setattr(module, "run_app", real)

    assert closed.failure == herdr.OpeningFailure.CLOSE
    assert closed.reason == "boom"
    assert (closed.tab_id, closed.terminal_id) == (None, None)
    assert project.options_for("tab.new") == []

    state = project.read_state()
    state["tab_new_fail_name"] = "Orquestador"
    project.state.write_text(json.dumps(state))
    uncreated = herdr.open_role_tab("Orquestador", "sp01", ["pi"],
                                    previous_tab="tb1", strict=True)

    assert uncreated.failure == herdr.OpeningFailure.CREATE
    assert "cannot open the tab" in uncreated.reason
    assert (uncreated.tab_id, uncreated.terminal_id) == (None, None)
    # La tab antigua sí se cerró aquí: el hecho no es el del cierre fallido.
    assert [opts["id"] for opts in project.options_for("tab.close")] == ["tb1"]


def test_open_role_tab_strict_says_when_ls_did_not_show_the_tab(project,
                                                               monkeypatch):
    """El tercer hecho: la tab se abrió y el listado no la enseña.

    El llamante `strict` tiene que poder decirlo, y con las tabs que el listado
    reportó sin aplicación, porque no es lo mismo que un `tab.new` que falló.
    """
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])
    module = sys.modules[project.module.herdr.__name__]
    # El doble refleja la firma real: `_reported_tab` pregunta si hay que esperar
    # a que el programa se anuncie, y desde `handoff request` eso se apaga.
    monkeypatch.setattr(module, "_reported_tab",
                        lambda space, name, known, *, await_app=True:
                        (None, ["Orquestador"]))

    opened = project.module.herdr.open_role_tab(
        "Orquestador", "sp01", ["pi"], previous_tab="tb1", strict=True)

    assert opened.failure == project.module.herdr.OpeningFailure.NOT_LISTED
    assert opened.pending == ("Orquestador",)
    assert (opened.tab_id, opened.terminal_id) == (None, None)


# --- team.launch_plan: the decision, before anything is spawned -------------


def _plan(project, entry, *, config=None, fresh=False):
    """The launch plan for one role, from the configuration on disk."""
    config = config or project.module.load_config()
    registry = {"herdr": {"space_id": "sp01", "tabs": {"orchestrator": entry}}}
    snapshot = project.module.team.Snapshot(registry, [], config)
    return project.module.team.launch_plan("orchestrator", config, snapshot,
                                           fresh=fresh)


def test_launch_plan_resumes_the_session_the_registry_recorded(project, capsys):
    seed_bootstrap_file(project)
    plan = _plan(project, {"name": "Orquestador", "session_id": SESSION})

    assert plan.resumed is True
    assert plan.session_id == SESSION
    assert plan.argv[0] == "pi"
    assert SESSION in plan.argv
    assert plan.argv[-1] == "@.torcha/bootstrap/orchestrator.md"
    assert plan.stale is None
    # Decide, y nada más: no lanza, no imprime, no escribe.
    assert project.calls() == []
    assert capsys.readouterr() == ("", "")


def test_launch_plan_with_fresh_starts_a_new_conversation(project):
    seed_bootstrap_file(project)
    plan = _plan(project, {"name": "Orquestador", "session_id": SESSION},
                 fresh=True)

    assert plan.resumed is False
    assert plan.session_id != SESSION
    uuid.UUID(plan.session_id)
    assert plan.session_id in plan.argv


def test_launch_plan_resumes_nothing_when_no_session_was_recorded(project):
    seed_bootstrap_file(project)
    plan = _plan(project, {"name": "Orquestador"})

    assert plan.resumed is False
    uuid.UUID(plan.session_id)
    assert plan.session_id in plan.argv


def test_launch_plan_has_nothing_to_launch_with_the_bootstrap_disabled(project):
    (project.root / ".torcha" / "agents.json").write_text(
        json.dumps({"pi": {"executable": "pi", "bootstrap": "none"},
                    "tabs": TABS}))
    plan = _plan(project, {"name": "Orquestador", "session_id": SESSION})

    assert plan.argv is None             # una tab sin argv es un shell vacío
    assert plan.stale is None            # y no hay fichero que leer


def test_launch_plan_refuses_a_prompt_that_disagrees_with_the_config(project):
    """S16: `pi` reads the file, not the mode, so the file wins."""
    seed_bootstrap_file(project, mode="recover")
    plan = _plan(project, {"name": "Orquestador", "session_id": SESSION})

    assert plan.argv is not None         # hay algo que lanzar, pero no esto
    assert ".torcha/bootstrap/orchestrator.md" in plan.stale
    assert "recover" in plan.stale and "greet" in plan.stale


# --- team.session_to_launch: the one rule which session a launch gets -------


def test_the_session_rule_resumes_the_recorded_id_unless_fresh(project):
    """One rule, three cases, and `start` and `init` ask it instead of each
    writing their own: the recorded id comes back, `fresh` mints another, and an
    empty record is not an exception but the rule's own answer -- a new id."""
    rule = project.module.team.session_to_launch

    kept = rule(SESSION)
    assert kept.session_id == SESSION
    assert kept.resumed is True

    replaced = rule(SESSION, fresh=True)
    assert replaced.session_id != SESSION
    uuid.UUID(replaced.session_id)
    assert replaced.resumed is False

    for nothing in (None, ""):
        started = rule(nothing)
        assert started.resumed is False
        uuid.UUID(started.session_id)
    # Y no es un id fijo: dos roles sin registro no comparten conversación.
    assert rule(None).session_id != rule(None).session_id


# --- start: parking the caller's tab ---------------------------------------


def test_start_parks_the_caller_tab_last_and_focuses_the_first_tab(project, capsys):
    """Una pasada que arrancó algo aparca esta tab y pone el foco en la primera."""
    space, caller = parking_space(project, caller_index=1)

    assert project.module.start(timeout=0.5, interval=0.01) == 0

    # La última posición se cuenta antes de mover: son las tabs que hay.
    assert project.options_for("tab.move") == [{"id": "tb-09", "index": "6"}]
    ids = [tab["id"] for tab in project.read_state()["spaces"][0]["tabs"]]
    assert ids[-1] == caller["id"]
    # El foco va a quien ocupa la primera posición después de aparcar.
    assert project.options_for("space.select") == [{"id": "sp01"}]
    assert project.options_for("tab.select") == [{"id": "tb-02"}]
    assert select_calls(project) == ["space.select", "tab.select"]
    out = capsys.readouterr().out
    assert "This tab parked at position 6." in out
    assert "Focus on Worker 1 (tb-02)." in out


def test_start_moves_nothing_when_no_role_was_started(project, capsys):
    """Todas las roles ya corrían: la pasada confirma, no reordena ni enfoca."""
    space, caller = parking_space(project, dead=None)

    assert project.module.start(timeout=0.5, interval=0.01) == 0

    assert project.options_for("tab.move") == []
    assert project.options_for("space.select") == []
    assert project.options_for("tab.select") == []
    ids = [tab["id"] for tab in project.read_state()["spaces"][0]["tabs"]]
    assert ids[1] == caller["id"]        # donde estaba, sin tocar


def test_start_never_moves_a_team_tab_and_still_focuses_the_first(project, capsys):
    """Mover la tab de una role reordenaría el equipo: se dice y no se mueve."""
    space, caller = parking_space(project, caller_index=None)

    assert project.module.start(timeout=0.5, interval=0.01) == 0

    assert project.options_for("tab.move") == []
    ids = [tab["id"] for tab in project.read_state()["spaces"][0]["tabs"]]
    assert ids[0] == "tb-02"
    reasons = [line for line in capsys.readouterr().err.splitlines()
               if "reorder the team" in line]
    assert len(reasons) == 1
    assert "This tab runs the role 'worker_1' of the team" in reasons[0]
    # El foco sí va a la primera tab.
    assert select_calls(project) == ["space.select", "tab.select"]
    assert project.options_for("tab.select") == [{"id": "tb-02"}]


def test_start_counts_the_tabs_before_moving_the_caller_last(project):
    """`tab.move` toma un índice: la última posición es cuántas tabs hay."""
    space, caller = parking_space(project, caller_index=1)

    assert project.module.start(timeout=0.5, interval=0.01) == 0

    moved = project.options_for("tab.move")
    assert len(moved) == 1
    assert moved[0]["id"] == caller["id"]
    ids = [tab["id"] for tab in project.read_state()["spaces"][0]["tabs"]]
    assert moved[0]["index"] == str(len(ids))     # contadas antes, no después
    assert ids[-1] == caller["id"]


def test_start_does_not_move_a_caller_tab_that_is_already_last(project):
    """Si la tab que ejecuta ya está al final, no hay nada que mover."""
    # La tab nueva se abre antes que la del llamante, así que esta queda última.
    space, caller = parking_space(project, caller_index=5, tab_new_position=0)

    assert project.module.start(timeout=0.5, interval=0.01) == 0

    assert project.options_for("tab.move") == []
    ids = [tab["id"] for tab in project.read_state()["spaces"][0]["tabs"]]
    assert ids[-1] == caller["id"]
    # Sin reordenar nada, el foco sigue yendo a la primera tab.
    selected = project.options_for("tab.select")
    assert len(selected) == 1
    assert selected[0]["id"] == ids[0]


def test_start_focuses_whatever_sits_at_position_one(project, capsys):
    """La primera tab puede no ser una role: es la que esté en la posición uno."""
    space, caller = parking_space(project, caller_index=2, lead="Notes")

    assert project.module.start(timeout=0.5, interval=0.01) == 0

    assert project.options_for("space.select") == [{"id": "sp01"}]
    assert project.options_for("tab.select") == [{"id": "tb-08"}]
    assert select_calls(project) == ["space.select", "tab.select"]
    assert "Focus on Notes (tb-08)." in capsys.readouterr().out


# --- start --replace: the name says what the user gets ---------------------


def test_recreate_is_no_longer_an_option(project):
    """S4: `--replace` names the outcome, so the old spelling is a usage error.

    The parser refuses it before `--project` is applied, so the proof is not
    only the exit code: nothing was read, closed, created or recorded.
    """
    start_registry(project)
    seed_bootstrap_file(project)
    project.state.write_text(json.dumps(
        {"spaces": [a_space_without_the_role(project)], "calls": []}))
    before = project.registry()

    result = run_cli(project, "start", "--recreate")

    assert result.returncode == 2, result.stdout
    assert result.stdout == ""
    assert "--recreate" in result.stderr
    assert "Traceback" not in result.stderr
    assert project.options_for("tab.new") == []
    assert project.options_for("tab.close") == []
    assert project.registry() == before
    assert project.read_state()["calls"] == []


def test_start_replace_creates_the_closed_tab_it_names(project):
    """S4: the flag reaches the command through the parser, not only in a call.

    Same behaviour as the flag it replaces: the tab that is gone comes back with
    the recorded session, the ids and the pid are the new ones, and the run says
    it resumed the conversation instead of starting another.
    """
    start_registry(project)
    seed_bootstrap_file(project)
    project.state.write_text(json.dumps(
        {"spaces": [a_space_without_the_role(project)], "calls": []}))

    result = run_cli(project, "start", "--replace")

    assert result.returncode == 0, result.stderr
    created = project.options_for("tab.new")
    assert created and created[0]["name"] == "Orquestador"
    assert SESSION in created[0]["argv"]
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["session_id"] == SESSION
    assert entry["tab_id"] != "tb1"
    assert "resumed" in result.stdout


# --- rename: removed, because the identity is the id -----------------------


def test_rename_is_no_longer_a_command(project):
    """S4: with the recorded id as identity the verb has no job left.

    `init` matches a role's tab by the id the registry records before it looks
    at any name, so a name changed anywhere no longer duplicates the tab: the
    name lives in `agents.json` and the reconciliation answers for it. Nothing
    is read or written here, because the parser refuses the name before the
    layout is checked.
    """
    before = snapshot_tree(project.root)

    result = run_cli(project, "rename", "orchestrator", "New name")

    assert result.returncode == 2, result.stdout
    assert result.stdout == ""
    assert "invalid choice" in result.stderr
    assert "Traceback" not in result.stderr
    assert snapshot_tree(project.root) == before
    assert project.read_state()["calls"] == []

# --- templates --------------------------------------------------------------


def test_the_software_team_template_is_available(project):
    found = {item["name"]: item for item in project.module.templates.available()}
    assert "software-team" in found
    assert found["software-team"]["tabs"] == 4


def test_the_template_keeps_the_loader_invariants(project):
    data = project.module.templates.load("software-team")
    keys = [tab["key"] for tab in data["tabs"]]
    assert keys[0] == "orchestrator"
    assert len(set(keys)) == len(keys)
    for tab in data["tabs"]:
        assert re.fullmatch(r"[a-z][a-z0-9_]*", tab["key"])
        assert tab["name"].strip()
        assert tab["role"].strip()
        assert tab.get("instructions")


def test_an_unknown_template_is_reported(project):
    with pytest.raises(project.module.TorchaError, match="There is no template"):
        project.module.templates.load("nope")


def test_init_list_templates_prints_the_same_json_payload(project, capsys):
    assert project.module.init(list_templates=True, as_json=True) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["templates"][0]["name"] == "software-team"
    # The same data, in the same order, as the catalogue the module reads: the
    # list was never the command's own.
    assert payload == {"templates": project.module.templates.available()}


def test_init_list_templates_prints_one_line_per_team(project, capsys):
    """The text form, which is what a human reads: name, roles, description."""
    assert project.module.init(list_templates=True) == 0

    out = capsys.readouterr().out
    assert "  software-team" in out
    assert "4 role(s)" in out
    assert "Four roles for a project" in out
    # Listing a catalogue of files is not a run: nothing is read or written.
    assert project.commands() == []


def test_init_template_with_an_unknown_name_refuses_with_the_valid_ones(project):
    """A name this torcha does not ship is a refusal that names the ones it does.

    The list is part of the refusal, so choosing a template never needs a second
    command to find out what the names are. Nothing is written: the flag is
    checked before git, before Herdr and before any file this run would create.
    """
    (project.root / ".torcha/agents.json").unlink()
    before = snapshot_tree(project.root)

    result = run_cli(project, "init", "--template", "bogus")

    assert result.returncode == 1, result.stdout
    assert result.stdout == ""
    assert "There is no template 'bogus'" in result.stderr
    assert "software-team" in result.stderr
    assert snapshot_tree(project.root) == before
    assert project.read_state()["calls"] == []


def test_init_template_writes_that_team_verbatim(project):
    """The choice the interview used to make, made by the flag that names it.

    A template is data: its `tabs` are what `agents.json` carries, and that is
    what the setup skill already told the interview to do. The run goes on to
    create the tabs of that team -- four roles, so three `tab.new`.
    """
    (project.root / ".torcha/agents.json").unlink()

    assert project.module.init(template="software-team") == 0

    shipped = project.module.templates.load("software-team")["tabs"]
    written = project.module.load_config()["tabs"]
    assert written == [{"key": tab["key"], "name": tab["name"],
                        "role": tab["role"],
                        "instructions": tab["instructions"]}
                       for tab in shipped]
    assert [tab["name"] for tab in written] == [
        "Orchestrator", "Implementer", "Reviewer", "Auditor"]
    assert project.commands().count("tab.new") == 3


def test_init_template_refuses_to_overwrite_a_team(project):
    """`agents.json` is written by a human or a run, never replaced in silence."""
    before = snapshot_tree(project.root)

    result = run_cli(project, "init", "--template", "software-team")

    assert result.returncode == 1, result.stdout
    assert "already exists" in result.stderr
    assert snapshot_tree(project.root) == before


# --- handoff: two intents, and no adjective ---------------------------------


def test_the_handoff_group_offers_prepare_request_swap_validate_and_catch_up(project):
    """S4: the intent is a verb, so the group is five subcommands and `run` is out.

    The parsers are read from `torcha.cli`, not from help text, so this pins the
    names and the order `torcha handoff -h` reports them in. `request` is the one
    verb added by the relief that cannot be launched from the tab it replaces.
    """
    paths = [path for path, _parser in parsers_from_the_cli()
             if path.startswith("torcha handoff")]

    assert paths == ["torcha handoff", "torcha handoff prepare",
                     "torcha handoff request", "torcha handoff swap",
                     "torcha handoff validate", "torcha handoff catch-up"]


def test_handoff_run_is_a_usage_error_and_no_alias_survives(project):
    """S4: a retired verb is argparse's own error, before anything is read.

    Exit 2 is the proof that there is no alias and no grace period: no herdr-app,
    no `hc`, no document and nothing on stdout.
    """
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])

    result = run_cli(project, "handoff", "run", "orchestrator")

    assert result.returncode == 2, (result.stdout, result.stderr)
    assert result.stdout == ""
    assert "run" in result.stderr
    assert project.commands() == []
    assert handoff_documents_on_disk(project) == []


def test_prepare_writes_the_document_and_replaces_nothing(project, monkeypatch):
    """S2: the document is on disk, and the session that wrote it is still there.

    Nothing is swapped -- same tab, same pid, no session minted, no bootstrap
    rendered -- and the document is left `prepared`, which is what `swap` reads.
    """
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.2,
                                                  interval=0.01) == 0

    document = handoff_documents_on_disk(project)[0]
    assert json.loads(document.read_text())["status"] == "prepared"
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert (entry["tab_id"], entry["pid"]) == ("tb1", 500)
    assert entry["session_id"] == "11111111-1111-4111-8111-111111111111"
    assert "tab.close" not in project.commands()
    assert "tab.new" not in project.commands()
    assert not (project.root / ".torcha" / "bootstrap").exists()


def test_the_prepare_notice_says_the_session_still_holds_the_role(
        project, monkeypatch):
    """L5: the notice of a run without a swap had a false premise.

    It said `<role> handed off: read <path> and continue from there` while that
    agent was still alive in its tab. `prepare` says what is true: the document
    is on disk and the session still holds the role.
    """
    team_registry(project)
    pinned_repository(project, monkeypatch)
    notices = notice_sends(project, monkeypatch)

    assert project.module.handoff_command.prepare(role="worker_1",
                                                  timeout=0.2,
                                                  interval=0.01) == 0

    document = handoff_documents_on_disk(project, role="worker_1")[0]
    assert notices == [("t1", (
        f"worker_1 prepared a handoff: read {document} for its state — the "
        "session still holds the role, and nothing was replaced."))]
    assert "handed off" not in notices[0][1]


def test_the_flags_of_the_other_intent_are_usage_errors(project, monkeypatch):
    """S3/S4: `--use-existing` is swap's and `--force` is prepare's.

    `run` used to refuse the pair with a sentence because both flags lived on
    it. Each flag now lives where it is needed, so asking one intent for the
    other's flag is argparse's own error: nothing is read, sent or written.
    """
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    document = reusable_handoff(project)

    for args in (("swap", "--force", "orchestrator"),
                 ("prepare", "--use-existing", "orchestrator")):
        result = run_cli(project, "handoff", *args)

        assert result.returncode == 2, (args, result.stdout, result.stderr)
        assert result.stdout == ""
        assert args[1] in result.stderr

    assert project.commands() == []
    assert project.registry()["herdr"]["tabs"]["orchestrator"]["pid"] == 500
    assert handoff_documents_on_disk(project) == [document]


def test_the_relevo_message_states_the_shape_of_structured_fields(project):
    """El agente no puede adivinar files_touched ni engram_refs: van vacíos."""
    text = project.module.handoff_command.RELEVO
    assert '"path"' in text and '"reason"' in text
    assert "engram_refs" in text and "STRINGS" in text
    assert "files_touched" in text and "OBJECTS" in text


def test_the_relevo_message_pins_the_git_block(project):
    """`git` lo mide torcha: reescribirlo fue cómo un handoff declaró un sha falso."""
    text = project.module.handoff_command.RELEVO
    assert "`git` is measured by torcha and must not be edited" in text


def test_the_relevo_message_says_where_the_todo_list_goes(project):
    """Una lista que solo vive en la sesión muere con ella: hay que pedirla."""
    text = project.module.handoff_command.RELEVO.format(path="/tmp/h.json")
    assert "TODO list" in text
    assert "`next_actions` is where it goes" in text
    assert "dies with it" in text


def test_handoff_prepare_writes_and_validates_a_handoff(project, monkeypatch):
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.2,
                                                  interval=0.01) == 0

    files = list((project.root / ".torcha" / "handoffs" / "orchestrator").rglob("*.json"))
    assert len(files) == 1
    data = json.loads(files[0].read_text())
    assert data["agent_id"] == "orchestrator"
    assert data["objective"] == "Relevar el trabajo en curso."
    assert len(data["git"]["head"]) == 40


def test_a_handoff_whose_head_moved_is_refused(project, monkeypatch, capsys):
    """El sha aceptado tiene que ser el del repositorio al validar, o el relevo nace rancia."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)
    pinned_repository(project, monkeypatch, head=MOVED)

    assert project.module.handoff_command.swap(role="orchestrator",
                                               timeout=0.2, interval=0.01) == 1

    err = capsys.readouterr().err
    assert f"the handoff declares {HEAD} and the repository is at {MOVED}" in err
    assert "tab.close" not in project.commands()          # no se releva nada
    assert project.registry()["herdr"]["tabs"]["orchestrator"]["pid"] == 500
    files = list((project.root / ".torcha" / "handoffs" / "orchestrator").rglob("*.json"))
    data = json.loads(files[0].read_text())
    assert data["status"] == "prepared"                    # el handoff no se consume
    assert data["git"]["head"] == HEAD


def test_a_handoff_with_the_head_the_repository_reports_is_accepted(project, monkeypatch):
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)
    pinned_repository(project, monkeypatch)

    assert project.module.handoff_command.swap(role="orchestrator",
                                               timeout=0.2, interval=0.01) == 0
    assert project.registry()["herdr"]["tabs"]["orchestrator"]["pid"] == 1002


def test_an_unconfirmed_head_is_reported_not_invented(project, monkeypatch, capsys):
    """Sin commit legible no se puede afirmar un desajuste: se dice y se acepta."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)
    pinned_repository(project, monkeypatch, head=None)

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.2,
                                                  interval=0.01) == 0

    err = capsys.readouterr().err
    assert "could not read the current commit" in err
    assert "declares" not in err


def test_handoff_prepare_fails_when_the_agent_writes_nothing(project, monkeypatch):
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch, fill=False)

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.2,
                                                  interval=0.01) == 1


def _torn_write(project, monkeypatch, complete=True):
    """An agent that writes half a document first, then finishes it.

    The order is answered with the document cut short — exactly what a poll can
    meet while the agent is still writing — and the loader reads that torn file
    for real, so the refusal is the one the process meets in the field. With
    `complete` the next read finds the document finished, because the agent
    completes its write; without it the file stays half-written, which is the
    agent that never got to it.
    """
    original_load = project.module.handoff_command.load_handoff
    original_send = project.module.handoff_command.send_text
    state: dict = {"torn_reads": 1, "complete": None}

    def fake_send(terminal, text):
        match = re.search(r"(/\S+\.json)", text)
        if not match:
            return original_send(terminal, text)
        path = Path(match.group(1))
        document = json.loads(path.read_text())
        document["objective"] = "Relevar el trabajo en curso."
        document["current_state"] = "Medido y comprobado."
        path.write_text(json.dumps(document)[:40])
        if complete:
            state["complete"] = document
        return True

    def torn_load(path):
        try:
            return original_load(path)
        except project.module.TorchaError:
            if state["torn_reads"] and state["complete"] is not None:
                state["torn_reads"] -= 1
                path.write_text(json.dumps(state["complete"]))
            raise

    monkeypatch.setattr(project.module.handoff_command, "send_text", fake_send)
    monkeypatch.setattr(project.module.handoff_command, "load_handoff", torn_load)
    return state


def _cut_inside_a_character(data: bytes) -> bytes:
    """The bytes up to a byte that lands inside a multi-byte character.

    A write that stops there ends in an incomplete UTF-8 sequence, which is
    exactly what `read_text(encoding="utf-8")` refuses with a
    `UnicodeDecodeError` -- the error an accented word leaves when the file is
    cut in the middle of it, and the one a torn write produces in Spanish text.
    """
    for index in range(1, len(data)):
        if data[index] & 0xC0 == 0x80:
            return data[:index]
    raise AssertionError("the document has no multi-byte character to cut inside")


def _send_a_document_cut_inside_a_character(project, monkeypatch):
    """An agent whose whole write ends inside an accent, and never completes it."""
    original_send = project.module.handoff_command.send_text

    def fake_send(terminal, text):
        match = re.search(r"(/\S+\.json)", text)
        if not match:
            return original_send(terminal, text)
        path = Path(match.group(1))
        document = json.loads(path.read_text(encoding="utf-8"))
        document["objective"] = "Relev\u00f3 el trabajo en curso."
        document["current_state"] = "Medido y comprobado."
        path.write_bytes(_cut_inside_a_character(
            json.dumps(document, ensure_ascii=False).encode("utf-8")))
        return True

    monkeypatch.setattr(project.module.handoff_command, "send_text", fake_send)


def test_a_document_cut_inside_a_character_ends_in_the_timeout_sentence(
        project, monkeypatch, capsys):
    """A file cut inside an accent is a wait, not a traceback (defect 2).

    `read_text(encoding="utf-8")` raises `UnicodeDecodeError` on bytes that stop
    inside a multi-byte character, and that is neither an `OSError` nor a
    `JSONDecodeError`: the loader let it out, `_read_document` absorbs only
    `TorchaError`, and the run ended with a Python traceback where every other
    unreadable half-file gets the timeout sentence.
    """
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch)
    _send_a_document_cut_inside_a_character(project, monkeypatch)

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.2,
                                                  interval=0.01) == 1

    err = capsys.readouterr().err
    assert "the agent did not get to write it in 0.2s" in err
    assert "UnicodeDecodeError" not in err
    assert "Traceback" not in err


def test_a_half_written_document_is_retried_instead_of_ending_the_run(
        project, monkeypatch, capsys):
    """A poll that meets a torn file waits, it does not abort the handoff (defect 2).

    The agent writes the document as it goes, so `load_handoff` on a half-written
    file refuses. That refusal used to escape `_wait_for_valid` and kill a run the
    agent was still answering.
    """
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch)
    torn = _torn_write(project, monkeypatch)

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.5,
                                                  interval=0.01) == 0

    out = capsys.readouterr().out
    assert "handoff written and validated" in out
    assert torn["torn_reads"] == 0          # la lectura rota se reintentó


def test_a_document_never_finished_ends_in_the_timeout_sentence(project,
                                                                monkeypatch, capsys):
    """Half a file until the deadline is a timeout, not a traceback (defect 2).

    The sentence is the one the other wait of the run already prints, so the two
    ways of running out of time read the same and neither invents a reason.
    """
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch)
    _torn_write(project, monkeypatch, complete=False)

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.2,
                                                  interval=0.01) == 1

    err = capsys.readouterr().err
    assert "the agent did not get to write it in 0.2s" in err
    assert "invalid handoff" in err
    assert "Could not read" not in err     # la lectura rota no es el veredicto


def test_a_timed_out_run_leaves_no_empty_document_as_the_newest(project,
                                                               monkeypatch, capsys):
    """The empty skeleton is removed when the agent never fills it (defect 3).

    The decision: a run that wrote nothing leaves nothing. The document torcha
    wrote and the agent never touched is deleted, so `status` keeps reporting the
    newest handoff that is actually a handoff, for ever instead of until someone
    notices. A file the agent did write is never deleted, and `superseded` is not
    needed to say a document that does not exist is not current.
    """
    handoff_registry(project)
    declare(project, "orchestrator")
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch)
    older = reusable_handoff(project, head=repo_head_now(project), minutes=300,
                             mtime=time.time() - 3600)
    fill_on_send(project, monkeypatch, fill=False)

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  force=True, timeout=0.2,
                                                  interval=0.01) == 1

    err = capsys.readouterr().err
    assert "did not get to write it" in err
    assert "removed" in err
    assert handoff_documents_on_disk(project) == [older]

    # Lo que `status` enseña es el handoff de verdad, no el esqueleto vacío.
    assert project.module.status(as_json=True) == 0
    assert status_roles(capsys)[0]["handoff"]["path"] == str(older)


def test_handoff_prepare_refuses_its_own_terminal(project, monkeypatch):
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)
    monkeypatch.setattr(project.module.handoff_command, "runs_inside",
                        lambda *_: True)

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.2,
                                                  interval=0.01) == 1


def test_prepare_leaves_every_session_in_its_tab(project, monkeypatch):
    """S2: the writing half alone. No tab is closed, opened or re-sessioned."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.2,
                                                  interval=0.01) == 0

    assert project.commands().count("space.new") == 0
    assert "tab.close" not in project.commands()
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["pid"] == 500
    assert json.loads(handoff_documents_on_disk(project)[0].read_text())["status"] \
        == "prepared"


def test_swap_asks_again_and_replaces_the_session(project, monkeypatch):
    """S1: a swap asks for a new document even when a valid one is on disk."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)
    reusable_handoff(project)          # ya había uno válido, y no se reutiliza

    assert project.module.handoff_command.swap(role="orchestrator",
                                               timeout=0.2, interval=0.01) == 0
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["pid"] == 1002     # el pid de la tab que crea el fake, no el viejo
    assert entry["session_id"] != "11111111-1111-4111-8111-111111111111"
    # El documento nuevo queda marcado: no se reutiliza en el próximo swap.
    statuses = [json.loads(path.read_text())["status"]
                for path in handoff_documents_on_disk(project)]
    assert statuses.count("consumed") == 1
    assert statuses.count("prepared") == 1
    # El relevo no teclea nada en un shell: cierra la tab y abre otra con --argv.
    assert [opts["id"] for opts in project.options_for("tab.close")] == ["tb1"]
    created = project.options_for("tab.new")
    assert len(created) == 1
    assert created[0]["name"] == "Orquestador"
    assert entry["tab_id"] != "tb1"
    new_argv = json.loads(created[0]["argv"])
    assert new_argv[0] == "pi" and "--session-id" in new_argv
    assert entry["session_id"] in new_argv


def test_a_swap_launches_the_successor_in_recover_mode(project, monkeypatch):
    """El relevo tiene que heredar el handoff: con `greet` la sesión nueva no lo lee."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)
    configured = json.loads((project.root / ".torcha/agents.json").read_text())
    assert configured["pi"]["bootstrap"] == "greet"

    assert project.module.handoff_command.swap(role="orchestrator",
                                               timeout=0.2, interval=0.01) == 0

    text = project.bootstrap("orchestrator")
    assert "Recovery protocol" in text
    assert "handoffs/orchestrator" in text
    new_argv = json.loads(project.options_for("tab.new")[0]["argv"])
    assert "@.torcha/bootstrap/orchestrator.md" in new_argv


def test_a_swap_records_the_mode_it_rendered_on_the_entry(project, monkeypatch,
                                                          capsys):
    """§2.1: el relevo deja dicho, en el registro y en su salida, qué modo escribió.

    El fichero y `agents.json` discrepan a propósito: el sucesor tiene que leer
    el protocolo de recuperación. El siguiente arranque no puede adivinar cuál
    de los dos manda para este rol, así que el relevo lo escribe en la entrada
    que ya está guardando, junto con los ids de la tab nueva.
    """
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)

    assert project.module.handoff_command.swap(role="orchestrator",
                                               timeout=0.2, interval=0.01) == 0

    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["bootstrap_mode"] == "recover"
    assert entry["session_id"]        # la misma escritura que grabó la sesión
    out = capsys.readouterr().out
    assert "bootstrap rendered in 'recover' mode" in out


def test_the_start_after_a_swap_is_not_refused_for_the_state_the_swap_created(
        project, monkeypatch):
    """§2.1: lo que el relevo cambió no manda al humano a `init`.

    La config sigue en `greet`, el fichero está en `recover` y el registro dice
    que ese `recover` es el de este rol: el arranque siguiente lo acepta y lanza
    el prompt que el relevo escribió, en vez de negarse por el estado que el
    propio relevo creó.
    """
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)
    assert project.module.handoff_command.swap(role="orchestrator",
                                               timeout=0.2, interval=0.01) == 0
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert "Recovery protocol" in project.bootstrap("orchestrator")
    configured = json.loads((project.root / ".torcha/agents.json").read_text())
    assert configured["pi"]["bootstrap"] == "greet"
    # El agente de la tab que el relevo abrió ya no está: el caso normal de un
    # `start`, y el fichero que el relevo dejó es el que tiene que lanzar.
    seed_live(project, [live_tab(entry["tab_id"], "Orquestador",
                                 entry["terminal_id"], app=None)])

    assert project.module.start(timeout=0.5, interval=0.01) == 0

    created = project.options_for("tab.new")
    assert len(created) == 1
    assert json.loads(created[0]["argv"])[-1] == \
        "@.torcha/bootstrap/orchestrator.md"
    assert "Recovery protocol" in project.bootstrap("orchestrator")


def test_a_file_that_matches_neither_mode_is_still_refused(project, capsys):
    """§2.1: el modo efectivo no relaja la guardia a «cualquiera de los dos vale».

    Con el modo grabado en el registro, un fichero que no es ninguno de los dos
    prompts se rechaza con la frase de siempre, y dice de dónde salió el modo
    con el que se comparó.
    """
    start_registry(project, bootstrap_mode="recover")
    path = project.root / ".torcha" / "bootstrap" / "orchestrator.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("a prompt nobody rendered\n")
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])

    assert project.module.start(timeout=0.5, interval=0.01) == 1

    error = capsys.readouterr().err
    assert "holds neither the 'greet' nor the 'recover' prompt" in error
    assert "the registry records the 'recover' mode for it" in error
    assert project.options_for("tab.close") == []
    assert project.options_for("tab.new") == []
    assert path.read_text() == "a prompt nobody rendered\n"


def test_the_recorded_mode_is_the_one_the_file_is_compared_with(project):
    """§2.1: con modo grabado, la comparación es contra él y no contra la config."""
    entry = {"name": "Orquestador", "session_id": SESSION,
             "bootstrap_mode": "recover"}
    seed_bootstrap_file(project, mode="recover")
    assert _plan(project, entry).stale is None

    seed_bootstrap_file(project)                   # `greet` en disco
    stale = _plan(project, entry).stale
    assert "the registry records the 'recover' mode for it" in stale
    assert "greet" in stale


def test_a_recorded_mode_this_build_does_not_know_is_not_trusted(project):
    """§2.1: una marca que no es un modo renderizado no se convierte en una adivinada.

    Es la frontera de «ningún modo se adivina»: un valor desconocido se ignora y
    contesta la configuración, en vez de aceptar el fichero por parecerse a algo.
    """
    entry = {"name": "Orquestador", "session_id": SESSION,
             "bootstrap_mode": "loud"}
    seed_bootstrap_file(project, mode="recover")

    stale = _plan(project, entry).stale

    assert "agents.json configures the 'greet' mode" in stale


def test_a_registry_written_before_the_record_existed_still_compares_with_the_config(
        project):
    """§2.1: sin marca en el registro, manda `agents.json`, como siempre."""
    entry = {"name": "Orquestador", "session_id": SESSION}
    seed_bootstrap_file(project)                   # `greet`, como la config
    assert _plan(project, entry).stale is None

    seed_bootstrap_file(project, mode="recover")
    stale = _plan(project, entry).stale
    assert "recover" in stale and "greet" in stale
    assert "agents.json configures the 'greet' mode" in stale


def test_swap_never_closes_a_working_agent(project, monkeypatch, capsys):
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    state = project.read_state()
    state["spaces"][0]["tabs"][0]["terminals"][0]["status"] = "working"
    project.state.write_text(json.dumps(state))
    fill_on_send(project, monkeypatch)

    assert project.module.handoff_command.swap(role="orchestrator",
                                               timeout=0.2, interval=0.01) == 1
    assert "the agent is still working" in capsys.readouterr().err


def test_a_swap_with_the_bootstrap_disabled_refuses_and_touches_nothing(
        project, monkeypatch, capsys):
    """T4a: la negativa del relevo se sigue diciendo igual, y sin tocar nada."""
    (project.root / ".torcha" / "agents.json").write_text(
        json.dumps({"pi": {"executable": "pi", "bootstrap": "none"},
                    "tabs": TABS}))
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)
    pinned_repository(project, monkeypatch)
    registry_before = project.registry()

    assert project.module.handoff_command.swap(role="orchestrator",
                                               timeout=0.2, interval=0.01) == 1

    # La frase vive en una sola casa, y aquí se dice con las mismas palabras.
    assert ("orchestrator: valid handoff, but the swap failed — bootstrap is "
            "disabled in agents.json" in capsys.readouterr().err)
    assert project.options_for("tab.close") == []    # no se cierra nada
    assert project.registry()["herdr"]["tabs"] == registry_before["herdr"]["tabs"]


def test_the_swap_creates_the_tab_through_the_one_launch_path(project):
    """T3c: el relevo abre y cierra por el camino común, no por una copia.

    Los nombres que la copia en línea necesitaba ya no están en el módulo: si
    vuelven, hay dos secuencias de creación otra vez. La composición -- qué
    space, qué nombre, cerrar antes o no, crear el space cuando falta y qué se
    devuelve -- es `herdr.open_role_tab` para este relevo y para los otros tres
    llamantes.

    `tab_id` y `tab_name` salieron de la lista porque ya no son de la copia: el
    catch-up vive en este módulo y su guarda de identidad *lee* la tab que el
    registro apunta — su id y su nombre — sin componer ninguna, que es lo que
    esta lista prohibe. `create_tab` salió por la misma razón: `handoff
    request` abre una tab que no es el lanzamiento de ningún rol — ni tab
    anterior que cerrar, ni sesión, ni nada que registrar — y para eso pide
    la primitiva, la misma que `open_role_tab` compone. Lo que se prohíbe es
    una segunda secuencia de creación, y esa no vuelve.
    """
    command = project.module.handoff_command

    assert command.open_role_tab is project.module.herdr.open_role_tab
    assert command.create_tab is project.module.herdr.create_tab
    inline = {"wait_for_apps", "extract_tab_ids", "tabs_of"}
    assert inline & set(vars(command)) == set()


def test_a_swap_waits_for_the_new_tab_to_report_its_app(project, monkeypatch):
    """El primer `ls` tras `tab.new` puede no ver la aplicación aún.

    El relevo espera a que Herdr la informe en vez de dar la tab por perdida; es
    lo que `create_tab` tiene que seguir haciendo por él.
    """
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    state = project.read_state()
    state["app_delay_default"] = 1
    project.state.write_text(json.dumps(state))
    monkeypatch.setattr(project.module.time, "sleep", lambda _seconds: None)
    fill_on_send(project, monkeypatch)

    assert project.module.handoff_command.swap(role="orchestrator",
                                               timeout=0.2, interval=0.01) == 0

    live = created_tab(project, "Orquestador")
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["tab_id"] == live["id"]
    assert entry["terminal_id"] == live["terminals"][0]["terminal"]
    # Tres: el primer `ls` que ve la tab, el que repite hasta que Herdr informa la
    # aplicación, y el de la identidad de la tab que el envío de la memoria
    # comprueba antes de teclear (S5).
    assert project.calls().count(["ls"]) == 3


def test_a_swap_takes_its_ids_from_the_listing_and_not_from_the_echo(
        project, monkeypatch):
    """El eco de `tab.new` puede mentir: el registro guarda lo que `ls` enseña."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    state = project.read_state()
    state["tab_new_echo"] = {"tab": "tb-other", "terminal": "t09"}
    project.state.write_text(json.dumps(state))
    fill_on_send(project, monkeypatch)

    assert project.module.handoff_command.swap(role="orchestrator",
                                               timeout=0.2, interval=0.01) == 0

    live = created_tab(project, "Orquestador")
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["tab_id"] == live["id"] != "tb-other"
    assert entry["terminal_id"] == live["terminals"][0]["terminal"]


def test_a_swap_that_cannot_open_the_tab_clears_the_entry_and_names_the_reason(
        project, monkeypatch, capsys):
    """La tab se cerró y no hay otra: el registro no puede seguir apuntando a
    la que ya no existe, y el motivo se dice entero."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    state = project.read_state()
    state["tab_new_fail_name"] = "Orquestador"
    project.state.write_text(json.dumps(state))
    fill_on_send(project, monkeypatch)

    assert project.module.handoff_command.swap(role="orchestrator",
                                               timeout=0.2, interval=0.01) == 1

    err = capsys.readouterr().err
    assert "the tab was closed and the new one could not be created" in err
    assert "cannot open the tab" in err
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["tab_id"] is None
    assert entry["terminal_id"] is None
    assert entry["pid"] is None
    assert "app" not in entry
    assert entry["session_id"] is None


def test_a_swap_that_cannot_close_the_tab_touches_nothing(project, monkeypatch,
                                                          capsys):
    """Cerrar y abrir son dos hechos distintos: si el cierre falla, la tab
    sigue ahí y el registro no cambia."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)
    module = sys.modules[project.module.herdr.__name__]
    real = module.run_app

    def explode(args, **kwargs):
        if args[:2] == ["do", "tab.close"]:
            raise project.module.TorchaError("boom")
        return real(args, **kwargs)

    monkeypatch.setattr(module, "run_app", explode)

    assert project.module.handoff_command.swap(role="orchestrator",
                                               timeout=0.2, interval=0.01) == 1

    assert "could not close tab tb1: boom" in capsys.readouterr().err
    assert project.options_for("tab.new") == []
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["tab_id"] == "tb1"
    assert entry["terminal_id"] == "t1"
    assert entry["pid"] == 500
    assert entry["session_id"] == "11111111-1111-4111-8111-111111111111"


def test_a_role_with_a_valid_handoff_is_skipped(project, monkeypatch, capsys):
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.2,
                                                  interval=0.01) == 0
    capsys.readouterr()

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.2,
                                                  interval=0.01) == 0
    assert "skipped" in capsys.readouterr().out


def test_a_handoff_the_repository_moved_past_does_not_skip_the_role(
        project, monkeypatch, capsys):
    """One policy: the skip path and `--use-existing` refuse the same document."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch, head=MOVED)
    document = reusable_handoff(project, head=HEAD)
    before = document.read_text()
    sent = record_sends(project, monkeypatch)

    # Sin --force, un documento que valida hace que el rol se salte.
    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.0,
                                                  interval=0.01) == 1

    assert "skipped" not in capsys.readouterr().out
    assert sent and ".torcha/handoffs/orchestrator" in sent[0]   # se pide otro
    assert document.read_text() == before             # el rancio no se toca


def test_a_busy_agent_is_reported_as_busy_not_as_wrong(project, monkeypatch, capsys):
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    state = project.read_state()
    state["spaces"][0]["tabs"][0]["terminals"][0]["status"] = "working"
    project.state.write_text(json.dumps(state))
    fill_on_send(project, monkeypatch, fill=False)

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.2,
                                                  interval=0.01) == 1
    err = capsys.readouterr().err
    assert "is working" in err
    assert "did not get to write it" in err
    assert "objective" not in err          # no se le acusa de escribirlo mal


def test_both_intents_need_a_target(project):
    handoff_registry(project)
    assert project.module.handoff_command.prepare() == 1
    assert project.module.handoff_command.swap() == 1


# --- a refusal is an error line, not a warning -------------------------------


@pytest.mark.parametrize("args", [
    ("handoff", "prepare"),
    ("handoff", "swap"),
    ("handoff", "prepare", "--all", "orchestrator"),
    ("handoff", "catch-up", "ghost"),
])
def test_handoff_refusals_print_the_error_prefix_of_the_contract(project, args):
    """A refusal says `[torcha] ERROR: <reason>`, as `docs/cli.md` promises (defect 4).

    It went through `note()` and exited 1, so a refusal and a warning arrived in
    the same shape on stderr and only the exit code told them apart — which is
    exactly what the documented promise exists to avoid.
    """
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])

    result = run_cli(project, *args)

    assert result.returncode == 1, result.stdout
    assert any(line.startswith("[torcha] ERROR: ")
               for line in result.stderr.splitlines()), result.stderr


def test_an_invalid_handoff_prints_its_verdict_as_the_error(project):
    """The verdict line of `handoff validate` is the reason, so it is the ERROR."""
    document = project.root / "handoff-broken.json"
    document.write_text(json.dumps({"handoff_id": "nope"}))

    result = run_cli(project, "handoff", "validate", str(document))

    assert result.returncode == 1
    assert "[torcha] ERROR: Invalid handoff" in result.stderr


def test_validate_refuses_a_document_cut_inside_a_character(project):
    """Every reader gets the same refusal for a file cut mid-character (defect 2).

    A decode failure is "could not read", the sentence `load_handoff` already
    prints for an unreadable file, and not an exception that reaches the user as
    a traceback.
    """
    document = project.root / "handoff-cut.json"
    payload = json.dumps(valid_handoff(objective="Relev\u00f3 el trabajo en curso."),
                         ensure_ascii=False).encode("utf-8")
    document.write_bytes(_cut_inside_a_character(payload))

    result = run_cli(project, "handoff", "validate", str(document))

    assert result.returncode == 1
    assert "[torcha] ERROR: Could not read" in result.stderr
    assert "Traceback" not in result.stderr
    assert "UnicodeDecodeError" not in result.stderr + result.stdout


def test_validate_json_keeps_its_payload_and_its_exit_code(project):
    """Moving the refusal to `error()` leaves the machine surface untouched."""
    document = project.root / "handoff-broken.json"
    document.write_text(json.dumps({"handoff_id": "nope"}))

    result = run_cli(project, "handoff", "validate", str(document), "--json")

    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["valid"] is False and payload["problems"]
    assert "ERROR" not in result.stderr


def test_init_refuses_an_unfinished_interview_as_an_error(project):
    """A role the interview left empty is a refusal, so it is the ERROR line (defect 4).

    Nothing was applied and the run exits 1, exactly the case the contract sends
    to `ERROR:`; it went through `note()`, so the sentence a script must be able
    to tell from a warning arrived in the warning's shape.
    """
    broken = [dict(TABS[0]), dict(TABS[1], instructions="")]
    config = project.root / ".torcha" / "agents.json"
    config.write_text(json.dumps({"pi": {"executable": "pi", "bootstrap": "greet"},
                                  "tabs": broken}))
    before = config.read_text()

    result = run_cli(project, "init")

    assert result.returncode == 1, result.stdout
    assert "[torcha] ERROR: The interview left unfilled: worker_1." \
        in result.stderr
    assert "Nothing was applied" in result.stderr
    assert config.read_text() == before     # nada se aplicó


def test_an_empty_catalogue_is_an_error_because_the_run_fails(project, monkeypatch,
                                                             capsys):
    """A package with no usable template is a failure, not a note (defect 4).

    `--list-templates` exits 1 when it finds nothing, because an empty catalogue
    and a broken one are different facts; the reason a run failed is the ERROR
    line, and this was the third refusal still going through `note()`.
    """
    monkeypatch.setattr(project.module.init_module.templates, "available",
                        lambda: [])

    assert project.module.init(list_templates=True) == 1

    err = capsys.readouterr().err
    assert err.strip() == "[torcha] ERROR: No templates are available."


def test_handoff_prepare_all_stops_at_the_first_failure(project, monkeypatch, capsys):
    write_registry(project, tabs={
        "orchestrator": {"name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
                         "pane_id": "p1", "app": "pi", "pid": 500, "session_id": None},
        "worker_1": {"name": "Worker 1", "tab_id": "tb2", "terminal_id": "t2",
                     "pane_id": "p2", "app": None, "pid": None, "session_id": None},
    })
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500),
                        live_tab("tb2", "Worker 1", "t2", app=None)])
    fill_on_send(project, monkeypatch)

    assert project.module.handoff_command.prepare(all_roles=True,
                                                  timeout=0.2,
                                                  interval=0.01) == 1
    err = capsys.readouterr().err
    assert "Stopping here" in err


# --- swap --use-existing: relieve with the document on disk ------------------


def test_use_existing_swaps_with_the_document_on_disk_without_asking(
        project, monkeypatch, capsys):
    """S3 and L6: reusing spares the turn, and asks no memory for a tab that dies.

    On this path nothing waits, so the memory ask would be a message the tab
    closes before answering — worse than not asking, because the human would
    believe something was recorded. The handoff order is not sent either.
    """
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch)
    document = reusable_handoff(project, minutes=120)
    before = document.read_text()
    sent = record_sends(project, monkeypatch)
    memory = []
    monkeypatch.setattr(project.module.team, "send_text",
                        lambda terminal, text: memory.append(text) or True)

    assert project.module.handoff_command.swap(role="orchestrator",
                                               use_existing=True, timeout=0.2,
                                               interval=0.01) == 0

    out = capsys.readouterr().out
    assert handoff_asks(sent) == []                     # no se pide otro handoff
    assert memory == []                    # ni se pide memoria: nadie la leería
    # El único envío es el aviso al orquestador, que es el rol que relevó aquí.
    assert len(sent) == 1 and sent[0].startswith("orchestrator handed off: ")
    assert "reusing the handoff written 2h ago" in out  # y se dice su edad
    # El contenido no se reescribe: el agente no vuelve a escribirlo. Pero el
    # documento queda gastado, o un segundo --use-existing relevaría con él otra
    # vez. Se comprueba el cuerpo intacto y solo el estado cambiado.
    after = json.loads(document.read_text())
    written = json.loads(before)
    assert after["status"] == "consumed"
    written["status"] = "consumed"
    assert after == written                            # nada más cambió
    assert len(list(document.parent.glob("*.json"))) == 1
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["pid"] == 1002
    assert entry["session_id"] != "11111111-1111-4111-8111-111111111111"
    assert [opts["id"] for opts in project.options_for("tab.close")] == ["tb1"]
    new_argv = json.loads(project.options_for("tab.new")[0]["argv"])
    assert "@.torcha/bootstrap/orchestrator.md" in new_argv
    # La sesión nueva lee el documento que se le dio, no otro.
    text = project.bootstrap("orchestrator")
    assert "Recovery protocol" in text
    assert ".torcha/handoffs/orchestrator/" in text


def test_reuse_still_refuses_a_handoff_the_repository_moved_past(
        project, monkeypatch, capsys):
    """El chequeo de HEAD no se salta: reutilizar no puede ser un atajo."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch, head=MOVED)
    document = reusable_handoff(project, head=HEAD)
    before = document.read_text()
    sent = record_sends(project, monkeypatch)

    assert project.module.handoff_command.swap(role="orchestrator",
                                               use_existing=True, timeout=0.2,
                                               interval=0.01) == 1

    err = capsys.readouterr().err
    assert f"the handoff declares {HEAD} and the repository is at {MOVED}" in err
    assert "ask for a new handoff" in err.lower()
    assert sent == []
    assert document.read_text() == before
    assert "tab.close" not in project.commands()
    assert project.registry()["herdr"]["tabs"]["orchestrator"]["pid"] == 500


def test_use_existing_falls_back_to_asking_and_says_so(project, monkeypatch, capsys):
    """L6: no document on disk means a document is asked for, memory included.

    The reuse path asks for no memory because it asks for no document; the
    fallback does request one, so it is a swap like any other and the dying
    session gets its last chance to write its memory.
    """
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch)
    fill_on_send(project, monkeypatch)
    memory = []
    monkeypatch.setattr(project.module.team, "send_text",
                        lambda terminal, text: memory.append(text) or True)

    assert project.module.handoff_command.swap(role="orchestrator",
                                               use_existing=True, timeout=0.2,
                                               interval=0.01) == 0

    err = capsys.readouterr().err
    assert "falling back to asking the agent" in err
    assert any("Engram is the only place to write" in text for text in memory)
    files = list((project.root / ".torcha" / "handoffs" / "orchestrator").rglob("*.json"))
    assert len(files) == 1
    assert json.loads(files[0].read_text())["status"] == "consumed"
    assert project.options_for("tab.new")


@pytest.mark.parametrize("changes", [
    {"status": "consumed"},
    {"status": "superseded"},
    {"agent_id": "worker_1"},
    {"project_name": "another-project"},
])
def test_a_document_that_no_longer_qualifies_is_not_reused(
        project, monkeypatch, capsys, changes):
    """Se vuelve a validar antes de usarlo: prepared, agent_id y project cuentan."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch)
    ineligible = reusable_handoff(project, **changes)
    before = ineligible.read_text()
    sent = record_sends(project, monkeypatch)

    assert project.module.handoff_command.swap(role="orchestrator",
                                               use_existing=True, timeout=0.0,
                                               interval=0.01) == 1

    err = capsys.readouterr().err
    assert "falling back to asking the agent" in err
    assert sent and ".torcha/handoffs/orchestrator" in sent[0]   # RELEVO salió
    assert ineligible.read_text() == before             # el no elegible no se toca
    assert "tab.close" not in project.commands()


def test_reuse_skips_an_ineligible_newer_document_for_a_valid_older_one(
        project, monkeypatch, capsys):
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch)
    now = time.time()
    older = reusable_handoff(
        project, minutes=300, mtime=now - 3600,
        handoff_id="22222222-2222-4222-8222-222222222222")
    newer = reusable_handoff(
        project, minutes=5, status="consumed", mtime=now,
        handoff_id="33333333-3333-4333-8333-333333333333")
    newer_before = newer.read_text()
    sent = record_sends(project, monkeypatch)

    assert project.module.handoff_command.swap(role="orchestrator",
                                               use_existing=True, timeout=0.2,
                                               interval=0.01) == 0

    assert handoff_asks(sent) == []
    assert len(sent) == 1 and sent[0].startswith("orchestrator handed off: ")
    assert "reusing the handoff written 5h ago" in capsys.readouterr().out
    assert newer.read_text() == newer_before
    assert older.exists()


def test_use_existing_consumes_the_newest_eligible_document(
        project, monkeypatch, capsys):
    """The newest document is the one the swap spends.

    The older one is not touched at all: same bytes, still `prepared`.
    """
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch)
    now = time.time()
    older = reusable_handoff(
        project, minutes=300, mtime=now - 3600,
        handoff_id="22222222-2222-4222-8222-222222222222")
    newer = reusable_handoff(
        project, minutes=5, mtime=now,
        handoff_id="33333333-3333-4333-8333-333333333333")
    older_before = older.read_text()
    sent = record_sends(project, monkeypatch)

    assert project.module.handoff_command.swap(role="orchestrator",
                                               use_existing=True, timeout=0.2,
                                               interval=0.01) == 0

    out = capsys.readouterr().out
    assert handoff_asks(sent) == []
    assert len(sent) == 1 and sent[0].startswith("orchestrator handed off: ")
    assert "reusing the handoff written 5m ago" in out
    assert newer.name in out                 # el que se reutilizó, por su nombre
    assert json.loads(newer.read_text())["status"] == "consumed"
    assert older.read_text() == older_before             # el viejo, byte a byte
    statuses = [json.loads(path.read_text())["status"]
                for path in newer.parent.glob("*.json")]
    assert statuses.count("consumed") == 1                # exactamente uno


def test_use_existing_takes_the_older_document_when_the_newer_head_is_stale(
        project, monkeypatch, capsys):
    """A newer document the repository moved past does not block an older one.

    `git.head` is the question this policy asks of every document, so the newest
    one that answers it is usable even when a newer one does not. The run names
    both: the one it passed over and why, and the one it used.
    """
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch, head=HEAD)
    now = time.time()
    older = reusable_handoff(
        project, minutes=300, mtime=now - 3600,
        handoff_id="22222222-2222-4222-8222-222222222222")
    newer = reusable_handoff(
        project, head=MOVED, minutes=5, mtime=now,
        handoff_id="33333333-3333-4333-8333-333333333333")
    newer_before = newer.read_text()
    sent = record_sends(project, monkeypatch)

    assert project.module.handoff_command.swap(role="orchestrator",
                                               use_existing=True, timeout=0.2,
                                               interval=0.01) == 0

    out = capsys.readouterr().out
    assert handoff_asks(sent) == []                 # no se pide otro handoff
    assert len(sent) == 1 and sent[0].startswith("orchestrator handed off: ")
    assert "reusing the handoff written 5h ago" in out
    assert older.name in out                       # el que se usó
    assert newer.name in out                       # el que se saltó
    assert f"the handoff declares {MOVED} and the repository is at {HEAD}" in out
    assert json.loads(older.read_text())["status"] == "consumed"
    assert newer.read_text() == newer_before        # el rancio no se toca


def test_the_skip_path_takes_the_older_document_and_names_what_it_passed(
        project, monkeypatch, capsys):
    """The skip path is the same policy, so it says what it passed over."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch, head=HEAD)
    now = time.time()
    older = reusable_handoff(
        project, minutes=300, mtime=now - 3600,
        handoff_id="22222222-2222-4222-8222-222222222222")
    newer = reusable_handoff(
        project, head=MOVED, minutes=5, mtime=now,
        handoff_id="33333333-3333-4333-8333-333333333333")
    newer_before = newer.read_text()
    sent = record_sends(project, monkeypatch)

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.2,
                                                  interval=0.01) == 0

    out = capsys.readouterr().out
    assert "skipped" in out
    assert older.name in out                       # el que sostiene el salto
    assert newer.name in out                       # el que se pasó
    assert f"the handoff declares {MOVED} and the repository is at {HEAD}" in out
    assert handoff_asks(sent) == []
    assert newer.read_text() == newer_before        # el rancio no se toca
    assert json.loads(older.read_text())["status"] == "prepared"


def test_both_callers_print_the_same_verdict_for_a_document_they_refuse(
        project, monkeypatch, capsys):
    """One document, one verdict: the sentence does not depend on the caller."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch, head=MOVED)
    document = reusable_handoff(project, head=HEAD)
    before = document.read_text()
    verdict = (f"{document.name}: the handoff declares {HEAD} "
               f"and the repository is at {MOVED}")

    # En prepare: el documento no sirve para saltar el rol, y se dice por qué
    # antes de pedir otro.
    record_sends(project, monkeypatch)
    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.0,
                                                  interval=0.01) == 1
    err = capsys.readouterr().err
    assert verdict in err
    assert "asking the agent for a new one" in err

    # --use-existing: el mismo documento, la misma frase, otro desenlace.
    sent = record_sends(project, monkeypatch)
    assert project.module.handoff_command.swap(role="orchestrator",
                                               use_existing=True, timeout=0.0,
                                               interval=0.01) == 1
    err = capsys.readouterr().err
    assert verdict in err
    assert "ask for a new handoff" in err.lower()
    assert sent == []
    assert document.read_text() == before
    assert "tab.close" not in project.commands()


@pytest.mark.parametrize("status", ["consumed", "superseded"])
def test_an_unprepared_newest_does_not_shadow_an_older_prepared_document(
        project, monkeypatch, capsys, status):
    """The README promised this before the policy was unified, and it held."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch)
    now = time.time()
    older = reusable_handoff(
        project, minutes=300, mtime=now - 3600,
        handoff_id="22222222-2222-4222-8222-222222222222")
    newer = reusable_handoff(
        project, status=status, minutes=5, mtime=now,
        handoff_id="33333333-3333-4333-8333-333333333333")
    newer_before = newer.read_text()
    sent = record_sends(project, monkeypatch)

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.2,
                                                  interval=0.01) == 0

    out = capsys.readouterr().out
    assert "skipped" in out
    assert older.name in out
    assert handoff_asks(sent) == []
    assert newer.read_text() == newer_before


def test_the_usable_lookup_breaks_a_tie_by_name(project, monkeypatch):
    """A tie on the modification time cannot depend on the enumeration order.

    `_usable_handoff` is what both callers of this directory consult, so the
    tie-break decides which document a role has. The two documents share an
    `st_mtime_ns` and the glob is forced to yield the lower name first: a lookup
    keyed only on the mtime returns it.

    The repository is pinned to the head both documents declare: the lookup
    compares it, and a document the repository moved past is not eligible.
    """
    pinned_repository(project, monkeypatch)
    low = reusable_handoff(
        project, minutes=5, handoff_id="22222222-2222-4222-8222-222222222222")
    high = reusable_handoff(
        project, minutes=5, handoff_id="33333333-3333-4333-8333-333333333333")
    stamp = 1_700_000_000_000_000_000
    for path in (low, high):
        os.utime(path, ns=(stamp, stamp))
    assert low.stat().st_mtime_ns == high.stat().st_mtime_ns
    force_glob_order(monkeypatch, low.parent, [low.name, high.name])

    assert project.module.handoff_command._usable_handoff("orchestrator") \
        == (high, [])


def test_force_still_asks_again_when_a_valid_handoff_exists(
        project, monkeypatch, capsys):
    """Lo que `--force` ya hacía sigue igual, con el flag nuevo en la mano."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch)
    reusable_handoff(project)
    fill_on_send(project, monkeypatch)

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  force=True, timeout=0.2,
                                                  interval=0.01) == 0

    assert "handoff written and validated" in capsys.readouterr().out
    files = list((project.root / ".torcha" / "handoffs" / "orchestrator").rglob("*.json"))
    assert len(files) == 2


def test_the_swap_help_states_what_use_existing_reuses(project):
    """S3: the flag is swap's own, so its help describes the reuse, not a pair.

    `run` documented `--use-existing` as requiring `--swap` beside it. On `swap`
    there is no companion flag to require: the help says what it reuses.
    """
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(SRC_DIR), env.get("PYTHONPATH", "")]).rstrip(os.pathsep)
    helped = subprocess.run([sys.executable, "-m", "torcha", "handoff",
                             "swap", "--help"],
                            cwd=project.root, env=env,
                            capture_output=True, text=True)
    text = " ".join(helped.stdout.split())   # el ancho de línea no importa
    assert helped.returncode == 0
    assert "--use-existing" in text
    assert "Requires --swap" not in text
    assert "git.head" in text


def test_the_author_is_resolved_env_then_local_then_git_and_the_run_names_the_source(
        project, monkeypatch, capsys):
    """S1: the order of the three sources, the source the run states, and the refusal."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)
    pinned_repository(project, monkeypatch)
    no_author_anywhere(project, monkeypatch, git_email="git@example.com")
    local_author_file(project, "local@example.com")
    monkeypatch.setenv("TORCHA_AUTHOR", "Ana Núñez")

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.2,
                                                  interval=0.01) == 0
    out = capsys.readouterr().out
    assert "author: Ana Núñez (from TORCHA_AUTHOR)" in out
    written = handoff_documents_on_disk(project)
    assert [path.parent.name for path in written] == ["ana-núñez"]
    assert json.loads(written[0].read_text())["author"] == "Ana Núñez"

    # The local file wins over git, and the run says which source it used.
    monkeypatch.delenv("TORCHA_AUTHOR")
    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  force=True, timeout=0.2,
                                                  interval=0.01) == 0
    out = capsys.readouterr().out
    assert "author: local@example.com (from .torcha/local.json)" in out
    assert sorted(path.parent.name
                  for path in handoff_documents_on_disk(project)) \
        == ["ana-núñez", "local-example-com"]

    # git is the last resort.
    (project.root / ".torcha" / "local.json").unlink()
    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  force=True, timeout=0.2,
                                                  interval=0.01) == 0
    out = capsys.readouterr().out
    assert "author: git@example.com (from git config user.email)" in out
    assert sorted(path.parent.name
                  for path in handoff_documents_on_disk(project)) \
        == ["ana-núñez", "git-example-com", "local-example-com"]

    # With none of the three, writing is refused: the message names all three
    # ways to provide an author, and nothing is sent or written.
    no_author_anywhere(project, monkeypatch)
    sent = record_sends(project, monkeypatch)
    before = {path: path.read_bytes()
              for path in handoff_documents_on_disk(project)}

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  force=True, timeout=0.2,
                                                  interval=0.01) == 1

    err = capsys.readouterr().err
    for source in ("TORCHA_AUTHOR", ".torcha/local.json",
                   "git config user.email"):
        assert source in err
    assert "Nothing was written" in err
    assert sent == []
    assert {path: path.read_bytes()
            for path in handoff_documents_on_disk(project)} == before


def test_an_author_with_no_letter_or_digit_is_refused(project, monkeypatch, capsys):
    """A slug that ends up empty is refused, not turned into a directory named '-'."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)
    pinned_repository(project, monkeypatch)
    no_author_anywhere(project, monkeypatch)
    monkeypatch.setenv("TORCHA_AUTHOR", "!!! --- ...")
    sent = record_sends(project, monkeypatch)
    role_dir = project.root / ".torcha" / "handoffs" / "orchestrator"

    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.2,
                                                  interval=0.01) == 1

    err = capsys.readouterr().err
    assert "no letter or digit" in err
    assert "Nothing was written" in err
    assert sent == []
    assert not (role_dir / "-").exists()
    assert handoff_documents_on_disk(project) == []


# --- handoff swap ends in the orchestrator ----------------------------------


def test_a_finished_handoff_tells_the_orchestrator_which_role_and_document(
        project):
    """S1: el orquestador recibe qué rol relevó y dónde está el documento.

    Por la CLI: lo que se comprueba es lo que llega al terminal del orquestador,
    no cómo llegó ahí.
    """
    team_registry(project)
    document = reusable_handoff(project, role="worker_1",
                                head=repo_head_now(project))

    result = run_cli(project, "handoff", "swap", "worker_1", "--use-existing")

    assert result.returncode == 0, result.stderr
    assert sent(project) == [["t1", f"worker_1 handed off: read {document} and "
                                    "continue from there."]]
    # Lo que no ha medido no lo dice: el sha lo midió, y no aparece.
    assert repo_head_now(project) not in sent(project)[0][1]


def test_all_roles_hands_the_orchestrator_one_notice_naming_each_role(
        project, monkeypatch):
    """L5: un solo mensaje al final, para que el último rol no tape a los demás."""
    team_registry(project, roles=("orchestrator", "worker_1", "worker_2"))
    pinned_repository(project, monkeypatch)
    notices = notice_sends(project, monkeypatch)

    assert project.module.handoff_command.prepare(all_roles=True,
                                                  timeout=0.2,
                                                  interval=0.01) == 0

    assert len(notices) == 1
    terminal, text = notices[0]
    assert terminal == "t1"
    for key in ("orchestrator", "worker_1", "worker_2"):
        documents = handoff_documents_on_disk(project, role=key)
        assert len(documents) == 1
        assert key in text
        assert str(documents[0]) in text


def test_the_orchestrator_is_not_told_when_no_agent_is_there_to_read_it(
        project, monkeypatch):
    """S3: la guarda es un Pi vivo, no una tab que existe."""
    team_registry(project)
    silence_role(project, "tb1")
    pinned_repository(project, monkeypatch)
    notices = notice_sends(project, monkeypatch)

    assert project.module.handoff_command.prepare(role="worker_1",
                                                  timeout=0.2,
                                                  interval=0.01) == 0

    assert notices == []
    assert len(handoff_documents_on_disk(project, role="worker_1")) == 1


def test_the_orchestrator_is_never_told_from_its_own_terminal(project, monkeypatch):
    """S3: avisar al terminal que ejecuta el comando es hablarle a sí mismo."""
    team_registry(project)
    pinned_repository(project, monkeypatch)
    notices = notice_sends(project, monkeypatch)
    monkeypatch.setattr(project.module.handoff_command, "runs_inside",
                        lambda foregrounds, terminal: terminal == "t1")

    assert project.module.handoff_command.prepare(role="worker_1",
                                                  timeout=0.2,
                                                  interval=0.01) == 0

    assert notices == []


def test_a_run_that_hands_nothing_off_tells_the_orchestrator_nothing(
        project, monkeypatch):
    """Un rol que ya tenía handoff válido no relevó: no hay nada que contar."""
    team_registry(project)
    pinned_repository(project, monkeypatch)
    notices = notice_sends(project, monkeypatch)

    assert project.module.handoff_command.prepare(role="worker_1",
                                                  timeout=0.2,
                                                  interval=0.01) == 0
    assert len(notices) == 1                      # el primero sí relevó
    notices.clear()

    assert project.module.handoff_command.prepare(role="worker_1",
                                                  timeout=0.2,
                                                  interval=0.01) == 0
    assert notices == []


def test_a_notice_herdr_refuses_is_a_note_not_a_failure(project, monkeypatch,
                                                        capsys):
    """L7: el relevo terminó; que el aviso no llegue no lo vuelve un fallo."""
    team_registry(project)
    pinned_repository(project, monkeypatch)
    notices = notice_sends(project, monkeypatch, accepted=False)

    assert project.module.handoff_command.prepare(role="worker_1",
                                                  timeout=0.2,
                                                  interval=0.01) == 0

    assert len(notices) == 1
    err = capsys.readouterr().err
    assert "the orchestrator was not told" in err
    assert "t1" in err
    assert len(handoff_documents_on_disk(project, role="worker_1")) == 1


def test_a_finished_handoff_leaves_the_focus_in_the_orchestrator(project,
                                                                monkeypatch):
    """S2: el foco termina en la tab del orquestador, el espacio primero."""
    team_registry(project)
    pinned_repository(project, monkeypatch)
    notice_sends(project, monkeypatch)

    assert project.module.handoff_command.prepare(role="worker_1",
                                                  timeout=0.2,
                                                  interval=0.01) == 0

    assert project.options_for("space.select") == [{"id": "sp01"}]
    assert project.options_for("tab.select") == [{"id": "tb1"}]
    assert select_calls(project) == ["space.select", "tab.select"]


def test_with_all_the_focus_moves_once_after_the_last_role(project, monkeypatch):
    """L5/S2: un solo salto, al final, a la tab que el orquestador tiene ahora."""
    team_registry(project, roles=("orchestrator", "worker_1", "worker_2"))
    pinned_repository(project, monkeypatch)
    notices = notice_sends(project, monkeypatch)

    assert project.module.handoff_command.swap(all_roles=True,
                                               timeout=0.2, interval=0.01) == 0

    assert select_calls(project) == ["space.select", "tab.select"]
    orchestrator = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert orchestrator["tab_id"] != "tb1"        # la nueva, la que relevó
    assert project.options_for("tab.select") == [{"id": orchestrator["tab_id"]}]
    # El foco se mueve después del último relevo, no entre uno y otro.
    commands = project.commands()
    last_new = max(index for index, name in enumerate(commands)
                   if name == "tab.new")
    assert commands.index("space.select") > last_new
    assert commands.index("tab.select") > last_new
    # Y el aviso va al terminal que el orquestador tiene ahora, no al viejo.
    assert [terminal for terminal, _ in notices] == [orchestrator["terminal_id"]]


def test_a_run_that_hands_nothing_off_moves_no_focus(project, monkeypatch):
    """S2 habla del final de un relevo: sin relevo no hay salto que dar."""
    team_registry(project)
    pinned_repository(project, monkeypatch)
    notice_sends(project, monkeypatch)

    assert project.module.handoff_command.prepare(role="worker_1",
                                                  timeout=0.2,
                                                  interval=0.01) == 0
    before = len(project.options_for("space.select"))
    assert before == 1

    assert project.module.handoff_command.prepare(role="worker_1",
                                                  timeout=0.2,
                                                  interval=0.01) == 0
    assert len(project.options_for("space.select")) == before
    assert len(project.options_for("tab.select")) == before


def test_the_focus_moves_even_when_the_orchestrator_has_no_agent_to_tell(
        project, monkeypatch):
    """S2 no tiene guarda: la guarda de S3 es del aviso, y el foco es del humano."""
    team_registry(project)
    silence_role(project, "tb1")
    pinned_repository(project, monkeypatch)
    notices = notice_sends(project, monkeypatch)

    assert project.module.handoff_command.prepare(role="worker_1",
                                                  timeout=0.2,
                                                  interval=0.01) == 0

    assert notices == []
    assert project.options_for("tab.select") == [{"id": "tb1"}]


def test_a_focus_herdr_refuses_is_a_note_not_a_failure(project, monkeypatch,
                                                      capsys):
    """L7: que Herdr rechace el foco no deshace un relevo que terminó."""
    team_registry(project)
    pinned_repository(project, monkeypatch)
    notice_sends(project, monkeypatch)
    state = project.read_state()
    state["select_fails"] = True
    project.state.write_text(json.dumps(state))

    assert project.module.handoff_command.prepare(role="worker_1",
                                                  timeout=0.2,
                                                  interval=0.01) == 0

    err = capsys.readouterr().err
    assert "the focus did not move to the orchestrator" in err
    assert len(handoff_documents_on_disk(project, role="worker_1")) == 1


# --- retention: five consumed documents per role and author ------------------


def test_writing_a_handoff_prunes_the_older_consumed_documents_of_the_pair(
        project, monkeypatch, capsys):
    """S3: five consumed per role and author; prepared, other authors and flat files survive."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)
    pinned_repository(project, monkeypatch)
    monkeypatch.setenv("TORCHA_AUTHOR", "ana")
    now = time.time()
    consumed = consumed_series(project, 6, now=now)
    # Older than every consumed document: a prune that read the directory by age
    # alone would reach the one a successor is about to read.
    prepared = nested_handoff(project, status="prepared", mtime=now - 3600,
                              handoff_id="aaaaaaaa-1111-4111-8111-111111111111")
    # Same role, another author: another directory, never this pair's business.
    other_author = nested_handoff(project, slug="luis", author="Luis",
                                  status="consumed", mtime=now - 7200,
                                  handoff_id="bbbbbbbb-1111-4111-8111-111111111111")
    # A flat document written before the layout: its name is not this tool's.
    legacy = reusable_handoff(project, status="consumed", mtime=now - 5400,
                              handoff_id="cccccccc-1111-4111-8111-111111111111")

    before = set(handoff_documents_on_disk(project))
    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  force=True, timeout=0.2,
                                                  interval=0.01) == 0
    after = set(handoff_documents_on_disk(project))
    out = capsys.readouterr().out

    assert before - after == {consumed[0]}      # only the oldest consumed went
    # Deleting is never silent, and the message says what went and why.
    assert (f"orchestrator: pruned 1 consumed handoff beyond the 5 newest for "
            f"author ana: {consumed[0].name}") in out
    assert [path for path in consumed[1:] if path.exists()] == consumed[1:]
    assert prepared.exists() and other_author.exists() and legacy.exists()
    assert len(after - before) == 1              # the document this run wrote


def test_the_retention_limit_is_max_handoffs_and_it_is_validated(
        project, monkeypatch, capsys):
    """S3: the limit is configuration, 5 by default, validated like max_tabs."""
    config_file = project.root / ".torcha" / "agents.json"
    assert project.module.load_config()["max_handoffs"] == 5

    config_file.write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "max_handoffs": 2, "tabs": TABS}))
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)
    pinned_repository(project, monkeypatch)
    monkeypatch.setenv("TORCHA_AUTHOR", "ana")
    now = time.time()
    consumed = consumed_series(project, 4, now=now)

    before = set(handoff_documents_on_disk(project))
    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  force=True, timeout=0.2,
                                                  interval=0.01) == 0
    after = set(handoff_documents_on_disk(project))
    out = capsys.readouterr().out

    assert before - after == set(consumed[:2])   # the two over the limit
    assert [path for path in consumed[2:] if path.exists()] == consumed[2:]
    assert (f"orchestrator: pruned 2 consumed handoffs beyond the 2 newest for "
            f"author ana: {consumed[1].name}, {consumed[0].name}") in out

    for value in (0, -1, "five", 2.5, True):
        config_file.write_text(json.dumps({
            "pi": {"executable": "pi", "bootstrap": "greet"},
            "max_handoffs": value, "tabs": TABS}))
        with pytest.raises(project.module.TorchaError, match="max_handoffs"):
            project.module.load_config()


# --- doctor: the preconditions, under the name the ecosystem uses ------------


# The 13 checks `docs/json.md` documents, in the order `doctor --json` prints them.
CHECKS = ("python", "git", "repository", "herdr-app", "hc", "herdr-core",
          "config", "pi", "credentials", "memory", "bootstrap", "registry",
          "permissions")


def test_doctor_is_the_only_name_the_parser_defines_for_the_preconditions(project):
    """S4: no alias and no grace period — `check` is argparse's usage error.

    The parser is the contract, so it is read from the code: a name that exists
    answers `-h` with 0, and a name that was removed is refused before anything
    is configured, read or written. `brew doctor`, `npm doctor` and `flutter
    doctor` own the word for "is my machine fit"; `check` means *compile*.
    """
    paths = [path for path, _parser in parsers_from_the_cli()]
    assert "torcha doctor" in paths
    assert "torcha check" not in paths

    removed = run_cli(project, "check")
    assert removed.returncode == 2
    assert removed.stdout == ""

    kept = run_cli(project, "doctor", "-h")
    assert kept.returncode == 0
    assert "--json" in kept.stdout


def test_check_save_and_resume_are_usage_errors(project, state_home):
    """No alias and no grace period: the three old verbs are argparse's errors.

    Exit 2 is argparse's own code, so the proof that a name is gone is that the
    parser refuses it before `cli.main()` configures a project: nothing on
    stdout, no `herdr-app` or `hc` call, and no snapshot written.
    """
    for name in ("check", "save", "resume"):
        result = run_cli(project, name)

        assert result.returncode == 2, (name, result.stdout, result.stderr)
        assert result.stdout == ""
        assert name in result.stderr

    assert project.commands() == []
    assert not (state_home / "torcha").exists()


def test_doctor_prints_the_same_payload_and_summary_check_printed(project,
                                                                 monkeypatch, capsys):
    """S4: a rename, not a feature — 13 checks, in order, one summary shape.

    The contract is the shape `docs/json.md` documents, not a count remembered:
    the names are the documented list and the summary partitions them by state.
    """
    monkeypatch.setattr(project.module.doctor_module, "which",
                        lambda name: "/usr/bin/" + name)

    assert project.module.doctor(as_json=True) == 0
    payload = json.loads(capsys.readouterr().out)

    assert list(payload) == ["checks", "summary"]
    assert [check["name"] for check in payload["checks"]] == list(CHECKS)
    for check in payload["checks"]:
        assert list(check) == ["name", "state", "detail"]
        assert check["state"] in {"ok", "warn", "fail"}
        assert isinstance(check["detail"], str) and check["detail"]

    summary = payload["summary"]
    assert list(summary) == ["total", "failures", "warnings"]
    assert summary["total"] == len(payload["checks"])
    assert summary["failures"] == [check["name"] for check in payload["checks"]
                                   if check["state"] == "fail"]
    assert summary["warnings"] == [check["name"] for check in payload["checks"]
                                   if check["state"] == "warn"]


def test_doctor_still_exits_one_when_a_precondition_fails(project, monkeypatch,
                                                          capsys):
    """S4: the exit-code contract did not move with the name."""
    monkeypatch.setattr(project.module.doctor_module, "which",
                        lambda name: None if name == "herdr-app"
                        else "/usr/bin/" + name)

    assert project.module.doctor(as_json=True) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["failures"] == ["herdr-app"]



def test_doctor_passes_with_everything_in_place(project, monkeypatch, capsys):
    monkeypatch.setattr(project.module.doctor_module, "which",
                        lambda name: "/usr/bin/" + name)
    assert project.module.doctor() == 0
    out = capsys.readouterr().out
    assert "0 failure(s)" in out
    assert "1 warning(s)" in out          # no hay registry todavía


def test_doctor_keeps_the_text_report_the_old_name_printed(project, monkeypatch,
                                                         capsys):
    """S4: the human report is the same list, line per check, no prose added."""
    monkeypatch.setattr(project.module.doctor_module, "which",
                        lambda name: "/usr/bin/" + name)

    assert project.module.doctor() == 0
    out = capsys.readouterr().out
    for name in CHECKS:
        assert re.search(rf"^\[torcha\] +{re.escape(name)} +\S+ ", out, re.M), out
    assert "13 check(s)" in out
    assert "0 failure(s)" in out


def test_doctor_fails_without_herdr_app(project, monkeypatch, capsys):
    monkeypatch.setattr(project.module.doctor_module, "which",
                        lambda name: None if name == "herdr-app" else "/usr/bin/" + name)
    assert project.module.doctor(as_json=True) == 1

    payload = json.loads(capsys.readouterr().out)
    assert "herdr-app" in payload["summary"]["failures"]


def test_doctor_fails_when_the_core_does_not_answer(project, monkeypatch, capsys):
    monkeypatch.setattr(project.module.doctor_module, "which",
                        lambda name: "/usr/bin/" + name)
    project.state.write_text(json.dumps({"spaces": [], "calls": [], "hc_down": True}))

    assert project.module.doctor(as_json=True) == 1
    payload = json.loads(capsys.readouterr().out)
    assert "herdr-core" in payload["summary"]["failures"]


def test_doctor_fails_with_a_broken_config(project, monkeypatch, capsys):
    monkeypatch.setattr(project.module.doctor_module, "which",
                        lambda name: "/usr/bin/" + name)
    (project.root / ".torcha" / "agents.json").write_text('{"tabs": []}')

    assert project.module.doctor(as_json=True) == 1
    payload = json.loads(capsys.readouterr().out)
    assert "config" in payload["summary"]["failures"]


def test_doctor_warns_when_the_registry_is_partial(project, monkeypatch, capsys):
    monkeypatch.setattr(project.module.doctor_module, "which",
                        lambda name: "/usr/bin/" + name)
    write_registry(project, status="partial")

    assert project.module.doctor(as_json=True) == 0
    payload = json.loads(capsys.readouterr().out)
    assert "registry" in payload["summary"]["warnings"]


def test_doctor_warns_when_a_bootstrap_file_holds_another_mode(project, monkeypatch, capsys):
    """S16: the same disagreement, as a report that does not fail a healthy project."""
    monkeypatch.setattr(project.module.doctor_module, "which",
                        lambda name: "/usr/bin/" + name)
    seed_bootstrap_file(project, mode="recover")   # la config dice `greet`

    assert project.module.doctor(as_json=True) == 0

    payload = json.loads(capsys.readouterr().out)
    assert "bootstrap" not in payload["summary"]["failures"]
    assert "bootstrap" in payload["summary"]["warnings"]
    check = next(item for item in payload["checks"] if item["name"] == "bootstrap")
    assert "orchestrator" in check["detail"]
    assert ".torcha/bootstrap/orchestrator.md" in check["detail"]


def test_doctor_does_not_warn_about_the_mode_a_swap_rendered(project, monkeypatch,
                                                            capsys):
    """§2.1: lo que el relevo grabó no es deriva, y check lee lo mismo que `start`.

    El fichero del orquestador está en `recover` y su entrada lo dice; el de los
    demás roles sigue en `greet`. Ninguno es un hallazgo, y el detalle nombra el
    modo que grabó el relevo en vez de afirmar que todo coincide con `greet`.
    """
    monkeypatch.setattr(project.module.doctor_module, "which",
                        lambda name: "/usr/bin/" + name)
    for tab in TABS:
        seed_bootstrap_file(project, tab["key"])
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)
    assert project.module.handoff_command.swap(role="orchestrator",
                                               timeout=0.2, interval=0.01) == 0
    capsys.readouterr()          # la salida del relevo no es el objeto de check

    assert project.module.doctor(as_json=True) == 0

    payload = json.loads(capsys.readouterr().out)
    check = next(item for item in payload["checks"] if item["name"] == "bootstrap")
    assert check["state"] == "ok"
    assert "but agents.json configures" not in check["detail"]
    assert "the mode a swap recorded for orchestrator" in check["detail"]


def test_doctor_still_reports_a_file_that_matches_neither_mode(project, monkeypatch,
                                                               capsys):
    """§2.1: con un modo grabado, un fichero que no es ninguno se sigue viendo."""
    monkeypatch.setattr(project.module.doctor_module, "which",
                        lambda name: "/usr/bin/" + name)
    start_registry(project, bootstrap_mode="recover")
    path = project.root / ".torcha" / "bootstrap" / "orchestrator.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("a prompt nobody rendered\n")

    assert project.module.doctor(as_json=True) == 0

    payload = json.loads(capsys.readouterr().out)
    check = next(item for item in payload["checks"] if item["name"] == "bootstrap")
    assert check["state"] == "warn"
    assert "holds neither the 'greet' nor the 'recover' prompt" in check["detail"]
    assert "the registry records the 'recover' mode for it" in check["detail"]


def test_doctor_is_quiet_about_bootstrap_files_that_match(project, monkeypatch, capsys):
    """S16: a file holding exactly the configured mode is not a finding."""
    monkeypatch.setattr(project.module.doctor_module, "which",
                        lambda name: "/usr/bin/" + name)
    for tab in TABS:
        seed_bootstrap_file(project, tab["key"])

    assert project.module.doctor(as_json=True) == 0

    payload = json.loads(capsys.readouterr().out)
    check = next(item for item in payload["checks"] if item["name"] == "bootstrap")
    assert check["state"] == "ok"


def test_init_discover_live_reports_tabs_and_their_roles(project, capsys):
    project.state.write_text(json.dumps(
        {"spaces": [live_space(str(project.root))], "calls": []}))
    write_agent(project.root / ".pi/agents/senior.md", "job-senior",
                "Job-search orchestrator.")
    write_agent(project.root / ".pi/agents/scout.md", "job-scout",
                "Indexes lead sources.")

    assert project.module.init(discover=True, live=True) == 0

    captured = capsys.readouterr()
    assert "Senior Orchestrator" in captured.err
    assert "renamed" in captured.err
    assert "agent=pi" in captured.err
    assert "job_senior" in captured.err
    # The proposal comes from the live tabs, not from the files: the human's
    # names win, and the keys come from the matched roles.
    proposed = json.loads(captured.out)["tabs"]
    assert [tab["name"] for tab in proposed] == ["Orchestrator", "Scout"]
    assert proposed[0]["key"] == "orchestrator"


def test_init_discover_live_without_a_space_for_the_project(project, capsys):
    write_agent(project.root / ".pi/agents/scout.md", "job-scout", "Indexes sources.")

    assert project.module.init(discover=True, live=True) == 0
    assert "There is no Herdr space for this project" in capsys.readouterr().err


def test_init_discover_live_points_at_a_space_whose_name_matches_another_folder(project, capsys):
    project.state.write_text(json.dumps({"spaces": [{
        "id": "sp01", "name": "proj", "folder": "/somewhere/else", "active": True,
        "tabs": [],
    }], "calls": []}))
    write_agent(project.root / ".pi/agents/scout.md", "job-scout", "Indexes sources.")

    assert project.module.init(discover=True, live=True) == 0

    err = capsys.readouterr().err
    assert "there is a space named 'proj'" in err
    assert "/somewhere/else" in err


def test_init_discover_writes_nothing_at_all(project, capsys):
    """`--discover` is the report: the proposal, and not one byte of state.

    Read-only is not the exit code alone. The whole tree is compared -- no git
    repository created, no `.gitignore`, no space, no registry, no interview --
    and the workspace is not asked anything when `--live` is absent.
    """
    project.state.write_text(json.dumps(
        {"spaces": [live_space(str(project.root))], "calls": []}))
    write_agent(project.root / ".pi/agents/senior.md", "job-senior",
                "Job-search orchestrator.")
    before = snapshot_tree(project.root)

    assert project.module.init(discover=True) == 0

    captured = capsys.readouterr()
    proposed = json.loads(captured.out)["tabs"]
    assert [tab["name"] for tab in proposed] == ["Orchestrator"]
    assert snapshot_tree(project.root) == before
    assert project.read_state()["calls"] == []


def test_init_discover_live_reads_the_workspace_and_changes_nothing(
        project, capsys):
    """`--live` keeps its meaning here: the report of what the workspace runs.

    The report and the proposal are the ones `discover --live` printed -- the
    space, one line per tab with the role it appears to have, the main session
    -- and the tree still ends the run exactly as it began.
    """
    project.state.write_text(json.dumps(
        {"spaces": [live_space(str(project.root))], "calls": []}))
    write_agent(project.root / ".pi/agents/senior.md", "job-senior",
                "Job-search orchestrator.")
    write_agent(project.root / ".pi/agents/scout.md", "job-scout",
                "Indexes lead sources.")
    before = snapshot_tree(project.root)

    assert project.module.init(discover=True, live=True) == 0

    captured = capsys.readouterr()
    assert "Space sp01 · 3 tab(s)" in captured.err
    assert "Main session: Senior Orchestrator" in captured.err
    proposed = json.loads(captured.out)["tabs"]
    assert [tab["name"] for tab in proposed] == ["Orchestrator", "Scout"]
    assert snapshot_tree(project.root) == before
    # What it did read: the workspace, and the terminal of each tab.
    assert "space.new" not in project.commands()
    assert "tab.new" not in project.commands()


def test_init_live_without_discover_is_refused(project, capsys):
    """A modifier with no report to modify would be silently ignored."""
    before = snapshot_tree(project.root)

    result = run_cli(project, "init", "--live")

    assert result.returncode == 1, result.stdout
    assert "--live" in result.stderr
    assert "--discover" in result.stderr
    assert snapshot_tree(project.root) == before
    assert project.read_state()["calls"] == []


# --- a named tab whose agent died is not lost in silence --------------------


def test_a_named_tab_without_an_agent_is_reported_once_with_a_way_forward(
        project, capsys):
    project.state.write_text(json.dumps({
        "spaces": [career_ops_space_with_a_dead_agent(str(project.root))],
        "calls": []}))

    assert project.module.init(discover=True, live=True) == 0

    captured = capsys.readouterr()
    # role_tabs has several callers in one command (the proposal, the election
    # of the orchestrator); the note belongs to the command, so it prints once.
    reported = [line for line in captured.err.splitlines()
                if "no agent running" in line]
    assert len(reported) == 1
    assert "Coach" in reported[0]
    # La frase ya no manda cerrar y reabrir con `--replace` desde el principio:
    # una tab en un bash vacío la reabre un `torcha start` pelado (defect 3).
    assert "'torcha start' reopens" in reported[0]
    assert "by hand" in reported[0]


def test_the_advice_for_an_empty_shell_does_not_prescribe_replace(project,
                                                                  capsys):
    """An empty shell needs no flag, so the advice must not ask for one (defect 3).

    The field case: four tabs named after roles, each one on a plain idle bash,
    and a plain `torcha start` reopened all four (`4 started, 1 already running,
    0 with problems`). A sentence that told the human to run
    `torcha start <role> --replace` for them prescribed a destructive flag for a
    situation that does not need it. `--replace` stays named for the case that
    does: a tab holding a Pi that is not that role.
    """
    project.state.write_text(json.dumps({
        "spaces": [career_ops_space_with_a_dead_agent(str(project.root))],
        "calls": []}))

    assert project.module.init(discover=True, live=True) == 0

    reported = [line for line in capsys.readouterr().err.splitlines()
                if "no agent running" in line]
    assert len(reported) == 1
    advice = reported[0]
    assert "They stay pending" in advice
    assert "'torcha start' reopens" in advice         # the plain run is enough
    assert "--replace' to reopen" not in advice        # no flag for an empty shell
    assert "'--replace'" in advice                     # still named, for the Pi case
    assert "not that role" in advice


def test_two_tabs_with_the_same_name_do_not_steal_the_registry(project):
    """Con dos tabs homónimas, el relevo adopta la que creó, no la ajena."""
    start_registry(project)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None),
                        live_tab("tb99", "Orquestador", "t99", app=None)])

    project.module.start(timeout=0.5, interval=0.01)

    live = [tab["id"] for tab in project.read_state()["spaces"][0]["tabs"]
            if tab["name"] == "Orquestador"]
    created = [identifier for identifier in live if identifier not in {"tb1", "tb99"}]
    assert created, "el fake debería haber creado una tab nueva"
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["tab_id"] == created[0]
    assert entry["tab_id"] != "tb99"


def test_a_failed_create_is_reported_and_the_registry_does_not_lie(project, monkeypatch):
    """Si `tab.new` falla después de cerrar, el registro no apunta a la tab cerrada."""
    start_registry(project)
    seed_bootstrap_file(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])
    module = sys.modules[project.module.herdr.__name__]
    real = module.run_app

    def explode(args):
        if args[:2] == ["do", "tab.new"]:
            raise project.module.TorchaError("boom")
        return real(args)

    monkeypatch.setattr(module, "run_app", explode)

    assert project.module.start(timeout=0.5, interval=0.01) == 1
    entry = project.registry()["herdr"]["tabs"]["orchestrator"]
    assert entry["tab_id"] is None
    assert entry["terminal_id"] is None


# --- status: the declared team, the registry and the workspace --------------


def test_status_prints_one_line_per_role_in_declaration_order(project, capsys):
    """The five states of the table, one line each, in the order agents.json has."""
    write_registry(project, tabs=status_registry_tabs())
    seed_live(project, status_live_tabs())

    assert project.module.status() == 1

    out = capsys.readouterr().out
    assert "[torcha] Space sp01 · proj" in out
    assert status_rows(out) == [
        "  orchestrator  alive       pid 500",
        "  worker_1      down        no agent (shell)",
        "  worker_2      missing     the tab no longer exists",
        "  worker_3      moved       the pid changed: 500 → 777",
        "  worker_4      not adopted no tab in the registry",
    ]
    assert "[torcha] No live tab is outside the team." in out
    assert "[torcha] 5 declared · 4 adopted" in out
    assert "[torcha] 1 of 4 role(s) alive" in out
    assert "the configuration, the registry and the workspace disagree" in out


def test_status_names_the_live_tabs_that_are_not_in_the_team(project, capsys):
    """The setup marker, a bare number and the caller's tab are never named."""
    declare(project, "orchestrator")
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "app": "pi", "pid": 500,
        "session_id": "01a1f453-0174-7369"}})
    folder = str(project.root)
    own = {"id": "tb-own", "name": "Scratch", "active": False,
           "terminals": [{"terminal": "t-own", "pane": "p-own", "cwd": folder,
                          "app": None, "status": None, "pid": os.getpid()}]}
    seed_live(project, [
        live_tab("tb1", "Orquestador", "t1", pid=500),
        live_tab("tb2", "Coach", "t2"),
        live_tab("tb3", "Reviewer", "t3", app=None),
        live_tab("tb4", "Torcha", "t4"),
        live_tab("tb5", "7", "t5", app=None),
        own,
    ])

    assert project.module.status() == 0

    out = capsys.readouterr().out
    assert "[torcha] Tabs not in the team (2): Coach, Reviewer" in out
    assert "Torcha" not in out
    assert "Scratch" not in out
    assert ", 7" not in out


def test_status_json_carries_the_declared_team(project, capsys):
    """One payload: the declared team, the verdict and the tabs outside it."""
    write_registry(project, tabs=status_registry_tabs())
    seed_live(project, status_live_tabs())

    assert project.module.status(as_json=True) == 1

    payload = json.loads(capsys.readouterr().out)
    assert [role["role"] for role in payload["roles"]] == [
        "orchestrator", "worker_1", "worker_2", "worker_3", "worker_4"]
    assert payload["roles"][0]["terminal"] == "t1"
    assert payload["roles"][0]["session"] == "01a1f453"
    assert payload["roles"][0]["session_id"] == "01a1f453-0174-7369"
    assert payload["roles"][0]["state"] == "alive"
    assert all(role["declared"] is True for role in payload["roles"])
    assert payload["roles"][-1]["state"] == "not adopted"
    assert payload["roles"][-1]["terminal"] is None
    assert payload["roles"][-1]["session"] is None
    assert payload["space"] == {"id": "sp01", "name": "proj"}
    assert payload["undeclared"] == []
    assert payload["summary"] == {"total": 4, "declared": 5, "adopted": 4,
                                  "alive": 1, "diverged": True}


def test_status_is_read_only(project, capsys):
    """No tab is created, closed, moved or focused, and the registry is untouched."""
    write_registry(project, tabs=status_registry_tabs())
    seed_live(project, status_live_tabs() + [live_tab("tb9", "Coach", "t9")])
    registry_file = project.root / ".torcha" / "registry.json"
    before = registry_file.read_text()

    assert project.module.status() == 1
    capsys.readouterr()

    assert project.commands() == []
    assert registry_file.read_text() == before
    assert project.read_state()["calls"] == [["ls"]]
    assert "hc_sent" not in project.read_state()


def test_status_reports_a_declared_role_that_was_never_adopted(project, capsys):
    """The case `status` could not see: a role in agents.json and nowhere else."""
    declare(project, "orchestrator", "worker_1")
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "pid": 500, "session_id": None}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])

    assert project.module.status(as_json=True) == 1

    payload = json.loads(capsys.readouterr().out)
    assert [(role["role"], role["state"]) for role in payload["roles"]] == [
        ("orchestrator", "alive"), ("worker_1", "not adopted")]
    assert payload["roles"][1]["detail"] == "no tab in the registry"
    assert payload["roles"][1]["handoff"]["present"] is False
    assert payload["summary"] == {"total": 1, "declared": 2, "adopted": 1,
                                  "alive": 1, "diverged": True}

    assert project.module.status() == 1
    assert "  worker_1      not adopted no tab in the registry" \
        in capsys.readouterr().out


def test_status_reports_a_registered_role_the_configuration_dropped(project,
                                                                    capsys):
    """The case `ls` could not see: the registry keeps a role the file dropped."""
    declare(project, "orchestrator")
    write_registry(project, tabs={
        "orchestrator": {"name": "Orquestador", "tab_id": "tb1",
                         "terminal_id": "t1", "pane_id": "p1", "pid": 500,
                         "session_id": None},
        "legacy": {"name": "Legacy", "tab_id": "tb2", "terminal_id": "t2",
                   "pane_id": "p2", "pid": 501, "session_id": None}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500),
                        live_tab("tb2", "Legacy", "t2", pid=501)])

    assert project.module.status() == 1

    out = capsys.readouterr().out
    assert ("[torcha] agents.json no longer declares 1 role(s) the registry "
            "still records: legacy") in out
    # The role keeps its own line: nothing disappears from the report.
    assert "  legacy        alive       pid 501" in out

    assert project.module.status(as_json=True) == 1
    payload = json.loads(capsys.readouterr().out)
    assert [(role["role"], role["declared"]) for role in payload["roles"]] == [
        ("orchestrator", True), ("legacy", False)]
    assert payload["summary"] == {"total": 2, "declared": 1, "adopted": 1,
                                  "alive": 2, "diverged": True}


def test_status_is_green_when_the_three_sources_agree(project, capsys):
    """Configuration, registry and workspace telling the same story is exit 0."""
    declare(project, "orchestrator", "worker_1")
    write_registry(project, tabs={
        "orchestrator": {"name": "Orquestador", "tab_id": "tb1",
                         "terminal_id": "t1", "pane_id": "p1", "pid": 500,
                         "session_id": None},
        "worker_1": {"name": "Worker 1", "tab_id": "tb2",
                     "terminal_id": "t2", "pane_id": "p2", "pid": 501,
                     "session_id": None}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500),
                        live_tab("tb2", "Worker 1", "t2", pid=501)])

    assert project.module.status() == 0

    out = capsys.readouterr().out
    assert "[torcha] 2 declared · 2 adopted" in out
    assert "[torcha] 2 of 2 role(s) alive" in out
    assert "no longer" not in out
    assert "disagree" not in out

    assert project.module.status(as_json=True) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"] == {"total": 2, "declared": 2, "adopted": 2,
                                  "alive": 2, "diverged": False}
    assert payload["undeclared"] == []


def test_ls_is_not_a_command_any_more(project):
    """The retired name: no alias, no grace period, exit 2 on the parser."""
    declare(project, "orchestrator")
    seed_live(project, [])

    result = run_cli(project, "ls")

    assert result.returncode == 2, result.stdout
    assert "invalid choice" in result.stderr
    assert "Traceback" not in result.stderr
    assert project.read_state()["calls"] == []


def test_status_refuses_an_unreadable_registry(project, capsys):
    """A read error is a refusal with its reason, not a report in band."""
    (project.root / ".torcha" / "registry.json").unlink(missing_ok=True)
    seed_live(project, status_live_tabs())

    result = run_cli(project, "status")

    assert result.returncode == 1, result.stdout
    assert "The registry does not exist" in result.stderr
    assert result.stdout == ""
    assert "Traceback" not in result.stderr


def test_status_refuses_an_unreadable_live_workspace(project):
    """Same rule the other way: no payload, no `?`, one refusal."""
    write_registry(project, tabs=status_registry_tabs())
    project.state.write_text(json.dumps(
        {"spaces": [], "calls": [], "ls_fails": True}))

    result = run_cli(project, "status")

    assert result.returncode == 1, result.stdout
    assert "herdr-app returned code 1" in result.stderr
    assert result.stdout == ""
    assert "Traceback" not in result.stderr


def test_status_says_a_space_the_registry_remembers_is_gone(project, capsys):
    """The space is missing, so the roles are: it says which space, and exits 1."""
    declare(project, "orchestrator")
    write_registry(project, space="sp-gone", tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "pid": 500,
        "session_id": "01a1f453-0174-7369"}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)],
              space="sp-other")

    assert project.module.status() == 1

    out = capsys.readouterr().out
    assert "[torcha] Space sp-gone is no longer in Herdr." in out
    assert "the space no longer exists" in out
    assert "[torcha] 1 declared · 1 adopted" in out
    assert "[torcha] 0 of 1 role(s) alive" in out


# --- handoff catch-up: catch up without replacing the session ---------------


def test_handoff_catch_up_sends_the_catch_up_to_the_running_agent(project):
    """The effect, not the shape: one message, nothing touched, no tab moved."""
    catch_up_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    before = registry_bytes(project)

    assert project.module.catch_up("orchestrator") == 0

    # Llega texto al agente vivo, y ese texto es el catch-up de su rol, entero:
    # el mismo que `recover` enviaba, palabra por palabra.
    assert [address for address, _ in sent(project)] == ["t1"]
    assert sent(project)[0][1] == catch_up_text(project)

    # Nada más se toca: ni tab, ni sesión, ni registro, ni handoff.
    assert project.commands() == []
    assert registry_bytes(project) == before
    assert not (project.root / ".torcha" / "handoffs").exists()


def test_the_handoff_catch_up_command_types_into_the_role(project):
    """`torcha handoff catch-up <role>`: the name the reference promises.

    What the function underneath does is pinned above, message included. This
    adds the wiring: the subcommand the parser defines reaches that function,
    prints its line and sends the same catch-up `recover` sent.
    """
    catch_up_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])

    result = run_cli(project, "handoff", "catch-up", "orchestrator")

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == (
        "[torcha] orchestrator: catch-up message sent to its running session "
        "(no tab, no session id and no handoff touched)")
    assert sent(project) == [["t1", catch_up_text(project)]]


def test_recover_is_not_a_command_any_more(project):
    """The retired name: no alias and no grace period, exit 2 on the parser.

    `handoff catch-up` is the same command under the group it belongs to, so
    nothing is left to run under the old name — and nothing is read, sent or
    written either: the parser refuses the word before `--project` is applied.
    """
    catch_up_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    before = snapshot_tree(project.root)

    result = run_cli(project, "recover", "orchestrator")

    assert result.returncode == 2, result.stdout
    assert result.stdout == ""
    assert "invalid choice" in result.stderr
    assert "Traceback" not in result.stderr
    assert snapshot_tree(project.root) == before
    assert project.read_state()["calls"] == []
    assert sent(project) == []


def test_handoff_catch_up_refuses_a_role_that_is_not_in_the_registry(project, capsys):
    catch_up_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    before = registry_bytes(project)

    assert project.module.catch_up("ghost") == 1

    assert "There is no role 'ghost' in the registry" in capsys.readouterr().err
    assert sent(project) == []
    assert registry_bytes(project) == before


def test_handoff_catch_up_refuses_a_role_with_no_running_agent(project, capsys):
    """No agent in that terminal: nothing is typed and `start` is the way forward."""
    catch_up_registry(project)
    seed_live(project, [live_tab("tb2", "Worker 1", "t2", app=None)])

    assert project.module.catch_up("worker_1") == 1

    err = capsys.readouterr().err
    assert "no agent is running" in err
    assert "torcha start worker_1" in err
    assert sent(project) == []
    assert project.commands() == []


def test_handoff_catch_up_refuses_the_terminal_running_the_command(project, monkeypatch,
                                                         capsys):
    """The guard is the send primitive's, so it is patched where it now lives."""
    catch_up_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    monkeypatch.setattr(project.module.team, "runs_inside",
                        lambda *_: True)

    assert project.module.catch_up("orchestrator") == 1

    assert ("that terminal is the one running this command"
            in capsys.readouterr().err)
    assert sent(project) == []


def test_the_catch_up_message_is_its_own_text(project):
    """Neither the launch bootstrap (confirm who you are) nor the relevo (write a handoff)."""
    text = catch_up_text(project)

    # Lo que un agente ya en marcha necesita leer.
    assert ".torcha/handoffs/orchestrator/" in text
    assert "git rev-parse HEAD" in text
    assert "the tree is the source of truth" in text
    assert "mem_search" in text
    assert "what is done" in text and "what is pending" in text
    assert "contradicts" in text
    assert "do not restart" in text

    # Ni el arranque, ni el relevo.
    assert "READY" not in text
    assert "Confirm your identity" not in text
    assert "wait for instructions" not in text
    assert "Fill in the handoff" not in text


def test_handoff_catch_up_refuses_a_terminal_that_now_lives_in_another_tab(project, capsys):
    """A terminal running the right executable is not enough: the id can carry
    another role's tab, and this role's handoff path would go to a stranger.
    """
    catch_up_registry(project)
    seed_live(project, [live_tab("tb9", "Worker 1", "t1", pid=500)])
    before = registry_bytes(project)

    assert project.module.catch_up("orchestrator") == 1

    err = capsys.readouterr().err
    assert "tb1" in err and "tb9" in err
    assert "now lives in tab" in err
    assert "torcha start orchestrator" in err
    assert sent(project) == []
    assert registry_bytes(project) == before


def test_handoff_catch_up_warns_about_a_renamed_tab_and_still_sends(project, capsys):
    """Renombrar la tab no cambia quién está dentro: se avisa y se envía."""
    catch_up_registry(project)
    seed_live(project, [live_tab("tb1", "Another name", "t1", pid=500)])

    assert project.module.catch_up("orchestrator") == 0

    err = capsys.readouterr().err
    assert "Another name" in err and "Orquestador" in err
    assert "torcha start orchestrator" in err
    assert [address for address, _ in sent(project)] == ["t1"]


def test_handoff_catch_up_refuses_an_entry_with_no_terminal(project, capsys):
    """No terminal id: nothing to prove, so nothing is sent and `start` is the way."""
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": None,
        "pane_id": None, "app": None, "pid": None, "session_id": None}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    before = registry_bytes(project)

    assert project.module.catch_up("orchestrator") == 1

    err = capsys.readouterr().err
    assert "the registry has no terminal" in err
    assert "torcha start orchestrator" in err
    assert sent(project) == []
    assert registry_bytes(project) == before


def test_handoff_catch_up_fails_when_herdr_core_refuses_the_send(project, capsys):
    """A refusal is a failure, never a silent success."""
    catch_up_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    state = project.read_state()
    state["hc_send_fails"] = True
    project.state.write_text(json.dumps(state))

    assert project.module.catch_up("orchestrator") == 1

    captured = capsys.readouterr()
    assert "did not accept the send" in captured.err
    assert "t1" in captured.err
    assert "sent to its running session" not in captured.out
    assert sent(project) == []


def test_handoff_catch_up_reports_a_mid_turn_agent_as_queued(project, capsys):
    """The message is sent, but the human is not told the agent has answered."""
    catch_up_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    state = project.read_state()
    state["spaces"][0]["tabs"][0]["terminals"][0]["status"] = "working"
    project.state.write_text(json.dumps(state))

    assert project.module.catch_up("orchestrator") == 0

    captured = capsys.readouterr()
    assert "the agent is working" in captured.err
    assert "queues behind its current turn" in captured.err
    assert "not been answered" in captured.err
    # El mensaje viaja igual: el agente lo lee al terminar su turno.
    assert len(sent(project)) == 1
    assert ".torcha/handoffs/orchestrator/" in sent(project)[0][1]


def test_the_catch_up_says_what_to_do_without_a_handoff_or_engram(project):
    """No instruction the agent cannot satisfy: both empty cases say so and continue."""
    text = catch_up_text(project)

    assert text.count("say so and continue") == 2
    assert "If there is none" in text        # no handoff for this role
    assert "If there is nothing" in text     # nothing in Engram for this role


def test_handoff_catch_up_names_the_project_it_was_run_in(project):
    """The project in the message is the one measured here, not a constant.

    `"proj" in text` would also match the word "project", so the whole phrase
    is compared against the name the fixture's own `project.PROJECT_NAME` holds.
    """
    catch_up_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    measured = project.module.paths.PROJECT_NAME

    assert project.module.catch_up("orchestrator") == 0

    text = sent(project)[0][1]
    assert f"the project `{measured}`" in text


def test_the_catch_up_names_the_project_and_the_role(project):
    text = catch_up_text(project)

    assert "`proj`" in text
    assert "Orquestador" in text and "`orchestrator`" in text
    # "The most recent file" is ambiguous: newest by modification time.
    assert "by modification time" in text
    # No pide releer el proyecto entero y a la vez leer el árbol.
    assert "read the working tree" not in text
    assert "do not re-read" in text
    # Ni vocabulario de escritura de handoff (`keys`, `sha`).
    assert "sha" not in text
    assert "keys" not in text
    assert "Do not write a handoff" in text


# --- a clean refusal when herdr-app cannot be run ---------------------------


def test_status_refuses_cleanly_without_herdr_app(project):
    """Herdr not installed is the first thing a stranger meets: say it, do not crash."""
    write_registry(project, tabs={})

    result = run_cli(project, "status", path=without_binaries(project))

    assert result.returncode == 1, result.stdout
    assert "'herdr-app' is not on PATH" in result.stderr
    assert "the Herdr workspace cannot be read" in result.stderr
    assert "Install Herdr" in result.stderr
    assert "Traceback" not in result.stderr


def test_status_still_reports_a_herdr_app_that_fails(project):
    """Only the missing binary gets the new message; a failing one speaks for itself."""
    write_registry(project, tabs={})
    project.state.write_text(json.dumps(
        {"spaces": [], "calls": [], "ls_fails": True}))

    result = run_cli(project, "status")

    assert result.returncode == 1, result.stdout
    assert "herdr-app returned code 1" in result.stderr
    assert "not on PATH" not in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize("name", ["discover", "templates"])
def test_the_two_listing_commands_are_not_commands_any_more(project, name):
    """Absorbed by `init` with no alias and no grace period: exit 2 on the parser.

    A usage error is the whole proof that nothing ran: the parser refuses the
    name before `--project` is applied, so nothing is read and nothing written.
    """
    before = snapshot_tree(project.root)

    result = run_cli(project, name)

    assert result.returncode == 2, result.stdout
    assert result.stdout == ""
    assert "invalid choice" in result.stderr
    assert "Traceback" not in result.stderr
    assert snapshot_tree(project.root) == before
    assert project.read_state()["calls"] == []


def test_migrate_is_no_longer_a_command(project):
    """The flag absorbed it with no alias: the old name is a usage error.

    Nothing is copied either: a parser that refuses a command has not run it.
    """
    legacy = make_old_layout(project)
    before = snapshot_tree(legacy)

    result = run_cli(project, "migrate")

    assert result.returncode == 2, result.stdout
    assert result.stdout == ""
    assert "invalid choice" in result.stderr
    assert not (project.root / ".torcha").exists()
    assert snapshot_tree(legacy) == before


def test_init_migrate_copies_and_verifies_the_old_data_directory(project):
    legacy = make_old_layout(project)
    original = snapshot_tree(legacy)

    result = run_cli(project, "init", "--migrate")

    assert result.returncode == 0, result.stderr
    current = project.root / ".torcha"
    assert snapshot_tree(legacy) == original        # copy, never move
    assert snapshot_tree(current) == original
    assert f"Copied {len(original)} file(s)" in result.stdout
    for name in original:
        assert name in result.stdout
    assert "Verified the copy" in result.stdout
    assert "agents.json" in result.stdout and "registry.json" in result.stdout


def test_init_migrate_says_there_is_nothing_to_do_when_the_data_is_already_there(
        project):
    current = project.root / ".torcha"
    before = snapshot_tree(current)

    result = run_cli(project, "init", "--migrate")

    assert result.returncode == 0, result.stderr
    assert "Nothing to migrate" in result.stdout
    assert snapshot_tree(current) == before
    assert not (project.root / ".agentorch").exists()


def test_init_migrate_refuses_to_guess_when_both_directories_exist(project):
    current = project.root / ".torcha"
    legacy = project.root / ".agentorch"
    legacy.mkdir()
    (legacy / "agents.json").write_text((current / "agents.json").read_text())
    before_legacy = snapshot_tree(legacy)
    before_current = snapshot_tree(current)

    result = run_cli(project, "init", "--migrate")

    assert result.returncode == 1
    assert "refusing to guess" in result.stderr
    assert "run 'torcha init --migrate' again" in result.stderr
    assert str(legacy) in result.stderr and str(current) in result.stderr
    assert snapshot_tree(legacy) == before_legacy
    assert snapshot_tree(current) == before_current


def test_init_migrate_upgrades_the_schema_version_and_verifies_it(project):
    """S4: version 1 is where a 0.5.0 project already is, and the run says so."""
    config_path = project.root / ".torcha" / "agents.json"
    before = config_path.read_bytes()
    assert "schema" not in json.loads(before)

    result = run_cli(project, "init", "--migrate")

    assert result.returncode == 0, result.stderr
    assert "Schema 1 -> 1" in result.stdout
    # L4: the first step of the table writes nothing, so nothing is rewritten.
    assert config_path.read_bytes() == before
    assert ("Verified the schema: agents.json read back at schema 1"
            in result.stdout)


def test_init_migrate_reads_the_handoff_documents_back_through_their_loader(
        project):
    """S4: the result is verified with the loader of each file, handoffs included."""
    write_status_handoff(project, "orchestrator", "a" * 40)

    result = run_cli(project, "init", "--migrate")

    assert result.returncode == 0, result.stderr
    assert "1 handoff document(s) read back" in result.stdout


def test_init_migrate_refuses_a_handoff_version_torcha_does_not_know(project):
    """S3: the verification names the version the document arrived with."""
    directory = project.root / ".torcha" / "handoffs" / "orchestrator"
    directory.mkdir(parents=True)
    document = valid_handoff(schema_version=9)
    document["project"] = project.root.name
    (directory / "handoff-v9.json").write_text(json.dumps(document))

    result = run_cli(project, "init", "--migrate")

    assert result.returncode == 1, result.stdout
    assert ("schema_version 9 is not one this torcha reads: it reads schema 1"
            in result.stderr)
    assert "Traceback" not in result.stderr


def test_init_migrate_leaves_a_json_that_is_not_a_handoff_alone(project):
    """A foreign file under handoffs/ cannot lock the only way out of the old layout."""
    directory = project.root / ".torcha" / "handoffs" / "orchestrator"
    directory.mkdir(parents=True)
    stray = directory / "notes.json"
    stray.write_text(json.dumps({"note": "not a handoff"}))
    broken = directory / "broken.json"
    broken.write_text("{not json")

    result = run_cli(project, "init", "--migrate")

    assert result.returncode == 0, result.stderr
    assert "notes.json: no schema_version, so not a handoff" in result.stdout
    assert "broken.json: not readable as a handoff document" in result.stdout
    assert json.loads(stray.read_text()) == {"note": "not a handoff"}
    assert broken.read_text() == "{not json"


def test_init_migrate_refuses_an_agents_schema_version_torcha_does_not_know(
        project):
    """S3: the run reads the version before it upgrades anything."""
    config_path = project.root / ".torcha" / "agents.json"
    config_path.write_text(json.dumps({
        "schema": 7,
        "pi": {"executable": "pi", "bootstrap": "greet"}, "tabs": TABS}))

    result = run_cli(project, "init", "--migrate")

    assert result.returncode == 1, result.stdout
    assert "agents.json declares schema 7" in result.stderr
    assert "Traceback" not in result.stderr


def test_init_migrate_applies_the_step_the_table_names_for_the_version(
        project, monkeypatch, capsys):
    """S4: the table drives the upgrade, so the next format change lands there."""
    config_path = project.root / ".torcha" / "agents.json"

    def step():
        data = json.loads(config_path.read_text())
        data["schema"] = 1
        config_path.write_text(json.dumps(data))

    monkeypatch.setattr(project.module.init_module, "MIGRATIONS",
                        {1: (1, step)})

    assert project.module.init_module.migrate_layout() == 0

    out = capsys.readouterr().out
    assert "Schema 1 -> 1" in out
    assert "Verified the schema" in out
    assert json.loads(config_path.read_text())["schema"] == 1


def test_init_migrate_refuses_a_step_whose_result_the_loader_does_not_confirm(
        project, monkeypatch, capsys):
    """S4: 'upgraded' is what the loader reads, not what the step claims."""

    def step():
        """A step that claims version 2 and writes nothing at all."""

    monkeypatch.setattr(project.module.init_module, "MIGRATIONS",
                        {1: (2, step)})

    with pytest.raises(project.module.TorchaError) as refused:
        project.module.init_module.migrate_layout()

    assert str(refused.value) == (
        "The migration from schema 1 was expected to leave agents.json at "
        "schema 2, and it reads 1.")


def test_init_migrate_with_json_leaves_stdout_for_the_machine(project):
    """`--json` promises a clean stdout, and a migration prints no payload."""
    legacy = make_old_layout(project)

    result = run_cli(project, "init", "--migrate", "--json")

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert "Verified the copy" in result.stderr
    assert str(legacy) in result.stderr


@pytest.mark.parametrize("args", [
    ("init", "--plain"), ("init", "--template", "software-team"),
    ("init", "--live"),
    ("status",), ("doctor",),
    ("start",), ("handoff", "catch-up", "orchestrator"),
    ("handoff", "validate", "handoff.md"), ("handoff", "prepare"),
])
def test_every_writing_or_reading_command_refuses_an_unmigrated_project(project,
                                                                        args):
    """Everything that reads or writes the data directory waits for `--migrate`.

    The two read-only runs of `init` are not in this list on purpose: they read
    the package and the project's declarations and touch no `.torcha/` at all,
    so the gate has nothing to protect (see the two tests below).
    """
    legacy = make_old_layout(project)

    result = run_cli(project, *args)

    assert result.returncode == 1, result.stdout
    assert "run 'torcha init --migrate'" in result.stderr
    assert str(legacy) in result.stderr
    assert not (project.root / ".torcha").exists()   # never migrates on its own


def test_init_list_templates_is_not_stopped_by_the_migration_gate(project):
    """The catalogue is read-only, so a project in the old layout still reads it.

    The layout gate ran before dispatch, so the one run that changes nothing was
    refused with the sentence that sends a human to the only run that does.
    """
    legacy = make_old_layout(project)
    before = snapshot_tree(legacy)

    result = run_cli(project, "init", "--list-templates")

    assert result.returncode == 0, result.stderr
    assert "software-team" in result.stdout
    assert "run 'torcha init --migrate'" not in result.stderr
    assert not (project.root / ".torcha").exists()   # nothing was migrated
    assert snapshot_tree(legacy) == before


def test_init_discover_reports_on_an_unmigrated_project(project):
    """`--discover` writes nothing either, so it is not behind the gate."""
    legacy = make_old_layout(project)
    before = snapshot_tree(legacy)

    result = run_cli(project, "init", "--discover")

    assert result.returncode == 0, result.stderr
    assert "run 'torcha init --migrate'" not in result.stderr
    assert not (project.root / ".torcha").exists()   # nothing was migrated
    assert snapshot_tree(legacy) == before


def test_init_refuses_an_unmigrated_project_and_names_the_flag(project):
    """The sentence a human in trouble reads names the command that gets out.

    Keeping its shape would not have been enough: the command it named no longer
    exists, so the sentence would have sent them to a usage error.
    """
    legacy = make_old_layout(project)

    result = run_cli(project, "init", "--plain")

    assert result.returncode == 1, result.stdout
    assert result.stderr.strip() == (
        f"[torcha] ERROR: This project still keeps its data in {legacy}: run "
        f"'torcha init --migrate' to copy it to {project.root / '.torcha'}.")
    assert not (project.root / ".torcha").exists()


def test_the_readme_tells_an_old_project_to_run_init_migrate():
    readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(
        encoding="utf-8")
    assert "torcha init --migrate" in readme
    assert "torcha migrate" not in readme


def test_the_notice_is_never_typed_into_a_shell(project, monkeypatch):
    """S3: an executable that is a shell must not become a typing target.

    The whole guard runs against the fake: the configured executable is a shell
    and the orchestrator's foreground is that shell, so `runs_agent` says yes for
    the one reason a shell must still be refused. Nothing here doubles a
    predicate -- a double that answers "is it a shell" would only echo the rule.
    """
    sent = []
    monkeypatch.setattr(project.module.handoff_command, "send_text",
                        lambda terminal, text: sent.append(text))
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", app=None)])

    project.module.handoff_command._end_in_the_orchestrator(
        {"orchestrator": {"terminal_id": "t1", "tab_id": "tb1"}},
        {"pi": {"executable": "bash", "bootstrap": "greet"}},
        {"herdr": {"space_id": "sp01"}},
        [("worker_1", Path("/tmp/handoff.json"))],
        relieve=False,
    )

    assert sent == []


# --- the bootstrap refusal: one sentence, one home --------------------------


def test_plain_help_states_the_refusal_the_run_actually_makes(project):
    """§2.3: the flag's help and its exit code have to tell the same story.

    The help promised "materialise directly" while the run refused with exit 1 on
    a role whose fields are still empty. Both halves are asserted here, because
    the trap was the disagreement, not either sentence alone.
    """
    broken = [dict(TABS[0]), dict(TABS[1], instructions="")]
    (project.root / ".torcha" / "agents.json").write_text(
        json.dumps({"pi": {"executable": "pi", "bootstrap": "greet"}, "tabs": broken}))
    before = (project.root / ".torcha" / "agents.json").read_text()

    hello = run_cli(project, "init", "--help")
    assert "materialise directly" not in hello.stdout
    assert "Refuses when a role still has an empty role or instructions" \
        in " ".join(hello.stdout.split())

    result = run_cli(project, "init", "--plain")
    assert result.returncode == 1
    assert "unfilled" in result.stderr
    assert (project.root / ".torcha" / "agents.json").read_text() == before


def test_a_swap_asks_the_session_rule_instead_of_minting_its_own_id(project):
    """A swap replaces the conversation, so it asks the one rule for a fresh one.

    The swap called `uuid.uuid4()` beside `session_to_launch`, which is how a second
    session policy starts. The proof is structural, the same way the launch path is
    pinned: the module reaches the rule and no longer owns a way to mint an id.
    """
    command = project.module.handoff_command

    assert command.session_to_launch is project.module.team.session_to_launch
    assert "uuid" not in vars(command), sorted(vars(command))


def test_handoff_alone_prints_its_own_help_not_the_root_help(project):
    """`torcha handoff` on its own used to print the root parser's help.

    The documentation has always said it prints the help of its subcommands, and
    a human typing the group name is asking what the group offers: the two
    intents of the protocol, the check, and the catch-up that used to be
    `torcha recover`.
    """
    result = run_cli(project, "handoff")

    assert result.returncode == 0
    assert "usage: torcha handoff" in result.stdout
    assert "{prepare,request,swap,validate,catch-up}" in result.stdout


def test_no_command_reaches_a_sibling_through_the_package_root():
    """A helper in the same package is imported with '.', never '..commands.'.

    `init_launch` used to write `from ..commands.init_team import recorded_sessions`:
    it climbs to `torcha` and comes back down into the package it is already in.
    The import works, but it reads as a command reaching across to another
    command, which is the coupling this phase removed everywhere else, and it
    hides that these modules are helpers rather than commands. Asserting the
    shape keeps the difference visible.
    """
    offenders = [(path.relative_to(SRC_DIR).as_posix(), number, line.strip())
                 for path in sorted((SRC_DIR / "torcha").rglob("*.py"))
                 for number, line in enumerate(path.read_text(encoding="utf-8")
                                               .splitlines(), 1)
                 if "..commands." in line]
    assert offenders == [], offenders


def test_the_bootstrap_refusal_has_one_home(project):
    """T4a: one sentence, one object, and no command module keeps a copy.

    `bootstrap: none` leaves no argv, and a tab opened without one is a bare
    shell, never a session, so every launch path refuses with the same sentence.
    The refusal belongs to the layer that owns what a launcher knows about the
    modes (`torcha.bootstrap`), and the paths that print it import it: three
    modules carried their own copy, and a copy is how one of them drifts.

    T4b repointed the last loop: `init_launch` no longer appears in it because
    it no longer refuses anything. Its refusal fired only on a `pi_argv` that
    returned None, which needs the mode this module has already refused, so the
    branch was unreachable and is gone; the scan above still covers that file,
    which is where a hidden copy would have to live.

    Fails on the tree before the consolidation, in both halves: the constant did
    not exist in `bootstrap` and the literal lived in the commands' own source.
    """
    source = sys.modules["torcha.bootstrap"]
    refusal = source.BOOTSTRAP_DISABLED_REFUSAL
    assert refusal == "bootstrap is disabled in agents.json"

    # Ni una copia escondida en un módulo de `commands`, en el camino que sea.
    for path in sorted((SRC_DIR / "torcha" / "commands").glob("*.py")):
        assert refusal not in path.read_text(encoding="utf-8"), path.name

    for name in ("torcha.commands.start", "torcha.commands.handoff"):
        assert sys.modules[name].BOOTSTRAP_DISABLED_REFUSAL is refusal, name


# --- the bootstrap mode: one reader -----------------------------------------


def test_the_bootstrap_mode_is_read_in_one_place(project):
    """T4b: `bootstrap_mode` is the only reader, and no module indexes the dict.

    `config.parse_bootstrap` is the one place that validates the mode and it was
    already alone; the *reading* was not. Ten sites in six modules took the
    value out of the parsed dict themselves, and ten readers cannot be repointed
    when the mode changes home -- one can. The pin is the count, not the shape
    of the call: a new module that indexes `config["pi"]["bootstrap"]` fails it
    wherever it lives, and `parse_bootstrap` is exempt because parsing is what
    puts the value there in the first place.

    Fails on the tree before the consolidation, both halves: the ten indexers
    are still there and `bootstrap_mode` does not exist yet.
    """
    readers = [(path.relative_to(SRC_DIR).as_posix(), number, line.strip())
               for path in sorted((SRC_DIR / "torcha").rglob("*.py"))
               if path.name != "bootstrap.py"
               for number, line in enumerate(path.read_text(encoding="utf-8")
                                             .splitlines(), 1)
               if '["pi"]["bootstrap"]' in line]
    assert readers == [], readers

    mode = sys.modules["torcha.bootstrap"].bootstrap_mode
    assert mode({"pi": {"bootstrap": "recover"}}) == "recover"
    assert mode({"pi": {"bootstrap": "none"}}) == "none"
    # Y las seis rutas preguntan a ese lector y no a una copia suya.
    for name in ("torcha.commands.doctor", "torcha.commands.init",
                 "torcha.commands.handoff", "torcha.commands.init_launch",
                 "torcha.team"):
        assert sys.modules[name].bootstrap_mode is mode, name


# --- the live payload: built where the workspace is read ---------------------


def test_the_live_payload_is_built_outside_the_commands(project):
    """T4c: `live_payload` lives with the module that reads the workspace.

    The payload is a report of a live read -- `herdr-app ls`, `terminal_folders`
    and one `hc get` per terminal -- so it belongs to `torcha.live`, which owns
    `LiveTab` and that read. Two commands need it, and a command that imports
    it from another command binds the two surfaces to never change
    independently: `discover` was the middleman nobody could move, and it has
    since been absorbed by `init`.

    The scan is over the whole package and not just the borrowers, because a
    third command could reach it tomorrow through the same door; `init` and
    `init_launch` are asserted by identity, which is what makes the scan
    meaningful rather than a spelling check.

    Fails on the tree before the move, both halves: `torcha.live` has no
    `live_payload` at all, and two command modules import it from a sibling
    command (`from ..commands.discover import live_payload`).
    """
    borrowers = [(path.relative_to(SRC_DIR).as_posix(), number, line.strip())
                 for path in sorted((SRC_DIR / "torcha").rglob("*.py"))
                 for number, line in enumerate(path.read_text(encoding="utf-8")
                                               .splitlines(), 1)
                 if "live_payload" in line
                 and "commands" in line.split("live_payload")[0]]
    assert borrowers == [], borrowers

    payload = sys.modules["torcha.live"].live_payload
    for name in ("torcha.commands.init", "torcha.commands.init_launch"):
        assert sys.modules[name].live_payload is payload, name


def test_match_tab_entry_is_asked_from_live_not_from_a_command(project):
    """T4e: which live tab a role owns is a question about the team, not about init.

    `match_tab_entry` is pure over the tab dicts: no file, no registry, no
    subprocess. It lived in `commands/init_team.py` and two other commands
    imported it from there, so three surfaces were bound to change together for a
    function none of them owns. It lives in `torcha.live` beside `names_the_role`
    and `match_tab`, which answer the neighbouring questions.

    Fails on the tree before the move: `torcha.live` has no `match_tab_entry` and
    two command modules import it from a sibling command.
    """
    borrowers = [(path.relative_to(SRC_DIR).as_posix(), number, line.strip())
                 for path in sorted((SRC_DIR / "torcha").rglob("*.py"))
                 for number, line in enumerate(path.read_text(encoding="utf-8")
                                               .splitlines(), 1)
                 if "match_tab_entry" in line
                 and "commands" in line.split("match_tab_entry")[0]]
    assert borrowers == [], borrowers

    entry = sys.modules["torcha.live"].match_tab_entry
    for name in ("torcha.commands.init", "torcha.commands.init_launch"):
        assert sys.modules[name].match_tab_entry is entry, name


# --- snapshot ---------------------------------------------------------------


@pytest.fixture
def state_home(tmp_path, monkeypatch):
    """An XDG state home inside the test: no run of `snapshot` reaches this machine."""
    directory = tmp_path / "xdg-state"
    monkeypatch.setenv("XDG_STATE_HOME", str(directory))
    return directory


def three_pinned(project, tmp_path):
    """Three pinned terminals: one role of a project, a stranger, and a lost one.

    `other` is a second torcha project whose registry records `worker_1` in the
    terminal `t-role`. `notes` is a directory that is not a torcha project at
    all, and `t-unrecorded` works in `other` without being any of its roles: the
    three facts `snapshot` has to keep apart.
    """
    other = other_project(tmp_path / "other", {"worker_1": {
        "name": "Worker 1", "tab_id": "tb9", "terminal_id": "t-role",
        "pane_id": "p9", "session_id": SESSION}})
    notes = tmp_path / "notes"
    notes.mkdir()
    seed_live(project, [
        live_tab("tb1", "Worker 1", "t-role", cwd=str(other), pinned=True),
        live_tab("tb2", "Notes", "t-notes", app=None, cwd=str(notes), pinned=True),
        live_tab("tb3", "Unrecorded", "t-unrecorded", cwd=str(other), pinned=True),
    ])
    return other, notes


def snapshot_on_disk(state_home):
    return json.loads((state_home / "torcha" / "snapshot.json").read_text())


def test_snapshot_stores_the_role_and_session_of_a_pinned_terminal(project, tmp_path,
                                                               capsys, state_home):
    """S1: the registry of the terminal's own project names the role and session."""
    other, _notes = three_pinned(project, tmp_path)

    assert project.module.snapshot() == 0
    out = capsys.readouterr().out

    entries = {entry["address"]: entry for entry in snapshot_on_disk(state_home)["entries"]}
    assert entries["t-role"] == {
        "address": "t-role", "cwd": str(other), "agent": "pi",
        "where": "proj / Worker 1", "role": "worker_1", "session_id": SESSION}
    assert f"role worker_1 of project other, session {SESSION}" in out
    assert "3 pinned terminal(s) written to" in out


def test_a_pinned_terminal_outside_torcha_is_stored_as_a_plain_terminal(
        project, tmp_path, capsys, state_home):
    """S3: a cwd that is not a torcha project gets no role and no session."""
    _other, notes = three_pinned(project, tmp_path)

    assert project.module.snapshot() == 0
    out = capsys.readouterr().out

    entries = {entry["address"]: entry for entry in snapshot_on_disk(state_home)["entries"]}
    assert entries["t-notes"]["cwd"] == str(notes)
    assert entries["t-notes"]["role"] is None
    assert entries["t-notes"]["session_id"] is None
    assert "terminal only: not a torcha project" in out


def test_a_pinned_terminal_no_role_records_stores_no_role(project, tmp_path,
                                                          capsys, state_home):
    """S3: a torcha project is not enough; the registry must name this terminal."""
    three_pinned(project, tmp_path)

    assert project.module.snapshot() == 0
    out = capsys.readouterr().out

    entries = {entry["address"]: entry for entry in snapshot_on_disk(state_home)["entries"]}
    assert entries["t-unrecorded"]["role"] is None
    assert entries["t-unrecorded"]["session_id"] is None
    assert "terminal only: no role of other records this terminal" in out


def test_a_project_without_a_registry_stores_the_terminal_only(project, tmp_path,
                                                               capsys, state_home):
    """A project that never launched has no registry: still no invented role."""
    fresh = tmp_path / "fresh"
    (fresh / ".torcha").mkdir(parents=True)
    (fresh / ".torcha" / "agents.json").write_text(json.dumps(
        {"tabs": [{"key": "orchestrator", "name": "Orchestrator"}]}))
    seed_live(project, [live_tab("tb1", "Fresh", "t-fresh", cwd=str(fresh),
                                 pinned=True)])

    assert project.module.snapshot() == 0
    out = capsys.readouterr().out

    entry = snapshot_on_disk(state_home)["entries"][0]
    assert entry["role"] is None and entry["session_id"] is None
    assert "terminal only: The registry does not exist" in out


def test_the_snapshot_is_written_where_xdg_state_home_says(project, tmp_path,
                                                           capsys, state_home):
    """S2: the snapshot lives outside every project, because the pins span them."""
    three_pinned(project, tmp_path)

    assert project.module.snapshot() == 0
    out = capsys.readouterr().out

    path = state_home / "torcha" / "snapshot.json"
    snapshot = snapshot_on_disk(state_home)
    assert datetime.fromisoformat(snapshot["written_at"]).tzinfo is not None
    assert snapshot["machine"] == socket.gethostname()
    assert [entry["address"] for entry in snapshot["entries"]] == [
        "t-role", "t-notes", "t-unrecorded"]
    assert str(path) in out
    assert not (project.root / ".torcha" / "snapshot.json").exists()
    # Written by the repository's atomic writer: no temp file survives it.
    assert [item.name for item in path.parent.iterdir()] == ["snapshot.json"]


def test_the_snapshot_defaults_to_local_state_under_home(project, monkeypatch,
                                                         tmp_path):
    """S2: with XDG_STATE_HOME unset, `~/.local/state/torcha/saved.json`."""
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    assert project.module.paths.snapshot_file() == (
        tmp_path / "home" / ".local" / "state" / "torcha" / "snapshot.json")


def test_snapshot_json_prints_the_snapshot_and_narrates_on_stderr(
        project, tmp_path, capsys, state_home):
    """`--json`: one object on stdout, exactly the file, and the why on stderr."""
    three_pinned(project, tmp_path)

    assert project.module.snapshot(as_json=True) == 0
    captured = capsys.readouterr()

    assert json.loads(captured.out) == snapshot_on_disk(state_home)
    assert "role worker_1 of project other" in captured.err
    assert "term-in" not in captured.out  # no prose in the object


def test_snapshot_asks_herdr_core_for_the_pin_label(project, tmp_path, capsys,
                                                state_home):
    """S1: the pin is read through the existing transport, with that exact argv."""
    three_pinned(project, tmp_path)

    assert project.module.snapshot() == 0
    capsys.readouterr()

    reads = [call for call in project.read_state()["hc_calls"]
             if call[:1] == ["ls"]]
    assert reads == [["ls", "--label", "herdr.pinned=1", "--json"]]


def test_an_empty_pin_set_is_a_failure_that_writes_nothing(project, state_home):
    """A snapshot of nothing would restore nothing, so it is not written."""
    result = run_cli(project, "snapshot")

    assert result.returncode == 1
    assert "no pinned terminals" in result.stderr
    assert not (state_home / "torcha" / "snapshot.json").exists()


def test_herdr_core_not_answering_is_a_reported_failure(project, state_home):
    project.state.write_text(json.dumps({"spaces": [], "calls": [],
                                         "hc_down": True}))

    result = run_cli(project, "snapshot")

    assert result.returncode == 1
    assert "herdr-core could not list the pinned terminals" in result.stderr
    assert not (state_home / "torcha" / "snapshot.json").exists()


def test_an_answer_that_is_not_json_is_a_reported_failure(project, state_home):
    """`hc` speaks JSON on stdout; anything else is a failure, not an empty set."""
    project.state.write_text(json.dumps({"spaces": [], "calls": [],
                                         "hc_ls_not_json": True}))

    result = run_cli(project, "snapshot")

    assert result.returncode == 1
    assert "not JSON" in result.stderr
    assert not (state_home / "torcha" / "snapshot.json").exists()


# --- snapshot writes the file and types into nobody's terminal (S3) ---------


def test_snapshot_writes_the_file_and_types_into_no_terminal(project, tmp_path,
                                                             state_home):
    """S3: the record only. Asking a live agent is `torcha memory`, not this."""
    three_pinned(project, tmp_path)

    result = run_cli(project, "snapshot")

    assert result.returncode == 0
    assert sent(project) == []
    # Not one `hc send`, not even a guarded one: nobody was asked at all.
    assert [call for call in project.read_state()["hc_calls"]
            if call[:1] == ["send"]] == []
    assert "3 pinned terminal(s) written to" in result.stdout
    entries = snapshot_on_disk(state_home)["entries"]
    assert [entry["address"] for entry in entries] == [
        "t-role", "t-notes", "t-unrecorded"]


def test_memory_is_no_longer_an_option(project, tmp_path, state_home):
    """S3: no alias and no grace period — the parser refuses it, exit 2.

    The flag asked the pinned agents of torcha projects for their memory, which
    is a verb now: `torcha memory`. Nothing is read, written or sent under the
    old spelling, and the parser refuses the word before `--project` is applied.
    """
    three_pinned(project, tmp_path)

    result = run_cli(project, "snapshot", "--memory")

    assert result.returncode == 2
    assert "--memory" in result.stderr
    assert not (state_home / "torcha" / "snapshot.json").exists()
    assert sent(project) == []


def test_ask_is_no_longer_an_option(project, tmp_path, state_home):
    """The first spelling of the flag, retired long before the flag itself.

    `--ask` said who was addressed but not what for, and `--memory` replaced it;
    `--memory` is a verb of its own now, so none of the three is a flag of
    `snapshot` any more. It exits 2 rather than being silently ignored.
    """
    three_pinned(project, tmp_path)

    result = run_cli(project, "snapshot", "--ask")

    assert result.returncode == 2
    assert "--ask" in result.stderr
    assert not (state_home / "torcha" / "snapshot.json").exists()


def test_no_memory_is_no_longer_an_option(project, tmp_path, state_home):
    """The flag that used to make asking opt-out: `--ask` replaced it, then
    `--memory`, and asking is `torcha memory` now."""
    three_pinned(project, tmp_path)

    result = run_cli(project, "snapshot", "--no-memory")

    assert result.returncode == 2
    assert "--no-memory" in result.stderr
    assert not (state_home / "torcha" / "snapshot.json").exists()


# --- restore ----------------------------------------------------------------

B_SESSION = "22222222-2222-4222-8222-222222222222"


def snapshot_entry(cwd, *, role="worker_1", session=SESSION, address="t-role",
                   agent="pi", where="proj / Worker 1"):
    """One entry of the file `snapshot` writes: what `restore` reads and nothing more."""
    return {"address": address, "cwd": str(cwd), "agent": agent,
            "where": where, "role": role, "session_id": session}


def resumable_role(project, tmp_path, *, session=None, role="worker_1",
                   space="sp01", names=None):
    """A second project with one role, and the live space `restore` must reopen it in.

    The registry records a tab and a terminal that are gone, and no session: the
    conversation to bring back is the one in the snapshot, so a run that resumes
    anything but that id has minted one. `orchestrator` is always declared first,
    because `agents.json` that `restore` loads has to be a file torcha reads.
    """
    missing = {"tab_id": "tb-gone", "terminal_id": "t-gone",
               "pane_id": "p-gone", "session_id": session}
    roles = {"orchestrator": {"name": "Orquestador", **missing}}
    roles[role] = {"name": (names or {}).get(role,
                                              role.replace("_", " ").title()),
                   **missing}
    other = other_project(tmp_path / "other", roles, space=space, names=names)
    seed_live(project, [live_tab("tb1", "Scratch", "t1", app=None,
                                 cwd=str(other))], space=space)
    return other


def registry_of(folder):
    return json.loads((Path(folder) / ".torcha" / "registry.json").read_text())


def created_argv(project, name):
    """The `--argv` the run passed to the tab it created with that name."""
    made = [item for item in made_tabs(project) if item.get("name") == name]
    assert len(made) == 1, made
    return json.loads(made[0]["argv"])


def test_restore_brings_back_the_recorded_session(project, tmp_path, state_home,
                                                pi_agent):
    """S6/S10: the tab comes back with the bootstrap and the snapshot's session."""
    other = resumable_role(project, tmp_path)
    render_bootstrap(project, other, "worker_1")
    write_transcript(pi_agent, SESSION)
    written_snapshot(state_home, [snapshot_entry(other)])

    result = run_cli(project, "restore")

    assert result.returncode == 0, result.stderr
    argv = created_argv(project, "Worker 1")
    assert argv[argv.index("--session-id") + 1] == SESSION
    assert "@.torcha/bootstrap/worker_1.md" in argv
    made = made_tabs(project)[0]
    assert made["space"] == "sp01"
    assert made["folder"] == str(other)
    assert [call[1] for call in project.calls()
            if len(call) > 1 and call[0] == "do"] == ["tab.new"]
    entry = registry_of(other)["herdr"]["tabs"]["worker_1"]
    assert entry["session_id"] == SESSION
    assert entry["tab_id"] == created_tab(project, "Worker 1")["id"]
    assert f"restored worker_1 of other (session {SESSION})" in result.stdout
    assert "1 restored, 0 already running, 0 skipped" in result.stdout


def test_an_entry_with_nothing_to_restore_is_skipped_with_its_reason(
        project, state_home, pi_agent):
    """S6: no role, or no session, is "a plain terminal", not a guess."""
    written_snapshot(state_home, [
        {"address": "t-shell", "cwd": "/somewhere/notes", "agent": "bash",
         "where": "notes / shell", "role": None, "session_id": None},
        {"address": "t-role", "cwd": "/somewhere/other", "agent": "pi",
         "where": "other / Worker 1", "role": "worker_1", "session_id": None},
    ])

    result = run_cli(project, "restore")

    assert result.returncode == 0, result.stderr
    lines = [line for line in without_prefix(result.stdout).splitlines()
             if line.startswith("  t-")]
    assert lines == [
        "  t-shell  skipped: stored in the snapshot as a terminal only, nothing to restore",
        "  t-role  skipped: stored in the snapshot as a terminal only, nothing to restore"]
    assert project.commands() == []


def test_a_project_whose_directory_is_gone_is_skipped(project, tmp_path,
                                                     state_home, pi_agent):
    """S6: a pin of a project that no longer exists is reported, never guessed."""
    gone = tmp_path / "gone"
    written_snapshot(state_home, [snapshot_entry(gone)])

    result = run_cli(project, "restore")

    assert result.returncode == 1
    assert f"skipped: {gone} is gone" in result.stdout
    assert "1 of them not brought back" in result.stdout
    assert project.commands() == []


def test_a_role_the_project_no_longer_declares_is_skipped(project, tmp_path,
                                                          state_home, pi_agent):
    """S6: the project exists, its agents.json dropped the role: nothing invented."""
    other = resumable_role(project, tmp_path)
    written_snapshot(state_home, [snapshot_entry(other, role="worker_2")])

    result = run_cli(project, "restore")

    assert result.returncode == 1
    assert "skipped: project other no longer declares role worker_2" in result.stdout
    assert made_tabs(project) == []


def test_a_tab_running_another_session_is_skipped_and_nothing_is_closed(
        project, tmp_path, state_home, pi_agent):
    """S7: a live conversation is never replaced to satisfy a snapshot."""
    other = other_project(tmp_path / "other", {
        "orchestrator": {"name": "Orquestador", "tab_id": "tb-o",
                         "terminal_id": "t-o", "pane_id": "p-o",
                         "session_id": None},
        "worker_1": {"name": "Worker 1", "tab_id": "tb9",
                     "terminal_id": "t-role", "pane_id": "p9",
                     "session_id": SESSION}})
    seed_live(project, [live_tab("tb9", "Worker 1", "t-role", cwd=str(other),
                                 session=B_SESSION)])
    written_snapshot(state_home, [snapshot_entry(other)])
    before = (other / ".torcha/registry.json").read_bytes()

    result = run_cli(project, "restore")

    assert result.returncode == 1
    assert (f"skipped: the tab of worker_1 of other runs session {B_SESSION}, "
            f"not {SESSION}; nothing was closed") in result.stdout
    assert "tab.close" not in project.commands()
    assert made_tabs(project) == []
    assert (other / ".torcha/registry.json").read_bytes() == before


def test_a_role_already_running_its_recorded_session_is_left_alone(
        project, tmp_path, state_home, pi_agent):
    """S7: the recorded conversation is up, so there is nothing to bring back."""
    other = other_project(tmp_path / "other", {
        "orchestrator": {"name": "Orquestador", "tab_id": "tb-o",
                         "terminal_id": "t-o", "pane_id": "p-o",
                         "session_id": None},
        "worker_1": {"name": "Worker 1", "tab_id": "tb9",
                     "terminal_id": "t-role", "pane_id": "p9",
                     "session_id": SESSION}})
    seed_live(project, [live_tab("tb9", "Worker 1", "t-role", cwd=str(other),
                                 session=SESSION)])
    written_snapshot(state_home, [snapshot_entry(other)])

    result = run_cli(project, "restore")

    assert result.returncode == 0, result.stderr
    assert f"already running worker_1 of other (session {SESSION})" in result.stdout
    assert project.commands() == []


def test_a_project_whose_space_is_gone_gets_it_back_with_the_role_in_it(
        project, tmp_path, state_home, pi_agent):
    """S6: the space is ensured, and it is created with the tab, not empty."""
    other = resumable_role(project, tmp_path, space="sp09")
    render_bootstrap(project, other, "worker_1")
    seed_live(project, [live_tab("tb1", "Scratch", "t1", app=None,
                                 cwd=str(other))], space="sp01")
    write_transcript(pi_agent, SESSION)
    written_snapshot(state_home, [snapshot_entry(other)])

    result = run_cli(project, "restore")

    assert result.returncode == 0, result.stderr
    made = project.options_for("space.new")
    assert len(made) == 1
    assert made[0]["name"] == "other"
    assert made[0]["folder"] == str(other)
    assert made[0]["tab"] == "Worker 1"
    argv = json.loads(made[0]["argv"])
    assert argv[argv.index("--session-id") + 1] == SESSION
    assert made_tabs(project) == []
    entry = registry_of(other)["herdr"]
    assert entry["space_id"] == "sp02"
    assert entry["tabs"]["worker_1"]["session_id"] == SESSION
    assert f"restored worker_1 of other (session {SESSION}), in a new space" \
        in result.stdout


def test_restore_names_a_tab_it_could_not_open(project, tmp_path, state_home,
                                             pi_agent):
    """El fallo de creación se dice con el rol y el proyecto, y no escribe nada."""
    other = resumable_role(project, tmp_path)
    render_bootstrap(project, other, "worker_1")
    write_transcript(pi_agent, SESSION)
    written_snapshot(state_home, [snapshot_entry(other)])
    project.state.write_text(json.dumps(
        {**project.read_state(), "tab_new_fail_name": "Worker 1"}))
    before = registry_of(other)

    result = run_cli(project, "restore")

    assert result.returncode == 1
    assert ("skipped: the tab of worker_1 of other could not be created"
            in result.stdout)
    assert registry_of(other)["herdr"]["tabs"] == before["herdr"]["tabs"]


def test_restore_names_a_close_it_could_not_do(project, tmp_path, state_home,
                                              pi_agent):
    """Un cierre fallido no es una creación fallida, y no cambia el registro."""
    other = other_project(tmp_path / "other", {
        "orchestrator": {"name": "Orquestador", "tab_id": "tb-o",
                         "terminal_id": "t-o", "pane_id": "p-o",
                         "session_id": None},
        "worker_1": {"name": "Worker 1", "tab_id": "tb9",
                     "terminal_id": "t-role", "pane_id": "p9",
                     "session_id": SESSION}})
    render_bootstrap(project, other, "worker_1")
    seed_live(project, [live_tab("tb9", "Worker 1", "t-role", app=None,
                                 cwd=str(other))])
    write_transcript(pi_agent, SESSION)
    written_snapshot(state_home, [snapshot_entry(other)])
    project.state.write_text(json.dumps(
        {**project.read_state(), "tab_close_fail_id": "tb9"}))
    before = (other / ".torcha" / "registry.json").read_bytes()

    result = run_cli(project, "restore")

    assert result.returncode == 1
    assert ("skipped: could not close the tab of worker_1 of other: "
            in result.stdout)
    assert made_tabs(project) == []
    assert (other / ".torcha" / "registry.json").read_bytes() == before


def test_dry_run_prints_the_plan_and_touches_nothing(project, tmp_path, state_home,
                                                    pi_agent):
    """S6/S7: the plan for every entry, with no space, no tab and no write."""
    other = resumable_role(project, tmp_path)
    render_bootstrap(project, other, "worker_1")
    write_transcript(pi_agent, SESSION)
    written_snapshot(state_home, [snapshot_entry(other),
                                 snapshot_entry(other, role="worker_2",
                                                address="t-two")])
    before = (other / ".torcha/registry.json").read_bytes()
    snapshot_before = (state_home / "torcha" / "snapshot.json").read_bytes()

    result = run_cli(project, "restore", "--dry-run")

    # The exit code is the one the real run would give: this plan loses an entry.
    assert result.returncode == 1, result.stderr
    assert f"would restore worker_1 of other (session {SESSION})" in result.stdout
    assert "skipped: project other no longer declares role worker_2" in result.stdout
    assert "--dry-run: nothing was created, closed or written." in result.stdout
    assert project.commands() == []
    assert (other / ".torcha/registry.json").read_bytes() == before
    assert (state_home / "torcha" / "snapshot.json").read_bytes() == snapshot_before


def test_a_dry_run_over_a_missing_space_creates_no_space(project, tmp_path,
                                                         state_home, pi_agent):
    """The dry run is the way a human tests this: it must be free of side effects."""
    other = resumable_role(project, tmp_path, space="sp09")
    render_bootstrap(project, other, "worker_1")
    seed_live(project, [live_tab("tb1", "Scratch", "t1", app=None,
                                 cwd=str(other))], space="sp01")
    write_transcript(pi_agent, SESSION)
    written_snapshot(state_home, [snapshot_entry(other)])

    result = run_cli(project, "restore", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "in a new space" in result.stdout
    assert project.commands() == []
    assert registry_of(other)["herdr"]["space_id"] == "sp09"


@pytest.mark.parametrize("content, message", [
    (None, "There is no snapshot to restore from"),
    ("{not json", "Could not read the snapshot"),
    ('{"written_at": "2026-12-03T09:00:00+00:00", "machine": "m"}',
     "has no 'entries' list"),
])
def test_a_snapshot_that_is_not_one_is_a_reported_failure(project, state_home,
                                                          content, message):
    """An empty success would claim five projects were brought back."""
    if content is not None:
        path = state_home / "torcha" / "snapshot.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    result = run_cli(project, "restore")

    assert result.returncode == 1
    assert message in result.stderr
    assert result.stdout == ""


def test_a_snapshot_under_the_old_name_is_still_restored(project, tmp_path,
                                                         state_home, pi_agent):
    """0.6.3 wrote `saved.json`: the rename must not lose a file it left behind.

    The old name is read, never written, and the run says which name it read so
    a human can re-run `snapshot` and move the record to the current one.
    """
    other = resumable_role(project, tmp_path)
    render_bootstrap(project, other, "worker_1")
    write_transcript(pi_agent, SESSION)
    legacy = written_snapshot(state_home, [snapshot_entry(other)],
                              name="saved.json")
    assert not (state_home / "torcha" / "snapshot.json").exists()

    result = run_cli(project, "restore")

    assert result.returncode == 0, result.stderr
    assert f"restored worker_1 of other (session {SESSION})" in result.stdout
    assert f"read the snapshot from its old name: {legacy}" in result.stdout
    assert "run 'torcha snapshot'" in result.stdout.lower()


def test_the_current_snapshot_name_wins_over_the_old_one(project, state_home,
                                                         pi_agent):
    """Two files, one snapshot: `snapshot.json` decides and the old one is not read."""
    written_snapshot(state_home, [
        {"address": "t-new", "cwd": "/nowhere/new", "agent": "bash",
         "where": "notes / shell", "role": None, "session_id": None}])
    written_snapshot(state_home, [
        {"address": "t-old", "cwd": "/nowhere/old", "agent": "bash",
         "where": "notes / shell", "role": None, "session_id": None}],
        name="saved.json")

    result = run_cli(project, "restore")

    assert result.returncode == 0, result.stderr
    assert "t-new" in result.stdout
    assert "t-old" not in result.stdout
    assert "old name" not in result.stdout


def test_two_projects_in_one_run_each_see_their_own_config(project, tmp_path,
                                                           state_home, pi_agent):
    """The hazard: the paths are globals, so every entry re-reads its own project."""
    other = other_project(tmp_path / "other", {"orchestrator": {
        "name": "Coordinador", "tab_id": "tb-b-gone", "terminal_id": "t-b-gone",
        "pane_id": "p-b-gone", "session_id": None}}, space="sp02",
        names={"orchestrator": "Coordinador"}, bootstrap="recover")
    render_bootstrap(project, other, "orchestrator")
    seed_bootstrap_file(project, "worker_1")
    write_registry(project, space="sp01", tabs={"worker_1": {
        "name": "Worker 1", "tab_id": "tb-a-gone", "terminal_id": "t-a-gone",
        "pane_id": "p-a-gone", "session_id": None}})
    project.state.write_text(json.dumps({"spaces": [
        status_space("sp01", [live_tab("tb-a", "Scratch", "t-a", app=None,
                                       cwd=str(project.root))]),
        status_space("sp02", [live_tab("tb-b", "Notes", "t-b", app=None,
                                       cwd=str(other))]),
    ], "calls": []}))
    write_transcript(pi_agent, SESSION)
    write_transcript(pi_agent, B_SESSION)
    written_snapshot(state_home, [snapshot_entry(project.root),
                                 snapshot_entry(other, role="orchestrator",
                                                session=B_SESSION,
                                                address="t-b-role")])

    result = run_cli(project, "restore")

    assert result.returncode == 0, result.stderr
    made = {item["name"]: item for item in made_tabs(project)}
    # Each tab is named after its own project's declaration, and opened in its
    # own space and folder: a cached config or a cached PROJECT_DIR fails here.
    assert sorted(made) == ["Coordinador", "Worker 1"]
    assert made["Worker 1"]["space"] == "sp01"
    assert made["Worker 1"]["folder"] == str(project.root)
    assert made["Coordinador"]["space"] == "sp02"
    assert made["Coordinador"]["folder"] == str(other)
    assert json.loads(made["Coordinador"]["argv"]).count(B_SESSION) == 1
    assert json.loads(made["Worker 1"]["argv"]).count(SESSION) == 1
    # And each registry got its own launch, with its own conversation.
    first = registry_of(project.root)["herdr"]
    second = registry_of(other)["herdr"]
    assert first["tabs"]["worker_1"]["session_id"] == SESSION
    assert second["tabs"]["orchestrator"]["session_id"] == B_SESSION
    assert first["space_id"] == "sp01" and second["space_id"] == "sp02"


def test_a_snapshot_older_than_the_terminals_it_describes_warns(project, tmp_path,
                                                               state_home,
                                                               pi_agent):
    """S9: the pin died and was recreated, so the addresses are not the same ones."""
    other = resumable_role(project, tmp_path)
    render_bootstrap(project, other, "worker_1")
    write_transcript(pi_agent, SESSION)
    written_snapshot(state_home, [snapshot_entry(other)],
                     written_at="2026-01-02T03:04:05+00:00",
                     machine="ana-old-laptop")

    result = run_cli(project, "restore")

    assert "written on ana-old-laptop" in result.stdout
    assert "none of the 1 terminal(s) this snapshot records is live any more" \
        in result.stdout


def test_restore_json_reports_every_entry_on_stdout(project, tmp_path, state_home,
                                                  pi_agent):
    """`--json`: one object on stdout, and the narration on stderr."""
    other = resumable_role(project, tmp_path)
    render_bootstrap(project, other, "worker_1")
    write_transcript(pi_agent, SESSION)
    written_snapshot(state_home, [snapshot_entry(other), snapshot_entry(
        tmp_path / "gone", address="t-gone-project")])

    result = run_cli(project, "restore", "--json")

    payload = json.loads(result.stdout)
    assert [entry["outcome"] for entry in payload["entries"]] == [
        "restored", "skipped"]
    assert payload["entries"][0]["role"] == "worker_1"
    assert payload["entries"][0]["performed"] is True
    assert payload["entries"][1]["performed"] is False
    assert payload["summary"] == {"restored": 1, "already_running": 0,
                                  "skipped": 1, "not_restored": 1}
    assert payload["dry_run"] is False
    assert payload["snapshot"]["machine"]
    assert result.returncode == 1
    assert "restored worker_1 of other" in result.stderr

def test_a_role_tab_holding_a_pi_with_no_session_is_not_replaced(project, tmp_path,
                                                                 state_home,
                                                                 pi_agent):
    """A hand-started Pi carries no id: the tab is left alone, not closed."""
    other = other_project(tmp_path / "other", {
        "orchestrator": {"name": "Orquestador", "tab_id": "tb-o",
                         "terminal_id": "t-o", "pane_id": "p-o",
                         "session_id": None},
        "worker_1": {"name": "Worker 1", "tab_id": "tb9",
                     "terminal_id": "t-role", "pane_id": "p9",
                     "session_id": SESSION}})
    seed_live(project, [live_tab("tb9", "Worker 1", "t-role", cwd=str(other),
                                 fg=["pi"])])
    written_snapshot(state_home, [snapshot_entry(other)])

    result = run_cli(project, "restore")

    assert result.returncode == 1
    assert ("skipped: the tab of worker_1 of other holds a Pi whose session "
            "cannot be read; nothing was closed") in result.stdout
    assert "tab.close" not in project.commands()
    assert made_tabs(project) == []


def test_a_tab_this_command_runs_in_is_never_replaced(project, tmp_path,
                                                      state_home, capsys,
                                                      pi_agent):
    """Replacing it would kill the restore halfway through, so it is reported."""
    other = other_project(tmp_path / "other", {
        "orchestrator": {"name": "Orquestador", "tab_id": "tb-o",
                         "terminal_id": "t-o", "pane_id": "p-o",
                         "session_id": None},
        "worker_1": {"name": "Worker 1", "tab_id": "tb9",
                     "terminal_id": "t-role", "pane_id": "p9",
                     "session_id": SESSION}})
    seed_live(project, [live_tab("tb9", "Worker 1", "t-role", app=None,
                                 pid=os.getpid(), cwd=str(other))])
    written_snapshot(state_home, [snapshot_entry(other)])

    assert project.module.restore() == 1
    out = capsys.readouterr().out

    assert ("skipped: this command runs in the tab of worker_1 of other, so "
            "that tab is not replaced") in out
    assert "tab.close" not in project.commands()
    assert made_tabs(project) == []


def test_a_dry_run_json_says_nothing_was_performed(project, tmp_path, state_home,
                                                  pi_agent):
    """The payload of a plan: what it would do, and `performed` false everywhere."""
    other = resumable_role(project, tmp_path)
    render_bootstrap(project, other, "worker_1")
    write_transcript(pi_agent, SESSION)
    written_snapshot(state_home, [snapshot_entry(other)])

    result = run_cli(project, "restore", "--dry-run", "--json")

    payload = json.loads(result.stdout)
    assert payload["dry_run"] is True
    assert payload["entries"][0]["outcome"] == "restored"
    assert payload["entries"][0]["performed"] is False
    assert payload["entries"][0]["tab_id"] is None
    assert project.commands() == []


# --- restore: continuing a conversation, never starting one (S10) -----------

UUID_SHAPE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def test_an_entry_whose_transcript_is_gone_is_skipped_with_its_reason(
        project, tmp_path, state_home, pi_agent):
    """S10: `pi --session-id` on an id Pi forgot starts an empty conversation.

    That is the opposite of a restore, so the store is asked before anything is
    launched: nothing is created, nothing is closed, and the run says why.
    """
    other = resumable_role(project, tmp_path)
    render_bootstrap(project, other, "worker_1")
    written_snapshot(state_home, [snapshot_entry(other)])
    before = (other / ".torcha/registry.json").read_bytes()

    result = run_cli(project, "restore")

    assert result.returncode == 1
    assert (f"  t-role  skipped: the recorded session is not in Pi's store: "
            f"{SESSION}") in result.stdout
    assert "0 restored, 0 already running, 1 skipped, 1 of them not brought back" \
        in result.stdout
    assert project.commands() == []
    assert made_tabs(project) == []
    assert (other / ".torcha/registry.json").read_bytes() == before


def test_a_dry_run_reports_the_gone_transcript_and_performs_nothing(
        project, tmp_path, state_home, pi_agent):
    """S10: the human sees the skip in the plan, before running it for real."""
    other = resumable_role(project, tmp_path)
    render_bootstrap(project, other, "worker_1")
    written_snapshot(state_home, [snapshot_entry(other)])
    before = (other / ".torcha/registry.json").read_bytes()

    result = run_cli(project, "restore", "--dry-run")

    assert result.returncode == 1
    assert (f"skipped: the recorded session is not in Pi's store: {SESSION}"
            in result.stdout)
    assert "would restore" not in result.stdout
    assert "--dry-run: nothing was created, closed or written." in result.stdout
    assert project.commands() == []
    assert made_tabs(project) == []
    assert (other / ".torcha/registry.json").read_bytes() == before


def test_the_launch_carries_the_skill_the_session_and_the_bootstrap(
        project, tmp_path, state_home, pi_agent):
    """S10: the argv is the continuation -- no handoff document, no `--fresh`."""
    other = resumable_role(project, tmp_path)
    render_bootstrap(project, other, "worker_1")
    write_transcript(pi_agent, SESSION)
    written_snapshot(state_home, [snapshot_entry(other)])

    result = run_cli(project, "restore")

    assert result.returncode == 0, result.stderr
    argv = created_argv(project, "Worker 1")
    assert argv[0] == "pi"
    assert argv[1] == "--skill"
    assert argv[2].endswith("skills/torcha/SKILL.md")
    assert argv[3:] == ["--session-id", SESSION,
                        "@.torcha/bootstrap/worker_1.md"]
    assert "--fresh" not in argv
    assert [token for token in argv if "handoff" in token.lower()] == []


def test_restore_never_mints_a_session_id(project, tmp_path, state_home, pi_agent):
    """S10: the id in the snapshot is the conversation, never a new one."""
    other = resumable_role(project, tmp_path)
    render_bootstrap(project, other, "worker_1")
    write_transcript(pi_agent, SESSION)
    written_snapshot(state_home, [snapshot_entry(other)])

    assert run_cli(project, "restore").returncode == 0

    launched = json.dumps(made_tabs(project))
    assert UUID_SHAPE.findall(launched) == [SESSION]
    stored = (other / ".torcha/registry.json").read_text()
    assert set(UUID_SHAPE.findall(stored)) <= {SESSION}


def test_init_migrate_refuses_a_flag_it_cannot_honour(project):
    """A flag this run cannot honour is refused by name, never ignored.

    `init --live` alone already refuses for exactly this reason; `--migrate`
    copied and verified while silently dropping `--template`, leaving the human
    believing a team had been written.
    """
    make_old_layout(project)

    result = run_cli(project, "init", "--migrate", "--template", "software-team")

    assert result.returncode == 1, result.stdout
    assert "--template" in result.stderr
    assert "--migrate" in result.stderr
    assert not (project.root / ".torcha").exists(), "it migrated anyway"


@pytest.mark.parametrize("flag", ["--discover", "--list-templates"])
def test_init_migrate_refuses_a_read_only_mode_by_name(project, flag):
    """A read-only mode answered before the refusal, so `--migrate` never ran (defect 1).

    `--discover` and `--list-templates` return before the conflict check, which
    made the two entries of its `ignored` list unreachable code:
    `init --migrate --list-templates` printed the catalogue, exited 0, migrated
    nothing and said nothing. `docs/cli.md` promises the combination is refused
    by name with exit 1 and nothing migrated.
    """
    legacy = make_old_layout(project)
    before = snapshot_tree(legacy)

    result = run_cli(project, "init", "--migrate", flag)

    assert result.returncode == 1, result.stdout
    refusal = next(line for line in result.stderr.splitlines()
                   if "[torcha] ERROR:" in line)
    assert flag in refusal
    assert "--migrate" in refusal
    assert not (project.root / ".torcha").exists(), "it migrated anyway"
    assert snapshot_tree(legacy) == before


def test_init_list_templates_refuses_live_by_name(project):
    """`--live` modifies the report, and the catalogue is not that report (defect 1).

    `init --live` alone was refused for exactly this reason, while
    `--list-templates --live` printed the catalogue and discarded the flag in
    silence, which is the hole one line over from the `--migrate` one.
    """
    before = snapshot_tree(project.root)

    result = run_cli(project, "init", "--list-templates", "--live")

    assert result.returncode == 1, result.stdout
    refusal = next(line for line in result.stderr.splitlines()
                   if "[torcha] ERROR:" in line)
    assert "--live" in refusal
    assert "--list-templates" in refusal
    assert snapshot_tree(project.root) == before


def test_init_discover_still_reads_the_workspace_with_live(project):
    """S6: the one pair `--live` is read with keeps working, flag and all."""
    project.state.write_text(json.dumps(
        {"spaces": [live_space(str(project.root))], "calls": []}))
    write_agent(project.root / ".pi/agents/senior.md", "job-senior",
                "Job-search orchestrator.")

    result = run_cli(project, "init", "--discover", "--live")

    assert result.returncode == 0, result.stderr
    names = [tab["name"] for tab in json.loads(result.stdout)["tabs"]]
    assert "Orchestrator" in names
    assert "Space sp01" in result.stderr      # the workspace was read
    assert "ERROR" not in result.stderr
