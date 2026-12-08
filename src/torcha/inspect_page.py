# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The pages of the inspection surface: HTML built here, no JavaScript.

Server-rendered on purpose. Every view is a URL the human can keep, the browser
needs nothing but HTML and a stylesheet, and the whole surface can be asserted on
as text. It also means the only injection risk is the one function here,
`html.escape`, which is applied to every string that comes from a file: a
handoff's objective is data written by an agent, not markup.
"""

from __future__ import annotations

from html import escape
from typing import Any

from .bootstrap import RENDERED_MODES

STYLE = """
:root { color-scheme: light dark; --fg: #1c1c1e; --dim: #6b6b70; --line: #d8d8dd;
        --bg: #fbfbfc; --panel: #ffffff; --alive: #1a7f37; --bad: #b3261e;
        --warn: #8a5b00; --accent: #2a5db0; }
@media (prefers-color-scheme: dark) { :root { --fg: #e8e8ea; --dim: #9a9aa0;
        --line: #33333a; --bg: #131316; --panel: #1b1b1f; --alive: #4ac26b;
        --bad: #ff6b60; --warn: #e0a94a; --accent: #7aa7ff; } }
* { box-sizing: border-box; }
body { margin: 0; padding: 1.5rem 2rem 4rem; background: var(--bg); color: var(--fg);
       font: 15px/1.5 ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }
header { margin-bottom: 1.5rem; }
h1 { font-size: 1.15rem; margin: 0 0 .35rem; letter-spacing: .01em; }
h2 { font-size: 1.35rem; margin: 0 0 .25rem; }
h3 { font-size: .95rem; text-transform: uppercase; letter-spacing: .08em;
     color: var(--dim); margin: 2rem 0 .6rem; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.path, .dim { color: var(--dim); font-size: .85rem; }
.chips { display: flex; flex-wrap: wrap; gap: .4rem; margin: 0; padding: 0; list-style: none; }
.chips li { border: 1px solid var(--line); border-radius: 999px; padding: .05rem .55rem;
            font-size: .8rem; color: var(--dim); }
.state { font-weight: 600; }
.state.alive { color: var(--alive); }
.state.missing, .state.moved { color: var(--bad); }
.state.unknown, .state.not-adopted { color: var(--warn); }
nav.team { margin: .4rem 0 1.25rem; }
table { border-collapse: collapse; width: 100%; background: var(--panel);
        border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
th, td { text-align: left; padding: .5rem .7rem; border-bottom: 1px solid var(--line);
         font-size: .9rem; vertical-align: top; }
th { font-size: .75rem; text-transform: uppercase; letter-spacing: .07em; color: var(--dim); }
tbody tr:last-child td { border-bottom: none; }
tbody tr:hover { background: color-mix(in oklab, var(--accent) 6%, transparent); }
section.panel { background: var(--panel); border: 1px solid var(--line);
                border-radius: 8px; padding: .9rem 1rem; margin: .6rem 0 1rem; }
pre { margin: .5rem 0 0; padding: .8rem; overflow-x: auto; white-space: pre-wrap;
      word-break: break-word; background: color-mix(in oklab, var(--fg) 4%, transparent);
      border: 1px solid var(--line); border-radius: 6px; font-size: .82rem;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
dl.facts { display: grid; grid-template-columns: max-content 1fr; gap: .2rem .9rem;
           margin: .4rem 0 0; font-size: .88rem; }
dl.facts dt { color: var(--dim); }
dl.facts dd { margin: 0; word-break: break-word; }
.modes { display: flex; gap: .5rem; margin: .2rem 0 .6rem; font-size: .85rem; }
.modes a { border: 1px solid var(--line); border-radius: 6px; padding: .1rem .5rem; }
.modes a.on { background: var(--accent); border-color: var(--accent); color: #fff; }
.warn { border-left: 3px solid var(--warn); padding: .35rem .7rem; margin: .5rem 0;
        background: color-mix(in oklab, var(--warn) 10%, transparent); font-size: .86rem; }
details.handoff { border: 1px solid var(--line); border-radius: 8px; margin: .5rem 0;
                  background: var(--panel); }
details.handoff > summary { cursor: pointer; padding: .55rem .8rem; font-size: .88rem; }
details.handoff[open] > summary { border-bottom: 1px solid var(--line); }
details.handoff .body { padding: .7rem .9rem .9rem; }
.status { font-size: .75rem; text-transform: uppercase; letter-spacing: .06em;
          border: 1px solid var(--line); border-radius: 4px; padding: 0 .35rem;
          color: var(--dim); }
.status.prepared { color: var(--accent); border-color: var(--accent); }
.status.consumed { color: var(--alive); border-color: var(--alive); }
.status.superseded { color: var(--warn); border-color: var(--warn); }
ul.tight { margin: .2rem 0 .6rem; padding-left: 1.1rem; font-size: .88rem; }
ul.tight li { margin: .1rem 0; }
form.action { display: inline-flex; align-items: center; gap: .5rem; margin: 0 .6rem .6rem 0; }
button { font: inherit; font-size: .85rem; padding: .3rem .8rem; border-radius: 6px;
         border: 1px solid var(--accent); background: var(--accent); color: #fff;
         cursor: pointer; }
button.secondary { background: transparent; color: var(--accent); }
code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: .85em; }
footer { margin-top: 3rem; border-top: 1px solid var(--line); padding-top: .6rem;
         color: var(--dim); font-size: .8rem; }
"""


def _doc(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>{STYLE}</style>
</head>
<body>
{body}
<footer>torcha inspect · read-only except the two actions · local loopback only</footer>
</body>
</html>
"""


def _state(state: str) -> str:
    """The verdict as a chip: the vocabulary is `RoleState`'s, never restated."""
    return f'<span class="state {escape(state.replace(" ", "-"))}">{escape(state)}</span>'


def _facts(pairs: list[tuple[str, Any]]) -> str:
    rows = "".join(
        f"<dt>{escape(label)}</dt><dd>{value}</dd>"
        for label, value in pairs if value not in (None, ""))
    return f'<dl class="facts">{rows}</dl>' if rows else ""


def _list(items: list[str]) -> str:
    if not items:
        return ""
    return "<ul class=\"tight\">" + "".join(
        f"<li>{escape(item)}</li>" for item in items) + "</ul>"


def _code(value: Any) -> str:
    return f"<code>{escape(str(value))}</code>"


def _chips(items: list[str]) -> str:
    return "<ul class=\"chips\">" + "".join(
        f"<li>{escape(item)}</li>" for item in items) + "</ul>"


def find_role(model: dict[str, Any], key: str | None) -> dict[str, Any] | None:
    """The role the page is about: by key, else the first one declared."""
    if key is None:
        return model["roles"][0] if model["roles"] else None
    return next((role for role in model["roles"] if role["key"] == key), None)


def _model_chips(model: dict[str, Any]) -> list[str]:
    chips = [f"HEAD {(model['repository']['head'] or 'unknown')[:7]}"]
    if model["repository"]["status_summary"]:
        chips.append(model["repository"]["status_summary"])
    registry = model["registry"]
    chips.append("registry " + (registry["status"] or "present")
                 if registry["present"] else "no registry")
    chips.append("live" if model["live"]["available"]
                 else "live unavailable")
    summary = model["summary"]
    chips.append(f"{summary['alive']}/{summary['roles']} alive")
    chips.append(f"{summary['handoffs']} handoff(s)")
    return chips


def _header(model: dict[str, Any]) -> str:
    project = model["project"]
    warnings = ""
    if model["registry"]["error"]:
        warnings += f'<p class="warn">{escape(model["registry"]["error"])}</p>'
    if model["live"]["error"]:
        warnings += f'<p class="warn">{escape(model["live"]["error"])}</p>'
    return (f"<header>\n<h1>{escape(project['name'])} "
            f"<span class=\"path\">{escape(project['path'])}</span></h1>\n"
            f"{_chips(_model_chips(model))}\n{warnings}</header>")


def render_index(model: dict[str, Any], *, token: str = "") -> str:
    """The team: one row per declared role, and the way into each one."""
    rows = []
    for role in model["roles"]:
        newest = role["handoffs"]["newest"]
        newest_text = (f"{escape(newest['age'])} · "
                       f"{escape(newest['status'] or 'unknown')}"
                       if newest else '<span class="dim">none</span>')
        counts = role["handoffs"]["counts"]
        rows.append(
            f'<tr><td><a href="/role/{escape(role["key"])}">'
            f'{escape(role["name"])}</a><br>'
            f'<span class="path">{escape(role["key"])}</span><br>'
            f'<span class="dim">{escape(role["role"])}</span></td>'
            f'<td>{_state(role["state"])}<br>'
            f'<span class="path">{escape(role["detail"])}</span></td>'
            f'<td>{counts["prepared"]} prepared · {counts["consumed"]} consumed'
            f' · {counts["superseded"]} superseded</td>'
            f'<td>{newest_text}</td></tr>')
    config = model["config"]
    body = (
        _header(model)
        + '<nav class="team">'
        + _facts([("bootstrap", _code(config["pi"].get("bootstrap"))),
                  ("executable", _code(config["pi"]["executable"])),
                  ("max_tabs", _code(config["max_tabs"])),
                  ("max_handoffs", _code(config["max_handoffs"])),
                  ("agents.json", _code(config["path"]))])
        + '</nav>'
        + "<table><thead><tr><th>Role</th><th>State</th><th>Handoffs</th>"
          "<th>Newest</th></tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
        + "<h3>The project</h3>"
        + f'<pre>{escape(_project_text(model))}</pre>')
    return _doc(f"torcha inspect — {model['project']['name']}", body)


def _project_text(model: dict[str, Any]) -> str:
    repository = model["repository"]
    registry = model["registry"]
    lines = [
        f"project      {model['project']['path']}",
        f"branch       {repository['branch'] or 'unknown'}",
        f"head         {repository['head'] or 'unknown'}",
        f"tree         {repository['status_summary'] or 'unknown'}",
        f"registry     {registry['status'] or ('present' if registry['present'] else 'absent')}",
        f"space        {registry['space_id'] or 'none'}",
        f"written      {registry['updated_at'] or 'unknown'}",
        f"generated    {model['generated_at']}",
    ]
    return "\n".join(lines)


def _mode_links(role: dict[str, Any], mode: str) -> str:
    key = escape(role["key"])
    links = "".join(
        f'<a class="{"on" if name == mode else ""}" '
        f'href="/role/{key}?mode={name}">{name}</a>'
        for name in RENDERED_MODES)
    return f'<nav class="modes">{links}</nav>'


def _prompt_section(role: dict[str, Any], mode: str) -> str:
    prompt = role["prompt"]
    parts = ["<h3>System prompt</h3>", _mode_links(role, mode)]
    if prompt["drift"]:
        parts.append(f'<p class="warn">{escape(prompt["drift"])}</p>')
    if prompt["read_error"]:
        parts.append(f'<p class="warn">{escape(prompt["read_error"])}</p>')
    if prompt["read_error"]:
        on_disk = "it could not be read"
    elif not prompt["exists"]:
        on_disk = "absent"
    elif prompt["on_disk_mode"]:
        on_disk = f"holds the {prompt['on_disk_mode']!r} prompt"
    else:
        on_disk = "holds neither rendered prompt"
    parts.append(_facts([
        ("file", _code(prompt["path"])),
        ("on disk", escape(on_disk)),
        ("configured", _code(prompt["configured_mode"])),
    ]))
    parts.append(f'<pre>{escape(prompt["modes"][mode])}</pre>')
    return "".join(parts)


def _document_body(document: dict[str, Any]) -> str:
    if not document["readable"]:
        return f'<p class="warn">Could not be read: {escape(document["error"] or "")}</p>'
    git = document["git"]
    validation = document["validation"]
    files = [f"{item.get('path', '?')} — {item.get('reason', '')}"
             for item in document["files_touched"]]
    commands = [str(item) for item in validation.get("commands_run") or []]
    results = [str(item) for item in validation.get("results") or []]
    return (
        _facts([("objective", escape(document["objective"] or "")),
                ("current state", escape(document["current_state"] or "")),
                ("git", escape(f"{git.get('branch', '?')} @ "
                               f"{str(git.get('head') or '')[:7]} · "
                               f"{git.get('status_summary', '')}")),
                ("session", _code(document["source_pi_session_id"] or "")),
                ("id", _code(document["handoff_id"] or "")),
                ("author", escape(document["author_field"] or document["author"]))])
        + ("<h4>Completed</h4>" + _list(document["completed"])
           if document["completed"] else "")
        + ("<h4>In progress</h4>" + _list(document["in_progress"])
           if document["in_progress"] else "")
        + ("<h4>Next actions</h4>" + _list(document["next_actions"])
           if document["next_actions"] else "")
        + ("<h4>Decisions</h4>" + _list(document["decisions"])
           if document["decisions"] else "")
        + ("<h4>Blockers</h4>" + _list(document["blockers"])
           if document["blockers"] else "")
        + ("<h4>Files touched</h4>" + _list(files) if files else "")
        + ("<h4>Validation</h4>" + _list(commands + results)
           if commands or results else "")
        + ("<h4>Engram</h4>" + _list(document["engram_refs"])
           if document["engram_refs"] else "")
        + f'<p class="path">{escape(document["file"])}</p>')


def _handoff_section(role: dict[str, Any]) -> str:
    handoffs = role["handoffs"]
    counts = handoffs["counts"]
    parts = ["<h3>Handoffs</h3>",
             _chips([f"{counts['prepared']} prepared",
                     f"{counts['consumed']} consumed",
                     f"{counts['superseded']} superseded",
                     f"{handoffs['total']} in total"])]
    if not handoffs["documents"]:
        parts.append('<p class="dim">No handoff has been written for this role: '
                     'nothing to read, nothing to compare.</p>')
    for index, document in enumerate(handoffs["documents"]):
        summary = (f'<span class="status {escape(document["status"] or "")}">'
                   f'{escape(document["status"] or "unknown")}</span> '
                   f'{escape(document["age"])} · {escape(document["author"])}'
                   + (f' · {escape(document["objective"])}'
                      if document["objective"] else "")
                   + ("" if document["readable"] else " · unreadable"))
        parts.append(f'<details class="handoff"{" open" if index == 0 else ""}>'
                     f'<summary>{summary}</summary>'
                     f'<div class="body">{_document_body(document)}</div></details>')
    return "".join(parts)


def _actions(role: dict[str, Any], token: str) -> str:
    key = escape(role["key"])
    field = f'<input type="hidden" name="token" value="{escape(token)}">'
    return (
        "<h3>Actions</h3>"
        f'<form class="action" method="post" action="/role/{key}/launch">{field}'
        f'<button type="submit">Launch</button>'
        f'<span class="path">torcha start {key}</span></form>'
        f'<form class="action" method="post" action="/role/{key}/recover">{field}'
        f'<button class="secondary" type="submit">Recover</button>'
        f'<span class="path">torcha handoff catch-up {key}</span></form>'
        '<p class="dim">Launch resumes the session the registry records; '
        'catch-up types the message into the agent already running. Nothing '
        'else is touched.</p>')


def _result(result: dict[str, Any] | None) -> str:
    if not result:
        return ""
    return (
        f'<section class="panel"><h3>{escape(result["action"])} · '
        f'exit code {escape(str(result["exit_code"]))}</h3>'
        f'<pre>{escape(result["stdout"] or "(no output)")}</pre>'
        + (f'<pre>{escape(result["stderr"])}</pre>' if result["stderr"] else "")
        + "</section>")


def render_role(role: dict[str, Any], *, mode: str, token: str,
                result: dict[str, Any] | None = None) -> str:
    """One role: who it is, its prompt, its whole history, and the two actions."""
    prompt = role["prompt"]
    if mode not in RENDERED_MODES:
        mode = prompt["configured_mode"] if prompt["configured_mode"] in RENDERED_MODES \
            else RENDERED_MODES[0]
    registry = role["registry"]
    body = (
        "<header>"
        '<p class="dim"><a href="/">← the team</a></p>'
        f'<h2>{escape(role["name"])} <span class="path">{escape(role["key"])}</span></h2>'
        f'<p>{_state(role["state"])} <span class="dim">{escape(role["detail"])}</span></p>'
        "</header>"
        + _result(result)
        + '<section class="panel"><h3>Role</h3>'
        + _chips([role["role"]])
        + (_facts([("instructions", escape(role["instructions"]))])
           if role["instructions"] else "")
        + _facts([("tab", _code(registry.get("tab_id"))),
                  ("terminal", _code(registry.get("terminal_id"))),
                  ("pid", _code(registry.get("pid"))),
                  ("session", _code(registry.get("session_id"))),
                  ("name in registry", escape(registry.get("name") or ""))])
        + "</section>"
        + f'<section class="panel">{_prompt_section(role, mode)}</section>'
        + f'<section class="panel">{_handoff_section(role)}</section>'
        + f'<section class="panel">{_actions(role, token)}</section>')
    return _doc(f'{role["key"]} — torcha inspect', body)
