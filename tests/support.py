# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The suite's harness: the fake Herdr, the throwaway project and its helpers.

`tests/conftest.py` holds the fixtures; everything they and the tests call
lives here, so a test module imports only what it uses.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest


SRC_DIR = Path(os.environ.get(
    "TORCHA_SRC",
    str(Path(__file__).resolve().parent.parent / "src"),
))


TABS = [
    {"key": "orchestrator", "name": "Orquestador", "role": "Coordina.",
     "instructions": "- Reparte el trabajo."},
    {"key": "worker_1", "name": "Worker 1", "role": "Investiga.",
     "instructions": "- Investiga y reporta."},
    {"key": "worker_2", "name": "Worker 2", "role": "Implementa.",
     "instructions": "- Implementa y prueba."},
    {"key": "worker_3", "name": "Worker 3", "role": "Revisa.",
     "instructions": "- Revisa lo implementado."},
    {"key": "worker_4", "name": "Worker 4", "role": "Prueba.",
     "instructions": "- Prueba de extremo a extremo."},
]


# A stand-in for the real binary: same command shapes, no window.
FAKE_HERDR = '''#!/usr/bin/env python3
import json, os, sys

STATE = os.environ["FAKE_HERDR_STATE"]


def load():
    with open(STATE) as fh:
        return json.load(fh)


def save(state):
    with open(STATE, "w") as fh:
        json.dump(state, fh)


def options(argv):
    opts, index = {}, 0
    while index < len(argv):
        token = argv[index]
        if not token.startswith("--"):
            index += 1
            continue
        key = token[2:]
        value = "true"
        if index + 1 < len(argv) and not argv[index + 1].startswith("--"):
            value = argv[index + 1]
            index += 1
        opts[key] = value
        index += 1
    return opts


def shown(state):
    """A copy of the spaces as `ls` reports them, honouring the app delay."""
    view = json.loads(json.dumps(state["spaces"]))
    for space in state["spaces"]:
        for tab in space["tabs"]:
            for terminal in tab["terminals"]:
                delay = terminal.get("app_delay", 0)
                if delay > 0:
                    terminal["app_delay"] = delay - 1
                    for seen in view:
                        if seen["id"] == space["id"]:
                            for tab_seen in seen["tabs"]:
                                if tab_seen["id"] == tab["id"]:
                                    for terminal_seen in tab_seen["terminals"]:
                                        if terminal_seen["terminal"] == terminal["terminal"]:
                                            terminal_seen["app"] = None
                                            terminal_seen["status"] = None
    return view


def new_tab(state, name, argv, delay, folder=None):
    # A counter for the ids, not the number of tabs open: a run that closes and
    # reopens several tabs would otherwise hand out an id that is already taken.
    number = state["next_number"] = state.get("next_number", 0) + 1
    # The pid keeps the shape it had: some tests pin the pid of the tab a
    # replacement run creates, and an id is not a pid.
    pid = 1000 + sum(len(space["tabs"]) for space in state["spaces"]) \
        + len(state["spaces"]) + 1
    tab = {
        "id": "tb%03d" % number,
        "name": name,
        "active": False,
        "settled": False,
        "terminals": [{
            "terminal": "t%03d" % number,
            "pane": "p%03d" % number,
            "cwd": folder,
            "app": "pi",
            "status": "working",
            "app_delay": delay,
            "pid": pid,
        }],
    }
    if argv is not None:
        tab["argv"] = argv
    return tab


def main(argv):
    if argv == ["--version"]:
        print("herdr-app test")
        return 0

    state = load()
    state.setdefault("calls", [])
    state["calls"].append(argv)

    if argv == ["ls"]:
        if state.get("ls_fails"):
            print(json.dumps({"error": "the app is not running"}))
            return 1
        view = shown(state)
        save(state)
        print(json.dumps({"spaces": view}))
        return 0

    if len(argv) < 2 or argv[0] != "do":
        print(json.dumps({"error": "unknown command %r" % argv}))
        return 1

    command, opts = argv[1], options(argv[2:])
    delay = state.get("app_delay_default", 0)

    if command == "space.new":
        space = {
            "id": "sp%02d" % (len(state["spaces"]) + 1),
            "name": opts.get("name"),
            "folder": opts.get("folder"),
            "active": True,
            "tabs": [new_tab(state, opts.get("tab", "1"), opts.get("argv"), delay,
                             opts.get("folder"))],
        }
        space["tabs"][0]["active"] = True
        state["spaces"].append(space)
        save(state)
        tab = space["tabs"][0]
        print(json.dumps({"space": space["id"], "tab": tab["id"],
                          "terminal": tab["terminals"][0]["terminal"]}))
        return 0

    if command == "tab.new":
        space = next((s for s in state["spaces"] if s["id"] == opts.get("space")), None)
        if space is None:
            print(json.dumps({"error": "no such space"}))
            return 1
        # One tab that refuses to open, so a run that starts several has a
        # failure to report. Consumed once: the next attempt is not refused.
        if state.get("tab_new_fail_name") == opts.get("name"):
            state.pop("tab_new_fail_name")
            save(state)
            print(json.dumps({"error": "cannot open the tab"}))
            return 1
        tab = new_tab(state, opts.get("name", "1"), opts.get("argv"), delay,
                      opts.get("folder"))
        # Herdr puede abrir la tab nueva antes de otra: `tab_new_position` deja
        # que un test diga dónde, en vez de dar por hecho que va al final.
        position = state.get("tab_new_position")
        if position is None:
            space["tabs"].append(tab)
        else:
            space["tabs"].insert(position, tab)
        # Un id de eco no es la verdad: `ls` es quien la dice.
        echo = state.get("tab_new_echo") or {"tab": tab["id"],
                                             "terminal": tab["terminals"][0]["terminal"]}
        save(state)
        print(json.dumps(echo))
        return 0

    if command == "tab.close":
        # Una tab que se niega a cerrarse: el hecho que el llamante tiene que
        # poder distinguir de una creación que no fue. Se consume una vez, como
        # el rechazo de `tab.new`, para que el reintento no lo herede.
        if state.get("tab_close_fail_id") == opts.get("id"):
            state.pop("tab_close_fail_id")
            save(state)
            print(json.dumps({"error": "cannot close the tab"}))
            return 1
        for space in state["spaces"]:
            space["tabs"] = [t for t in space["tabs"] if t["id"] != opts.get("id")]
        save(state)
        print(json.dumps({"ok": True}))
        return 0

    if command in ("space.select", "tab.select", "space.close"):
        # Herdr puede negarse a mover el foco: solo cuando un test lo pide.
        if state.get("select_fails") in (True, command):
            save(state)
            print(json.dumps({"error": "cannot move the focus"}))
            return 1
        save(state)
        print(json.dumps({"ok": True}))
        return 0

    if command == "tab.rename":
        for space in state["spaces"]:
            for tab in space["tabs"]:
                if tab["id"] == opts.get("id"):
                    tab["name"] = opts.get("name")
        save(state)
        print(json.dumps({"ok": True}))
        return 0

    if command == "tab.move":
        tab_id, index = opts.get("id"), int(opts.get("index", "1"))
        for space in state["spaces"]:
            ids = [tab["id"] for tab in space["tabs"]]
            if tab_id in ids:
                tab = space["tabs"].pop(ids.index(tab_id))
                space["tabs"].insert(index - 1, tab)
        save(state)
        print(json.dumps({"ok": True}))
        return 0

    print(json.dumps({"error": "unknown command %r" % command}))
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''


FAKE_HC = '''#!/usr/bin/env python3
import json, os, sys

STATE = os.environ["FAKE_HERDR_STATE"]


def _save(state):
    with open(STATE, "w") as fh:
        json.dump(state, fh)


