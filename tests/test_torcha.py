# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for src/torcha.py.

The suite never talks to a real Herdr window. A fake `herdr-app` is placed on
PATH and keeps its state in a JSON file, so every assertion is about what the
tool asked Herdr to do and what it wrote to the registry.

Run with: python3 -m pytest tests -q
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import zipfile
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from support import (
    ENGRAM_GO,
    HEAD,
    MEMORY_PROMPT,
    REPO_ROOT,
    SRC_DIR,
    TABS,
    _fixed_hc,
    declared_pair,
    documented_names,
    documented_sections,
    documented_usage,
    fill_on_send,
    flat,
    force_glob_order,
    handoff_asks,
    handoff_documents_on_disk,
    handoff_registry,
    interface_of,
    live_space,
    live_tab,
    make_tab,
    memory_check,
    nested_handoff,
    no_author_anywhere,
    parsers_from_the_cli,
    pinned_repository,
    record_sends,
    reusable_handoff,
    role_tab,
    run_cli,
    seed_live,
    team_space,
    valid_handoff,
    what_one_init_asks,
    write_agent,
    write_registry,
)


# --- configuration and prompt text -----------------------------------------


@pytest.mark.parametrize("value,expected", [
    ("greet", "greet"),
    ("RECOVER", "recover"),
    ("none", "none"),
    (True, "greet"),
    (False, "none"),
])
def test_parse_bootstrap_accepts_modes_and_legacy_bools(project, value, expected):
    assert project.module.parse_bootstrap(value) == expected


def test_parse_bootstrap_rejects_unknown_value(project):
    with pytest.raises(project.module.TorchaError, match="pi.bootstrap"):
        project.module.parse_bootstrap("loud")


def test_greet_prompt_does_not_ask_for_repository_inspection(project):
    text = project.module.bootstrap_text(TABS[1], "greet")
    assert "Worker 1" in text
    assert str(project.root) in text
    assert "git status" not in text
    assert "mem_search" not in text
    assert "Do not run any command" in text


def test_recover_prompt_reads_the_handoff_first(project):
    """The file exists; the Engram pointer does not yet, so the file goes first."""
    text = project.module.bootstrap_text(TABS[0], "recover")
    assert ".torcha/handoffs/orchestrator/" in text
    # La ruta tiene un directorio por autor: un prompt que pidiera "el fichero"
    # de ese directorio estaría una capa por encima de donde viven.
    assert "at any depth" in text
    assert "git rev-parse HEAD" in text
    assert "mem_search" in text
    assert "READY" in text
    # El handoff y su validación contra el repo van antes que Engram.
    assert text.index("handoffs/orchestrator") < text.index("mem_search")
    assert text.index("git rev-parse HEAD") < text.index("mem_search")


def test_recover_prompt_says_when_a_handoff_is_written(project):
    """The bootstrap states both halves: reading one is not writing one."""
    text = project.module.bootstrap_text(TABS[0], "recover")
    flat = " ".join(text.split())
    assert "replaced by its successor" in flat
    assert "not at the end of a working day" in flat
    assert "means memory" in flat
    # `greet` no gana la frase: el arranque no habla de handoffs.
    greet = project.module.bootstrap_text(TABS[0], "greet")
    assert "replaced by its successor" not in greet


def test_config_rejects_pi_executable_with_arguments(project):
    (project.root / ".torcha" / "agents.json").write_text(
        json.dumps({"pi": {"executable": "pi --model x"}, "tabs": TABS}))
    with pytest.raises(project.module.TorchaError, match="pi.executable"):
        project.module.load_config()


@pytest.mark.parametrize("value", [0, -1, "ten", 2.5, True])
def test_an_invalid_max_tabs_is_refused(project, value):
    """El tope del equipo se lee del proyecto, y se valida: no se ignora."""
    (project.root / ".torcha" / "agents.json").write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "max_tabs": value, "tabs": TABS}))

    with pytest.raises(project.module.TorchaError, match="max_tabs"):
        project.module.load_config()


# --- Herdr output parsing --------------------------------------------------


def test_extract_tab_ids_reads_the_real_ls_shape(project):
    tab = {"id": "tb1", "terminals": [{"terminal": "t1", "pane": "p1", "app": "pi"}]}
    assert project.module.extract_tab_ids(tab) == {"terminal_id": "t1", "pane_id": "p1"}


def test_tab_app_reads_the_application_from_the_terminal(project):
    tab = {"terminals": [{"terminal": "t1", "app": "pi"}]}
    assert project.module.tab_app(tab) == "pi"
    assert project.module.tab_app({"terminals": [{"terminal": "t1"}]}) is None


def test_get_spaces_finds_the_space_list(project):
    payload = {"spaces": [{"id": "sp1", "folder": "/tmp/x", "tabs": []}]}
    assert project.module.get_spaces(payload) == [{"id": "sp1", "folder": "/tmp/x", "tabs": []}]


# --- init ------------------------------------------------------------------


def test_every_launched_agent_loads_the_packaged_team_skill(project):
    """La skill del equipo viaja en el argv: no se descubre, se carga siempre."""
    agent = "22222222-2222-4222-8222-222222222222"
    argv = project.module.pi_argv(
        {"pi": {"executable": "pi", "bootstrap": "greet"}}, TABS[0],
        session_id=agent)

    assert argv[0] == "pi"
    assert argv[1] == "--skill"
    skill = Path(argv[2])
    assert skill.is_absolute()
    assert skill.is_file()                       # viaja con el paquete
    assert skill.parent.name == "torcha" and skill.name == "SKILL.md"
    assert argv[argv.index("--session-id") + 1] == agent
    assert "@.torcha/bootstrap/orchestrator.md" in argv


def test_bootstrap_none_builds_no_argv_at_all(project):
    argv = project.module.pi_argv(
        {"pi": {"executable": "pi", "bootstrap": "none"}}, TABS[0],
        session_id="22222222-2222-4222-8222-222222222222")
    assert argv is None


# --- discovery of declared agents ------------------------------------------


def test_parse_frontmatter_reads_scalars_and_block_scalars(project):
    text = "---\nname: lead\ndescription: >\n  Coordinates the\n  whole team.\n---\n"
    fields = project.module.discovery.parse_frontmatter(text)
    assert fields["name"] == "lead"
    assert fields["description"] == "Coordinates the whole team."


def test_parse_frontmatter_returns_empty_without_a_block(project):
    assert project.module.discovery.parse_frontmatter("# Title\n\nProse.\n") == {}


