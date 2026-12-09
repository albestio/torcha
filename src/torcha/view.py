# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""The live team view of `torcha start`: one row per role, redrawn in place.

The trace this replaces is the engine's, one line per poll and per Herdr call
(`Running: herdr-app …`, `Waiting for Pi to start: N/M`). That trace is
`--verbose`'s now: `herdr.run_app` and `herdr.wait_for_apps` print it only when
the switch in `output` is on, and `start` is the only command that turns it on.

Without a terminal there is no view. A pipe, a CI log or a `tee` gets exactly the
lines the command printed before this view existed -- the same `log` and `note`
calls, in the same order, and no escape sequence. `TeamView` answers that once,
on `isatty`, and writes both paths out in `done`, `skip`, `fail` and `close`
instead of hiding the difference in a renderer that always runs.

The form is the one the terminal floor asks for: no boxes, no decorative blank
rows, one family of four glyphs (`○ ◐ ✓ ✗`), colour as a role and never as the
only thing that carries a state, and no line wider than the terminal.
"""

from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass
from typing import Iterable, TextIO

from .output import log, note

# Los cuatro estados de una fila. La palabra va siempre con el glifo: el color
# es un rol, nunca el portador único, y así la vista se lee igual en un terminal
# sin color.
PENDING = "pending"
WAITING = "waiting"
DONE = "done"
FAILED = "failed"

GLYPHS = {PENDING: "○", WAITING: "◐", DONE: "✓", FAILED: "✗"}

DIM = "\x1b[2m"
BOLD = "\x1b[1m"
GREEN = "\x1b[32m"
RED = "\x1b[31m"
ACCENT = "\x1b[36m"
RESET = "\x1b[0m"
ERASE_LINE = "\x1b[K"

# Etiqueta tenue, fila en curso en negrita y acento, hecho en verde, fallo en
# rojo. El glifo y la palabra están en la línea pase lo que pase.
STYLE = {PENDING: DIM, WAITING: BOLD + ACCENT, DONE: GREEN, FAILED: RED}

FALLBACK_WIDTH = 80
FALLBACK_HEIGHT = 24
MIN_WIDTH = 20
MIN_HEIGHT = 8
MIN_STATE = 8
GAP = "  "


def terminal_width() -> int:
    """The columns of the terminal, 80 when nothing answers.

    A width below the floor is raised to it: a terminal narrower than this cannot
    hold a glyph, a key, a name and a word, and pretending otherwise would print
    a line that is wrong instead of one that is cut.
    """
    try:
        columns = shutil.get_terminal_size(fallback=(FALLBACK_WIDTH, 24)).columns
    except OSError:
        columns = FALLBACK_WIDTH
    return max(int(columns), MIN_WIDTH)


def terminal_height() -> int:
    """The rows of the terminal, 24 when nothing answers."""
    try:
        lines = shutil.get_terminal_size(
            fallback=(FALLBACK_WIDTH, FALLBACK_HEIGHT)).lines
    except OSError:
        lines = FALLBACK_HEIGHT
    return max(int(lines), MIN_HEIGHT)


def fits(rows: int, stream: TextIO | None = None) -> bool:
    """Whether a frame of `rows` can be redrawn where it was drawn.

    A frame is the header, one row per role and the count. Redrawing moves the
    cursor up by as many lines as the last frame had, so a frame taller than the
    window does not fill the list in place: every redraw pushes it up the screen
    and the terminal scrolls. When the roster does not fit, the caller prints the
    lines of the plain path instead — a degradation the human never has to ask
    for, and the same one a pipe gets.
    """
    target = sys.stdout if stream is None else stream
    if not bool(getattr(target, "isatty", lambda: False)()):
        return False
    return rows + 2 <= terminal_height()


def fit(text: str, width: int) -> str:
    """`text` cut to `width`, ending in `…` when something was cut."""
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    return text[:width - 1] + "…"


@dataclass
class Row:
    """One role of the team and what the run knows about it now.

    `kind` picks the glyph and the colour; `state` is the word the human reads;
    `outcome` is what the row contributes to the summary once it has settled
    (`started`, `skipped` or `failed`), and it is None while the role is still
    pending or waiting.
    """

    key: str
    name: str
    kind: str = PENDING
    state: str = PENDING
    outcome: str | None = None


class TeamView:
    """The team `start` is working through, drawn where the last frame was."""

    def __init__(self, project: str, roles: Iterable[tuple[str, str]], *,
                 subject: str = "the team", stream: TextIO | None = None,
                 width: int | None = None, live: bool | None = None) -> None:
        self.project = project
        self.subject = subject
        self.stream = sys.stdout if stream is None else stream
        # `live` is the caller's answer when it has one: a terminal running with
        # `--verbose` is a terminal that asked for the lines instead of the view.
        asks_for_the_view = (bool(getattr(self.stream, "isatty", lambda: False)())
                             if live is None else bool(live))
        self.rows = [Row(key=key, name=name) for key, name in roles]
        # Una lista más alta que la ventana no se puede rellenar en el sitio: se
        # imprime como líneas, que es lo que el humano ve en un pipe.
        self.live = asks_for_the_view and fits(len(self.rows), self.stream)
        self.width = terminal_width() if width is None else width
        self._summary: str | None = None
        # Las negativas que la fila tuvo que cortar: `start` las escribe enteras
        # cuando el fotograma ya está cerrado, que es el único momento en que
        # una línea suelta no rompe el redibujado.
        self.failures: list[tuple[str, str]] = []
        self._drawn = 0            # las líneas del último fotograma
        self._closed = False
        if self.live:
            self._draw()

    # --- lo que `start` le cuenta a la vista --------------------------------

    def waiting(self, key: str, seconds: float) -> None:
        """The role is polling for its agent; silent without a terminal."""
        if not self.live:
            return
        self._settle(key, WAITING, f"waiting for Pi · {int(seconds)}s", None)

    def done(self, key: str, state: str, *, line: str | None = None,
             outcome: str = "started") -> None:
        """The role is settled: the row says `state` where a terminal reads it.

        Without a terminal this is the line the command always printed, and
        `line` is that line when it says more than the row does -- the session
        the role was resumed on, or the tab it was recreated in.
        """
        if not self.live:
            log(f"{key}: {state if line is None else line}")
            return
        self._settle(key, DONE, state, outcome)

    def skip(self, key: str, state: str, *, line: str | None = None) -> None:
        """A role with nothing to launch: a note, and a settled row."""
        if not self.live:
            note(f"{key}: {state if line is None else line}")
            return
        self._settle(key, DONE, state, "skipped")

    def fail(self, key: str, reason: str) -> None:
        """A role that could not be brought up: a note, and a red row.

        In a terminal the row has room for a few words, so the reason is kept
        here as well and the caller writes it whole once the frame is closed.
        """
        if not self.live:
            note(f"{key}: {reason}")
            return
        self.failures.append((key, reason))
        self._settle(key, FAILED, f"failed: {reason}", "failed")

    def close(self, summary: str) -> None:
        """The run's last line: the count, with the subject it counted."""
        if not self.live:
            log(summary)
            self._closed = True
            return
        self._summary = summary
        self._draw()
        self._closed = True

    # --- dibujar ------------------------------------------------------------

    def _row(self, key: str) -> Row:
        for row in self.rows:
            if row.key == key:
                return row
        # Una fila que `start` no anunció no puede tumbar el comando: la vista es
        # presentación y una clave sin fila es un fallo suyo, no del arranque.
        row = Row(key=key, name=key)
        self.rows.append(row)
        return row

    def _settle(self, key: str, kind: str, state: str,
                outcome: str | None) -> None:
        row = self._row(key)
        row.kind = kind
        row.state = state
        row.outcome = outcome
        self._draw()

    def _draw(self) -> None:
        if not self.live or self._closed:
            return
        lines = self._frame()
        if self._drawn:
            self.stream.write(f"\x1b[{self._drawn}A")
        for line in lines:
            self.stream.write(f"{ERASE_LINE}{line}\n")
        self._drawn = len(lines)
        self.stream.flush()

    def _frame(self) -> list[str]:
        key_width, name_width = self._fields()
        lines = [self._paint(fit(f"torcha start · {self.project}", self.width),
                             BOLD)]
        lines += [self._row_line(row, key_width, name_width) for row in self.rows]
        lines.append(self._paint(fit(self._summary or self._provisional(),
                                     self.width), BOLD))
        return lines

    def _fields(self) -> tuple[int, int]:
        """The width of the key and the name columns, and room left for a word.

        The cap grows with the terminal and never eats the state: a column that
        would leave no room for the glyph and the word is shortened first. At 80
        columns a key and a name that start differently stay distinguishable.
        """
        budget = max(self.width - 6, 1)          # glifo, su espacio y dos huecos
        cap = max(budget // 3, 4)
        key_width = min(max((len(row.key) for row in self.rows), default=0), cap)
        name_width = min(max((len(row.name) for row in self.rows), default=0),
                         cap)
        while name_width > 4 and key_width + name_width > budget - MIN_STATE:
            name_width -= 1
        while key_width > 4 and key_width + name_width > budget - MIN_STATE:
            key_width -= 1
        return key_width, name_width

    def _row_line(self, row: Row, key_width: int, name_width: int) -> str:
        glyph = GLYPHS.get(row.kind, GLYPHS[PENDING])
        key_field = fit(row.key, key_width).ljust(key_width)
        name_field = fit(row.name, name_width).ljust(name_width)
        prefix = f"{glyph} {key_field}{GAP}{name_field}{GAP}"
        style = STYLE.get(row.kind, DIM)
        state = fit(row.state, self.width - len(prefix))
        return (f"{self._paint(glyph, style)} {self._paint(key_field, DIM)}"
                f"{GAP}{name_field}{GAP}{self._paint(state, style)}")

    def _provisional(self) -> str:
        """The summary of the rows that have settled so far."""
        started = sum(1 for row in self.rows if row.outcome == "started")
        skipped = sum(1 for row in self.rows if row.outcome == "skipped")
        failed = sum(1 for row in self.rows if row.outcome == "failed")
        return (f"{self.subject}: {started} started, {skipped} already running, "
                f"{failed} with problems")

    @staticmethod
    def _paint(text: str, style: str) -> str:
        return f"{style}{text}{RESET}" if text else ""