def main(argv):
    with open(STATE) as fh:
        state = json.load(fh)
    state.setdefault("hc_calls", []).append(argv)

    if argv == ["server", "start"]:
        if state.get("hc_start_fails"):
            print(json.dumps({"error": "cannot start"}))
            return 1
        state["hc_down"] = False
        _save(state)
        print(json.dumps({"ok": True}))
        return 0

    if argv[:1] == ["ls"]:
        if state.get("hc_down"):
            _save(state)
            print(json.dumps({"error": "core not running"}))
            return 1
        # `hc ls --label key=value` filters by the label on the terminal, which
        # is how the pin is read from outside (`--json` is accepted and changes
        # nothing here: this fake always answers JSON).
        wanted = None
        rest = list(argv[1:])
        while rest:
            token = rest.pop(0)
            if token == "--json":
                continue
            if token == "--label" and rest:
                wanted = rest.pop(0)
            elif token.startswith("--label="):
                wanted = token[len("--label="):]
        key, _, value = (wanted or "").partition("=")
        terminals = []
        for space in state["spaces"]:
            for tab in space["tabs"]:
                for terminal in tab["terminals"]:
                    labels = terminal.get("labels") or {}
                    if wanted and labels.get(key) != value:
                        continue
                    terminals.append({
                        "address": terminal["terminal"],
                        "cwd": terminal.get("cwd"),
                        "agent": "pi" if terminal.get("app") else "bash",
                        "status": terminal.get("status"),
                        "where": "%s / %s" % (space.get("name"), tab.get("name")),
                    })
        _save(state)
        if state.get("hc_ls_not_json"):
            print("herdr-core: 3 terminals")
            return 0
        print(json.dumps({"terminals": terminals}))
        return 0

    if argv[:1] == ["kill"] and len(argv) == 2:
        for space in state["spaces"]:
            for tab in space["tabs"]:
                for terminal in tab["terminals"]:
                    if terminal["terminal"] == argv[1]:
                        terminal["app"] = None
                        terminal["pid"] = None
                        terminal["status"] = None
                        _save(state)
                        print(json.dumps({"ok": True}))
                        return 0
        _save(state)
        print(json.dumps({"error": "unknown terminal"}))
        return 1

    if argv[:1] == ["send"] and len(argv) >= 3:
        # `hc_send_fails` refuses every send; `hc_send_fails_for` refuses only
        # the terminals it names, so one unreachable agent does not stand for a
        # core that answers nobody.
        if state.get("hc_send_fails") \
                or argv[1] in (state.get("hc_send_fails_for") or []):
            _save(state)
            print(json.dumps({"error": "the core refused the send"}))
            return 1
        address, text = argv[1], " ".join(argv[2:])
        state.setdefault("hc_sent", []).append([address, text])
        for space in state["spaces"]:
            for tab in space["tabs"]:
                for terminal in tab["terminals"]:
                    if terminal["terminal"] == address:
                        if text.startswith("pi"):
                            terminal["app"] = "pi"
                            terminal["pid"] = state.get("next_pid", 9000)
                            terminal["status"] = "working"
                        _save(state)
                        print(json.dumps({"ok": True}))
                        return 0
        _save(state)
        print(json.dumps({"error": "unknown terminal"}))
        return 1

    if argv[:1] == ["keys"] and len(argv) >= 3:
        state.setdefault("hc_keys", []).append([argv[1]] + argv[2:])
        for space in state["spaces"]:
            for tab in space["tabs"]:
                for terminal in tab["terminals"]:
                    if terminal["terminal"] == argv[1] and "ctrl+d" in argv[2:]:
                        terminal["app"] = None
                        terminal["pid"] = None
                        terminal["status"] = None
        _save(state)
        print(json.dumps({"ok": True}))
        return 0

    if argv[:1] == ["wait"] and len(argv) >= 2:
        if "--output" in argv:
            ok = bool(state.get("hc_ready", True))
        else:
            ok = not state.get("hc_wait_fails")
        _save(state)
        print(json.dumps({"ok": ok}))
        return 0 if ok else 1

    if state.get("hc_down"):
        _save(state)
        print(json.dumps({"error": "core not running"}))
        return 1

    if len(argv) != 2 or argv[0] != "get":
        _save(state)
        print(json.dumps({"error": "unsupported"}))
        return 1

    for space in state["spaces"]:
        for tab in space["tabs"]:
            for terminal in tab["terminals"]:
                if terminal["terminal"] == argv[1]:
                    _save(state)
                    # The workspace's claim (`app`, from OSC 7501) and the
                    # process in the foreground are two different facts, and a
                    # test may say so: `fg_argv` is the process, and its default
                    # keeps the old derivation so no existing test changes
                    # meaning. The verdict reads the process, never the claim,
                    # which is the defect tabcabin showed and the reason this
                    # fake must be able to tell the two apart. An explicit
                    # `fg_argv: []` is a terminal whose foreground could not be
                    # read at all: it is not the `["pi"]` default.
                    running = bool(terminal.get("app"))
                    if "fg_argv" in terminal:
                        fg = terminal["fg_argv"]
                    else:
                        fg = ["pi"] if running else ["/usr/bin/bash"]
                    print(json.dumps({"address": argv[1],
                                      "labels": terminal.get("labels") or {},
                                      "foreground": {"name": fg[0] if fg else None,
                                                     "pid": terminal.get("pid"),
                                                     "argv": fg},
                                      "status": {"app": terminal.get("app"),
                                                 "state": terminal.get("status")}}))
                    return 0
    _save(state)
    print(json.dumps({"error": "unknown terminal"}))
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''


def load_modules():
    """Importa el paquete desde SRC_DIR y expone los módulos que usa la suite."""
    if str(SRC_DIR) not in sys.path:
        sys.path.insert(0, str(SRC_DIR))
    for name in [n for n in list(sys.modules) if n == "torcha" or n.startswith("torcha.")]:
        del sys.modules[name]

    import torcha.bootstrap
    import torcha.commands.discover
    import torcha.commands.doctor
    import torcha.commands.handoff
    import torcha.commands.init
    import torcha.commands.init_launch
    import torcha.commands.inspect
    import torcha.commands.migrate
    import torcha.commands.recover
    import torcha.commands.rename
    import torcha.commands.resume
    import torcha.commands.save
    import torcha.commands.start
    import torcha.commands.status
    import torcha.commands.templates
    import torcha.templates
    import torcha.config
    import torcha.discovery
    import torcha.errors
    import torcha.git
    import torcha.herdr
    import torcha.live
    import torcha.inspect
    import torcha.inspect_page
    import torcha.inspect_server
    import torcha.preflight
    import torcha.project
    import torcha.team

    return SimpleNamespace(
        init=torcha.commands.init.init,
        TorchaError=torcha.errors.TorchaError,
        load_config=torcha.config.load_config,
        parse_bootstrap=torcha.config.parse_bootstrap,
        bootstrap_text=torcha.bootstrap.bootstrap_text,
        pi_argv=torcha.bootstrap.pi_argv,
        extract_tab_ids=torcha.herdr.extract_tab_ids,
        tab_app=torcha.herdr.tab_app,
        get_spaces=torcha.herdr.get_spaces,
        time=torcha.herdr.time,
        sys=torcha.git.sys,
        paths=torcha.project,
        discovery=torcha.discovery,
        live=torcha.live,
        discover=torcha.commands.discover.discover,
        config=torcha.config,
        herdr=torcha.herdr,
        team=torcha.team,
        init_module=torcha.commands.init,
        init_launch=torcha.commands.init_launch,
        migrate_module=torcha.commands.migrate,
        status=torcha.commands.status.status,
        handoff=torcha.handoff,
        handoff_command=torcha.commands.handoff,
        start=torcha.commands.start.start,
        recover=torcha.commands.recover.recover,
        recover_module=torcha.commands.recover,
        rename=torcha.commands.rename.rename,
        save=torcha.commands.save.save,
        save_module=torcha.commands.save,
        resume=torcha.commands.resume.resume,
        resume_module=torcha.commands.resume,
        templates=torcha.templates,
        templates_command=torcha.commands.templates.templates,
        doctor=torcha.commands.doctor.doctor,
        doctor_module=torcha.commands.doctor,
        inspect=torcha.commands.inspect.inspect,
        inspect_module=torcha.commands.inspect,
        inspect_page=torcha.inspect_page,
        inspect_server=torcha.inspect_server,
        run_cli=run_cli,
        preflight=torcha.preflight,
    )