def test_slug_produces_keys_the_config_validator_accepts(project):
    slug = project.module.discovery.slug
    assert slug("SDD Verify") == "sdd_verify"
    assert slug("job-builder") == "job_builder"
    assert slug("123") == "agent_123"
    assert slug("!!!") == "agent"


def test_scan_finds_project_agents_and_skips_undeclared_files(project):
    write_agent(project.root / ".pi/agents/lead.md", "lead", "Coordinates the team.")
    write_agent(project.root / ".pi/agents/builder.md", "builder", "Implements changes.")
    (project.root / ".pi/agents/modes.md").write_text("# Modes\n\nProse only.\n")

    found = project.module.discovery.scan(project.root, user_home=project.root / "nohome")
    assert [c.name for c in found] == ["builder", "lead"]
    assert all(c.scope == "project" for c in found)


def test_scan_deduplicates_the_same_role_across_sources(project):
    write_agent(project.root / ".claude/agents/reviewer.md", "reviewer", "Reviews code.")
    write_agent(project.root / ".cursor/agents/reviewer.md", "reviewer", "Reviews code too.")

    found = project.module.discovery.scan(project.root, user_home=project.root / "nohome")
    assert len(found) == 1
    assert found[0].source == "claude"


def test_scan_skips_a_file_with_a_name_but_no_description(project):
    (project.root / ".pi/agents/half.md").parent.mkdir(parents=True, exist_ok=True)
    (project.root / ".pi/agents/half.md").write_text("---\nname: half\n---\n\nBody.\n")

    found = project.module.discovery.scan(project.root, user_home=project.root / "nohome")
    assert found == []


def test_scan_reads_user_agents_when_the_project_declares_none(project):
    home = project.root / "home"
    write_agent(home / ".pi/agent/agents/helper.md", "helper", "Helps out.")

    found = project.module.discovery.scan(project.root, user_home=home)
    assert [c.name for c in found] == ["helper"]
    assert found[0].scope == "user"


def test_choose_puts_a_declared_orchestrator_first(project):
    discovery = project.module.discovery
    candidates = [
        discovery.Candidate("builder", "builder", "Implements.", "pi", "project", "p"),
        discovery.Candidate("lead", "lead", "Runs the team.", "pi", "project", "p"),
    ]
    tabs = discovery.choose(candidates)
    assert tabs[0] == {"key": "orchestrator", "name": "Orchestrator",
                       "role": "Runs the team."}


def test_choose_synthesises_an_orchestrator_when_none_is_declared(project):
    tabs = project.module.discovery.choose([])
    assert tabs == [project.module.discovery.DEFAULT_ORCHESTRATOR]


def test_choose_does_not_elect_an_agent_that_merely_mentions_lead(project):
    """Real case: "Indexes lead sources" must not beat "Job-search orchestrator".

    Neither name states a role, so only the descriptions can decide.
    """
    discovery = project.module.discovery
    candidates = [
        discovery.Candidate("job_scout", "job-scout",
                            "Indexes lead sources (job fairs, portals).",
                            "pi", "project", "p"),
        discovery.Candidate("job_triage", "job-triage",
                            "Job-search orchestrator. Owns triage.",
                            "pi", "project", "p"),
    ]
    assert discovery.orchestrator_score(candidates[0]) == 0
    assert discovery.orchestrator_score(candidates[1]) == 1
    assert [tab["name"] for tab in discovery.choose(candidates)] == ["Orchestrator", "Scout"]


def test_choose_prefers_a_name_that_states_the_role(project):
    discovery = project.module.discovery
    candidates = [
        discovery.Candidate("helper", "helper", "Says it coordinates things.",
                            "pi", "project", "p"),
        discovery.Candidate("lead", "lead", "Runs the team.", "pi", "project", "p"),
    ]
    tabs = discovery.choose(candidates)
    assert tabs[0] == {"key": "orchestrator", "name": "Orchestrator",
                       "role": "Runs the team."}


def test_role_name_strips_the_project_namespace_and_seniority(project):
    role_name = project.module.discovery.role_name
    assert role_name("job-scout", {"job"}) == "Scout"
    assert role_name("Senior Orchestrator") == "Orchestrator"
    assert role_name("Porteador Implementer") == "Porteador Implementer"
    # Seniority alone is still the only name there is.
    assert role_name("job-senior", {"job"}) == "Senior"
    # Stripping the prefix would leave nothing but a digit.
    assert role_name("Worker 1", {"worker"}) == "Worker 1"


def test_repeated_prefixes_are_discovered_not_assumed(project):
    prefixes = project.module.discovery.repeated_prefixes
    assert prefixes(["job-scout", "job-auditor"]) == {"job"}
    assert prefixes(["scout", "auditor"]) == set()
    assert prefixes(["Scout"]) == set()
    # Families are per token: one prefixed family does not hide the others.
    assert prefixes(["job-scout", "job-auditor", "repro"]) == {"job"}


def test_choose_names_roles_not_the_project_prefix(project):
    discovery = project.module.discovery
    candidates = [
        discovery.Candidate("job_senior", "job-senior", "Job-search orchestrator.",
                            "pi", "project", "p"),
        discovery.Candidate("job_scout", "job-scout", "Indexes sources.",
                            "pi", "project", "p"),
        discovery.Candidate("job_auditor", "job-auditor", "Audits state.",
                            "pi", "project", "p"),
    ]
    assert [(tab["key"], tab["name"]) for tab in discovery.choose(candidates)] == [
        ("orchestrator", "Orchestrator"), ("scout", "Scout"), ("auditor", "Auditor"),
    ]


def test_choose_caps_tabs_and_keeps_keys_unique(project):
    discovery = project.module.discovery
    candidates = [
        discovery.Candidate("dup", "dup", f"Role {i}", "pi", "project", "p")
        for i in range(8)
    ]
    tabs = discovery.choose(candidates, max_tabs=3)
    assert len(tabs) == 3
    assert len({tab["key"] for tab in tabs}) == 3


# --- the terminal pid -------------------------------------------------------


def test_terminal_pid_is_none_for_an_unknown_terminal(project):
    assert project.module.herdr.terminal_pid("t99") is None


