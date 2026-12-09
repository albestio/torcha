# Copyright (C) 2026 Alberto Linares
# SPDX-License-Identifier: GPL-3.0-or-later

"""CLI output helpers."""

from __future__ import annotations

import sys

# El rastro del motor (`Running: herdr-app …`, y cada sondeo de espera) se
# imprime salvo que la tirada que lo sustituye lo calle: la vista viva de
# `torcha start` en un terminal. Apagarlo por defecto sería cambiar lo que ven los
# otros siete verbos, y nadie lo pidió.
_quiet = False


def log(message: str) -> None:
    print(f"[torcha] {message}")

def error(message: str) -> None:
    print(f"[torcha] ERROR: {message}", file=sys.stderr)


def note(message: str) -> None:
    """A message for the human, on stderr, so stdout stays machine-readable."""
    print(f"[torcha] {message}", file=sys.stderr)


def set_quiet(enabled: bool) -> None:
    """Silence the engine's trace for the run that draws something instead.

    One caller: `torcha start` while its live view is on screen. It is a property
    of one run and not of the process -- `start` sets it on entry and clears it on
    the way out -- and it is off everywhere else, so every other command and
    every piped run prints exactly the trace it always printed.
    """
    global _quiet
    _quiet = bool(enabled)


def is_quiet() -> bool:
    """Whether this run is drawing something the trace would desynchronise."""
    return _quiet