class Project:
    """A throwaway project wired to a fake Herdr."""

    def __init__(self, root: Path, module, state: Path, bin_dir: Path):
        self.root = root
        self.module = module
        self.state = state
        self.bin_dir = bin_dir
        # Preflight paths: none of them may be the real home directory.
        self.preflight = module.preflight
        self.auth_file = root.parent / "pi-agent" / "auth.json"
        self.global_settings = root.parent / "pi-agent" / "settings.json"
        self.claude_dir = root.parent / "claude-home"
        self.local_settings = root / ".pi" / "settings.json"
        # The file `engram setup pi` writes: the declaration Pi reads.
        self.mcp_file = root.parent / "pi-agent" / "mcp.json"
        # What the fake `pi` answers, and what it leaves behind.
        self.preflight_calls: list[list[str]] = []
        self.pi_auth: dict[str, int] = {}
        self.pi_install = 0
        self.pi_install_settings = {
            "packages": ["github.com/earendil-works/pi-claude-code"]}
        # What the fake `engram setup pi` and `brew install` answer.
        self.engram_setup = 0
        self.engram_declaration = {
            "mcpServers": {"engram": {"command": "engram", "args": ["mcp"]}}}
        self.brew_install = 0
        self.answers: list[str] = []
        # Binaries a test provides itself, and the ones this machine may have
        # but the suite must not see: nothing here reads the real `engram`,
        # `brew` or `claude`.
        self.fake_binaries: dict[str, str] = {}
        self.absent_binaries = {"claude", "engram", "brew"}

    def store_credentials(self, codes: dict[str, int]) -> None:
        """Providers with a stored credential, and what `pi auth check` says."""
        self.auth_file.parent.mkdir(parents=True, exist_ok=True)
        self.auth_file.write_text(json.dumps(
            {name: {"type": "oauth"} for name in codes}))
        self.pi_auth.update(codes)

    def forget_credentials(self) -> None:
        """The store `pi auth login` has not written."""
        self.auth_file.unlink(missing_ok=True)
        self.pi_auth.clear()

    def read_state(self):
        return json.loads(self.state.read_text())

    def calls(self):
        return self.read_state()["calls"]

    def commands(self):
        return [call[1] for call in self.calls() if len(call) > 1 and call[0] == "do"]

    def options_for(self, command):
        found = []
        for call in self.calls():
            if len(call) > 1 and call[0] == "do" and call[1] == command:
                opts, index = {}, 2
                while index < len(call):
                    if call[index].startswith("--"):
                        key = call[index][2:]
                        value = "true"
                        if index + 1 < len(call) and not call[index + 1].startswith("--"):
                            value = call[index + 1]
                            index += 1
                        opts[key] = value
                    index += 1
                found.append(opts)
        return found

    def registry(self):
        return json.loads((self.root / ".torcha" / "registry.json").read_text())

    def bootstrap(self, key):
        return (self.root / ".torcha" / "bootstrap" / f"{key}.md").read_text()


def install_fake_pi(project, monkeypatch):
    """Point preflight at the test's own store and answer its commands.

    Nothing here reaches the network, `~/.pi`, `~/.claude`, a real `engram` or a
    real `brew`: the paths are inside `tmp_path`, and `run_command` answers
    instead of running a binary. Any other command is a bug in the code under
    test, not a test failure to paper over.
    """
    preflight = project.module.preflight
    monkeypatch.setattr(preflight, "AUTH_FILE", project.auth_file)
    monkeypatch.setattr(preflight, "GLOBAL_SETTINGS", project.global_settings)
    monkeypatch.setattr(preflight, "CLAUDE_DIR", project.claude_dir)
    monkeypatch.setattr(preflight, "MCP_FILE", project.mcp_file)
    # An installation outside PATH is named by this variable: a test decides its
    # value, so this machine's own environment never reaches a run.
    monkeypatch.delenv(preflight.ENGRAM_BIN_ENV, raising=False)
    # Pi already declares Engram, so no test meets the memory offer by accident;
    # a test that wants the unwired case removes the file.
    project.mcp_file.parent.mkdir(parents=True, exist_ok=True)
    project.mcp_file.write_text(json.dumps(project.engram_declaration))

    def fake_run_command(command):
        project.preflight_calls.append(list(command))
        if command[:3] == ["pi", "auth", "check"]:
            provider = command[command.index("--provider") + 1]
            code = project.pi_auth.get(provider, 0)
            return subprocess.CompletedProcess(
                command, code,
                {0: "ready", 1: "not_ready", 2: "invalid"}.get(code, "invalid") + "\n",
                "")
        if command[:2] == ["pi", "install"]:
            if project.pi_install == 0 and project.pi_install_settings is not None:
                target = (project.local_settings if "-l" in command
                          else project.global_settings)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(json.dumps(project.pi_install_settings))
            return subprocess.CompletedProcess(
                command, project.pi_install, "",
                "the package could not be installed\n" if project.pi_install else "")
        if command[1:] == ["setup", "pi"]:
            if project.engram_setup == 0 and project.engram_declaration is not None:
                project.mcp_file.parent.mkdir(parents=True, exist_ok=True)
                project.mcp_file.write_text(json.dumps(project.engram_declaration))
            return subprocess.CompletedProcess(
                command, project.engram_setup, "",
                "the integration could not be written\n"
                if project.engram_setup else "")
        if command == ["brew", "install",
                       "gentleman-programming/tap/engram"]:
            return subprocess.CompletedProcess(
                command, project.brew_install, "",
                "brew could not install it\n" if project.brew_install else "")
        raise AssertionError(f"preflight ran an unexpected command: {command}")

    monkeypatch.setattr(preflight, "run_command", fake_run_command)
    monkeypatch.setattr(preflight, "ask",
                        lambda: project.answers.pop(0) if project.answers else "")
    monkeypatch.setattr(preflight, "which",
                        lambda name: project.fake_binaries.get(name)
                        if name in project.fake_binaries
                        else (None if name in project.absent_binaries
                              else shutil.which(name)))

    # A stored credential that answers `ready`, so no test meets the offer by
    # accident; a test that wants the other cases says so.
    project.store_credentials({"anthropic": 0})


IGNORED_IN_THE_DATA_DIRECTORY = (
    "registry.json", "bootstrap/", "proposals/", "last-ls.json", "state/",
    "local.json")


