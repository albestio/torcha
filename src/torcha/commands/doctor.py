# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The doctor command: check the preconditions torcha needs.

It only reports. Fixing is `init`'s job, and a diagnostic that mutates the system
it is diagnosing is not a diagnostic.

The name is the one the ecosystem already uses for this question — `brew doctor`,
`npm doctor`, `flutter doctor` — because `check` in cargo and npm means *compile*.
The 13 checks, their order, the payload and the exit-code rule are unchanged.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from shutil import which
from typing import Any

from .. import preflight, project
from ..bootstrap import (bootstrap_disagreement, bootstrap_mode,
                         recorded_bootstrap_mode)
from ..config import load_config
from ..errors import TorchaError
from ..herdr import core_report
from ..output import log, note
from ..registry import load_registry

OK, WARN, FAIL = "ok", "warn", "fail"


def _check_python() -> tuple[str, str]:
    current = ".".join(str(part) for part in sys.version_info[:3])
    if sys.version_info >= (3, 10):
        return OK, f"{current} (requires >=3.10)"
    return FAIL, f"{current}; requires >=3.10"


def _check_binary(name: str) -> tuple[str, str]:
    path = which(name)
    return (OK, path) if path else (FAIL, "not on PATH")


def _check_repo() -> tuple[str, str]:
    result = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"],
                            cwd=project.PROJECT_DIR, text=True,
                            capture_output=True, check=False)
    if result.returncode == 0 and result.stdout.strip() == "true":
        return OK, str(project.PROJECT_DIR)
    return FAIL, f"{project.PROJECT_DIR} is not a git repository"


def _check_herdr_app() -> tuple[str, str]:
    path = which("herdr-app")
    if path is None:
        return FAIL, "not on PATH"
    result = subprocess.run(["herdr-app", "--version"], text=True,
                            capture_output=True, check=False)
    version = (result.stdout or "").strip() or "unknown version"
    return OK, f"{version} ({path})"


def _check_core() -> tuple[str, str]:
    if which("hc") is None:
        return FAIL, "not on PATH"
    ok, detail = core_report()
    return (OK if ok else FAIL), detail


def _check_config() -> tuple[tuple[str, str], str]:
    """Returns the check and the configured pi executable."""
    if not project.CONFIG_FILE.exists():
        return (WARN, "there is no agents.json; 'init' will create a default one"), "pi"
    try:
        config = load_config()
    except TorchaError as exc:
        return (FAIL, str(exc)), "pi"
    executable = config["pi"]["executable"]
    mode = bootstrap_mode(config)
    return (OK, f"{len(config['tabs'])} tab(s), bootstrap={mode}, pi={executable}"), executable


def _check_pi(executable: str) -> tuple[str, str]:
    path = which(executable)
    return (OK, path) if path else (FAIL, f"'{executable}' is not on PATH")


def _check_hc() -> tuple[str, str]:
    """`hc` (herdr-core) is a launch need of its own: torcha sends prompts
    through it and asks it whether an agent is alive."""
    return _check_binary("hc")


def _check_credentials() -> tuple[str, str]:
    """Which provider Pi would answer with. A warning, never a failure: a
    project can be configured on a machine whose credential is still missing,
    and `torcha init` is where that gets fixed."""
    credentials = preflight.resolve()
    return (OK if credentials.usable else WARN), credentials.detail


def _check_memory() -> tuple[str, str]:
    """Whether Pi has the memory tools the team's prompts ask for.

    A warning, never a failure: a project can be configured on a machine with no
    memory yet, and the offer in `torcha init` is where that gets fixed. The
    binary is not the answer — the declaration in Pi's MCP file is, because
    that is what an agent reads — and whether the daemon answers is `engram ps`,
    which this diagnostic does not run.
    """
    state = preflight.memory()
    if state.wired:
        written = ", ".join(f"'{entry}'" for entry in state.declared)
        return OK, f"Pi has the memory tools: {preflight.MCP_FILE} names {written}"
    if state.installed:
        return WARN, (f"'engram' is at {state.binary}, but Pi declares no memory "
                      "tools: run 'engram setup pi'")
    brew = " ".join(preflight.HOMEBREW_COMMAND)
    go = " ".join(preflight.GO_COMMAND)
    return WARN, ("no Engram: Pi declares no memory tools, so nothing survives "
                  f"between sessions; install it with '{brew}' or '{go}', then "
                  "run 'engram setup pi'")


