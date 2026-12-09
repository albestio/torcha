# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The handoff document: contract, validation and storage.

A handoff is the operational state of one role at one moment. It is a file, not a
memory entry, because the session swap validates it (schema, ids, checksum)
before replacing anything: a memory store cannot be a validation target.

It is never versioned. The current handoff is gitignored and the chain of
revisions lives in Engram, where each new one supersedes the previous.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from . import project
from .errors import TorchaError

SCHEMA_VERSION = 1
STATUSES = ("prepared", "consumed", "superseded")

AUTHOR_ENV = "TORCHA_AUTHOR"
LOCAL_AUTHOR_SOURCE = ".torcha/local.json"
GIT_AUTHOR_SOURCE = "git config user.email"

REQUIRED_STRINGS = (
    "handoff_id", "project", "agent_id", "role", "created_at",
    "source_pi_session_id", "status", "objective", "current_state",
)
REQUIRED_STRING_LISTS = (
    "completed", "in_progress", "next_actions", "decisions", "blockers",
    "engram_refs",
)

HEX = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")

# High-confidence credential shapes. A handoff must never carry one.
SECRET_PATTERNS = (
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)\b(password|api[_-]?key|secret[_-]?key)\s*[:=]\s*\S+"),
)


def handoff_dir(role: str) -> Path:
    return project.TORCHA_DIR / "handoffs" / role


def author_slug(author: str) -> str:
    """The directory name an author gets: lowercase, one hyphen, no edges.

    Every run of characters that are not letters or digits becomes a single
    hyphen, so `Ana Núñez <a@b.c>` and `ana--nunez` cannot collide on case or on
    whitespace. It can come back empty — an author of punctuation only — and the
    caller has to refuse that instead of writing to a directory called `-`.
    """
    spaced = "".join(ch if ch.isalnum() else " " for ch in author)
    return "-".join(spaced.split()).lower()


def git_author_email() -> str | None:
    """`git config user.email` in the project, or None when git cannot answer."""
    try:
        result = subprocess.run(["git", "config", "user.email"],
                                cwd=project.PROJECT_DIR, text=True,
                                capture_output=True, check=False)
    except OSError:
        return None
    return result.stdout.strip() or None


def local_author() -> str | None:
    """The `author` of `.torcha/local.json`, or None when the file yields none."""
    path = project.LOCAL_FILE
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    author = data.get("author")
    return author.strip() if isinstance(author, str) and author.strip() else None


def resolve_author() -> tuple[str, str] | None:
    """Who writes this handoff, and where the name came from.

    The order is the one agreed for a team: the environment first, because it
    scopes one run; then `.torcha/local.json`, which is this machine's own answer
    and never committed; then `git config user.email`, which every clone has.
    None means none of them yielded a name, and writing is then refused.
    """
    from_env = os.environ.get(AUTHOR_ENV, "").strip()
    if from_env:
        return from_env, AUTHOR_ENV
    from_local = local_author()
    if from_local:
        return from_local, LOCAL_AUTHOR_SOURCE
    from_git = git_author_email()
    if from_git:
        return from_git, GIT_AUTHOR_SOURCE
    return None


def author_dir(role: str, author: str) -> Path:
    return handoff_dir(role) / author_slug(author)


def handoff_name(handoff_id: str, when: datetime) -> str:
    """The file name of a document: the instant in UTC, then the id's first 8 hex."""
    stamp = when.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{handoff_id[:8]}.json"


def handoff_path(role: str, handoff_id: str, author: str,
                 when: datetime | None = None) -> Path:
    """Where a document is written: one directory per role and author.

    The timestamp is UTC and comes before the id, so a listing of the directory
    reads as a history; the author's slug keeps two people apart in the same role.
    """
    return author_dir(role, author) / handoff_name(
        handoff_id, when or datetime.now(timezone.utc))


HANDOFF_NAME = re.compile(r"^\d{8}T\d{6}Z-[0-9a-f]{8}\.json$")
"""The name this tool gives a document: the UTC write, then the id's first 8 hex.

A name that does not match was not written by this tool — the flat documents of
before this layout among them — and a prune must never decide to delete one.
"""

CONSUMED = "consumed"


