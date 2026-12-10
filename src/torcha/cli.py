# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""Torcha command line entry point."""

from __future__ import annotations

import argparse
from pathlib import Path

from . import __version__ as VERSION
from .commands.doctor import doctor
from .commands.handoff import catch_up as catch_up_handoff_command
from .commands.handoff import prepare as prepare_handoff_command
from .commands.handoff import request as request_handoff_command
from .commands.handoff import swap as swap_handoff_command
from .commands.handoff import validate as validate_handoff_command
from .commands.init import init
from .commands.inspect import DEFAULT_PORT
from .commands.inspect import inspect as inspect_command
from .commands.memory import memory
from .commands.restore import restore
from .commands.snapshot import snapshot
from .commands.start import start
from .commands.status import status
from .errors import TorchaError
from .output import error
from .project import configure_project, require_current_layout


def main() -> int:
    parser = argparse.ArgumentParser(prog="torcha",
        description="Bootstrap and recovery of Herdr spaces and tabs.")
    parser.add_argument("--version", action="version", version=f"Torcha {VERSION}")
    parser.add_argument("--project", metavar="PATH",
                        help="Project directory (the current one by default).")
    sub = parser.add_subparsers(dest="command")
    for name, help_text in (
        ("init", "Create or recover the space and its tabs."),
        ("status", "Whether the declared team, the registry and Herdr agree."),
        ("doctor", "Check the preconditions torcha needs."),
        ("inspect", "Serve the team, its prompts and its handoffs on loopback."),
        ("start", "Bring this project's sessions back from its registry. Needs no snapshot."),
        ("memory", "Ask an agent to write to Engram what its session must not "
                    "lose."),
        ("snapshot", "Snapshot the pinned terminals outside every project."),
        ("restore", "Replay the snapshot written earlier, across every project "
                     "it names."),
    ):
        child = sub.add_parser(name, help=help_text)
        if name == "init":
            child.add_argument("--plain", action="store_true",
                               help="Skip the interview and its offers and write the "
                                    "team directly. Refuses when a role still has an "
                                    "empty role or instructions.")
            child.add_argument("--fresh", action="store_true",
                               help="A new session instead of resuming the recorded one.")
            child.add_argument("--migrate", action="store_true",
                               help="Copy the old .agentorch/ data directory to "
                                    ".torcha/, verify the copy and raise the "
                                    "schema. The only run allowed on a project "
                                    "that has not migrated yet.")
            child.add_argument("--discover", action="store_true",
                               help="Report what the project declares and, with "
                                    "--live, what the workspace runs, then "
                                    "print a proposed agents.json. Changes "
                                    "nothing: no file, no space, no interview.")
            child.add_argument("--live", action="store_true",
                               help="With --discover, include the tabs open in "
                                    "Herdr and the role each one appears to "
                                    "have.")
            child.add_argument("--template", metavar="NAME",
                               help="Write the team of this bundled template "
                                    "when there is no agents.json yet. "
                                    "--list-templates names them.")
            child.add_argument("--list-templates", action="store_true",
                               help="List the bundled teams and exit: nothing "
                                    "is read from the project or written.")
            child.add_argument("--json", action="store_true",
                               help="JSON output for scripts: the live tabs outside "
                                    "the team and the role each one would add.")
        child.add_argument("--project", metavar="PATH", default=argparse.SUPPRESS,
                           help="Project directory (the current one by default).")
        if name == "memory":
            child.add_argument("role", nargs="?",
                               help="Ask only this role. Without one, every role "
                                    "the registry knows is asked, in order.")
        if name == "snapshot":
            child.add_argument("--json", action="store_true",
                               help="JSON output for scripts: the snapshot that "
                                    "was written.")
        if name == "restore":
            child.add_argument("--json", action="store_true",
                               help="JSON output for scripts: one outcome per "
                                    "snapshot entry.")
            child.add_argument("--dry-run", action="store_true",
                               help="Print what would be restored and touch "
                                    "nothing: no space, no tab, no registry write.")
        if name == "status":
            child.add_argument("--json", action="store_true",
                               help="JSON output for scripts.")
        if name == "doctor":
            child.add_argument("--json", action="store_true",
                               help="JSON output for scripts.")
        if name == "inspect":
            child.add_argument("--port", type=int, default=DEFAULT_PORT,
                               help=f"The port to serve on ({DEFAULT_PORT} by "
                                    f"default). Only 127.0.0.1 is bound.")
            child.add_argument("--no-open", action="store_true",
                               help="Do not open a browser.")
            child.add_argument("--json", action="store_true",
                               help="Print the whole model and exit: no socket "
                                    "is opened.")
        if name == "start":
            child.add_argument("role", nargs="?",
                               help="Start only this role. Without one, every role "
                                    "the registry knows is brought up.")
            child.add_argument("--replace", action="store_true",
                               help="Replace the tab of a role that is not running: "
                                    "one that has been closed, or one that runs "
                                    "a Pi which is not the role's recorded "
                                    "session.")
            child.add_argument("--verbose", action="store_true",
                               help="Print every Herdr call and every poll of a "
                                    "wait, the trace the live view of the team "
                                    "replaces.")
    handoff_parser = sub.add_parser("handoff", help="Handoff documents.")
    # So `torcha handoff` alone can print its own help instead of the root's.
    parser.set_defaults(handoff_parser=handoff_parser)
    handoff_parser.add_argument("--project", metavar="PATH", default=argparse.SUPPRESS,
                                help="Project directory (the current one by default).")
    handoff_sub = handoff_parser.add_subparsers(dest="handoff_command")
    prepare_parser = handoff_sub.add_parser(
        "prepare", help="Ask an agent for its handoff and validate it, without "
                         "replacing its session. The document is left on disk "
                         "for a later swap.")
    prepare_parser.add_argument("role", nargs="?", help="Role in the registry.")
    prepare_parser.add_argument("--all", action="store_true",
                                help="Every role, in sequence.")
    prepare_parser.add_argument("--timeout", type=float, default=300.0,
                                help="Seconds to wait per agent (300 by "
                                     "default).")
    prepare_parser.add_argument("--force", action="store_true",
                                help="Ask for the handoff again even when there "
                                     "is already a valid one.")
    request_parser = handoff_sub.add_parser(
        "request", help="Ask a tab to run the swap for a role, without relieving "
                         "it: swap cannot be launched from the tab it replaces. "
                         "One role at a time.")
    request_parser.add_argument("role", help="Role in the registry.")
    request_parser.add_argument("--tab", metavar="NAME|TERMINAL",
                                help="Reuse a tab that is already open instead "
                                     "of opening one: its name, its tab id or "
                                     "the id of its terminal. Its foreground "
                                     "must be a shell, because the command is "
                                     "typed into it.")
    swap_parser = handoff_sub.add_parser(
        "swap", help="Ask an agent for a new handoff, validate it and replace "
                      "its session with it.")
    swap_parser.add_argument("role", nargs="?", help="Role in the registry.")
    swap_parser.add_argument("--all", action="store_true",
                             help="Every role, in sequence.")
    swap_parser.add_argument("--use-existing", action="store_true",
                             help="Reuse the newest handoff on disk that is still "
                                  "usable — prepared, valid, and its git.head is "
                                  "still the repository's — instead of asking "
                                  "the agent for another one.")
    swap_parser.add_argument("--timeout", type=float, default=300.0,
                             help="Seconds to wait per agent (300 by default).")
    validate_parser = handoff_sub.add_parser("validate", help="Validate a handoff.")
    validate_parser.add_argument("path", help="Path to the handoff file.")
    validate_parser.add_argument("--json", action="store_true",
                                 help="JSON output for scripts.")
    validate_parser.add_argument("--check-head", action="store_true",
                                 help="Compare git.head with the current commit.")
    catch_up_parser = handoff_sub.add_parser(
        "catch-up", help="Send one catch-up message to a role's running agent, "
                          "without replacing its session.")
    catch_up_parser.add_argument("role", help="Role in the registry, running in "
                                              "its own tab.")
    args = parser.parse_args()
    try:
        configure_project(Path(args.project) if getattr(args, "project", None) else None)
        # One place, after `--project` is applied, and never for the runs that do
        # not read or write the data directory: `--migrate` is the way out of the
        # old layout, and `--list-templates` and `--discover` are the two read-only
        # modes of `init` — the catalogue is the package's and the report touches
        # no `.torcha/` at all. Stopping them was stopping a command that changes
        # nothing with the sentence that sends a human to the one that does.
        read_only = args.command == "init" and (
            getattr(args, "migrate", False)
            or getattr(args, "list_templates", False)
            or getattr(args, "discover", False))
        if args.command is not None and not read_only:
            require_current_layout()
    except TorchaError as exc:
        error(str(exc))
        return 1
    if args.command == "init":
        def call():
            return init(plain=getattr(args, "plain", False),
                        as_json=getattr(args, "json", False),
                        fresh=getattr(args, "fresh", False),
                        migrate=getattr(args, "migrate", False),
                        discover=getattr(args, "discover", False),
                        live=getattr(args, "live", False),
                        template=getattr(args, "template", None),
                        list_templates=getattr(args, "list_templates", False))
    elif args.command == "status":
        def call():
            return status(as_json=getattr(args, "json", False))
    elif args.command == "doctor":
        def call():
            return doctor(as_json=getattr(args, "json", False))
    elif args.command == "inspect":
        def call():
            return inspect_command(port=args.port,
                                   open_browser=not getattr(args, "no_open", False),
                                   as_json=getattr(args, "json", False))
    elif args.command == "snapshot":
        def call():
            return snapshot(as_json=getattr(args, "json", False))
    elif args.command == "memory":
        def call():
            return memory(role=getattr(args, "role", None))
    elif args.command == "restore":
        def call():
            return restore(as_json=getattr(args, "json", False),
                           dry_run=getattr(args, "dry_run", False))
    elif args.command == "start":
        def call():
            return start(role=getattr(args, "role", None),
                         replace=getattr(args, "replace", False),
                         verbose=getattr(args, "verbose", False))
    elif args.command == "handoff" and getattr(args, "handoff_command", None) == "prepare":
        def call():
            return prepare_handoff_command(
                role=args.role, all_roles=getattr(args, "all", False),
                timeout=getattr(args, "timeout", 300.0),
                force=getattr(args, "force", False))
    elif args.command == "handoff" and getattr(args, "handoff_command", None) == "request":
        def call():
            return request_handoff_command(args.role, tab=getattr(args, "tab", None))
    elif args.command == "handoff" and getattr(args, "handoff_command", None) == "swap":
        def call():
            return swap_handoff_command(
                role=args.role, all_roles=getattr(args, "all", False),
                timeout=getattr(args, "timeout", 300.0),
                use_existing=getattr(args, "use_existing", False))
    elif args.command == "handoff" and getattr(args, "handoff_command", None) == "validate":
        def call():
            return validate_handoff_command(
                args.path, as_json=getattr(args, "json", False),
                check_head=getattr(args, "check_head", False))
    elif args.command == "handoff" and getattr(args, "handoff_command", None) == "catch-up":
        def call():
            return catch_up_handoff_command(args.role)
    elif args.command == "handoff":
        args.handoff_parser.print_help()
        return 0
    else:
        parser.print_help()
        return 0
    try:
        return call()
    except TorchaError as exc:
        error(str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