def test_terminal_pid_is_none_without_herdr_core(project, monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(project.module.herdr.subprocess, "run", missing)
    assert project.module.herdr.terminal_pid("t01") is None


# --- the handoff document ---------------------------------------------------


def test_a_complete_handoff_is_valid(project):
    assert project.module.handoff.validate_handoff(valid_handoff()) == []


def test_a_missing_field_is_reported(project):
    data = valid_handoff()
    del data["objective"]
    problems = project.module.handoff.validate_handoff(data)
    assert any("objective" in problem for problem in problems)


def test_an_unknown_schema_version_is_rejected(project):
    problems = project.module.handoff.validate_handoff(valid_handoff(schema_version=2))
    assert any("schema_version" in problem for problem in problems)


def test_a_handoff_schema_version_torcha_does_not_know_is_refused_by_name(project):
    """S3: the sentence says which version arrived, not only that it is wrong."""
    problems = project.module.handoff.validate_handoff(valid_handoff(schema_version=3))

    assert problems[0] == ("schema_version 3 is not one this torcha reads: "
                           "it reads schema 1")


def test_a_handoff_without_a_schema_version_is_still_refused(project):
    """PRESERVE: 0.5.0 wrote the field, so an absent one is broken, not older."""
    data = valid_handoff()
    del data["schema_version"]

    problems = project.module.handoff.validate_handoff(data)

    assert len(problems) == 1
    assert "schema_version" in problems[0] and "missing" in problems[0]


def test_an_unknown_status_is_rejected(project):
    problems = project.module.handoff.validate_handoff(valid_handoff(status="done"))
    assert any("status" in problem for problem in problems)


def test_git_head_must_be_a_sha(project):
    data = valid_handoff(git={"branch": "main", "head": "not-a-sha",
                              "status_summary": "clean"})
    problems = project.module.handoff.validate_handoff(data)
    assert any("git.head" in problem for problem in problems)


def test_a_non_uuid_handoff_id_is_rejected(project):
    problems = project.module.handoff.validate_handoff(valid_handoff(handoff_id="x"))
    assert any("handoff_id" in problem for problem in problems)


def test_a_bad_created_at_is_rejected(project):
    problems = project.module.handoff.validate_handoff(
        valid_handoff(created_at="ayer"))
    assert any("created_at" in problem for problem in problems)


def test_files_touched_needs_a_reason(project):
    problems = project.module.handoff.validate_handoff(
        valid_handoff(files_touched=[{"path": "a.py"}]))
    assert any("reason" in problem for problem in problems)


def test_a_credential_is_refused(project):
    token = "ghp_" + "a" * 30
    problems = project.module.handoff.validate_handoff(
        valid_handoff(current_state=f"deployed with {token}"))
    assert any("credential" in problem for problem in problems)


def test_a_project_mismatch_is_reported(project):
    problems = project.module.handoff.validate_handoff(valid_handoff(),
                                                       project_name="other")
    assert any("project" in problem for problem in problems)


# --- not replacing the session that invokes you ------------------------------


def test_runs_inside_detects_the_invoking_session(project, monkeypatch):
    herdr = project.module.herdr
    monkeypatch.setattr(herdr, "terminal_pid", lambda terminal: 500)
    monkeypatch.setattr(herdr, "_parent_pid",
                        lambda pid: 500 if pid == os.getpid() else 0)
    assert herdr.runs_inside("t1") is True


def test_runs_inside_is_false_for_a_foreign_session(project, monkeypatch):
    herdr = project.module.herdr
    monkeypatch.setattr(herdr, "terminal_pid", lambda terminal: 500)
    monkeypatch.setattr(herdr, "_parent_pid", lambda pid: 1)
    assert herdr.runs_inside("t1") is False


def test_runs_inside_is_false_without_a_foreground_pid(project, monkeypatch):
    herdr = project.module.herdr
    monkeypatch.setattr(herdr, "terminal_pid", lambda terminal: None)
    assert herdr.runs_inside("t1") is False


# --- instructions and launch safety ----------------------------------------


def test_instructions_accepts_a_list_of_bullets(project):
    (project.root / ".torcha/agents.json").write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "tabs": [{"key": "orchestrator", "name": "Orquestador",
                  "role": "Coordinates.", "instructions": ["- one", "- two"]}]}))

    config = project.module.load_config()
    assert config["tabs"][0]["instructions"] == "- one\n- two"


def test_instructions_rejects_a_shape_it_cannot_use(project):
    (project.root / ".torcha/agents.json").write_text(json.dumps({
        "pi": {"executable": "pi", "bootstrap": "greet"},
        "tabs": [{"key": "orchestrator", "name": "Orquestador",
                  "role": "Coordinates.", "instructions": 42}]}))

    with pytest.raises(project.module.TorchaError, match="instructions"):
        project.module.load_config()


# --- who writes a handoff, and where it lands -------------------------------


def test_two_authors_get_their_own_directory_and_the_author_is_in_the_document(
        project, monkeypatch, capsys):
    """S2: the path, the UTC name, the deterministic slug and the optional field."""
    handoff = project.module.handoff
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    fill_on_send(project, monkeypatch)
    pinned_repository(project, monkeypatch)
    no_author_anywhere(project, monkeypatch)
    role_dir = project.root / ".torcha" / "handoffs" / "orchestrator"

    monkeypatch.setenv("TORCHA_AUTHOR", "Ana Núñez")
    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  timeout=0.2,
                                                  interval=0.01) == 0
    monkeypatch.setenv("TORCHA_AUTHOR", "Luis Gómez")
    assert project.module.handoff_command.prepare(role="orchestrator",
                                                  force=True, timeout=0.2,
                                                  interval=0.01) == 0

    documents = handoff_documents_on_disk(project)
    assert sorted(path.parent.name for path in documents) \
        == ["ana-núñez", "luis-gómez"]
    for path in documents:
        assert path.parent.parent == role_dir          # role/<slug>/<name>.json
        assert re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{8}\.json", path.name), path.name
        data = json.loads(path.read_text())
        assert data["author"] in ("Ana Núñez", "Luis Gómez")
        assert path.name.endswith("-" + data["handoff_id"][:8] + ".json")
        # The stamp is the write in UTC, not this machine's clock.
        stamp = datetime.strptime(path.name[:16], "%Y%m%dT%H%M%SZ")
        created = datetime.fromisoformat(data["created_at"])
        assert abs((created - stamp.replace(tzinfo=timezone.utc)).total_seconds()) < 120

    # The slug: lowercase, every run of anything else a single hyphen, trimmed.
    assert handoff.author_slug("  Ana   Núñez!! ") == "ana-núñez"
    assert handoff.author_slug("a.b/c_d") == "a-b-c-d"
    # The field is optional: a document written before it still validates.
    assert "author" not in valid_handoff()
    assert handoff.validate_handoff(valid_handoff()) == []
    # Present and empty is a mistake, not a shape.
    assert handoff.validate_handoff(valid_handoff(author="")) != []


