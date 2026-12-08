# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The inspection surface: the model, the page and the loopback server."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

from support import (HEAD, SESSION, nested_handoff, one_role, seed_bootstrap_file,
                     valid_handoff, write_registry)


@pytest.fixture
def model_module(project):
    """The model module, imported after the fixture configured the project."""
    import torcha.inspect as module
    return module


def roles_of(model):
    return {role["key"]: role for role in model["roles"]}


# --- the model ---------------------------------------------------------------


def test_the_model_lists_every_declared_role_with_its_text(project, model_module):
    model = model_module.build()

    assert [role["key"] for role in model["roles"]] == [
        "orchestrator", "worker_1", "worker_2", "worker_3", "worker_4"]
    orchestrator = roles_of(model)["orchestrator"]
    assert orchestrator["name"] == "Orquestador"
    assert orchestrator["role"] == "Coordina."
    assert orchestrator["instructions"] == "- Reparte el trabajo."


def test_the_model_carries_the_project_the_limits_and_the_repository(project,
                                                                    model_module):
    model = model_module.build()

    assert model["schema"] == 1
    assert model["project"] == {"name": "proj",
                                "path": str(project.module.paths.PROJECT_DIR)}
    assert model["config"] == {"path": ".torcha/agents.json", "schema": 1,
                               "max_tabs": 10, "max_handoffs": 5,
                               "pi": {"executable": "pi", "bootstrap": "greet"}}
    import torcha.git as git
    assert model["repository"]["head"] == git.repo_head()
    assert model["repository"]["error"] is None


def test_a_role_the_registry_records_is_verdicted_by_the_live_workspace(project,
                                                                       model_module):
    one_role(project, session_id=SESSION)

    model = model_module.build()
    orchestrator = roles_of(model)["orchestrator"]

    assert model["live"] == {"available": True, "error": None}
    assert orchestrator["state"] == "alive"
    assert orchestrator["detail"] == "pid 500"
    assert orchestrator["registry"]["session_id"] == SESSION
    assert orchestrator["registry"]["tab_id"] == "tb1"
    assert orchestrator["registry"]["terminal_id"] == "t1"


def test_a_declared_role_the_registry_does_not_record_is_not_adopted(project,
                                                                     model_module):
    one_role(project, session_id=SESSION)

    worker = roles_of(model_module.build())["worker_1"]

    assert worker["state"] == "not adopted"
    assert worker["detail"] == "no tab in the registry"
    assert worker["registry"] == {}


def test_the_prompt_is_rendered_for_both_modes_with_the_role_text(project,
                                                                 model_module):
    prompt = roles_of(model_module.build())["orchestrator"]["prompt"]

    assert prompt["configured_mode"] == "greet"
    assert "Coordina." in prompt["modes"]["greet"]
    assert "Coordina." in prompt["modes"]["recover"]
    assert "- Reparte el trabajo." in prompt["modes"]["greet"]
    assert "Recovery protocol" not in prompt["modes"]["greet"]
    assert "Recovery protocol" in prompt["modes"]["recover"]
    assert prompt["modes"]["greet"] != prompt["modes"]["recover"]


def test_the_file_on_disk_is_named_and_compared_with_the_configured_mode(project,
                                                                        model_module):
    prompt = roles_of(model_module.build())["orchestrator"]["prompt"]

    assert prompt["path"] == ".torcha/bootstrap/orchestrator.md"
    assert prompt["exists"] is False
    assert prompt["on_disk_mode"] is None
    assert "does not exist" in prompt["drift"]

    seed_bootstrap_file(project)
    prompt = roles_of(model_module.build())["orchestrator"]["prompt"]

    assert prompt["exists"] is True
    assert prompt["on_disk_mode"] == "greet"
    assert prompt["drift"] is None


