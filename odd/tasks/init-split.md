# Split init

`commands/init.py` is 1,012 lines and does five jobs: decide the team, run the
setup interview, adopt the session already open, offer and perform the launches,
and the command sequence itself. A change to any of them means reading all of
them. Branch: `feature/init-split`.

## Specs

S1. Each of `init`'s jobs has its own module, and the command reads as the
sequence that calls them: "explícame de forma sencilla qué has pensado hacer" —
the shape agreed is a split by responsibility, not by size.

S2. Nothing it does changes: same messages, same options, same order of calls,
same exit codes. "Cero cambio de comportamiento."

## Tasks

| ID | Spec | Route | Commit |
| --- | --- | --- | --- |
| T1 | S1, S2 | worker | `refactor: the launch offers live in their own module` |
| T2 | S1, S2 | worker | `refactor: the adoption of the open session has its own module` |
| T3 | S1, S2 | worker | `refactor: the team helpers have their own module` |
| T4 | S1, S2 | inline | `docs: say how init is put together` |

## Log

L1 (the human, on the shape, verbatim): "Ok, ataquemos el problema." — after the
plan was explained as: give each of the five jobs its own file, moving code and
never rewriting it, in slices, with the full suite between them.

L2 (evidence, the constraint that decides what may move): the suite monkeypatches
names on the module itself. Counted over `tests/`:
`init_module.sys` (69, which patches the object `sys.stdin`, so it survives a
move), `start_interview` (13), `Interview` (6), `SETUP_SKILL` (5),
`_interview_prompt` (4), `_mark_setup_tab` (3), `unfilled_roles` (2),
`subprocess` and `_run_interview` (2 each), `initial_tabs` (2), `run_app` (1).

**A name a test patches does not move.** Moving `start_interview` to another
module would leave `monkeypatch.setattr(init_module, "start_interview", …)`
writing to a name nobody calls, and 13 tests would keep passing while asserting
nothing. So `init`, `start_interview`, `Interview`, `SETUP_SKILL`,
`_interview_prompt`, `_mark_setup_tab`, `unfilled_roles`, `initial_tabs`,
`_run_interview`, `subprocess` and `run_app` stay in `commands/init.py`, and the
imports that keep them reachable stay too.

L3 (what moves, and why it is safe): only what no test reaches through the module
and no other module imports — the launch offers
(`call_up_offer`, `start_offer`, `_start_pi_now`, `_planned_tabs`, `_idle_roles`,
`_start_agents`, `_maybe_bring_up_agents`, `_interactive`, `_count_word`), the
adoption (`_adopt_open_session`, `_tab_role_cell`, `_own_tab_id_from`) and the
team helpers (`match_tab_entry`, `_missing_fields`, `_pending_keys`,
`_orchestrator_refusal`, `write_ignore_file`, `proposed_sessions`,
`load_config_default_executable`).

L4 (decision, where they go): beside the command, not in a package.
`commands/init_launch.py`, `commands/init_adoption.py`, `commands/init_team.py`.
Turning `init.py` into a package would change the import path that both `cli.py`
and the suite use, for a directory nobody asked for.

L5 (decision, the slices are movements): every slice moves code and adds the
imports the moved code needs. No message, no option, no branch and no order
changes. The suite is the evidence: 375 tests green before and after each slice,
and the same count.

L6 (decision, the honest limit of this unit): after the three slices `init.py`
still holds the interview, the command sequence and the seams the suite patches,
so it does not become small — it becomes navigable, and no file is the whole
feature any more. A further split would mean changing test seams, which is a
different decision and not this one.

L7 (the result): three modules beside the command. `init_launch.py` 231 lines
(the offers and the launches), `init_adoption.py` 79 (the session already open),
`init_team.py` 148 (the team, the data directory, the skeleton), and
`commands/init.py` **1,106 → 714**: the sequence, the interview and the seams the
suite patches. `init.py` gained a module docstring that says which job lives
where and why the leftovers are not a mistake.

L8 (the seams that stay, and why they are documented where they bite): three
call-time imports remain, each with the reason in the code beside it.
`init_adoption` reads `run_app` through `init`'s namespace because the suite
patches `init_module.run_app` to make the rename fail; a top-level import would
leave that patch writing to a name nothing calls, and the worker proved it by
lifting it and watching the test go red. `init_team` asks `init` for
`ignore_file_content` and `ROLE_FIELDS` for the same cycle reason. None of them
can be tidied away without changing what the suite can intercept, which is a
different decision and not this unit.

L9 (what was verified, since no slice had a failing test to offer): every slice
was a movement, so the evidence is structural and was run by the parent as well
as the worker — an AST comparison of each moved definition against the pre-slice
file (only the declared call-time imports differ), 375 tests passing with the
same count before and after, and a dead-knob check that caught the one real
defect: `AGENT_TIMEOUT` and `AGENT_INTERVAL` were still being patched on
`init_module` after moving to `init_launch`, which left the suite green and the
knob inert.