def write_agent(path, name, description, extra=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nname: {name}\ndescription: {description}\n{extra}---\n\nBody.\n")


def write_registry(project, space="sp01", tabs=None, status="ready"):
    payload = {"version": "0.3.0", "status": status, "error": None,
               "herdr": {"space_id": space, "tabs": tabs or {}}}
    (project.root / ".torcha" / "registry.json").write_text(json.dumps(payload))
    return payload


def live_tab(tab_id_value, name, terminal, app="pi", pid=None, fg=None,
             session=None, cwd=None, pinned=False, state=None):
    """A live tab. `fg` is the argv in the terminal's foreground, when a test
    needs it to differ from what `app` claims: the two are separable on purpose
    (see `FAKE_HC`), and a test that only wants the usual case omits it.

    `session` is the sugar for the usual case now that the verdict reads the
    conversation and not only the executable: the argv torcha launches, with
    `--session-id <that id>`. Omitting both leaves the default `[\"pi\"]`, which
    is a Pi started by hand -- the state no command repairs, and a state a test
    asks for on purpose rather than by accident.

    `state` is what the program reports over OSC 7501 (`working`, `done`,
    `idle`, `blocked`). It defaults to `idle` for a terminal that claims an
    agent, so a test that cares about a turn in flight says `working`.
    """
    terminal_view = {"terminal": terminal, "pane": "p", "cwd": None,
                     "app": app,
                     "status": state if state is not None
                     else ("idle" if app else None),
                     "pid": pid}
    if session is not None:
        fg = ["pi", "--session-id", session]
    if fg is not None:
        terminal_view["fg_argv"] = list(fg)
    if cwd is not None:
        terminal_view["cwd"] = cwd
    # The pin is a label on the terminal in herdr-core, not a field of
    # `herdr-app ls`: `hc ls --label herdr.pinned=1` is what reports it.
    if pinned:
        terminal_view["labels"] = {"herdr.pinned": "1"}
    return {"id": tab_id_value, "name": name, "active": False,
            "terminals": [terminal_view]}


def other_project(directory, roles, *, name=None, space="sp01",
                  names=None, bootstrap="greet"):
    """A second torcha project on disk: its agents.json and its registry.

    `roles` maps a role key to the registry entry that records it, so a test
    can say whether a pinned terminal is one of that project's roles without
    this helper knowing anything about save.

    `space` is the space its registry records and `names` renames a role in
    `agents.json` (a resumed tab is named after the declaration, so a test that
    has to tell two projects apart says so here). `bootstrap` is that project's
    own mode: the snapshot spans projects, and each one configures its own.
    """
    names = names or {}
    data = directory / ".torcha"
    data.mkdir(parents=True, exist_ok=True)
    (data / "agents.json").write_text(json.dumps({
        "schema": 1,
        "pi": {"executable": "pi", "bootstrap": bootstrap},
        "tabs": [{"key": key,
                  "name": names.get(key, key.replace("_", " ").title())}
                 for key in roles],
    }))
    (data / "registry.json").write_text(json.dumps({
        "status": "ready",
        "herdr": {"space_id": space, "tabs": roles},
    }))
    return directory


def status_space(space_id_value, tabs):
    return {"id": space_id_value, "name": "proj", "folder": "/x",
            "active": True, "tabs": tabs}


def seed_live(project, tabs, space="sp01"):
    project.state.write_text(json.dumps({
        "spaces": [status_space(space, tabs)], "calls": []}))


def commit_empty(project, message="next"):
    """A commit on the project, so a handoff's head falls behind HEAD."""
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                    "commit", "-q", "--allow-empty", "-m", message],
                   cwd=project.root, check=True)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=project.root,
                          text=True, capture_output=True, check=True).stdout.strip()


def abandoned_commit(project):
    """A commit of this repository that is not on its branch.

    `commit-tree` writes an object and touches neither HEAD nor the index, so the
    test gets the shape a rebase leaves behind without rewriting anything.
    """
    tree = subprocess.run(["git", "mktree"], cwd=project.root, input="",
                          text=True, capture_output=True, check=True).stdout.strip()
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                           "commit-tree", tree, "-m", "abandoned"],
                          cwd=project.root, text=True, capture_output=True,
                          check=True).stdout.strip()


def iso_ago(**delta):
    return (datetime.now().astimezone() - timedelta(**delta)).isoformat(timespec="seconds")


def write_status_handoff(project, role, head, *, created_at=None, handoff_id=None):
    """A handoff document shaped like the ones the agents write."""
    directory = project.root / ".torcha" / "handoffs" / role
    directory.mkdir(parents=True, exist_ok=True)
    data = {"schema_version": 1,
            "handoff_id": handoff_id or str(uuid.uuid4()),
            "project": project.root.name, "agent_id": role, "role": role,
            "created_at": created_at or iso_ago(minutes=5),
            "source_pi_session_id": "01a1f453-0174-7369",
            "status": "prepared",
            "git": {"branch": "master", "head": head,
                    "status_summary": "clean tree"}}
    path = directory / f"{data['handoff_id']}.json"
    path.write_text(json.dumps(data))
    return path


# A presence block that belongs to some other session: what an intercom tool
# result carries inside a transcript it did not write.
FOREIGN_ID = "01a21214-4e63-7118-9a50-74009be0c4b9"


def presence_block(**fields):
    """The figures Pi's own status bar shows, as it writes them beside a message.

    A block written beside a message belongs to the session that wrote it, so the
    default id is the session under test. A test that deliberately wants a block
    from somewhere else passes `id=FOREIGN_ID`.
    """
    block = {"id": SESSION,
             "name": "subagent-chat-01a21214", "cwd": "/project",
             "model": "deepseek-v4.1-flash", "pid": 14118,
             "status": "idle", "trustedLocal": True}
    block.update(fields)
    return block


def presence_line(block, shape="details"):
    """One transcript line carrying a presence block, in either shape Pi writes.

    `details` is the shape an intercom message has on this machine (the figures
    sit at `details.from`); `from` is the shape of a line that states them next
    to its own `message`. The code must not care which.
    """
    if shape == "details":
        return {"type": "custom_message", "customType": "intercom_message",
                "display": "notice",
                "details": {"from": block, "message": {"id": "m1"}},
                "content": "a message"}
    return {"type": "message", "from": block,
            "message": {"role": "user", "content": [
                {"type": "text", "text": "and now?"}]}}


def write_transcript(agent_dir, session_id, *, model="test-model", total=176283,
                     cache_read=0, project_dir="proj", presence=None,
                     presence_shape="details"):
    """One Pi transcript: one JSON object per line, as Pi writes them."""
    store = Path(agent_dir) / "sessions" / project_dir
    store.mkdir(parents=True, exist_ok=True)
    path = store / f"2026-11-25T10-00-00-000Z_{session_id}.jsonl"
    records = [
        {"type": "message", "message": {"role": "user", "content": [
            {"type": "text", "text": "go"}]}},
        {"type": "message", "message": {
            "role": "assistant", "model": model,
            "usage": {"input": 10, "output": 20, "cacheRead": cache_read,
                      "reasoning": 0, "totalTokens": total}}},
        # La última línea no lleva `usage`: se toma el último mensaje que sí.
        {"type": "message", "message": {"role": "user", "content": [
            {"type": "text", "text": "and now?"}]}},
    ]
    blocks = [presence] if isinstance(presence, dict) else list(presence or [])
    records.extend(presence_line(block, presence_shape) for block in blocks)
    path.write_text("\n".join(json.dumps(record) for record in records) + "\n")
    return path


def one_role(project, *, session_id=None, pid=500):
    """One adopted role, alive: the foreground carries the recorded session.

    A role whose session the registry recorded is running the argv torcha
    launched, `--session-id` included, so that is what the fake foreground says.
    A test that wants a hand-started `pi` -- no `--session-id` at all -- seeds its
    own tab with `fg=["pi"]`, because that state is the subject of a test and
    never the background.
    """
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "app": "pi", "pid": pid, "session_id": session_id}})
    seed_live(project, [live_tab("tb1", "Orquestador", "t1", pid=pid,
                                 session=session_id)])


def status_roles(capsys):
    return json.loads(capsys.readouterr().out)["roles"]


def valid_handoff(**overrides):
    data = {
        "schema_version": 1,
        "handoff_id": "3f2b1c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
        "project": "proj",
        "agent_id": "orchestrator",
        "role": "Coordinates the team.",
        "created_at": "2026-11-23T15:00:00+01:00",
        "source_pi_session_id": "01a1f453-0174-7369",
        "status": "prepared",
        "objective": "Finish the handoff format.",
        "current_state": "Module written, tests pending.",
        "completed": ["wrote handoff.py"],
        "in_progress": ["tests"],
        "next_actions": ["run the suite"],
        "files_touched": [{"path": "src/torcha/handoff.py",
                           "reason": "new module"}],
        "decisions": ["the handoff is JSON, not YAML"],
        "blockers": [],
        "validation": {"commands_run": ["pytest"], "results": ["77 passed"]},
        "git": {"branch": "main", "head": "a" * 40, "status_summary": "clean"},
        "engram_refs": ["torcha/handoff/orchestrator"],
    }
    data.update(overrides)
    return data