def test_a_file_holding_the_other_mode_is_the_same_drift_the_launch_refuses(project,
                                                                           model_module):
    seed_bootstrap_file(project, mode="greet")
    path = project.root / ".torcha" / "agents.json"
    data = json.loads(path.read_text())
    data["pi"]["bootstrap"] = "recover"
    path.write_text(json.dumps(data))

    prompt = roles_of(model_module.build())["orchestrator"]["prompt"]

    assert prompt["configured_mode"] == "recover"
    assert prompt["on_disk_mode"] == "greet"
    assert "holds the 'greet' prompt" in prompt["drift"]
    assert "configures the 'recover' mode" in prompt["drift"]


def test_the_recover_a_swap_rendered_is_not_drift(project, model_module):
    """§2.1: la entrada del registro manda, así que el fichero del relevo encaja.

    La config sigue en `greet` y el fichero está en `recover`: es el estado que
    deja un relevo a propósito, y el arranque lo acepta. La superficie informa la
    misma regla, así que no lo llama deriva.
    """
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "pid": 500, "session_id": SESSION,
        "bootstrap_mode": "recover"}})
    seed_bootstrap_file(project, mode="recover")

    prompt = roles_of(model_module.build())["orchestrator"]["prompt"]

    assert prompt["configured_mode"] == "greet"
    assert prompt["on_disk_mode"] == "recover"
    assert prompt["drift"] is None


def test_a_file_that_matches_neither_mode_is_drift_under_a_recorded_mode(
        project, model_module):
    """§2.1: el modo grabado no relaja la comparación a «cualquiera vale»."""
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "pid": 500, "session_id": SESSION,
        "bootstrap_mode": "recover"}})
    path = project.root / ".torcha" / "bootstrap" / "orchestrator.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("a prompt nobody rendered\n")

    prompt = roles_of(model_module.build())["orchestrator"]["prompt"]

    assert "holds neither the 'greet' nor the 'recover' prompt" in prompt["drift"]
    assert "the registry records the 'recover' mode for it" in prompt["drift"]


def test_the_handoff_history_is_every_document_newest_first(project, model_module):
    now = time.time()
    nested_handoff(project, status="prepared", minutes=90, mtime=now - 5400,
                   handoff_id="aaaaaaaa-1111-4111-8111-111111111111")
    nested_handoff(project, status="consumed", minutes=5, mtime=now,
                   handoff_id="bbbbbbbb-1111-4111-8111-111111111111")

    handoffs = roles_of(model_module.build())["orchestrator"]["handoffs"]

    assert handoffs["total"] == 2
    assert handoffs["counts"] == {"prepared": 1, "consumed": 1,
                                  "superseded": 0, "other": 0}
    newest = handoffs["documents"][0]
    assert newest["handoff_id"].startswith("bbbbbbbb")
    assert newest["status"] == "consumed"
    assert newest["author"] == "ana"
    assert newest["file"].startswith(".torcha/handoffs/orchestrator/ana/")
    assert newest["objective"] == "Finish the handoff format."
    assert newest["current_state"] == "Module written, tests pending."
    assert newest["next_actions"] == ["run the suite"]
    assert newest["decisions"] == ["the handoff is JSON, not YAML"]
    assert newest["files_touched"] == [{"path": "src/torcha/handoff.py",
                                        "reason": "new module"}]
    assert newest["validation"] == {"commands_run": ["pytest"],
                                   "results": ["77 passed"]}
    assert newest["engram_refs"] == ["torcha/handoff/orchestrator"]
    assert newest["git"]["head"] == HEAD
    assert newest["age_seconds"] >= 0
    assert newest["readable"] is True
    assert handoffs["newest"]["handoff_id"].startswith("bbbbbbbb")


def test_a_document_that_cannot_be_read_is_reported_and_not_dropped(project,
                                                                    model_module):
    directory = project.root / ".torcha" / "handoffs" / "orchestrator" / "ana"
    directory.mkdir(parents=True)
    (directory / "20260101T000000Z-deadbeef.json").write_text("{not json")

    handoffs = roles_of(model_module.build())["orchestrator"]["handoffs"]

    assert handoffs["total"] == 1
    assert handoffs["counts"] == {"prepared": 0, "consumed": 0,
                                  "superseded": 0, "other": 1}
    document = handoffs["documents"][0]
    assert document["readable"] is False
    assert document["error"]
    assert document["handoff_id"] is None


