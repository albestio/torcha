# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""`torcha memory`: ask an agent for the memory its session must not lose (T2).

The verb, the prompt it sends, the four guards in front of the send, and the one
place the swap uses it: memory is asked *before* the handoff, from the session
that is about to die, and a refused memory send never costs a swap.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from support import (REPO_ROOT, SESSION, handoff_registry, live_tab,
                     pinned_repository, registry_bytes, run_cli, seed_live,
                     sent, write_registry)


ROLES = {
    "orchestrator": {"name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
                     "pane_id": "p1", "pid": 500, "session_id": SESSION},
    "worker_1": {"name": "Worker 1", "tab_id": "tb2", "terminal_id": "t2",
                 "pane_id": "p2", "pid": 501, "session_id": SESSION},
}


@pytest.fixture
def verb(project):
    """The command under test, imported after the fixture rebuilt the package."""
    import torcha.commands.memory as module
    return module


@pytest.fixture
def two_roles(project):
    """Two roles the registry records and Herdr runs in their own tabs."""
    write_registry(project, tabs=json.loads(json.dumps(ROLES)))
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500),
                        live_tab("tb2", "Worker 1", "t2", pid=501)])
    return project


def ask(verb, project):
    """The text the verb sends, as its own constant renders it."""
    return verb.MEMORY_ASK.format(project=project.root.name)


# --- the verb asks one role, or every role of the registry -------------------


def test_memory_without_a_role_asks_every_role_of_the_registry(
        two_roles, verb, capsys):
    """S1: no role, every role, in the order the registry stores them."""
    assert verb.memory() == 0
    out = capsys.readouterr().out

    assert [address for address, _ in sent(two_roles)] == ["t1", "t2"]
    assert [text for _, text in sent(two_roles)] == [ask(verb, two_roles)] * 2
    assert "2 role(s) asked to write their memory, 0 not asked" in out
    # Asked, never saved: what an agent writes to Engram cannot be seen here.
    assert "asked, not saved" in out
    assert "saved their memory" not in out


def test_memory_with_a_role_asks_that_role_and_no_other(two_roles, verb, capsys):
    """S1: with a role, that role; the other is not touched."""
    assert verb.memory("worker_1") == 0
    capsys.readouterr()

    assert [address for address, _ in sent(two_roles)] == ["t2"]


def test_a_role_that_cannot_be_asked_does_not_stop_the_others(two_roles, verb,
                                                              capsys):
    """S1 and S5: the run keeps going, names the role and says why, exits 1."""
    state = two_roles.read_state()
    state["spaces"][0]["tabs"][1]["terminals"][0]["app"] = None
    state["spaces"][0]["tabs"][1]["terminals"][0]["status"] = None
    two_roles.state.write_text(json.dumps(state))

    assert verb.memory() == 1

    captured = capsys.readouterr()
    assert [address for address, _ in sent(two_roles)] == ["t1"]
    assert "[torcha] ERROR: worker_1: no agent is running in terminal t2" in \
        captured.err
    assert "torcha start worker_1" in captured.err
    assert "1 role(s) asked to write their memory, 1 not asked" in captured.out


def test_memory_names_a_role_the_registry_does_not_have(two_roles, verb, capsys):
    """S1: an unknown role is a refusal naming the ones there are."""
    before = registry_bytes(two_roles)

    assert verb.memory("ghost") == 1

    err = capsys.readouterr().err
    assert "There is no role 'ghost' in the registry" in err
    assert "orchestrator" in err and "worker_1" in err
    assert sent(two_roles) == []
    assert registry_bytes(two_roles) == before


def test_memory_refuses_a_registry_with_no_role(two_roles, verb, capsys):
    """A count of zero reads as success: an empty registry is a refusal."""
    write_registry(two_roles, tabs={})

    assert verb.memory() == 1

    err = capsys.readouterr().err
    assert "run 'torcha init'" in err
    assert sent(two_roles) == []


# --- the four guards, the ones `handoff catch-up` already makes --------------


def test_memory_refuses_the_terminal_running_this_command(two_roles, verb,
                                                          monkeypatch, capsys):
    """S5: sending a prompt to yourself is pointless and is refused."""
    monkeypatch.setattr(two_roles.module.team, "runs_inside", lambda *_: True)

    assert verb.memory() == 1

    err = capsys.readouterr().err
    assert "that terminal is the one running this command" in err
    assert sent(two_roles) == []