def test_readers_find_a_flat_legacy_document_and_a_nested_new_one(
        project, monkeypatch, capsys):
    """S2: both readers walk the role directory, so both layouts are found."""
    handoff = project.module.handoff
    handoff_command = project.module.handoff_command
    handoff_registry(project)
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=500)])
    pinned_repository(project, monkeypatch)
    no_author_anywhere(project, monkeypatch)      # reading never needs an author
    now = time.time()
    legacy = reusable_handoff(
        project, minutes=300, mtime=now - 3600,
        handoff_id="22222222-2222-4222-8222-222222222222")
    nested = nested_handoff(
        project, minutes=5, mtime=now, head=HEAD,
        handoff_id="33333333-3333-4333-8333-333333333333")
    legacy_before = legacy.read_text()

    # The flat document written before authors existed validates without one.
    assert "author" not in json.loads(legacy_before)
    assert handoff.validate_handoff(json.loads(legacy_before)) == []

    # Both readers order the two layouts by modification time, as before.
    assert handoff.newest_handoff("orchestrator") == nested
    assert handoff_command._prepared_documents("orchestrator") == [nested, legacy]

    # A role whose only document is flat is still found.
    only_flat = reusable_handoff(
        project, role="worker_1", minutes=10,
        handoff_id="44444444-4444-4444-8444-444444444444")
    assert handoff.newest_handoff("worker_1") == only_flat

    # --use-existing reuses the nested one through the same recursive lookup.
    sent = record_sends(project, monkeypatch)
    assert handoff_command.swap(role="orchestrator",
                                use_existing=True, timeout=0.2,
                                interval=0.01) == 0

    out = capsys.readouterr().out
    assert handoff_asks(sent) == []
    assert len(sent) == 1 and sent[0].startswith("orchestrator handed off: ")
    assert "reusing the handoff written 5m ago" in out
    assert nested.name in out
    assert json.loads(nested.read_text())["status"] == "consumed"
    assert legacy.read_text() == legacy_before


# --- live workspace: renamed tabs that already run an agent -----------------


def test_is_renamed_treats_numeric_names_as_untouched(project):
    is_renamed = project.module.live.is_renamed
    assert is_renamed("1") is False
    assert is_renamed("12") is False
    assert is_renamed("") is False
    assert is_renamed(None) is False
    assert is_renamed("Scout") is True
    assert is_renamed("Worker 1") is True


def test_match_tab_needs_every_word_of_the_tab_name(project):
    match_tab = project.module.live.match_tab
    candidates = declared_pair(project)
    assert match_tab("Scout", candidates).key == "job_scout"
    assert match_tab("Senior Orchestrator", candidates).key == "job_senior"
    assert match_tab("Revisor", candidates) is None


def test_inspect_space_classifies_renamed_tabs_with_agents(project):
    candidates = declared_pair(project)
    tabs = project.module.live.inspect_space(live_space(str(project.root)), candidates)

    assert [tab.renamed for tab in tabs] == [True, True, False]
    assert [tab.claims_agent for tab in tabs] == [True, True, False]
    assert tabs[0].candidate.key == "job_senior"
    assert tabs[1].candidate.key == "job_scout"
    assert tabs[2].candidate is None
    assert tabs[1].status == "working"


def test_inspect_space_does_not_match_an_untouched_numeric_tab(project):
    """A tab named "1" would otherwise match a role called "worker-1"."""
    discovery = project.module.discovery
    candidates = [discovery.Candidate("worker_1", "worker-1", "Implements changes.",
                                      "pi", "project", "p")]
    space = {"id": "sp01", "folder": "/x", "tabs": [
        {"id": "tb1", "name": "1", "active": True,
         "terminals": [{"terminal": "t1", "pane": "p1", "app": "pi",
                        "status": "idle"}]},
    ]}

    tabs = project.module.live.inspect_space(space, candidates)
    assert tabs[0].renamed is False
    assert tabs[0].candidate is None


def test_proposal_from_live_is_empty_without_renamed_tabs(project):
    space = {"id": "sp01", "folder": "/x", "tabs": [
        {"id": "tb1", "name": "1", "active": True,
         "terminals": [{"terminal": "t1", "pane": "p1", "app": "pi",
                        "status": "idle"}]},
    ]}
    tabs = project.module.live.inspect_space(space, [])
    assert project.module.live.proposal_from_live(tabs) == []


def test_proposal_from_live_marks_roles_nobody_declared(project):
    space = {"id": "sp01", "folder": "/x", "tabs": [
        {"id": "tb1", "name": "Orchestrator", "active": True,
         "terminals": [{"terminal": "t1", "pane": "p1", "app": "pi",
                        "status": "idle"}]},
        {"id": "tb2", "name": "Revisor", "active": False,
         "terminals": [{"terminal": "t2", "pane": "p2", "app": None,
                        "status": None}]},
    ]}
    live = project.module.live
    proposal = live.proposal_from_live(live.inspect_space(space, []))
    assert [tab["key"] for tab in proposal] == ["orchestrator", "revisor"]
    assert proposal[1]["role"] == live.UNDECLARED_ROLE


# --- one run, one answer about the process tree -----------------------------


def test_one_run_asks_each_parent_pid_once(project, monkeypatch):
    """A ppid cannot change while the command runs, so asking it twice buys nothing.

    One `init()` identifies its own terminal several times -- the proposal, the
    interview and the report at the end -- and each of those walked the chain
    with one `ps` per ancestor: the same pids, the same answers, one process a
    piece. The walk is not cached across runs (a command is one process), so
    this asserts it is not repeated inside one.
    """
    parents, _ = what_one_init_asks(project, monkeypatch)

    assert parents, "the run did not walk its parent chain at all"
    assert len(parents) == len(set(parents)), parents


def test_one_run_looks_its_own_terminal_up_once(project, monkeypatch):
    """The listing behind that lookup is a process too, and it answers the same."""
    _, asks = what_one_init_asks(project, monkeypatch)

    assert [ask for ask in asks if ask == ["ls"]]
    assert len([ask for ask in asks if ask == ["ls"]]) == 1