def test_a_project_without_a_registry_still_shows_the_declared_team(project,
                                                                    model_module):
    model = model_module.build()

    assert model["registry"]["present"] is False
    assert "does not exist" in model["registry"]["error"]
    assert model["live"] == {"available": False,
                             "error": "there is no registry to compare against"}
    assert len(model["roles"]) == 5
    assert roles_of(model)["orchestrator"]["state"] == "not adopted"


def test_an_unreadable_workspace_is_reported_and_the_team_still_shows(project,
                                                                      model_module,
                                                                      monkeypatch):
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "session_id": SESSION}})

    def boom(*args, **kwargs):
        raise project.module.TorchaError("herdr is not running")

    monkeypatch.setattr(model_module, "run_app", boom)

    model = model_module.build()

    assert model["live"] == {"available": False, "error": "herdr is not running"}
    orchestrator = roles_of(model)["orchestrator"]
    assert orchestrator["state"] == "unknown"
    assert orchestrator["detail"] == "herdr is not running"
    assert len(model["roles"]) == 5


def test_the_summary_counts_the_roles_alive_and_the_handoffs(project, model_module):
    one_role(project, session_id=SESSION)
    nested_handoff(project)

    model = model_module.build()

    assert model["summary"] == {"roles": 5, "alive": 1, "diverged": False,
                                "handoffs": 1, "roles_with_handoffs": 1}


def test_the_model_is_json_serialisable(project, model_module):
    one_role(project, session_id=SESSION)
    nested_handoff(project)

    json.dumps(model_module.build())


# --- the page ----------------------------------------------------------------


@pytest.fixture
def page_module(project):
    import torcha.inspect_page as module
    return module


def write_document(project, data, role="orchestrator", slug="ana",
                   name="20260101T000000Z-aaaaaaaa.json"):
    directory = project.root / ".torcha" / "handoffs" / role / slug
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(json.dumps(data))
    return path


def test_the_index_lists_every_role_with_its_state_and_a_link(project, model_module,
                                                              page_module):
    one_role(project, session_id=SESSION)

    page = page_module.render_index(model_module.build(), token="tok")

    for name in ("Orquestador", "Worker 1", "Worker 2", "Worker 3", "Worker 4"):
        assert name in page
    assert 'href="/role/orchestrator"' in page
    assert 'href="/role/worker_4"' in page
    assert "alive" in page
    assert "not adopted" in page
    assert "proj" in page


def test_the_role_page_shows_the_prompt_of_the_selected_mode(project, model_module,
                                                            page_module):
    model = model_module.build()
    role = page_module.find_role(model, "orchestrator")

    greet = page_module.render_role(role, mode="greet", token="tok")
    recover = page_module.render_role(role, mode="recover", token="tok")

    assert "- Reparte el trabajo." in greet
    assert "## Now" in greet
    assert "Recovery protocol" not in greet
    assert "Recovery protocol" in recover
    assert "## Now" not in recover
    assert 'href="/role/orchestrator?mode=recover"' in greet
    assert 'href="/role/orchestrator?mode=greet"' in recover


def test_the_role_page_names_the_bootstrap_file_and_its_drift(project, model_module,
                                                             page_module):
    seed_bootstrap_file(project, mode="greet")
    path = project.root / ".torcha" / "agents.json"
    data = json.loads(path.read_text())
    data["pi"]["bootstrap"] = "recover"
    path.write_text(json.dumps(data))

    page = page_module.render_role(
        page_module.find_role(model_module.build(), "orchestrator"),
        mode="recover", token="tok")

    assert ".torcha/bootstrap/orchestrator.md" in page
    assert "holds the &#x27;greet&#x27; prompt" in page or "holds the 'greet' prompt" in page
    assert "configures the &#x27;recover&#x27; mode" in page or "configures the 'recover' mode" in page