def consumed_documents(role: str, author: str) -> list[Path]:
    """The consumed documents of one role and author, newest first.

    Only the author's own directory: the same role written by someone else is a
    different pair and a different history, so a prune here can never reach it.
    A document that cannot be read is left alone rather than guessed about.
    """
    directory = author_dir(role, author)
    try:
        candidates = [path for path in directory.glob("*.json")
                      if path.is_file() and HANDOFF_NAME.match(path.name)]
    except OSError:
        return []
    found: list[Path] = []
    for path in candidates:
        try:
            data = load_handoff(path)
        except TorchaError:
            continue
        if data.get("status") == CONSUMED:
            found.append(path)
    return sorted(found, key=handoff_recency, reverse=True)


def prune_consumed(role: str, author: str, keep: int) -> list[Path]:
    """Delete the consumed documents beyond `keep`, newest first.

    Returns what it removed, because deleting is never silent: the caller names
    every file. A `prepared` document is never touched — it is the one a
    successor is about to read — and neither is anything this tool did not write.
    """
    removed: list[Path] = []
    for path in consumed_documents(role, author)[keep:]:
        try:
            path.unlink()
        except OSError:
            continue
        removed.append(path)
    return removed


def handoff_documents(role: str) -> list[Path]:
    """Every handoff document of a role, at any depth under its directory.

    Recursive because authors write one level deeper now; documents written
    before that change sit flat in the role directory and are still found.
    """
    return list(_walk_documents(handoff_dir(role)))


def _walk_documents(directory: Path) -> Iterator[Path]:
    try:
        yield from (path for path in directory.glob("*.json") if path.is_file())
        children = [child for child in directory.iterdir()
                    if child.is_dir() and not child.is_symlink()]
    except OSError:
        return
    # A fixed order keeps the walk from depending on the filesystem: the
    # documents are ordered by their own marks afterwards, and a tie is rare but
    # must not be decided by whichever entry the directory happened to list first.
    for child in sorted(children):
        yield from _walk_documents(child)


def handoff_recency(path: Path) -> tuple[int, str, str]:
    """The order between documents: last written wins, then name, then path."""
    return (path.stat().st_mtime_ns, path.name, str(path))