SESSION = "11111111-1111-4111-8111-111111111111"


def start_registry(project, session_id=SESSION, **extra):
    entry = {"name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
             "pane_id": "p1", "app": None, "pid": None, "session_id": session_id}
    entry.update(extra)
    write_registry(project, tabs={"orchestrator": entry})


def seed_bootstrap_file(project, key="orchestrator", mode=None):
    """The prompt `pi` reads, rendered exactly as `init` writes it.

    `start` refuses to launch on a file that does not hold the configured
    mode's text, so every test that expects a launch has to have this file.
    """
    config = json.loads((project.root / ".torcha/agents.json").read_text())
    mode = mode or config["pi"]["bootstrap"]
    item = next(tab for tab in config["tabs"] if tab["key"] == key)
    path = project.module.paths.BOOTSTRAP_DIR / f"{key}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(project.module.bootstrap_text(item, mode))
    return path


def render_bootstrap(project, folder, key="orchestrator", mode=None):
    """Write `folder`'s bootstrap file the way `init` renders it.

    The prompt names the project's own root and name, so it can only be rendered
    with that project configured: the current project is restored before this
    returns, and the caller never sees the globals move.
    """
    paths = project.module.paths
    home = paths.PROJECT_DIR
    paths.configure_project(folder)
    try:
        config = project.module.load_config()
        mode = mode or config["pi"]["bootstrap"]
        item = next(tab for tab in config["tabs"] if tab["key"] == key)
        path = paths.BOOTSTRAP_DIR / f"{key}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(project.module.bootstrap_text(item, mode))
        return path
    finally:
        paths.configure_project(home)


def written_snapshot(state_home, entries, *, written_at=None, machine=None):
    """The file `save` writes, built here so `resume` is never its own fixture."""
    path = Path(state_home) / "torcha" / "saved.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "written_at": written_at or datetime.now(timezone.utc).isoformat(),
        "machine": machine or socket.gethostname(),
        "entries": entries,
    }))
    return path


def made_tabs(project):
    """The `tab.new` calls of a run, in order, as their options."""
    return project.options_for("tab.new")


def created_tab(project, name):
    """La tab que el fake acaba de crear, tal como la reporta `ls`."""
    for space in project.read_state()["spaces"]:
        for tab in space["tabs"]:
            if tab["name"] == name:
                return tab
    return None


def a_space_without_the_role(project):
    """The space still matches by cwd, but the orchestrator's tab is gone."""
    return {"id": "sp01", "name": "proj", "folder": "/wrong", "active": True,
            "tabs": [{"id": "tb-other", "name": "Revisor", "active": True,
                      "terminals": [{"terminal": "t09", "pane": "p09",
                                     "cwd": str(project.root), "app": "pi",
                                     "status": "idle", "pid": 111}]}]}


def parking_space(project, caller_index=1, dead="orchestrator", lead=None,
                  tab_new_position=None):
    """A live space where this process runs in one of its tabs.

    `dead` names the role whose agent died, so the run has something to start;
    `None` leaves every role running. `caller_index=None` means the command runs
    in the tab of the `worker_1` role itself, which is the team-tab case. The
    caller's terminal carries this process's pid, so `own_terminal` finds it with
    no test-only seam. `lead` opens one more tab, without an agent, first.
    """
    folder = str(project.root)
    space = team_space(folder)
    if dead is not None:
        for terminal in space["tabs"][0]["terminals"]:
            terminal["app"] = None
            terminal["status"] = None
    if lead is not None:
        space["tabs"].insert(0, role_tab(8, lead, folder, app=None))
    if caller_index is None:
        caller = space["tabs"][1]
        caller["terminals"][0]["pid"] = os.getpid()
    else:
        caller = role_tab(9, "Scratch", folder, app=None)
        caller["terminals"][0]["pid"] = os.getpid()
        space["tabs"].insert(caller_index, caller)
    state = {"spaces": [space], "calls": []}
    if tab_new_position is not None:
        state["tab_new_position"] = tab_new_position
    entries = {
        "orchestrator": {"name": "Orquestador", "tab_id": "tb-01",
                         "terminal_id": "t-01", "pane_id": "p-01",
                         "app": None, "pid": None, "session_id": SESSION},
        "worker_1": {"name": "Worker 1", "tab_id": "tb-02",
                     "terminal_id": "t-02", "pane_id": "p-02",
                     "app": "pi", "pid": os.getpid(), "session_id": SESSION},
    }
    # Todo rol cuyo agente sigue vivo corre la sesión que el registro grabó: este
    # escenario mide el aparcado de la tab, no el veredicto, y un `pi` a secas
    # aquí sería justo el caso que `start` deja en paz en vez de arrancar.
    for entry in entries.values():
        terminal = next(tab["terminals"][0] for tab in space["tabs"]
                        if tab["id"] == entry["tab_id"])
        if terminal["app"]:
            terminal["fg_argv"] = ["pi", "--session-id", entry["session_id"]]
    project.state.write_text(json.dumps(state))
    seed_bootstrap_file(project)
    write_registry(project, tabs=entries)
    return space, caller


def select_calls(project):
    """The two focus calls, in the order the run made them."""
    return [call[1] for call in project.calls()
            if len(call) > 1 and call[0] == "do"
            and call[1] in ("space.select", "tab.select")]


def handoff_registry(project, session_id="11111111-1111-4111-8111-111111111111"):
    # The shape torcha writes: no `app`. A registry that still carries it is an
    # older file, and the tests that need one say so by adding the key.
    write_registry(project, tabs={"orchestrator": {
        "name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
        "pane_id": "p1", "pid": 500, "session_id": session_id}})


def fill_on_send(project, monkeypatch, fill=True):
    """Simulate the agent: it fills the handoff file, but it does not launch Pi.

    The handoff order is the only text the command injects: the swap replaces the
    tab with `--argv` and types nothing, so any other send goes to the real
    send_text.
    """
    original = project.module.handoff_command.send_text

    def fake_send(terminal, text):
        match = re.search(r"(/\S+\.json)", text)
        if not match:
            return original(terminal, text)
        if fill:
            path = Path(match.group(1))
            data = json.loads(path.read_text())
            data["objective"] = "Relevar el trabajo en curso."
            data["current_state"] = "Medido y comprobado."
            path.write_text(json.dumps(data))
        return True

    monkeypatch.setattr(project.module.handoff_command, "send_text", fake_send)


HEAD = "a" * 40


MOVED = "b" * 40


def pinned_repository(project, monkeypatch, head=HEAD):
    """Fija lo que el repositorio mide, sin tocar git desde el test."""
    monkeypatch.setattr(project.module.handoff_command, "repo_state",
                        lambda: {"branch": "main", "head": HEAD,
                                 "status_summary": "clean tree"})
    monkeypatch.setattr(project.module.handoff_command, "repo_head", lambda: head)


def reusable_handoff(project, role="orchestrator", head=HEAD, *, minutes=120,
                     status="prepared", agent_id=None, project_name=None,
                     handoff_id=None, mtime=None):
    """Un handoff que ya valida sobre el disco: lo que `--use-existing` reutiliza."""
    directory = project.root / ".torcha" / "handoffs" / role
    directory.mkdir(parents=True, exist_ok=True)
    data = valid_handoff(
        handoff_id=handoff_id or str(uuid.uuid4()),
        project=project_name or project.root.name,
        agent_id=agent_id or role,
        status=status,
        created_at=iso_ago(minutes=minutes),
        git={"branch": "main", "head": head, "status_summary": "clean tree"})
    path = directory / f"{data['handoff_id']}.json"
    path.write_text(json.dumps(data))
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def record_sends(project, monkeypatch):
    """El agente no escribe nada: solo se anota todo lo que se le manda."""
    sent = []
    monkeypatch.setattr(project.module.handoff_command, "send_text",
                        lambda terminal, text: sent.append(text) or True)
    return sent