def test_memory_refuses_a_terminal_that_now_lives_in_another_tab(
        two_roles, verb, capsys):
    """S5: the tab id is the identity, so the send does not happen."""
    seed_live(two_roles, [live_tab("tb9", "Orquestador", "t1", pid=500)])

    assert verb.memory("orchestrator") == 1

    err = capsys.readouterr().err
    assert "tb1" in err and "tb9" in err
    assert "now lives in tab" in err
    assert "torcha start orchestrator" in err
    assert sent(two_roles) == []


def test_memory_warns_about_a_renamed_tab_and_still_sends(two_roles, verb,
                                                          capsys):
    """S5: the name is only a label; the id is who is inside the terminal."""
    seed_live(two_roles, [live_tab("tb1", "Another name", "t1", pid=500)])

    assert verb.memory("orchestrator") == 0

    captured = capsys.readouterr()
    assert "Another name" in captured.err and "Orquestador" in captured.err
    assert "torcha start orchestrator" in captured.err
    assert [address for address, _ in sent(two_roles)] == ["t1"]


def test_memory_refuses_an_entry_with_no_terminal(two_roles, verb, capsys):
    """S5: nothing to prove, so nothing is typed into that role's name."""
    roles = json.loads(json.dumps(ROLES))
    roles["orchestrator"].update({"tab_id": None, "terminal_id": None,
                                  "pane_id": None})
    write_registry(two_roles, tabs=roles)

    assert verb.memory("orchestrator") == 1

    err = capsys.readouterr().err
    assert "the registry has no terminal" in err
    assert "torcha start orchestrator" in err
    assert sent(two_roles) == []


def test_a_foreground_that_cannot_be_read_is_not_an_agent(two_roles, verb,
                                                          capsys):
    """S5: a missing verdict is not permission to type into the terminal."""
    seed_live(two_roles, [live_tab("tb1", "Orquestador", "t1", pid=500, fg=[])])

    assert verb.memory("orchestrator") == 1

    err = capsys.readouterr().err
    assert "no agent is running in terminal t1" in err
    assert sent(two_roles) == []


def test_a_working_agent_is_asked_and_the_run_says_it_queues(two_roles, verb,
                                                             capsys):
    """S5: `working` is not a refusal — the ask is the last chance of the session.

    The guards are the ones `handoff catch-up` makes, and that verb sends into a
    turn in flight and says the message queues. Skipping the ask here would skip
    it exactly when the session has the most to write down.
    """
    seed_live(two_roles, [live_tab("tb1", "Orquestador", "t1", pid=500,
                                   state="working")])

    assert verb.memory("orchestrator") == 0

    captured = capsys.readouterr()
    assert [address for address, _ in sent(two_roles)] == ["t1"]
    assert "the agent is working" in captured.err
    assert "queues behind its current turn" in captured.err


# --- the prompt is the one that already existed ------------------------------


def test_memory_sends_the_prompt_that_forbids_touching_a_file(two_roles, verb,
                                                             capsys):
    """S2: `MEMORY_ASK`, word for word: duty, destination, prohibition, reply."""
    assert verb.memory("orchestrator") == 0
    capsys.readouterr()

    _address, text = sent(two_roles)[0]
    assert "proj" in text                        # the project, by name
    assert "Engram is the only place to write" in text
    assert "what this session must not lose" in text
    assert "decisions" in text and "next steps" in text
    assert "Change no file" in text
    assert "The reply is the keys you wrote, one per line" in text
    # A duty, not a protocol: short enough that nothing else can be read in it.
    assert len(text.splitlines()) == 4


def test_the_memory_command_is_the_verb_the_parser_names(two_roles, verb, capsys):
    """T2: the wiring, from the parser the reference documents to the send."""
    result = run_cli(two_roles, "memory")

    assert result.returncode == 0, result.stderr
    assert [address for address, _ in sent(two_roles)] == ["t1", "t2"]
    assert sent(two_roles)[0][1] == ask(verb, two_roles)
    assert "2 role(s) asked to write their memory, 0 not asked" in result.stdout