def walk_strings(value: Any, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, child in value.items():
            yield from walk_strings(child, f"{path}.{key}" if path else str(key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk_strings(child, f"{path}[{index}]")


def secret_findings(data: Any) -> list[str]:
    """Fields whose value looks like a credential."""
    findings = []
    for path, text in walk_strings(data):
        if any(pattern.search(text) for pattern in SECRET_PATTERNS):
            findings.append(f"{path}: looks like it contains a credential")
    return findings


def _iso(value: str) -> bool:
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def schema_version_problem(data: Any) -> str | None:
    """The sentence for a document whose version this torcha does not read.

    The field is required and has been since 0.5.0 wrote it, so a document
    without one is broken rather than older, and absence is named as absence. An
    unknown value is named by what arrived, which is the only thing its author
    can act on (S3).
    """
    value = data.get("schema_version") if isinstance(data, dict) else None
    if isinstance(value, int) and not isinstance(value, bool) and value == SCHEMA_VERSION:
        return None
    if value is None:
        return (f"schema_version is missing: this torcha reads "
                f"schema {SCHEMA_VERSION}")
    return (f"schema_version {value!r} is not one this torcha reads: "
            f"it reads schema {SCHEMA_VERSION}")


def schema_version_of(data: dict[str, Any]) -> int:
    """The version a document declares, or a refusal that names what arrived."""
    problem = schema_version_problem(data)
    if problem is not None:
        raise TorchaError(problem)
    return SCHEMA_VERSION


def validate_handoff(data: Any, *, project_name: str | None = None,
                     agent_id: str | None = None) -> list[str]:
    """Everything wrong with a handoff document. An empty list means valid."""
    if not isinstance(data, dict):
        return ["the document is not a JSON object"]

    problems: list[str] = []

    problem = schema_version_problem(data)
    if problem is not None:
        problems.append(problem)

    for field in REQUIRED_STRINGS:
        value = data.get(field)
        if not isinstance(value, str) or not value.strip():
            problems.append(f"'{field}' is missing or is not a non-empty string")

    handoff_id = data.get("handoff_id")
    if isinstance(handoff_id, str) and handoff_id:
        try:
            uuid.UUID(handoff_id)
        except ValueError:
            problems.append(f"'handoff_id' is not a UUID: {handoff_id!r}")

    created_at = data.get("created_at")
    if isinstance(created_at, str) and created_at and not _iso(created_at):
        problems.append(f"'created_at' is not ISO-8601: {created_at!r}")

    # Optional: documents written before authors existed carry no author, and
    # they have to keep validating. Present but empty is a mistake, not a shape.
    if "author" in data:
        author = data.get("author")
        if not isinstance(author, str) or not author.strip():
            problems.append("'author' is present and is not a non-empty string")

    status = data.get("status")
    if isinstance(status, str) and status and status not in STATUSES:
        problems.append(f"'status' must be one of {STATUSES}: {status!r}")

    for field in REQUIRED_STRING_LISTS:
        value = data.get(field)
        if not isinstance(value, list):
            problems.append(f"'{field}' must be a list")
        elif any(not isinstance(item, str) for item in value):
            problems.append(f"'{field}' must contain strings only")

    files = data.get("files_touched")
    if not isinstance(files, list):
        problems.append("'files_touched' must be a list")
    else:
        for index, item in enumerate(files):
            if not isinstance(item, dict):
                problems.append(f"'files_touched[{index}]' must be an object")
                continue
            if not isinstance(item.get("path"), str) or not item["path"].strip():
                problems.append(f"'files_touched[{index}].path' is missing")
            if not isinstance(item.get("reason"), str) or not item["reason"].strip():
                problems.append(f"'files_touched[{index}].reason' is missing")

    validation = data.get("validation")
    if not isinstance(validation, dict):
        problems.append("'validation' must be an object")
    else:
        for field in ("commands_run", "results"):
            value = validation.get(field)
            if not isinstance(value, list) or any(not isinstance(x, str) for x in value):
                problems.append(f"'validation.{field}' must be a list of strings")

    git = data.get("git")
    if not isinstance(git, dict):
        problems.append("'git' must be an object")
    else:
        for field in ("branch", "head", "status_summary"):
            if not isinstance(git.get(field), str) or not git[field].strip():
                problems.append(f"'git.{field}' is missing or empty")
        head = git.get("head")
        if isinstance(head, str) and head and not HEX.match(head):
            problems.append(f"'git.head' is not a 40 or 64 character sha: {head!r}")

    if project_name is not None and data.get("project") != project_name:
        problems.append(f"'project' is {data.get('project')!r}, "
                        f"expected {project_name!r}")
    if agent_id is not None and data.get("agent_id") != agent_id:
        problems.append(f"'agent_id' is {data.get('agent_id')!r}, "
                        f"expected {agent_id!r}")

    problems.extend(secret_findings(data))
    return problems


def newest_handoff(role: str) -> Path | None:
    """The newest handoff document of a role, or None when it has none.

    "Newest" is the last one written, by modification time: that is the document
    the agents are told to read and the one that describes the role now.
    """
    try:
        candidates = handoff_documents(role)
        if not candidates:
            return None
        # El nombre desempata: dos documentos escritos en el mismo instante
        # tienen la misma marca, y sin desempate el "más nuevo" depende del
        # orden del sistema de ficheros — que cambia entre versiones.
        return max(candidates, key=handoff_recency)
    except OSError:
        return None


def load_handoff(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise TorchaError(f"The handoff does not exist: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        # A file cut inside a multi-byte character is a torn write like any
        # other: `read_text` raises `UnicodeDecodeError`, which is not an
        # `OSError`, and in Spanish text the accent is usually the last byte an
        # agent got to write. Every reader gets the same refusal, so the poll
        # that meets it retries instead of ending the run with a traceback.
        raise TorchaError(f"Could not read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise TorchaError(f"The handoff is not a JSON object: {path}")
    return data


def new_handoff(*, agent_id: str, role: str, source_pi_session_id: str,
                objective: str, current_state: str, git_branch: str,
                git_head: str, git_status_summary: str,
                project_name: str | None = None,
                author: str | None = None) -> dict[str, Any]:
    """A handoff with every required field, ready to be filled in and validated."""
    document = {
        "schema_version": SCHEMA_VERSION,
        "handoff_id": str(uuid.uuid4()),
        "project": project_name or project.PROJECT_NAME,
        "agent_id": agent_id,
        "role": role,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source_pi_session_id": source_pi_session_id,
        "status": "prepared",
        "objective": objective,
        "current_state": current_state,
        "completed": [],
        "in_progress": [],
        "next_actions": [],
        "files_touched": [],
        "decisions": [],
        "blockers": [],
        "validation": {"commands_run": [], "results": []},
        "git": {"branch": git_branch, "head": git_head,
                "status_summary": git_status_summary},
        "engram_refs": [],
    }
    if author is not None:
        document["author"] = author
    return document