def handoff_asks(sent):
    """Los envíos que piden un handoff: el aviso al orquestador no lo es."""
    return [text for text in sent if "about to be relieved" in text]


def force_glob_order(monkeypatch, directory, names):
    """Make `Path.glob` enumerate one directory in this exact order.

    Two documents can share a modification time, and then the winner is decided
    by the name. Left to the filesystem, whether a name-only tie-break is really
    there depends on the machine: this pins the order every run.
    """
    real_glob = Path.glob

    def ordered(self, *args, **kwargs):
        found = list(real_glob(self, *args, **kwargs))
        if self == directory:
            rank = {name: index for index, name in enumerate(names)}
            found.sort(key=lambda path: rank.get(path.name, len(rank)))
        return iter(found)

    monkeypatch.setattr(Path, "glob", ordered)


def no_author_anywhere(project, monkeypatch, git_email=None):
    """No author in the environment, in the local file or in git.

    `git config user.email` answers through this seam instead of running git: a
    test that reads the machine's identity passes where the developer's email is
    set and fails where it is not.
    """
    monkeypatch.delenv("TORCHA_AUTHOR", raising=False)
    (project.root / ".torcha" / "local.json").unlink(missing_ok=True)
    monkeypatch.setattr(project.module.handoff, "git_author_email",
                        lambda: git_email)


def local_author_file(project, author):
    path = project.root / ".torcha" / "local.json"
    path.write_text(json.dumps({"author": author}))
    return path


def handoff_documents_on_disk(project, role="orchestrator"):
    """Every handoff document of a role, at any depth, sorted by path."""
    return sorted((project.root / ".torcha" / "handoffs" / role).rglob("*.json"))


def nested_handoff(project, role="orchestrator", slug="ana", head=HEAD, *,
                   author="ana", minutes=5, status="prepared",
                   handoff_id="33333333-3333-4333-8333-333333333333",
                   mtime=None):
    """A document where the tool writes one now: role/<slug>/<stamp>-<id8>.json."""
    directory = project.root / ".torcha" / "handoffs" / role / slug
    directory.mkdir(parents=True, exist_ok=True)
    data = valid_handoff(
        handoff_id=handoff_id, project=project.root.name, agent_id=role,
        status=status, created_at=iso_ago(minutes=minutes), author=author,
        git={"branch": "main", "head": head, "status_summary": "clean tree"})
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = directory / f"{stamp}-{handoff_id[:8]}.json"
    path.write_text(json.dumps(data))
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


TEAM_NAMES = {"orchestrator": "Orquestador", "worker_1": "Worker 1",
              "worker_2": "Worker 2"}


def team_registry(project, roles=("orchestrator", "worker_1")):
    """Un registro y un workspace con un Pi vivo en cada uno de estos roles."""
    tabs, live = {}, []
    for index, key in enumerate(roles, start=1):
        tabs[key] = {"name": TEAM_NAMES[key], "tab_id": f"tb{index}",
                     "terminal_id": f"t{index}", "pane_id": f"p{index}",
                     "app": "pi", "pid": 500 + index,
                     "session_id": f"session-{key}"}
        live.append(live_tab(f"tb{index}", TEAM_NAMES[key], f"t{index}",
                             pid=500 + index))
    write_registry(project, tabs=tabs)
    seed_live(project, live)


def notice_sends(project, monkeypatch, accepted=True):
    """El agente rellena el handoff que se le pide; lo demás se anota.

    El aviso al orquestador es el único otro texto que manda este comando, así
    que todo lo que no sea el pedido de RELEVO cae en la lista devuelta, con el
    terminal al que iba. `accepted` decide qué contesta herdr-core a ese envío.
    """
    sent_text = []

    def fake_send(terminal, text):
        if "You are about to be relieved" not in text:
            sent_text.append((terminal, text))
            return accepted
        path = Path(re.search(r"(/\S+\.json)", text).group(1))
        data = json.loads(path.read_text())
        data["objective"] = "Relevar el trabajo en curso."
        data["current_state"] = "Medido y comprobado."
        path.write_text(json.dumps(data))
        return True

    monkeypatch.setattr(project.module.handoff_command, "send_text", fake_send)
    return sent_text


def silence_role(project, tab):
    """La tab sigue abierta, pero el Pi de dentro se fue: quedaría un shell."""
    state = project.read_state()
    for space in state["spaces"]:
        for entry in space["tabs"]:
            if entry["id"] != tab:
                continue
            for terminal in entry["terminals"]:
                terminal["app"] = None
                terminal["pid"] = None
                terminal["status"] = None
    project.state.write_text(json.dumps(state))


def repo_head_now(project):
    """El commit en el que está el repositorio, medido como lo mide el comando."""
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=project.root,
                          text=True, capture_output=True,
                          check=True).stdout.strip()


def consumed_series(project, count, *, now, role="orchestrator", slug="ana",
                    author="ana"):
    """`count` consumed documents of one role and author, oldest first."""
    return [nested_handoff(
        project, role=role, slug=slug, author=author, status="consumed",
        mtime=now - (count - index) * 60,
        handoff_id=f"{index:08x}-1111-4111-8111-111111111111")
        for index in range(count)]


def seeded_space(space_id, name, folder, cwd, terminal="t01", app="pi"):
    return {
        "id": space_id, "name": name, "folder": folder, "active": True,
        "tabs": [{"id": "tb-" + space_id, "name": "Orquestador", "active": True,
                  "terminals": [{"terminal": terminal, "pane": "p-" + terminal,
                                 "cwd": cwd, "app": app, "status": "idle",
                                 "pid": 500}]}],
    }


def live_space(folder):
    return {
        "id": "sp01", "name": "proj", "folder": folder, "active": True,
        "tabs": [
            {"id": "tb1", "name": "Senior Orchestrator", "active": True,
             "terminals": [{"terminal": "t1", "pane": "p1", "cwd": folder,
                            "app": "pi", "status": "idle"}]},
            {"id": "tb2", "name": "Scout", "active": False,
             "terminals": [{"terminal": "t2", "pane": "p2", "cwd": folder,
                            "app": "pi", "status": "working"}]},
            {"id": "tb3", "name": "3", "active": False,
             "terminals": [{"terminal": "t3", "pane": "p3", "cwd": folder,
                            "app": None, "status": None}]},
        ],
    }


def declared_pair(project):
    discovery = project.module.discovery
    return [
        discovery.Candidate("job_senior", "job-senior",
                            "Job-search orchestrator. Owns triage.", "pi", "project", "p"),
        discovery.Candidate("job_scout", "job-scout",
                            "Indexes lead sources (job fairs).", "pi", "project", "p"),
    ]


# The shape measured in career-ops: six named roles, the setup tab a previous
# interview renamed, and Herdr's own "7" for a fresh tab.
CAREER_OPS_ROLES = ["Senior Orchestrator", "Scout", "Communicator",
                    "Auditor", "Builder", "Coach"]


def role_tab(number: int, name: str, folder: str, app="pi") -> dict:
    return {"id": "tb-%02d" % number, "name": name, "active": number == 1,
            "terminals": [{"terminal": "t-%02d" % number,
                           "pane": "p-%02d" % number, "cwd": folder,
                           "app": app, "status": "idle" if app else None}]}


def career_ops_space(folder: str, roles=None) -> dict:
    names = list(roles or CAREER_OPS_ROLES)
    tabs = [role_tab(number, name, folder)
            for number, name in enumerate(names, 1)]
    tabs.append(role_tab(len(names) + 1, "Torcha", folder))
    tabs.append({"id": "tb-new", "name": str(len(names) + 2), "active": False,
                 "terminals": [{"terminal": "t-new", "pane": "p-new",
                                "cwd": folder, "app": None, "status": None}]})
    return {"id": "sp01", "name": "proj", "folder": folder, "active": True,
            "tabs": tabs}


