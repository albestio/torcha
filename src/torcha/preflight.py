"""Preflight: whether this machine has a Pi that can answer.

Everything here asks Pi, or reads what Pi wrote, instead of guessing:

- `pi auth check` requires `--provider` or `--model`: with neither it errors, so
  the provider candidates come from the keys of the store `pi auth login`
  writes. `--no-refresh` is what makes the question free of side effects.
- The exit code is Pi's own verdict: 0 `ready`, 1 `not_ready`, 2 `invalid`.
- `pi install` is the only action this module takes, and only after a human
  answered. What it wrote is read back from the settings file of that scope;
  nothing here claims a provider works, because only Pi can say that.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from shutil import which

from . import project
from .output import note

# `pi auth login` writes this file. A test replaces it, so no run reads `~`.
AUTH_FILE = Path.home() / ".pi" / "agent" / "auth.json"

# `pi install` without `-l` writes this one: the configuration of every project.
GLOBAL_SETTINGS = Path.home() / ".pi" / "agent" / "settings.json"

# `pi install -l` writes inside the project, and Pi reads it only after trust.
LOCAL_SETTINGS_NAME = ".pi/settings.json"

# Where Claude Code keeps its configuration, for "this looks like Claude Code".
CLAUDE_DIR = Path.home() / ".claude"

INSTALL_SOURCE = "github.com/earendil-works/pi-claude-code"
INSTALL_URL = f"https://{INSTALL_SOURCE}"

READY, NOT_READY, INVALID, UNRUNNABLE = "ready", "not_ready", "invalid", "unrunnable"

LOCAL, GLOBAL = "local", "global"


def run_command(command: list[str]) -> subprocess.CompletedProcess:
    """The only place preflight runs another binary. A test replaces it."""
    return subprocess.run(command, text=True, capture_output=True, check=False)


def ask() -> str:
    """The only place preflight reads the terminal. A test replaces it.

    The question is printed by the caller, on the stream the run narrates on, so
    a `--json` run keeps stdout for the object and a test can read the answer.
    """
    return input()


def local_settings() -> Path:
    """The settings file `pi install -l` writes in the project being acted on."""
    return project.PROJECT_DIR / LOCAL_SETTINGS_NAME


def settings_path(scope: str) -> Path:
    """The file `pi install` writes in that scope."""
    return local_settings() if scope == LOCAL else GLOBAL_SETTINGS


def providers(path: Path | None = None) -> list[str]:
    """Providers with a stored credential: the keys of the auth store.

    Sorted so the same store always produces the same question, and empty when
    the file is absent, unreadable or not the object `pi auth login` writes.
    """
    store = AUTH_FILE if path is None else path
    try:
        data = json.loads(Path(store).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, dict):
        return []
    return sorted(str(key) for key in data)


def check_provider(provider: str) -> tuple[str, str]:
    """Pi's verdict on one stored provider, and what it answered.

    Never a bare `pi auth check`: without `--provider` or `--model` Pi refuses
    the question, so there is nothing to learn from asking it.
    """
    command = ["pi", "auth", "check", "--provider", provider, "--no-refresh"]
    try:
        result = run_command(command)
    except OSError as exc:
        return UNRUNNABLE, f"'pi' could not be run: {exc}"
    answer = (result.stdout or "").strip()
    return {0: READY, 1: NOT_READY, 2: INVALID}.get(result.returncode, INVALID), answer


@dataclass(frozen=True)
class Credentials:
    """What Pi can authenticate with, and the sentence that says so."""

    providers: tuple[str, ...] = ()
    ready: str | None = None
    detail: str = ""

    @property
    def usable(self) -> bool:
        return self.ready is not None


def resolve() -> Credentials:
    """Whether any stored provider answers `pi auth check` as ready.

    Candidates are asked in order until one answers `ready`, so a stale token
    next to a good one is a warning, not a refusal. When none is ready the
    report describes the first candidate, which is the one a human would fix.
    """
    names = tuple(providers())
    stored = f"; stored: {', '.join(names)}" if len(names) > 1 else ""
    if not names:
        return Credentials((), None,
                           f"no stored credential in {AUTH_FILE}: run "
                           "'pi auth login <provider>'")
    states = []
    for name in names:
        state, answer = check_provider(name)
        states.append((name, state, answer))
        if state == READY:
            return Credentials(names, name,
                               f"provider '{name}' is ready{stored}")
    name, state, answer = states[0]
    if state == NOT_READY:
        return Credentials(names, None,
                           f"provider '{name}' is not ready (expired or "
                           f"incomplete): run 'pi auth login {name}'{stored}")
    if state == INVALID:
        return Credentials(names, None,
                           f"provider '{name}' is not valid: run "
                           f"'pi auth login {name}'{stored}")
    return Credentials(names, None,
                       f"the credential could not be checked ({answer}): put "
                       "'pi' on PATH, or run 'pi auth login <provider>'")


def no_interview_message(credentials: Credentials) -> str:
    """Why `init` did not hand the terminal to Pi, and what unblocks it."""
    return ("The setup interview was not opened: a Pi session with no ready "
            f"provider cannot answer, and nothing would be written. "
            f"{credentials.detail}. Other ways out: give a provider its key in "
            "the environment (for example ANTHROPIC_API_KEY) and run "
            "'torcha init' again. This run continues and the configuration is "
            "still written.")


OFFER = """\
No Pi provider is ready, and this project looks like it uses Claude Code.