def test_a_new_run_asks_the_tree_again(project, tmp_path, monkeypatch):
    """A command is one process, and the next one inherits no answer from it.

    A workspace can move between runs: a terminal recorded in one would make the
    next command report a window that is no longer there. Two real commands, two
    processes of their own, each walking the chain: `ps` counts the walks here
    instead of the suite's own parent tree, so the count is what the runs asked.
    """
    counting = tmp_path / "counting-ps"
    counting.mkdir()
    walked = tmp_path / "ps.log"
    fake = counting / "ps"
    fake.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$PS_LOG"\necho 1\n')
    fake.chmod(0o755)
    monkeypatch.setenv("PS_LOG", str(walked))

    space = team_space(str(project.root))
    # A named tab nobody declared: naming it costs the walk that identifies the
    # tab this command runs in, which is the one the two runs must not share.
    space["tabs"].append(role_tab(9, "Coach", str(project.root)))
    project.state.write_text(json.dumps({"spaces": [space], "calls": []}))
    # The team the fixture declares, adopted: the command is green on it, so a
    # non-zero exit here would be about the run and not about the workspace.
    write_registry(project, tabs={
        tab["key"]: {"name": tab["name"], "tab_id": "tb-%02d" % number,
                     "terminal_id": "t-%02d" % number,
                     "pane_id": "p-%02d" % number}
        for number, tab in enumerate(TABS, start=1)})
    path = os.pathsep.join([str(counting), str(project.bin_dir),
                            os.environ["PATH"]])

    for _ in range(2):
        assert run_cli(project, "status", path=path).returncode == 0

    assert len(walked.read_text().splitlines()) == 2


# --- the main session -------------------------------------------------------


def test_designate_orchestrator_by_its_name(project):
    module = project.module
    tabs = [make_tab(module, "Orquestador"), make_tab(module, "Worker 1")]
    assert module.live.designate_orchestrator(tabs).name == "Orquestador"


def test_designate_orchestrator_falls_back_to_the_only_live_agent(project):
    module = project.module
    tabs = [make_tab(module, "Alice", app="pi"), make_tab(module, "Bob")]
    assert module.live.designate_orchestrator(tabs).name == "Alice"


def test_designate_orchestrator_refuses_to_guess_between_two_agents(project):
    module = project.module
    tabs = [make_tab(module, "Alice", app="pi"), make_tab(module, "Bob", app="pi")]
    assert module.live.designate_orchestrator(tabs) is None


def test_designate_orchestrator_prefers_a_stated_name_over_the_only_agent(project):
    module = project.module
    tabs = [make_tab(module, "Orchestrator"), make_tab(module, "Worker", app="pi")]
    assert module.live.designate_orchestrator(tabs).name == "Orchestrator"


# --- the schema versions the files carry -----------------------------------


def test_the_config_is_written_with_the_schema_version_it_is_read_with(project):
    """S1: agents.json says which shape it is, written by the tool that reads it."""
    (project.root / ".torcha" / "agents.json").unlink()

    assert project.module.init() == 0

    text = (project.root / ".torcha" / "agents.json").read_text()
    assert '"schema": 1' in text
    assert json.loads(text)["schema"] == 1
    assert project.module.load_config()["schema"] == 1


def test_a_config_without_a_schema_version_is_read_as_version_one(project):
    """L3: a file written by 0.5.0 had no field to declare, and it is version 1."""
    written = json.loads((project.root / ".torcha/agents.json").read_text())
    assert "schema" not in written
    write_registry(project)

    assert project.module.load_config()["schema"] == 1
    # Y el comando que la lee no la rechaza por el campo que no está.
    result = run_cli(project, "status")
    assert "schema" not in result.stderr


@pytest.mark.parametrize("value,shown", [(2, "2"), (0, "0"), ("1", "'1'"),
                                          (True, "True")])
def test_a_config_schema_version_torcha_does_not_know_is_refused_by_name(
        project, value, shown):
    """S3: the refusal says which version arrived, not just that it is wrong."""
    (project.root / ".torcha" / "agents.json").write_text(json.dumps({
        "schema": value,
        "pi": {"executable": "pi", "bootstrap": "greet"}, "tabs": TABS}))

    with pytest.raises(project.module.TorchaError) as refused:
        project.module.load_config()

    assert str(refused.value) == (
        f"agents.json declares schema {shown}, and this torcha reads schema 1.")


def test_a_command_refuses_the_config_schema_version_it_does_not_know(project):
    """S3 through the command line: the version that arrived is on stderr."""
    (project.root / ".torcha" / "agents.json").write_text(json.dumps({
        "schema": 7,
        "pi": {"executable": "pi", "bootstrap": "greet"}, "tabs": TABS}))
    # A registry it can read, so the refusal is the configuration's and not the
    # first source the command tries.
    write_registry(project, tabs={})

    result = run_cli(project, "status")

    assert result.returncode == 1, result.stdout
    assert "agents.json declares schema 7" in result.stderr
    assert "Traceback" not in result.stderr


def test_the_registry_no_longer_writes_a_version_nobody_reads(project):
    """L5: a version field torcha never reads claims a compatibility it does not make."""
    (project.root / ".torcha" / "agents.json").unlink()

    assert project.module.init() == 0

    registry = project.registry()
    assert "version" not in registry
    assert registry["status"] == "ready"


def test_the_registry_no_longer_records_the_app_claim(project):
    """L11's deferred schema change: `app` is a claim nothing decides on (S6).

    The registry recorded the executable a tab was launched with. Since the
    verdict reads the terminal's foreground, that field was a recorded claim
    that decided nothing -- a fact a later reader would believe. `init` is the
    writer a suite can drive end to end, so it is the one pinned here by
    behaviour; the source pin below covers the rest.
    """
    assert project.module.init() == 0

    registry = project.registry()
    assert registry["status"] == "ready"
    for tab in TABS:
        assert "app" not in registry["herdr"]["tabs"][tab["key"]]


def test_no_registry_write_mentions_the_app_claim():
    """Every writer of the registry stopped saying `app` at all.

    The template every run seeds, `start`'s recreate path and the swap's clears
    and write are paths a cheap test cannot drive to each branch, so the pin is
    the source: three writer modules that carry no mention of the claim, and
    `init` -- which also builds a live payload -- named line by line. One of its
    mentions reads the live listing for the interview, one reports a live tab in
    the run's own JSON, and one prints the tab in the `--discover` report;
    neither writes the registry.
    """
    for relative in ("registry.py", "commands/start.py", "commands/handoff.py"):
        text = (SRC_DIR / "torcha" / relative).read_text(encoding="utf-8")
        assert '"app"' not in text, relative

    mentions = [line.strip() for line in
                (SRC_DIR / "torcha" / "commands" / "init.py")
                .read_text(encoding="utf-8").splitlines()
                if '"app"' in line]
    assert mentions == ['if not entry.get("renamed") and entry.get("app")',
                        '"app": item["tab"].app,',
                        'if tab["app"]:'], mentions


# --- the command line reference --------------------------------------------


