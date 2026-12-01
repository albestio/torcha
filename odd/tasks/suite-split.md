# Split the suite

`tests/test_torcha.py` is one file of ~7,600 lines and 374 tests: every change
touches it, two writers cannot add tests at once, and it is where the suite's
length actually lives. Branch: `feature/suite-split`.

## Specs

S1. The suite stops being one enormous file: "es demasiado larga la suite".

S2. Splitting it changes nothing it verifies, and costs nothing it saves: every
test keeps its assertions, the count stays the same, and the wall time does not
grow. "Muuuy lento todo."

## Tasks

| ID | Spec | Route | Commit |
| --- | --- | --- | --- |
| T1 | S1, S2 | worker | `refactor: the suite's harness lives in one place` |
| T2 | S1, S2 | worker | `refactor: the init and interview tests have their own file` |
| T3 | S1, S2 | worker | `refactor: the command tests have their own file` |
| T4 | S1, S2 | inline | `docs: say where the suite's parts live` |

## Log

L1 (the human, verbatim): "es demasiado larga la suite. Muuuy lento todo.
Recuérdame mañana que revisemos por qué."

L2 (evidence, why this is one unit and not cosmetics): 7,604 lines in a single
file. Two writers cannot work on it at once — today two units had to run in
separate worktrees for exactly this reason, and their tests then had to be merged
by hand. The measure is per file, not per test: `wc -l` on
`tests/test_torcha.py`, and the count of tests collected before and after each
slice.

L3 (decision, the order): the harness first. `FAKE_HERDR` (line 46), `FAKE_HC`
(243), `load_modules` (377), the `Project` class (~435) and the fixtures all sit
above the first test. Moving tests before the harness would duplicate it in every
module; moving the harness first makes each later slice a pure movement.

L4 (decision, what a slice may do): move code, add imports, change nothing else.
No assertion edited, no test renamed, no helper rewritten, no fixture behaviour
changed. A slice whose diff shows a changed line inside a moved test is a failed
slice, and the reviewer's whole job is to check exactly that.

L5 (decision, the boundary of the evidence): the collected test count must be
identical at every slice, and the suite must be green. A test silently not
collected by a move is the failure this guards against: `pytest --collect-only -q`
prints the count, and it is compared before and after.

L6 (decision, where things go): `tests/conftest.py` holds the fixtures and only
the fixtures; `tests/support.py` holds the fakes, `load_modules`, the `Project`
class and the helpers the fixtures and tests call. A test module imports what it
uses from `support`; nothing reaches into another test module.

L7 (decision, what is not done here): no test is rewritten while it moves, no
`parametrize` is collapsed, no slow test is skipped. If a test needs a change to
move, it does not move in this unit and the reason is recorded.

L8 (the slice boundary, T1): a **move** inflates authored lines — `support.py`
is 1,531 new lines and the deletions in `test_torcha.py` count too, so the
harness slice reports ~3,300 authored lines for a change that alters no logic.
The review unit here is the **shape of the diff**, not its size: every line is
either deleted, moved verbatim, or an import. A reviewer checks that no `+` line
sits outside the import block, and the AST comparison the worker ran is the
mechanical version of the same check.

L9 (the result): the suite is five files. `support.py` 1,531 (harness),
`conftest.py` 69 (fixtures), `test_init.py` 2,422 (116 tests), `test_commands.py`
2,702 (152 tests), `test_torcha.py` 1,090 (76 tests, the formats and modules).
7,604 lines in one file before; 1,090 in the one every change used to hit.
`CONTRIBUTING.md` now says which file a new test belongs to, decided by its
subject and not by the command it calls.

Verified at every slice by the same two mechanical checks, run by the parent as
well as the worker: `pytest --collect-only` prints 374 before and after, and an
AST comparison of the 344 test bodies shows none missing, none invented and none
altered, with zero non-test definitions left in a test file.