The bridge below lets Pi use your Claude subscription by routing requests
through the Claude Code CLI. It counts against your Claude quota and is
experimental. You can install it now, or print the command and run it yourself.

  1) Local  - install now for this project only: .pi/settings.json
              Pi loads it after you grant project trust for this directory.
  2) Global - install now for every project: ~/.pi/agent/settings.json
              No trust step, and it changes your personal Pi configuration.
  3) Manual - install nothing; print the command and carry on."""

PROMPT = "Choose 1 local / 2 global / 3 manual (default 3 manual): "

MANUAL = f"""\
  For this project:  pi install -l {INSTALL_URL}
  For every project: pi install    {INSTALL_URL}
  `-l` writes .pi/settings.json here and loads after project trust; the other
  form writes ~/.pi/agent/settings.json and affects every project."""


def parse_scope(answer: str) -> tuple[bool, str | None]:
    """(recognised, scope) for one answer; scope None means Manual.

    The names are accepted as well as the numbers, and an empty answer is the
    default. Anything else is not recognised, so the caller re-asks instead of
    guessing which scope was meant.
    """
    key = answer.strip().casefold()
    if key in ("1", LOCAL):
        return True, LOCAL
    if key in ("2", GLOBAL):
        return True, GLOBAL
    if key in ("3", "manual", ""):
        return True, None
    return False, None


def declared_entries(path: Path) -> list[str]:
    """Every entry of a Pi settings file that names the bridge source.

    Read, not assumed: a settings file is JSON, and `pi install` may write the
    source into any list it chooses.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    found: list[str] = []

    def walk(value: object) -> None:
        if isinstance(value, str):
            if INSTALL_SOURCE in value:
                found.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(data)
    return found


def claude_code_here() -> bool:
    """Whether this machine looks like it uses Claude Code: binary or folder."""
    return which("claude") is not None or CLAUDE_DIR.is_dir()


def should_offer(credentials: Credentials) -> bool:
    """The exact conditions of the offer, and nothing else shows it.

    The terminal being interactive is the caller's business: this decides the
    rest, and a project that already declares the bridge is not asked again.
    """
    return (not credentials.usable
            and which("pi") is not None
            and claude_code_here()
            and not declared_entries(local_settings()))


def _chosen_scope(say) -> str | None:
    """Ask once, re-ask once on an unknown answer, then mean Manual."""
    say(PROMPT)
    answer = ask()
    recognised, scope = parse_scope(answer)
    if recognised:
        return scope
    say(f"'{answer.strip()}' is not one of the three options: asking once more.")
    say(PROMPT)
    answer = ask()
    recognised, scope = parse_scope(answer)
    if recognised:
        return scope
    say("No option was chosen: nothing is installed.")
    return None


def maybe_offer_install(credentials: Credentials, say=note) -> str | None:
    """Offer the bridge when it applies; return the scope installed, or None.

    Manual is a real outcome, not a refusal: it prints both forms so the choice
    survives this run.
    """
    if not should_offer(credentials):
        return None
    say(OFFER)
    scope = _chosen_scope(say)
    if scope is None:
        say("Nothing was installed. Run either form yourself when you want it:")
        say(MANUAL)
        return None
    return install(scope, say=say)


def install(scope: str, say=note) -> str | None:
    """Run `pi install` in that scope, then report only what the file says."""
    command = ["pi", "install"] + (["-l"] if scope == LOCAL else []) + [INSTALL_URL]
    try:
        result = run_command(command)
    except OSError as exc:
        say(f"The install did not run: {exc}. Nothing was installed and the run "
            "continues.")
        return None
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        say(f"The install failed (exit {result.returncode})"
            + (f": {detail}" if detail else "")
            + f". Nothing was installed and the run continues; by hand: "
            f"{' '.join(command)}")
        return None
    path = settings_path(scope)
    entries = declared_entries(path)
    if not entries:
        say(f"{' '.join(command)} finished, but {path} does not declare "
            f"{INSTALL_SOURCE}: nothing is claimed and the run continues.")
        return None
    written = ", ".join(f"'{entry}'" for entry in entries)
    caveat = ("Pi loads it after you grant project trust for this directory"
              if scope == LOCAL
              else "It is your personal Pi configuration and now affects every project")
    say(f"{'Local' if scope == LOCAL else 'Global'} scope written to {path}: "
        f"{written}.")
    say(f"{caveat}. It counts against your Claude quota and the bridge is "
        "experimental.")
    say("Whether the provider works is not knowable from here: run "
        "/claude-code-status inside Pi to confirm it, then 'torcha init' again "
        "for the setup interview.")
    return scope