def test_every_option_and_subcommand_is_in_the_documented_contract():
    parsed = parsers_from_the_cli()
    documented = documented_sections()
    bodies = dict(documented)
    order = [path for path, _ in documented]
    expected = [path for path, _ in parsed]

    problems = []
    for path, parser in parsed:
        body = bodies.get(path)
        if body is None:
            problems.append(f"{path}: the parser defines it and docs/cli.md "
                            "has no section for it")
            continue
        names = interface_of(parser)
        written = documented_names(body)
        for name in names:
            if name not in written:
                problems.append(f"{path}: {name!r} is an option of the parser "
                                "and docs/cli.md does not document it")
        for name in written:
            if name not in names:
                problems.append(f"{path}: docs/cli.md documents {name!r} and "
                                "the parser does not define it")
        usage = documented_usage(body)
        real = " ".join(parser.format_usage().split())
        if usage != real:
            problems.append(f"{path}: docs/cli.md states the usage as "
                            f"{usage!r} and the parser prints {real!r}")
    for path in order:
        if path not in expected:
            problems.append(f"docs/cli.md documents {path!r}, which the "
                            "parsers do not define")
    if order != expected:
        problems.append("docs/cli.md documents the commands in this order: "
                        f"{order}; the top-level help lists them as {expected}")

    assert not problems, "\n".join(problems)


# --- los payloads de json.md ------------------------------------------------

DOCTOR_SECTION = "## `torcha doctor --json`"


def _doctor_documented_checks():
    """The check list and the `total` docs/json.md claims for `check --json`."""
    body = (REPO_ROOT / "docs" / "json.md").read_text(encoding="utf-8")
    start = body.index(DOCTOR_SECTION) + len(DOCTOR_SECTION)
    rest = body[start:]
    end = rest.find("\n## ")
    section = rest if end < 0 else rest[:end]
    row = next(line for line in section.splitlines()
               if line.startswith("| `checks` | array of object |"))
    # The row opens with the field name in backticks; the rest are the checks.
    names = re.findall(r"`([^`]+)`", row)[1:]
    total_row = next(line for line in section.splitlines()
                     if line.startswith("| `summary` | object |"))
    found = re.search(r"always (\d+)", total_row)
    assert found, "the summary row of docs/json.md no longer states a total"
    claimed = int(found.group(1))
    return names, claimed, section


def test_the_doctor_payload_is_the_list_the_reference_prints(project, capsys):
    """S4.1: the check list and the total, from the code and from json.md.

    `docs/json.md` was the one payload nothing compared against the code: it
    described 12 checks while the command printed 13, and `memory` was missing
    from both the list and the example. This test is what turns that sentence
    about "no test would notice a rename" into a promise the suite keeps.
    """
    documented, claimed, section = _doctor_documented_checks()

    assert project.module.doctor(as_json=True) == 0
    payload = json.loads(capsys.readouterr().out)
    printed = [check["name"] for check in payload["checks"]]

    assert printed == documented, (
        "docs/json.md lists the checks as " + repr(documented)
        + " and check prints " + repr(printed))
    assert payload["summary"]["total"] == len(printed)
    assert claimed == len(printed), (
        f"docs/json.md states `total` is {claimed} and check prints {len(printed)}")

    examples = re.findall(r'"total": (\d+)', section)
    assert examples, "the check example in docs/json.md lost its summary"
    assert int(examples[-1]) == len(printed), (
        "the example payload in docs/json.md states a different total")


def test_the_readme_status_names_every_command_the_parser_has():
    """S4.2: `migrate` existed and the Status section did not name it."""
    commands = []
    for path, _parser in parsers_from_the_cli():
        parts = path.split()
        if len(parts) < 2:
            continue  # the top-level parser names no command of its own
        name = parts[1]
        if name not in commands:
            commands.append(name)

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("## Status", 1)[1].split("\n## ", 1)[0]
    missing = [name for name in commands if f"`{name}`" not in section]

    assert not missing, (
        "the README's Status section does not name these commands: "
        + ", ".join(missing))


def test_the_readme_status_lists_the_commands_in_help_order():
    """S4.2 (order): the Status list follows `torcha --help`, not a memory of it."""
    order = []
    for path, _parser in parsers_from_the_cli():
        parts = path.split()
        if len(parts) > 1 and parts[1] not in order:
            order.append(parts[1])
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("## Status", 1)[1].split("\n## ", 1)[0]
    listed = re.findall(r"`([a-z]+)`", section.split("exist", 1)[0])
    assert listed == order, (listed, order)


# --- el paquete -------------------------------------------------------------


def test_the_wheel_carries_the_files_a_launch_depends_on(tmp_path):
    """Cada arranque pasa `--skill <paquete>/skills/...`: si no viaja, no arranca.

    El modo editable lee el árbol de fuentes y esconde el fallo; esto construye
    el paquete de verdad y mira dentro.
    """
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not installed: a wheel cannot be built here")

    result = subprocess.run([uv, "build", "--wheel", "--out-dir", str(tmp_path), "."],
                            cwd=str(REPO_ROOT), capture_output=True, text=True)
    assert result.returncode == 0, result.stderr

    wheel = next(tmp_path.glob("*.whl"))
    names = set(zipfile.ZipFile(wheel).namelist())
    for expected in ("torcha/skills/torcha/SKILL.md",
                     "torcha/skills/setup/SKILL.md",
                     "torcha/templates/software-team.json"):
        assert expected in names, f"{expected} is missing from the wheel"