def test_the_role_page_shows_the_handoff_history_with_its_counts(project,
                                                                 model_module,
                                                                 page_module):
    write_document(project, valid_handoff(status="consumed",
                                          objective="Ship the surface."))
    write_document(project, valid_handoff(
        handoff_id="bbbbbbbb-1111-4111-8111-111111111111", status="prepared",
        objective="Then document it."),
        name="20260101T010000Z-bbbbbbbb.json")

    page = page_module.render_role(
        page_module.find_role(model_module.build(), "orchestrator"),
        mode="greet", token="tok")

    assert "1 prepared" in page
    assert "1 consumed" in page
    assert "Ship the surface." in page
    assert "Then document it." in page
    assert "run the suite" in page
    assert "the handoff is JSON, not YAML" in page
    assert "ana" in page


def test_the_role_page_escapes_every_document_text(project, model_module,
                                                    page_module):
    write_document(project, valid_handoff(
        objective="<script>alert('pwned')</script>",
        current_state="</pre><img src=x onerror=alert(1)>"))

    page = page_module.render_role(
        page_module.find_role(model_module.build(), "orchestrator"),
        mode="greet", token="tok")

    assert "<script>alert" not in page
    assert "<img src=x" not in page
    assert "&lt;script&gt;alert(&#x27;pwned&#x27;)&lt;/script&gt;" in page


def test_the_role_page_carries_the_actions_with_the_token(project, model_module,
                                                          page_module):
    page = page_module.render_role(
        page_module.find_role(model_module.build(), "orchestrator"),
        mode="greet", token="s3cret")

    assert 'action="/role/orchestrator/launch"' in page
    assert 'action="/role/orchestrator/recover"' in page
    assert 'method="post"' in page
    assert 'name="token" value="s3cret"' in page


def test_the_action_outcome_is_shown_with_its_output(project, model_module,
                                                     page_module):
    result = {"action": "launch", "role": "orchestrator", "exit_code": 1,
              "stdout": "[torcha] orchestrator: no agent\n",
              "stderr": "[torcha] ERROR: herdr failed\n"}

    page = page_module.render_role(
        page_module.find_role(model_module.build(), "orchestrator"),
        mode="greet", token="tok", result=result)

    assert "launch" in page
    assert "exit code 1" in page.lower()
    assert "no agent" in page
    assert "herdr failed" in page


def test_a_role_that_is_not_declared_is_not_found(project, model_module,
                                                  page_module):
    model = model_module.build()

    assert page_module.find_role(model, "nobody") is None


# --- the server --------------------------------------------------------------


