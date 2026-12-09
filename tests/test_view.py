# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The live team view: one frame per state, redrawn in place, 80 columns.

`torcha start` in a terminal shows the roles and what each one is doing. The
frames are built here from `TeamView` directly, without a pty: a fake stream
that answers `isatty` is enough to make the view draw, and the text of every
state can then be read. The degraded path -- no terminal -- is proven against
the real command in `test_commands.py`, where a run has to print exactly the
lines it printed before this view existed.
"""

from __future__ import annotations

import io
import re

from torcha import view

ROLES = [("orchestrator", "Orquestador"), ("worker_1", "Worker 1")]

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
CURSOR_UP = re.compile(r"\x1b\[(\d+)A")


class Terminal(io.StringIO):
    """A stream that says it is a terminal, which is the whole difference."""

    def isatty(self) -> bool:
        return True


def plain(text: str) -> str:
    """What a reader sees: the frames without their ANSI sequences."""
    return ANSI.sub("", text)


def frames(text: str) -> tuple[list[list[str]], list[int]]:
    """Every frame in the stream, and how many lines each redraw moved up.

    A redraw starts with `\\x1b[{n}A`, so the stream splits into the frames it
    holds. Each frame comes back as its visible lines.
    """
    parts = CURSOR_UP.split(text)
    texts = [parts[0], *parts[2::2]]
    ups = [int(count) for count in parts[1::2]]
    return [[plain(line) for line in frame.splitlines()] for frame in texts], ups


def make(roles=None, width=80):
    stream = Terminal()
    return view.TeamView("proj", ROLES if roles is None else roles,
                         stream=stream, width=width), stream


def test_the_first_frame_names_the_run_and_gives_every_role_a_row():
    """The header, one row per role and the summary, before anything happens."""
    _terminal, stream = make()

    drawn = stream.getvalue()

    assert not CURSOR_UP.search(drawn)         # the first frame is drawn, not rewritten
    assert plain(drawn).splitlines() == [
        "torcha start · proj",
        "○ orchestrator  Orquestador  pending",
        "○ worker_1      Worker 1     pending",
        "the team: 0 started, 0 already running, 0 with problems",
    ]


def test_a_waiting_row_says_how_long_the_role_has_been_waiting():
    terminal, stream = make()

    terminal.waiting("orchestrator", 3)

    drawn, ups = frames(stream.getvalue())
    assert ups == [4]
    assert drawn[-1][0] == "torcha start · proj"
    assert drawn[-1][1] == "◐ orchestrator  Orquestador  waiting for Pi · 3s"
    assert drawn[-1][-1] == ("the team: 0 started, 0 already running, "
                             "0 with problems")


def test_a_redraw_rewrites_the_same_rows_instead_of_appending():
    """Same number of rows, cursor up over the last frame, header drawn once."""
    terminal, stream = make()

    terminal.waiting("worker_1", 1)
    terminal.waiting("worker_1", 2)
    terminal.done("worker_1", "reopened · new session",
                  line="new session (2222), pid=1", outcome="started")

    drawn, ups = frames(stream.getvalue())
    assert ups == [4, 4, 4]
    assert [len(frame) for frame in drawn] == [4, 4, 4, 4]
    # Cuatro fotogramas de cuatro líneas: ninguno añade una fila al anterior.
    assert len(plain(stream.getvalue()).splitlines()) == 16
    assert drawn[-1][2] == "✓ worker_1      Worker 1     reopened · new session"
    assert drawn[-1][-1] == ("the team: 1 started, 0 already running, "
                             "0 with problems")


def test_a_role_that_already_runs_is_done_and_counted_as_already_running():
    terminal, stream = make()

    terminal.done("orchestrator", "already running", outcome="skipped")

    drawn, _ups = frames(stream.getvalue())
    assert drawn[-1][1] == "✓ orchestrator  Orquestador  already running"
    assert drawn[-1][-1] == ("the team: 0 started, 1 already running, "
                             "0 with problems")


def test_a_reopened_row_names_the_session_it_was_resumed_on():
    terminal, stream = make()

    terminal.done("orchestrator", "reopened · resumed 11111111",
                  line="resumed (1111), pid=9")

    drawn, _ups = frames(stream.getvalue())
    assert drawn[-1][1] == ("✓ orchestrator  Orquestador  "
                            "reopened · resumed 11111111")
    assert drawn[-1][-1] == ("the team: 1 started, 0 already running, "
                             "0 with problems")


def test_a_failed_row_carries_the_reason_and_is_counted_as_a_problem():
    terminal, stream = make()

    terminal.fail("worker_1", "the tab could not be recreated.")

    drawn, _ups = frames(stream.getvalue())
    assert drawn[-1][2] == ("✗ worker_1      Worker 1     failed: "
                            "the tab could not be recreated.")
    assert drawn[-1][-1] == ("the team: 0 started, 0 already running, "
                             "1 with problems")


def test_a_skipped_row_says_it_was_skipped_and_counts_as_one():
    terminal, stream = make()

    terminal.skip("worker_1", "skipped · the bootstrap is disabled.")

    drawn, _ups = frames(stream.getvalue())
    assert drawn[-1][2] == ("✓ worker_1      Worker 1     skipped · "
                            "the bootstrap is disabled.")
    assert drawn[-1][-1] == ("the team: 0 started, 1 already running, "
                             "0 with problems")


def test_no_line_of_a_frame_is_wider_than_the_terminal():
    """80 columns: the line is cut with `…`, and key and name stay readable."""
    roles = [("orchestrator", "Orquestador del proyecto entero"),
             ("worker_with_a_long_key", "Worker 1")]
    terminal, stream = make(roles)

    terminal.fail("worker_with_a_long_key",
                  "the tab was closed and the new one could not be created.")

    for line in plain(stream.getvalue()).splitlines():
        assert len(line) <= 80, line
    last = frames(stream.getvalue())[0][-1]
    assert "orchestrator" in last[1]
    assert "Orquestador del proyec" in last[1]
    assert last[2].endswith("…")


def test_the_glyphs_are_one_family_of_four():
    terminal, stream = make()

    terminal.waiting("orchestrator", 1)
    terminal.done("worker_1", "already running", outcome="skipped")
    terminal.fail("orchestrator", "boom")

    drawn, _ups = frames(stream.getvalue())
    seen = {line[0] for frame in drawn for line in frame[1:-1]}
    assert seen == {"○", "◐", "✓", "✗"}
    decoration = "●•◇◆▪▸»→"
    assert [char for char in decoration if char in plain(stream.getvalue())] == []


def test_no_terminal_gets_the_lines_and_no_escape(capsys):
    """No tty: the same log/note calls in the same order, and nothing else."""
    terminal = view.TeamView("proj", ROLES, stream=io.StringIO())

    terminal.waiting("orchestrator", 3)
    terminal.done("orchestrator", "already running", outcome="skipped")
    terminal.fail("worker_1", "the tab could not be recreated.")
    terminal.close("the team: 0 started, 1 already running, 1 with problems")

    captured = capsys.readouterr()
    assert terminal.live is False
    assert captured.out == (
        "[torcha] orchestrator: already running\n"
        "[torcha] the team: 0 started, 1 already running, 1 with problems\n")
    assert captured.err == "[torcha] worker_1: the tab could not be recreated.\n"
    assert "\x1b" not in captured.out + captured.err


def test_the_width_falls_back_to_80_when_no_terminal_answers(monkeypatch):
    def no_terminal(*args, **kwargs):
        raise OSError("no terminal")

    monkeypatch.setattr(view.shutil, "get_terminal_size", no_terminal)

    assert view.terminal_width() == 80


def test_a_roster_taller_than_the_window_is_written_as_lines(capsys):
    """A frame the window cannot hold is drawn the plain way, never scrolled.

    Redrawing moves the cursor up by the last frame's height, so a roster taller
    than the terminal pushes the list up the screen instead of filling it in
    place. The view decides against drawing, and the lines of the plain path come
    out -- to stdout, where `log` has always written them -- with no escape at all.
    """
    roster = [(f"role_{index:02d}", f"Role {index}") for index in range(40)]

    taller = view.TeamView("proj", roster, stream=Terminal(), width=80)
    shorter = view.TeamView("proj", ROLES, stream=Terminal(), width=80)

    assert shorter.live is True
    assert taller.live is False

    taller.done("role_00", "already running", outcome="skipped")
    taller.close("the team: 0 started, 1 already running, 0 with problems")

    written = capsys.readouterr().out
    assert "\x1b" not in written
    assert "[torcha] role_00: already running" in written
    assert "[torcha] the team: 0 started, 1 already running, 0 with problems" \
        in written