def open_sessions_space(folder: str, names: list[str], apps=None) -> dict:
    """The measured greenfield shape: Herdr's numeric tabs, no role on any.

    `apps` says what runs in each one, positionally: `None` is a bare shell,
    which is a tab and not a session.
    """
    running = list(apps or ["pi"] * len(names))
    return {"id": "sp01", "name": "proj", "folder": "/wrong", "active": True,
            "tabs": [role_tab(number, name, folder, app=running[number - 1])
                     for number, name in enumerate(names, 1)]}


def fill_the_only_role(project, role="Coordinates from the open session."):
    """What the setup interview does with the skeleton of an adopted session."""
    def run(path, exe):
        config = json.loads((project.root / ".torcha/agents.json").read_text())
        config["tabs"][0]["role"] = role
        config["tabs"][0]["instructions"] = "- Keeps the context."
        (project.root / ".torcha/agents.json").write_text(json.dumps(config))
        return 0
    return run


def career_ops_space_with_a_dead_agent(folder: str) -> dict:
    """The measured career-ops shape: Coach is named but has no program."""
    space = career_ops_space(folder)
    for tab in space["tabs"]:
        if tab["name"] == "Coach":
            tab["terminals"][0]["app"] = None
            tab["terminals"][0]["status"] = None
    return space


def agent_less_space(folder: str) -> dict:
    """The career-ops shape with every named tab back on a bare shell."""
    space = career_ops_space(folder)
    for tab in space["tabs"]:
        tab["terminals"][0]["app"] = None
        tab["terminals"][0]["status"] = None
    return space


# The field case: an orchestrator with its Pi, and tabs the human named and
# left on a bare shell. They are the team, and nobody is in them yet.
AGENT_LESS_ROLES = ["Junior", "Tester", "Senior"]


# The offer as the human reads it, copied from the specification: the test must
# not build it with the same code the command uses.
THE_OFFER = """\
Three tabs are named but have no agent running: Junior, Tester, Senior.

  1) Start Pi in them now (recommended)   closes each tab and reopens it with the
                                          role's bootstrap; the tab id changes
  2) Later - do not touch them; they stay pending

Choose 1 start / 2 later (default 2 later): """


def space_with_agent_less_roles(folder: str, caller: bool = True) -> dict:
    """An orchestrator running its Pi, every other named tab on a shell, and the
    tabs that are never roles: the setup marker, Herdr's numeric default and,
    unless a test counts the report lines, the pane this command runs in."""
    tabs = [role_tab(1, "Senior Orchestrator", folder)]
    tabs += [role_tab(number, name, folder, app=None)
             for number, name in enumerate(AGENT_LESS_ROLES, start=2)]
    tabs.append(role_tab(5, "Torcha", folder, app=None))
    tabs.append(role_tab(6, "7", folder, app=None))
    if caller:
        own = role_tab(7, "Scratch", folder, app=None)
        own["terminals"][0]["pid"] = os.getpid()
        tabs.append(own)
    return {"id": "sp01", "name": "proj", "folder": folder, "active": True,
            "tabs": tabs}


def fill_the_roles(project):
    """What the setup Pi does: write a role and instructions into the skeleton."""
    path = project.root / ".torcha" / "agents.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for tab in data["tabs"]:
        tab["role"] = tab.get("role") or "Coordinates its part of the team."
        tab["instructions"] = tab.get("instructions") or "- Stay in scope."
    path.write_text(json.dumps(data))


def without_prefix(text: str) -> str:
    """The run's narration as the human reads it, without the `[torcha]` mark."""
    return "\n".join(line[len("[torcha] "):] if line.startswith("[torcha] ")
                     else line for line in text.splitlines())


def start_offer_run(project, monkeypatch, answer=None, caller=True):
    """A first run where the offer applies, with the interview stubbed out."""
    (project.root / ".torcha/agents.json").unlink()
    project.state.write_text(json.dumps({
        "spaces": [space_with_agent_less_roles(str(project.root), caller)],
        "calls": []}))
    monkeypatch.setattr(project.module.init_module.sys.stdin, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module.sys.stdout, "isatty",
                        lambda: True)
    monkeypatch.setattr(project.module.init_module, "_run_interview",
                        lambda path, exe: fill_the_roles(project) or 0)
    # Los dos mandos viven con el código que los usa (`init_launch`): parchearlos
    # en `init.py` escribiría en un nombre que nadie lee, y el test pasaría sin
    # afirmar nada.
    monkeypatch.setattr(project.module.init_launch, "AGENT_TIMEOUT", 0.2)
    monkeypatch.setattr(project.module.init_launch, "AGENT_INTERVAL", 0.01)
    if answer is not None:
        project.answers = [answer]


def team_space(folder: str) -> dict:
    """One space where the team declared in TABS is already live."""
    return {"id": "sp01", "name": "proj", "folder": folder, "active": True,
            "tabs": [role_tab(index, tab["name"], folder)
                     for index, tab in enumerate(TABS, start=1)]}


def add_live_tab(space: dict, name: str, app="pi", pid=None) -> dict:
    """One more tab in the space, with its own tab, terminal and pane ids."""
    tab = role_tab(len(space["tabs"]) + 1, name, space["folder"], app=app)
    if pid is not None:
        tab["terminals"][0]["pid"] = pid
    space["tabs"].append(tab)
    return tab


def what_one_init_asks(project, monkeypatch):
    """One `init()`, and every question it asks about the tree it runs in.

    A parent pid is counted where the walk asks `ps` for it and a herdr-core
    question where the lookup asks `hc`, so asking the same thing twice shows up
    as the same pid or the same argv twice. Both wrappers answer for real.
    """
    herdr = project.module.herdr
    parents: list[int] = []
    asked_parent = herdr._parent_pid

    def counting_parent_pid(pid):
        parents.append(pid)
        return asked_parent(pid)

    monkeypatch.setattr(herdr, "_parent_pid", counting_parent_pid)
    asks: list[list[str]] = []
    answered = herdr.run_hc

    def counting_run_hc(args):
        asks.append(list(args))
        return answered(args)

    monkeypatch.setattr(herdr, "run_hc", counting_run_hc)
    space = team_space(str(project.root))
    project.state.write_text(json.dumps({"spaces": [space], "calls": []}))

    assert project.module.init() == 0
    return parents, asks


def make_tab(module, name, app=None, candidate=None):
    return module.live.LiveTab(name=name, app=app, status=None, active=False,
                               renamed=module.live.is_renamed(name),
                               candidate=candidate)


def declare(project, *keys):
    """`agents.json` declaring exactly these roles of the team fixture (TABS).

    `status` answers for the team the configuration declares *and* the registry
    records, so a fixture whose file declares five roles while one is registered
    is a project the three sources disagree about: the command reports four
    `not adopted` roles and exits 1, which is not what those tests are about. A
    test about one role declares one role.
    """
    known = {tab["key"]: tab for tab in TABS}
    unknown = [key for key in keys if key not in known]
    assert not unknown, f"no such role in the team fixture: {unknown}"
    path = project.root / ".torcha" / "agents.json"
    config = json.loads(path.read_text())
    config["tabs"] = [dict(known[key]) for key in keys]
    path.write_text(json.dumps(config))
    return config


def status_registry_tabs():
    """Four of the five declared roles adopted, each in a different state."""
    return {
        "orchestrator": {"name": "Orquestador", "tab_id": "tb1",
                         "terminal_id": "t1", "pane_id": "p1", "app": "pi",
                         "pid": 500, "session_id": "01a1f453-0174-7369"},
        "worker_1": {"name": "Worker 1", "tab_id": "tb2", "terminal_id": "t2",
                     "pane_id": "p2", "app": None, "pid": None,
                     "session_id": None},
        "worker_2": {"name": "Worker 2", "tab_id": "tb-missing",
                     "terminal_id": "t9", "pane_id": "p9", "app": "pi",
                     "pid": 600, "session_id": "02b2b2b2-2222-4222"},
        "worker_3": {"name": "Worker 3", "tab_id": "tb3", "terminal_id": "t3",
                     "pane_id": "p3", "app": "pi", "pid": 500,
                     "session_id": "03c3c3c3-3333-4333"},
    }