@pytest.fixture
def geometry(project, model_module):
    """A surface whose action only records the role it was asked to act on."""
    import torcha.inspect_server as module
    calls = []

    def launch(role):
        calls.append(("launch", role))
        print(f"[torcha] {role}: launched")
        return 0

    def recover(role):
        calls.append(("recover", role))
        import sys
        print("[torcha] ERROR: no agent in that terminal", file=sys.stderr)
        return 1

    surface = module.Surface(loader=model_module.build,
                             actions={"launch": launch, "recover": recover})
    server = module.make_server(surface, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, calls, module
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def fetch(server, path, *, form=None, host=None):
    url = f"http://127.0.0.1:{server.server_address[1]}{path}"
    data = urllib.parse.urlencode(form).encode() if form is not None else None
    request = urllib.request.Request(
        url, data=data, method="POST" if form is not None else "GET")
    if host is not None:
        request.add_header("Host", host)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read().decode(), dict(response.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(), dict(exc.headers)


def test_the_server_serves_the_team_the_roles_and_a_404(project, geometry):
    server, _, _ = geometry

    status, body, headers = fetch(server, "/")
    assert status == 200
    assert headers["Content-Type"].startswith("text/html")
    assert "Orquestador" in body
    assert 'href="/role/worker_1"' in body

    status, body, _ = fetch(server, "/role/orchestrator")
    assert status == 200
    assert "- Reparte el trabajo." in body

    status, body, _ = fetch(server, "/role/nobody")
    assert status == 404
    assert "Orquestador" not in body


def test_a_request_for_another_host_is_refused(project, geometry):
    server, _, _ = geometry

    status, body, _ = fetch(server, "/", host="evil.example")

    assert status == 403
    assert "Orquestador" not in body


def test_an_action_without_the_token_is_refused_and_runs_nothing(project, geometry):
    server, calls, _ = geometry

    status, body, _ = fetch(server, "/role/orchestrator/launch", form={})

    assert status == 403
    assert calls == []
    assert "Orquestador" not in body


def test_an_action_with_the_wrong_token_is_refused_and_runs_nothing(project,
                                                                   geometry):
    server, calls, _ = geometry

    status, _, _ = fetch(server, "/role/orchestrator/launch",
                         form={"token": "not-the-token"})

    assert status == 403
    assert calls == []


def test_an_action_with_the_token_runs_and_shows_its_output(project, geometry):
    server, calls, _ = geometry

    status, body, _ = fetch(server, "/role/orchestrator/launch",
                            form={"token": server.surface.token})

    assert status == 200
    assert calls == [("launch", "orchestrator")]
    assert "launched" in body
    assert "exit code 0" in body.lower()


def test_a_failing_action_is_reported_with_its_exit_code(project, geometry):
    server, calls, _ = geometry

    status, body, _ = fetch(server, "/role/orchestrator/recover",
                            form={"token": server.surface.token})

    assert status == 200
    assert calls == [("recover", "orchestrator")]
    assert "exit code 1" in body.lower()
    assert "no agent in that terminal" in body


def test_an_undeclared_action_is_not_found(project, geometry):
    server, calls, _ = geometry

    status, _, _ = fetch(server, "/role/orchestrator/handoff",
                         form={"token": server.surface.token})

    assert status == 404
    assert calls == []


def test_an_action_path_cannot_be_run_with_a_get(project, geometry):
    server, calls, _ = geometry

    status, _, headers = fetch(server, "/role/orchestrator/launch")

    assert status == 405
    assert headers["Allow"] == "POST"
    assert calls == []


def test_a_non_loopback_bind_is_refused(project, geometry):
    _, _, module = geometry
    surface = module.Surface(loader=lambda: {"roles": []}, actions={})

    with pytest.raises(project.module.TorchaError):
        module.make_server(surface, host="0.0.0.0", port=0)


def test_no_response_carries_a_cross_origin_permission(project, geometry):
    server, _, _ = geometry

    _, _, headers = fetch(server, "/")

    assert "Access-Control-Allow-Origin" not in headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'none'" in headers["Content-Security-Policy"]


# --- the command -------------------------------------------------------------


def test_the_cli_prints_the_model_as_json_and_binds_nothing(project):
    completed = project.module.run_cli(project, "inspect", "--json")

    assert completed.returncode == 0, completed.stderr
    model = json.loads(completed.stdout)
    assert [role["key"] for role in model["roles"]][0] == "orchestrator"
    assert model["schema"] == 1


def test_the_command_is_in_the_help(project):
    completed = project.module.run_cli(project, "--help")

    assert completed.returncode == 0
    assert "inspect" in completed.stdout


def test_the_action_on_the_tab_running_the_server_is_refused(project, monkeypatch):
    import torcha.commands.inspect as command

    one_role(project, session_id=SESSION)
    monkeypatch.setattr(command, "own_tab",
                        lambda: {"id": "tb1", "name": "Orquestador",
                                 "terminals": []})
    launched = []
    monkeypatch.setattr(command, "start",
                        lambda role=None, **options: launched.append(role) or 0)

    actions = command.actions()

    assert actions["launch"]("orchestrator") == 1
    assert launched == []
    assert actions["launch"]("worker_1") == 0
    assert launched == ["worker_1"]


def test_the_recover_action_runs_recover_for_the_role(project, monkeypatch):
    import torcha.commands.inspect as command

    one_role(project, session_id=SESSION)
    monkeypatch.setattr(command, "own_tab",
                        lambda: {"id": "tb9", "name": "elsewhere",
                                 "terminals": []})
    recovered = []
    monkeypatch.setattr(command, "recover", lambda role: recovered.append(role) or 0)

    assert command.actions()["recover"]("orchestrator") == 0
    assert recovered == ["orchestrator"]


# --- findings the independent verification reproduced ------------------------


def test_the_index_escapes_the_status_of_the_newest_handoff(project, model_module,
                                                            page_module):
    """S5: the index printed `status` raw; a document is data, never markup."""
    write_document(project, valid_handoff(
        status="<img src=x onerror=alert('status-xss')>"))

    page = page_module.render_index(model_module.build(), token="tok")

    assert "<img src=x" not in page
    assert "&lt;img src=x" in page


def test_a_token_that_is_not_ascii_is_refused_and_runs_nothing(project, geometry):
    """S5: `compare_digest` raised on non-ASCII, so the request got no answer."""
    server, calls, _ = geometry

    status, _, _ = fetch(server, "/role/orchestrator/launch", form={"token": "é"})

    assert status == 403
    assert calls == []


def test_an_unrecognisable_live_workspace_degrades_instead_of_refusing(project,
                                                                       model_module,
                                                                       monkeypatch):
    """L4: a `herdr-app ls` answer with no spaces is a report, not a refusal."""
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "session_id": SESSION}})
    monkeypatch.setattr(model_module, "parse_json_output",
                        lambda data, what: {"error": "the app is not running"})

    model = model_module.build()

    assert model["live"]["available"] is False
    assert "recognisable list of spaces" in model["live"]["error"]
    assert roles_of(model)["orchestrator"]["state"] == "unknown"
    assert len(model["roles"]) == 5