def test_the_memory_command_takes_one_role(two_roles, verb):
    result = run_cli(two_roles, "memory", "orchestrator")

    assert result.returncode == 0, result.stderr
    assert [address for address, _ in sent(two_roles)] == ["t1"]


# --- the swap asks for memory first (T4) -------------------------------------


def prompt_order(project, monkeypatch):
    """Every text that reaches a terminal, in the order it reached it.

    The memory ask leaves through `team.send_text` and the handoff order through
    the command's own seam, so both are recorded here; the handoff order also
    fills the document, which is what the run then waits for.
    """
    texts = []

    def record(terminal, text):
        texts.append(text)
        found = re.search(r"(/\S+\.json)", text)
        if found:
            path = Path(found.group(1))
            data = json.loads(path.read_text())
            data["objective"] = "Relevar el trabajo en curso."
            data["current_state"] = "Medido y comprobado."
            path.write_text(json.dumps(data))
        return True

    monkeypatch.setattr(project.module.team, "send_text", record)
    monkeypatch.setattr(project.module.handoff_command, "send_text", record)
    return texts


def swap_world(project, monkeypatch):
    """One role, its live tab, a fixed repository and a recorded prompt order."""
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch)
    return prompt_order(project, monkeypatch)


def test_a_swap_asks_for_memory_before_it_asks_for_the_handoff(project, verb,
                                                               monkeypatch):
    """S4 and T4: two sends, in this order, and only then the wait."""
    order = swap_world(project, monkeypatch)

    assert project.module.handoff_command.run(role="orchestrator", timeout=0.2,
                                              interval=0.01, swap=True) == 0

    memory_ask, releve = order[0], order[1]
    assert memory_ask == verb.MEMORY_ASK.format(project=project.root.name)
    assert "Change no file" in memory_ask
    assert releve.startswith("You are about to be relieved.")
    # The two prompts cannot be one: one forbids touching a file, the other
    # orders a file to be filled in.
    assert memory_ask != releve


def test_a_run_without_a_swap_asks_nobody_for_its_memory(project, verb,
                                                         monkeypatch):
    """S4: nothing is closed without `--swap`, so nothing has to be remembered."""
    order = swap_world(project, monkeypatch)

    assert project.module.handoff_command.run(role="orchestrator", timeout=0.2,
                                              interval=0.01) == 0

    assert [text for text in order if "Engram is the only place to write" in text] \
        == []
    assert any(text.startswith("You are about to be relieved.") for text in order)


def test_a_refused_memory_send_is_a_note_and_the_swap_goes_on(project, verb,
                                                              monkeypatch,
                                                              capsys):
    """S4: the session is dying anyway; a note, never a reason to abort."""
    swap_world(project, monkeypatch)
    monkeypatch.setattr(project.module.team, "send_text",
                        lambda terminal, text: False)

    assert project.module.handoff_command.run(role="orchestrator", timeout=0.2,
                                              interval=0.01, swap=True) == 0

    err = capsys.readouterr().err
    assert "memory was not asked" in err
    assert "herdr-core did not accept the send to terminal t1" in err
    # El relevo ocurrió: el documento se escribió y la sesión se reemplazó.
    assert project.registry()["herdr"]["tabs"]["orchestrator"]["pid"] == 1002


# --- the flag this verb replaced is not taught anywhere ----------------------


def test_no_document_teaches_the_retired_memory_flag():
    """S3: the flag is gone from the documentation, not only from the parser.

    Prose may say it used to exist — the changelog is history — but no document
    may keep instructing `torcha snapshot --memory`, which now exits 2.
    """
    sources = [REPO_ROOT / "README.md", REPO_ROOT / "docs" / "cli.md",
               REPO_ROOT / "docs" / "json.md",
               REPO_ROOT / "src" / "torcha" / "skills" / "torcha" / "SKILL.md",
               REPO_ROOT / ".pi" / "skills" / "torcha" / "SKILL.md"]
    offenders = []
    for path in sources:
        if not path.is_file():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip().lstrip("$# ").strip()
            if stripped.startswith("torcha snapshot --memory"):
                offenders.append(f"{path.relative_to(REPO_ROOT)}:{number}")
    assert offenders == [], offenders