def status_live_tabs():
    """The live world the five-state table reads: each tab runs what was recorded.

    The two tabs whose foreground the table rules on carry the recorded
    `--session-id`, so the table still says `alive` and `moved` for the reasons it
    was written for (a pid that changed, a shell with no agent) and not because a
    bare `pi` was mistaken for the role's conversation.
    """
    return [live_tab("tb1", "Orquestador", "t1", pid=500,
                     session="01a1f453-0174-7369"),
            live_tab("tb2", "Worker 1", "t2", app=None),
            live_tab("tb3", "Worker 3", "t3", pid=777,
                     session="03c3c3c3-3333-4333")]


def status_rows(stdout):
    """The role lines, without the `[torcha] ` prefix and keeping the padding.

    The detail lines under a role are indented further, so a line whose first
    character after the two-space indent is another space is not a role.
    """
    return [line[len("[torcha] "):] for line in stdout.splitlines()
            if line.startswith("[torcha]   ") and line[11:12] != " "]


def recover_registry(project):
    """Two roles: one running, one whose terminal no longer holds an agent."""
    write_registry(project, tabs={
        "orchestrator": {"name": "Orquestador", "tab_id": "tb1", "terminal_id": "t1",
                         "pane_id": "p1", "app": "pi", "pid": 500,
                         "session_id": "11111111-1111-4111-8111-111111111111"},
        "worker_1": {"name": "Worker 1", "tab_id": "tb2", "terminal_id": "t2",
                     "pane_id": "p2", "app": None, "pid": None, "session_id": None},
    })


def registry_bytes(project):
    return (project.root / ".torcha" / "registry.json").read_bytes()


def sent(project):
    """What the fake herdr-core accepted as text for a terminal."""
    return project.read_state().get("hc_sent", [])


def catch_up_text(project, **overrides):
    """The catch-up as the command renders it, with every field it names."""
    fields = {"project": "proj", "key": "orchestrator", "name": "Orquestador"}
    fields.update(overrides)
    return project.module.recover_module.CATCH_UP.format(**fields)


def run_cli(project, *args, path=None):
    """The real entry point, with `--project` applied before the subcommand.

    `path` replaces PATH for the run, so a test can decide which binaries do not
    exist instead of inheriting this machine's own.
    """
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(SRC_DIR), env.get("PYTHONPATH", "")]).rstrip(os.pathsep)
    if path is not None:
        env["PATH"] = str(path)
    return subprocess.run(
        [sys.executable, "-m", "torcha", "--project", str(project.root), *args],
        cwd=project.root, env=env, capture_output=True, text=True)


def without_binaries(project):
    """An empty PATH directory: every binary, `herdr-app` included, is missing."""
    directory = project.root.parent / "no-binaries"
    directory.mkdir(exist_ok=True)
    return directory


def snapshot_tree(root):
    return {str(path.relative_to(root)): path.read_bytes()
            for path in sorted(root.rglob("*")) if path.is_file()}


def make_old_layout(project):
    """The data of an adopted project, under the old directory name."""
    data = project.root / ".torcha"
    write_registry(project)
    (data / "bootstrap").mkdir(exist_ok=True)
    (data / "bootstrap" / "orchestrator.md").write_text("Bootstrap text.\n")
    (data / "handoffs").mkdir(exist_ok=True)
    (data / "handoffs" / "2026-11-25.md").write_text("# Handoff\n")
    legacy = project.root / ".agentorch"
    data.rename(legacy)
    return legacy


CLI_DOC = Path(__file__).resolve().parent.parent / "docs" / "cli.md"


# A command section is `## `torcha start``; the shared sections have no
# backticks and are not compared with the parsers.
COMMAND_HEADING = re.compile(r"^## `(torcha(?: [^`]*)?)`\s*$")


def parsers_from_the_cli():
    """Every parser `torcha.cli` defines: the root, then each subcommand.

    The parsers come from the module itself, not from the `--help` text it
    renders, so the test states the contract and not one formatting of it.
    `main()` is the only place the tree is built, so its single `parse_args()`
    call is intercepted before anything is resolved or executed.
    """
    if str(SRC_DIR) not in sys.path:
        sys.path.insert(0, str(SRC_DIR))
    import argparse
    import torcha.cli as cli

    captured = {}

    class Intercepted(Exception):
        pass

    def intercept(self, args=None, namespace=None):
        captured.setdefault("root", self)
        raise Intercepted

    original = argparse.ArgumentParser.parse_args
    argparse.ArgumentParser.parse_args = intercept
    try:
        with pytest.raises(Intercepted):
            cli.main()
    finally:
        argparse.ArgumentParser.parse_args = original

    found = []

    def walk(parser, path):
        found.append((path, parser))
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, child in action.choices.items():
                    walk(child, f"{path} {name}")

    walk(captured["root"], "torcha")
    return found


def interface_of(parser):
    """The options and positionals one parser defines, `-h`/`--help` aside."""
    import argparse
    names = []
    for action in parser._actions:
        if isinstance(action, (argparse._HelpAction, argparse._SubParsersAction)):
            continue
        names.append(max(action.option_strings, key=len)
                     if action.option_strings else action.dest)
    return names


def documented_sections():
    """The command sections of docs/cli.md, in document order."""
    sections = []
    body = None
    for line in CLI_DOC.read_text(encoding="utf-8").splitlines():
        heading = COMMAND_HEADING.match(line)
        if heading:
            body = []
            sections.append((heading.group(1), body))
        elif line.startswith("## "):
            body = None
        elif body is not None:
            body.append(line)
    return [(path, "\n".join(lines)) for path, lines in sections]


def documented_names(body):
    """The names in the `### Arguments and options` table of one section."""
    names, inside = [], False
    for line in body.splitlines():
        if line.startswith("### "):
            inside = line.strip().lower() == "### arguments and options"
            continue
        if not inside or not line.startswith("|"):
            continue
        cell = line.split("|")[1].strip()
        found = re.fullmatch(r"`([^`]+)`", cell)
        if found:
            names.append(found.group(1).strip())
    return names


def documented_usage(body):
    """The `usage:` line of one section, with its wrapping neutralised."""
    line = next((line for line in body.splitlines()
                 if line.strip().startswith("usage: ")), None)
    return " ".join(line.split()) if line else None


REPO_ROOT = Path(__file__).resolve().parent.parent


def flat(text: str) -> str:
    """One line per sentence, so a wrapped message is still one assertion."""
    return " ".join(text.split())


OFFER_PROMPT = "Choose 1 local / 2 global / 3 manual (default 3 manual):"


MEMORY_PROMPT = "Choose 1 setup / 2 homebrew / 3 manual (default 3 manual):"


ENGRAM_BREW = ["brew", "install", "gentleman-programming/tap/engram"]


ENGRAM_SETUP = ["engram", "setup", "pi"]


ENGRAM_GO = "go install github.com/Gentleman-Programming/engram/v3/cmd/engram@latest"


def memory_check(capsys):
    payload = json.loads(capsys.readouterr().out)
    return next(check for check in payload["checks"] if check["name"] == "memory")


def _fixed_hc(monkeypatch, herdr, cwd, pid):
    """Answer `hc ls`/`hc get` from a fixed listing, without a process."""
    def fake(args):
        if args == ["ls"]:
            payload = {"terminals": [{"address": "t-x", "cwd": cwd}]}
        else:
            payload = {"foreground": {"pid": pid}}
        return subprocess.CompletedProcess(["hc", *args], 0, json.dumps(payload), "")
    monkeypatch.setattr(herdr, "run_hc", fake)