def _check_bootstrap() -> tuple[str, str]:
    """Report the files `pi` reads that do not hold the mode their role expects.

    The expected mode is not always the configured one: a swap renders `recover`
    for the successor it launches and records that on the role's registry entry,
    and those files are as correct as the configured ones. The comparison is
    `bootstrap_disagreement` itself, the sentence `torcha start` refuses on, so
    this check can never warn about a state a launch accepts.

    It is a finding, never a failure: nothing here is broken enough to stop the
    tool, and a disagreement is reconciled by `torcha init`. Before the first
    `init` there is no directory and no `pi` session has read anything, so a
    project that never wrote prompts is not reported.
    """
    if not project.CONFIG_FILE.exists():
        return OK, "no agents.json; there is nothing to compare"
    try:
        config = load_config()
    except TorchaError as exc:
        return OK, f"the configuration could not be read: {exc}"
    mode = bootstrap_mode(config)
    if mode == "none":
        return OK, "bootstrap is none; no prompt is read"
    if not project.BOOTSTRAP_DIR.is_dir():
        return OK, "no bootstrap file has been written yet"
    entries = _registry_tabs()
    problems = []
    recorded = []
    for item in config.get("tabs") or []:
        entry = entries.get(item["key"])
        problem = bootstrap_disagreement(item["key"], item, config, entry)
        if problem is not None:
            problems.append(f"{item['key']}: {problem}")
        elif recorded_bootstrap_mode(entry):
            recorded.append(str(item["key"]))
    if problems:
        return WARN, "; ".join(problems)
    if recorded:
        # Saying "match bootstrap=greet" would be false for a role whose file a
        # swap rendered in `recover` on purpose, so that role is named instead.
        return OK, (f"{len(config.get('tabs') or [])} file(s) match: "
                    f"bootstrap={mode}, and the mode a swap recorded for "
                    f"{', '.join(recorded)}")
    return OK, f"{len(config.get('tabs') or [])} file(s) match bootstrap={mode}"


def _registry_tabs() -> dict[str, Any]:
    """The registry entries, for the one check that needs a role's recorded mode.

    A registry that cannot be read answers nothing here: `_check_registry`
    reports that in its own check, and this one is about the prompts. The
    comparison then falls back to `agents.json`, as it does for a registry
    written before the mode was recorded.
    """
    if not project.REGISTRY_FILE.exists():
        return {}
    try:
        registry = load_registry()
    except TorchaError:
        return {}
    tabs = (registry.get("herdr") or {}).get("tabs")
    if not isinstance(tabs, dict):
        return {}
    return {str(key): entry for key, entry in tabs.items()
            if isinstance(entry, dict)}


def _check_registry() -> tuple[str, str]:
    if not project.REGISTRY_FILE.exists():
        return WARN, "there is no registry; run 'torcha init'"
    try:
        registry = load_registry()
    except TorchaError as exc:
        return FAIL, str(exc)
    status = registry.get("status")
    if status == "ready":
        space = (registry.get("herdr") or {}).get("space_id")
        return OK, f"ready, space {space}"
    detail = f"state {status!r}"
    if registry.get("error"):
        detail += f": {registry['error']}"
    return WARN, detail


def _check_writable() -> tuple[str, str]:
    directory = project.TORCHA_DIR if project.TORCHA_DIR.exists() else project.PROJECT_DIR
    try:
        with tempfile.NamedTemporaryFile(dir=directory, prefix=".torcha-check-"):
            pass
    except OSError as exc:
        return FAIL, f"cannot write to {directory}: {exc}"
    return OK, str(directory)


def doctor(as_json: bool = False) -> int:
    config_check, executable = _check_config()
    checks = [
        ("python", _check_python()),
        ("git", _check_binary("git")),
        ("repository", _check_repo()),
        ("herdr-app", _check_herdr_app()),
        ("hc", _check_hc()),
        ("herdr-core", _check_core()),
        ("config", config_check),
        ("pi", _check_pi(executable)),
        ("credentials", _check_credentials()),
        ("memory", _check_memory()),
        ("bootstrap", _check_bootstrap()),
        ("registry", _check_registry()),
        ("permissions", _check_writable()),
    ]

    failures = [name for name, (state, _) in checks if state == FAIL]
    warnings = [name for name, (state, _) in checks if state == WARN]

    if as_json:
        print(json.dumps({
            "checks": [{"name": name, "state": state, "detail": detail}
                       for name, (state, detail) in checks],
            "summary": {"total": len(checks), "failures": failures,
                        "warnings": warnings},
        }, indent=2, ensure_ascii=False))
        return 1 if failures else 0

    width = max(len(name) for name, _ in checks)
    for name, (state, detail) in checks:
        log(f"  {name:<{width}}  {state:<5} {detail}")
    log(f"{len(checks)} check(s) · {len(failures)} failure(s), "
        f"{len(warnings)} warning(s)")
    if failures:
        note("Run 'torcha init' once the preconditions are resolved.")
    return 1 if failures else 0
