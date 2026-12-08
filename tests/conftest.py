# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The fixtures every test module shares."""

from __future__ import annotations

import json
import os
import subprocess

import pytest

from support import FAKE_HC, FAKE_HERDR, Project, TABS, install_fake_pi, load_modules


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "proj"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                    "commit", "-q", "--allow-empty", "-m", "init"],
                   cwd=root, check=True)

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "herdr-app"
    fake.write_text(FAKE_HERDR)
    fake.chmod(0o755)
    core = bin_dir / "hc"
    core.write_text(FAKE_HC)
    core.chmod(0o755)
    # `pi` también es un binario del entorno, y su ausencia en un runner cambiaba
    # el camino: `init` no abre la entrevista si no lo encuentra, así que ocho
    # tests de las ofertas pasaban solo en una máquina con Pi instalado. Un fichero
    # aquí los hace herméticos; el que necesite «no hay Pi» lo quita o stubea
    # `which` explícitamente.
    agent = bin_dir / "pi"
    agent.write_text("#!/bin/sh\nexit 0\n")
    agent.chmod(0o755)

    state = tmp_path / "herdr-state.json"
    state.write_text(json.dumps({"spaces": [], "calls": []}))

    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_HERDR_STATE", str(state))
    # An author for the run, so no test depends on this machine's
    # `git config user.email`. A test about the resolution unsets it.
    monkeypatch.setenv("TORCHA_AUTHOR", "test-author")

    module = load_modules()
    torcha_dir = root / ".torcha"
    monkeypatch.setattr(module.paths, "PROJECT_DIR", root)
    monkeypatch.setattr(module.paths, "PROJECT_NAME", root.name)
    monkeypatch.setattr(module.paths, "TORCHA_DIR", torcha_dir)
    monkeypatch.setattr(module.paths, "CONFIG_FILE", torcha_dir / "agents.json")
    monkeypatch.setattr(module.paths, "REGISTRY_FILE", torcha_dir / "registry.json")
    monkeypatch.setattr(module.paths, "BOOTSTRAP_DIR", torcha_dir / "bootstrap")
    monkeypatch.setattr(module.paths, "LOCAL_FILE", torcha_dir / "local.json")

    torcha_dir.mkdir(parents=True, exist_ok=True)
    (torcha_dir / "agents.json").write_text(
        json.dumps({"pi": {"executable": "pi", "bootstrap": "greet"}, "tabs": TABS}))

    project = Project(root, module, state, bin_dir)
    install_fake_pi(project, monkeypatch)
    return project


@pytest.fixture
def pi_agent(tmp_path, monkeypatch):
    """A throwaway Pi agent directory: its session store and its model catalogue."""
    agent_dir = tmp_path / "pi-agent"
    (agent_dir / "sessions").mkdir(parents=True)
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(agent_dir))
    # The store of the machine running the suite is not a fixture: a role's
    # session id must only ever resolve against the throwaway store.
    monkeypatch.delenv("PI_SESSION_FILE", raising=False)
    return agent_dir