def test_two_handoffs_written_at_the_same_instant_have_a_stable_winner(
        project, monkeypatch):
    """El "más reciente" no puede depender del orden del sistema de ficheros.

    Dos documentos con la misma marca de tiempo eligen siempre el mismo, aquí y
    en cualquier versión de Python: el nombre desempata. El orden del glob se
    fuerza —el que devuelve este sistema no significa nada—, así que un
    desempate que solo mire la marca falla aquí, no solo en otra máquina.
    """
    directory = project.root / ".torcha" / "handoffs" / "orchestrator"
    directory.mkdir(parents=True)
    for name in ("zzz.json", "aaa.json"):
        path = directory / name
        path.write_text(json.dumps({"status": "prepared", "objective": name}))
        os.utime(path, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    force_glob_order(monkeypatch, directory, ["aaa.json", "zzz.json"])

    chosen = project.module.handoff.newest_handoff("orchestrator")

    assert chosen is not None and chosen.name == "zzz.json"



def test_each_shipped_skill_states_the_rules_it_was_written_for(project):
    """Contract lint on the two skills that ship, and nothing more.

    These are greps on Markdown: they prove the rule survives an edit, not that
    an agent obeys it. One test per file, with the rules that have been broken in
    the field, instead of a dozen assertions scattered across tests that look
    behavioural and are not.
    """
    setup = " ".join(project.module.init_module.SETUP_SKILL.read_text(
        encoding="utf-8").split())
    for rule in ("Ask only the roles the prompt marks as pending",
                 "never ask it again and never rewrite it",
                 "One question at a time"):
        assert rule in setup, f"the setup skill stopped saying: {rule}"
    assert "Ask every agent in the list" not in setup

    argv = project.module.pi_argv({"pi": {"executable": "pi", "bootstrap": "greet"}},
                                  {"key": "orchestrator"}, "abc")
    team = " ".join(Path(argv[2]).read_text(encoding="utf-8").split())
    for rule in ("Write one only when you are asked to",
                 "mean Engram, not a handoff",
                 "Write a handoff nobody asked for",
                 "Say what you saw"):
        assert rule in team, f"the team skill stopped saying: {rule}"


def test_the_repository_does_not_track_a_runtime_data_directory():
    """El repo es la herramienta, no un proyecto adoptado.

    Esta comprobación habría fallado en el commit del renombrado: el barrido
    cambió las reglas del `.gitignore` de `.agentorch/` a `.torcha/` y el mismo
    commit, con `git add -A`, publicó el estado de máquina.
    """
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is not available")

    tracked = subprocess.run([git, "ls-files"], cwd=str(REPO_ROOT),
                             capture_output=True, text=True, check=True).stdout
    offenders = [line for line in tracked.splitlines()
                 if line.startswith((".torcha/", ".agentorch/"))]
    assert offenders == [], f"runtime state is tracked: {offenders}"


# --- preflight: an interview only where it can answer ----------------------


def test_doctor_reports_hc_and_the_credentials_pi_can_use(project, monkeypatch,
                                                          capsys):
    """S1: `hc` is a launch need, and so is a credential Pi will answer for.

    The credentials check asks Pi one provider at a time: a bare
    `pi auth check` is refused by Pi itself, so it can never be the question.
    """
    monkeypatch.setattr(project.module.doctor_module, "which",
                        lambda name: "/usr/bin/" + name)

    # No stored credential: a warning that names the command that fixes it.
    project.forget_credentials()
    assert project.module.doctor(as_json=True) == 0      # warn, not fail
    missing = next(check for check in json.loads(capsys.readouterr().out)["checks"]
                   if check["name"] == "credentials")
    assert missing["state"] == "warn"
    assert "pi auth login <provider>" in missing["detail"]
    payload = json.loads(capsys.readouterr().out or '{"summary": {}}')

    # A credential Pi refuses to use is a different warning.
    project.store_credentials({"anthropic": 1})
    assert project.module.doctor(as_json=True) == 0
    payload = json.loads(capsys.readouterr().out)
    expired = next(check for check in payload["checks"]
                   if check["name"] == "credentials")
    assert expired["state"] == "warn"
    assert "not ready" in expired["detail"]
    assert "pi auth login anthropic" in expired["detail"]
    assert expired["detail"] != missing["detail"]

    # A ready provider is reported by name, and the check passes.
    project.store_credentials({"anthropic": 0})
    assert project.module.doctor(as_json=True) == 0
    payload = json.loads(capsys.readouterr().out)
    ready = next(check for check in payload["checks"]
                 if check["name"] == "credentials")
    assert ready["state"] == "ok"
    assert "anthropic" in ready["detail"]

    # `hc` is its own check, and a missing one fails the run.
    monkeypatch.setattr(project.module.doctor_module, "which",
                        lambda name: None if name == "hc" else "/usr/bin/" + name)
    assert project.module.doctor(as_json=True) == 1
    payload = json.loads(capsys.readouterr().out)
    assert "hc" in payload["summary"]["failures"]
    hc = next(check for check in payload["checks"] if check["name"] == "hc")
    assert hc["detail"] == "not on PATH"
    assert "herdr-core" in payload["summary"]["failures"]

    # Pi was never asked without a provider, and never without --no-refresh.
    asked = [call for call in project.preflight_calls
             if call[:3] == ["pi", "auth", "check"]]
    assert asked
    for call in asked:
        assert "--provider" in call
        assert "--no-refresh" in call


# --- memory: whether Pi can answer `mem_search` ----------------------------


def test_doctor_reports_whether_pi_is_wired_to_engram(project, monkeypatch,
                                                      capsys):
    """S1: three layers, one check, and the daemon is never asked.

    `engram` on PATH is not enough: what gives the agent the tools is the
    declaration in `mcp.json`, so the check is ok only when that file names it.
    """
    monkeypatch.setattr(project.module.doctor_module, "which",
                        lambda name: "/usr/bin/" + name)

    # Wired: the declaration is reported, and the check is ok.
    assert project.module.doctor(as_json=True) == 0
    wired = memory_check(capsys)
    assert wired["state"] == "ok"
    assert str(project.mcp_file) in wired["detail"]
    assert "engram" in wired["detail"].casefold()

    # The binary without the declaration: Pi still has nothing to call.
    project.mcp_file.unlink()
    project.fake_binaries["engram"] = "/opt/engram/bin/engram"
    assert project.module.doctor(as_json=True) == 0      # warn, not fail
    installed = memory_check(capsys)
    assert installed["state"] == "warn"
    assert "engram setup pi" in installed["detail"]

    # Neither: both install routes are named, and the wiring step after either.
    project.fake_binaries.clear()
    assert project.module.doctor(as_json=True) == 0
    missing = memory_check(capsys)
    assert missing["state"] == "warn"
    assert "brew install gentleman-programming/tap/engram" in missing["detail"]
    assert ENGRAM_GO in missing["detail"]
    assert "engram setup pi" in missing["detail"]
    assert missing["detail"] != installed["detail"]

    # An installation outside PATH is named by ENGRAM_BIN, not guessed.
    monkeypatch.setenv(project.module.preflight.ENGRAM_BIN_ENV, "/snap/engram")
    assert project.module.doctor(as_json=True) == 0
    overridden = memory_check(capsys)
    assert overridden["state"] == "warn"
    assert "/snap/engram" in overridden["detail"]
    assert "engram setup pi" in overridden["detail"]

    # The daemon status is a command to name, never one to run here.
    assert [call for call in project.preflight_calls if call[1:] == ["ps"]] == []


def test_the_memory_check_and_the_offer_are_documented(project):
    """S5: the reference and the README say what the code now does."""
    sections = dict(documented_sections())

    check = sections["torcha doctor"]
    assert "memory" in check
    assert "mcp.json" in check
    assert "engram setup pi" in check
    assert "engram ps" in check
    assert "brew install gentleman-programming/tap/engram" in check
    assert ENGRAM_GO in check

    init_section = flat(sections["torcha init"])
    assert "No memory system is wired into Pi" in init_section
    assert MEMORY_PROMPT in init_section
    assert "Homebrew" in init_section
    assert "brew install gentleman-programming/tap/engram" in init_section

    readme = flat((REPO_ROOT / "README.md").read_text(encoding="utf-8"))
    assert "optional" in readme.casefold()
    assert "nothing survives between sessions" in readme
    assert "engram setup pi" in readme
    assert "brew install gentleman-programming/tap/engram" in readme
    assert ENGRAM_GO in readme


def test_a_broken_walk_does_not_freeze_the_terminal_for_the_run(project, monkeypatch):
    """L8: a failed ps is asked again, so one bad pid cannot decide the run."""
    herdr = project.module.herdr
    _fixed_hc(monkeypatch, herdr, str(project.root), os.getppid())
    real, seen = herdr._parent_pid, []

    def flaky(pid):
        seen.append(pid)
        return None if len(seen) == 1 else real(pid)

    monkeypatch.setattr(herdr, "_parent_pid", flaky)

    assert herdr.own_terminal() is None      # the walk broke before the match
    assert herdr._ancestors is None          # the walk is not remembered
    assert herdr.own_terminal() == "t-x"     # nor is the answer it produced


def test_the_declared_agents_limit_names_what_it_leaves_out(project, capsys):
    """S1: no cut is silent, whichever way the team was generated."""
    from types import SimpleNamespace
    candidates = [SimpleNamespace(name=f"Role {n}", role=f"Does {n}.")
                  for n in range(1, 13)]

    tabs = project.module.discovery.choose(candidates, max_tabs=10)

    assert len(tabs) == 10
    err = capsys.readouterr().err
    # Nadie gana la elección de orquestador con estos nombres, así que el
    # orquestador es sintético: 9 declarados entran y 3 se quedan fuera.
    assert ("The limit of 10 tabs leaves out 3 declared role(s): "
            "Role 10, Role 11, Role 12") in err
    assert "max_tabs" in err


def test_the_readme_installs_the_version_the_tree_declares():
    """Un enlace de instalación a otra versión es un 404 con buena prosa."""
    import re
    from support import REPO_ROOT

    readme = (REPO_ROOT / "README.md").read_text()
    urls = re.findall(r"releases/download/v(\d+\.\d+\.\d+)/(\S+\.whl)", readme)
    assert urls, "the README no longer offers a release to install"
    version = REPO_ROOT.joinpath("src/torcha/__init__.py").read_text()
    declared = re.search(r'__version__ = "(\d+\.\d+\.\d+)"', version)
    assert declared, "src/torcha/__init__.py no longer declares __version__"
    version = declared.group(1)
    for tagged, asset in urls:
        assert tagged == version, f"README installs v{tagged}, the tree is {version}"
        assert asset == f"torcha_cli-{version}-py3-none-any.whl", asset


REMOVED_COMMANDS = ("ls", "migrate", "discover", "templates", "recover",
                    "rename", "check", "save", "resume")

# Un subcomando retirado es un caso aparte: la línea no empieza por `torcha run`
# sino por `torcha handoff run`, así que la lista de verbos no lo ve. 0.8.0 retiró
# `handoff run` y esta guarda no podía cazarlo, que es justo lo que una guarda no
# puede permitirse.
REMOVED_SUBCOMMANDS = ("handoff run",)


def test_no_document_teaches_a_command_this_release_removed():
    """A release that removes a verb has to remove it from the documentation too.

    Prose may say a command used to exist — the README explains where `catch-up`
    came from, and the changelog is history. What must not exist is an
    instruction: a line that invokes one, in a document a human or an agent
    reads. This is the guard the surface fusions kept needing by hand.

    What this cannot see is a command named in the middle of a sentence. Judging
    that would mean reading intent out of prose, and a document that explains
    what used to exist is legitimate; the check is the line that starts with the
    invocation, which is the shape an instruction actually takes.
    """
    sources = [REPO_ROOT / "README.md", REPO_ROOT / "CONTRIBUTING.md",
               REPO_ROOT / "docs" / "cli.md", REPO_ROOT / "docs" / "json.md",
               REPO_ROOT / "src" / "torcha" / "skills" / "torcha" / "SKILL.md",
               REPO_ROOT / ".pi" / "skills" / "torcha" / "SKILL.md"]

    offenders = []
    for path in sources:
        if not path.is_file():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip().lstrip("$# ").strip()
            for command in REMOVED_COMMANDS + REMOVED_SUBCOMMANDS:
                invocation = f"torcha {command}"
                # El límite importa: `torcha ls-foo` no es `torcha ls`.
                if stripped == invocation or stripped.startswith(f"{invocation} "):
                    offenders.append(f"{path.relative_to(REPO_ROOT)}:{number}")
    assert offenders == [], offenders


# --- refusals: which command prints `ERROR:` -------------------------------


def test_only_the_commands_the_contract_names_print_the_error_prefix():
    """The exit-code promise is a property of the code, so both sides are pinned.

    `docs/cli.md` says two things a script depends on: every `TorchaError`
    reaches `main()` and prints `[torcha] ERROR:` whichever command raised it,
    and the commands named there add their own refusals in that form. The
    module set pins the second half to the code; a command that starts saying
    `ERROR:` on its own, or stops, changes what the sentence promises — the kind
    of drift no other test would notice, because both halves stay green alone.
    """
    commands = REPO_ROOT / "src" / "torcha" / "commands"
    users = {path.stem for path in commands.glob("*.py")
             if re.search(r"^from \.\.output import .*\berror\b",
                          path.read_text(encoding="utf-8"), re.M)}

    assert users == {"handoff", "init", "memory"}, sorted(users)

    contract = " ".join((REPO_ROOT / "docs" / "cli.md")
                        .read_text(encoding="utf-8").split())
    assert ("Every `TorchaError` raised anywhere is caught once in `main()` and "
            "printed as `[torcha] ERROR: <reason>`, whichever command raised it") \
        in contract
    assert ("`handoff prepare`, `handoff request`, `handoff swap`, "
            "`handoff validate`, `handoff catch-up`, `init` and "
            "`memory` print their own refusals") in contract