def test_a_read_during_an_action_does_not_land_in_its_result(project, model_module):
    """S4/S5: `redirect_stdout` is process-global; a concurrent read leaked into it."""
    import torcha.inspect_server as module

    acting, release = threading.Event(), threading.Event()

    def loader():
        print("[torcha] loaded the team")
        return model_module.build()

    def slow(role):
        print("[torcha] acting")
        acting.set()
        release.wait(timeout=10)
        return 0

    surface = module.Surface(loader=loader, actions={"launch": slow})
    server = module.make_server(surface, port=0)
    serving = threading.Thread(target=server.serve_forever, daemon=True)
    serving.start()
    answer = {}

    def run_action():
        answer["status"], answer["body"], _ = fetch(
            server, "/role/orchestrator/launch", form={"token": surface.token})

    action = threading.Thread(target=run_action)
    try:
        action.start()
        assert acting.wait(timeout=10)
        status, _, _ = fetch(server, "/")
        assert status == 200
        release.set()
        action.join(timeout=10)
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        serving.join(timeout=5)

    assert answer["status"] == 200
    assert "acting" in answer["body"]
    assert "loaded the team" not in answer["body"]
    assert "herdr-app ls" not in answer["body"]


def test_an_out_of_range_port_is_refused_without_a_traceback(project):
    """S2: `--port 70000` raised a raw OverflowError instead of a refusal."""
    completed = project.module.run_cli(project, "inspect", "--port", "70000")

    assert completed.returncode == 1
    assert "Traceback" not in completed.stderr
    assert "65535" in completed.stderr


def test_a_bootstrap_file_that_cannot_be_read_is_not_called_absent(project,
                                                                  model_module,
                                                                  page_module):
    """S8: the file is there and unreadable, which is not the same as missing."""
    import os

    if os.geteuid() == 0:
        pytest.skip("root reads a 000 file, so the case cannot exist")
    path = seed_bootstrap_file(project)
    path.chmod(0o000)
    try:
        role = page_module.find_role(model_module.build(), "orchestrator")
        prompt = role["prompt"]

        assert prompt["exists"] is True
        assert prompt["read_error"]
        assert prompt["on_disk_mode"] is None
        page = page_module.render_role(role, mode="greet", token="tok")
        assert "could not be read" in page
    finally:
        path.chmod(0o644)
