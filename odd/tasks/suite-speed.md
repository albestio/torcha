# Suite speed

350 tests in one file of ~7,000 lines take ~88 s, and both the duration and the
size of that file are a complaint: "es demasiado larga la suite. Muuuy lento
todo". The unit measures first, then removes the cost the measurement names.
Branch: `feature/suite-speed`.

## Specs

S1. The suite stops being slow: "Muuuy lento todo".

S2. Why it is slow is measured and written down, not guessed: "Recuérdame mañana
que revisemos por qué".

## Tasks

| ID | Spec | Route | Commit |
| --- | --- | --- | --- |
| T1 | S2 | worker | `docs: measure what the suite spends its time on` |
| T2 | S1 | worker | `perf: cut the cost the measurement names out of the suite` |

## Log

L1 (the human, verbatim):

> es demasiado larga la suite. Muuuy lento todo. Recuérdame mañana que revisemos
> por qué.

L2 (decision, what "larga" means here): two things, treated separately. The
**duration** is measured with `pytest --durations` and is what T2 attacks. The
**size** — one file of ~7,000 lines — is recorded and left alone in this unit: a
wholesale split while the cost is unknown would produce a 7,000-line diff nobody
can review, and could hide the very cost being hunted. Splitting becomes its own
unit once the numbers say what it would buy.

L3 (decision, what may not be traded away): speed cannot be bought with weaker
evidence. A test may keep spawning the real binary; a test that moves in-process
must still assert the exit code and both output streams, because that is what
`python -m torcha` was there to prove. Keeping every existing assertion and
dropping none is part of the task, not a nicety.

L4 (constraint, surfaces): this unit does not change `src/`. If the dominant cost
can only be removed by changing product code, stop and report it: that is a
decision for the parent, not a side effect of a perf task.

L5 (the measurement, T1): 350 tests, 86.5 s. 78.1 s in test bodies, 9.5 s in
setup, median test call 0.080 s. `tests/test_torcha.py` is 6,954 lines /
296 KB. A throwaway plugin wrapping `subprocess.run` counted **4,792 spawns**
inside test bodies: `ps` 1,856 (~27 s), `hc` 1,734 (~27 s), `herdr-app` 889
(~15 s), `git` 284 (~4 s), `python -m torcha` 28 (~3.5 s). 98% of test-body time
is inside a subprocess. One `init()` costs 40 spawns (~0.65 s): 16 `ps`, 15
`hc get`, 3 `hc ls`, 3 `herdr-app ls`, 2 `herdr-app do`, 1 `git rev-parse`.

**The hypothesis in L6 of the first draft was wrong**: per-test `python -m
torcha` is 4%, not the dominant cost. The process the product starts on its own
is. `herdr.py:196` walks the parent chain asking `ps` once per pid, and
`own_terminal` (`herdr.py:206`) is called several times per command
(`live.own_tab:142`, `commands/init.py:574`).

L6 (amended scope, after the measurement): L4 kept `src/` out until the numbers
spoke, and they have. T2 may now touch `src/torcha/herdr.py` and
`src/torcha/live.py` to stop asking the same question about the same process
tree more than once inside one run. What still binds: the same observable
behaviour — same messages, same exit codes, same effects — and a test that
notices the tree being asked twice, because a cache nobody tests is a bug with a
delay. Nothing may be cached across runs: a command is one process, and a value
that outlives it would report a workspace that has moved.

L7 (measurement, the detail behind L5): taken on this branch before any change.
`uv run pytest -q --durations=25`: **350 passed in 86.53 s**. A second run asking
for every duration (`--durations=0 --durations-min=0`) took 87.82 s and splits
into 78.1 s of test bodies, 9.5 s of setup and 0.0 s of teardown; the median test
body is 0.080 s, so the suite is not uniformly slow, it has a long tail.
`tests/test_torcha.py` is 6,954 lines and 296,332 bytes — the size L2 leaves
alone.

The 15 slowest, all test bodies: no setup block comes near them (the slowest
setup is 0.05 s).

| # | s | test |
| --- | --- | --- |
| 1 | 6.46 | `test_init_offers_the_bridge_only_under_its_conditions` |
| 2 | 4.33 | `test_init_offers_the_memory_setup_only_when_pi_is_not_wired` |
| 3 | 2.49 | `test_init_installs_only_what_the_settings_file_shows` |
| 4 | 1.87 | `test_init_reports_the_declaration_it_read_back` |
| 5 | 1.25 | `test_the_interview_asks_the_tabs_the_run_just_started` |
| 6 | 1.25 | `test_init_never_downloads_a_release_binary_itself` |
| 7 | 1.23 | `test_init_writes_the_gitignore_inside_the_data_directory` |
| 8 | 1.21 | `test_init_second_run_creates_nothing_and_does_not_fail` |
| 9 | 1.21 | `test_choosing_start_closes_and_reopens_each_named_tab_without_an_agent` |
| 10 | 1.10 | `test_no_offer_when_every_named_tab_already_runs_an_agent` |
| 11 | 0.93 | `test_init_offers_once_to_start_pi_in_the_tabs_without_an_agent` |
| 12 | 0.82 | `test_the_report_skips_the_setup_tab_the_numeric_tab_and_the_caller` |
| 13 | 0.81 | `test_skipping_the_launch_leaves_the_roles_pending_with_the_way_forward[True]` |
| 14 | 0.81 | `test_skipping_the_launch_leaves_the_roles_pending_with_the_way_forward[False]` |
| 15 | 0.78 | `test_init_accepts_the_json_flag_from_the_command_line` |

Those 15 are 26.6 s of 78.1 s. What the rest spends its time on needed a
throwaway pytest plugin (kept out of the tree) that wraps `subprocess.run` and
times each test body: **4,792 processes are started in the test bodies, and
76.5 s of the 78.1 s (98%) is spent waiting for them.** By what is started:

| spawned | count | mean per spawn | share of the test bodies |
| --- | --- | --- | --- |
| `ps` | 1,856 | 14.4 ms | ~27 s |
| `hc` (the stand-in script) | 1,734 | 15.9 ms | ~27 s |
| `herdr-app` (the stand-in script) | 889 | 16.4 ms | ~15 s |
| `git` | 284 | 13.3 ms | ~4 s |
| `python -m torcha` | 28 | 126.3 ms | 3.5 s |
| this suite's own `uv` call | 1 | 376 ms | 0.4 s |

Setup adds 692 `git` spawns (2.5 s of its 9.5 s): the `project` fixture runs
`git init` and `git commit` once per test, ~6 ms a pair, so it is not the cost.

A single `init()` starts 40 processes and costs ~0.65 s. Run once, with nothing
slow in the test around it, `test_a_workspace_inside_the_team_says_nothing_extra`
is exactly that: 16 `ps -o ppid=`, 15 `hc get`, 3 `hc ls`, 3 `herdr-app ls`,
2 `herdr-app do`, 1 `git rev-parse`. The test that costs 6.46 s calls `init()`
ten times: 152 `ps`, 145 `hc get`, 30 `herdr-app ls`, 29 `hc ls`, 25 `herdr-app do`,
10 `git rev-parse`. Each spawn is one fresh process — a Python interpreter for
the two stand-in scripts, the real binary for `ps` — at 13 to 16 ms apiece.

Hypothesis, checked against those numbers instead of assumed: **refuted for
`python -m torcha`, confirmed for process startup as such.** The only helper that
spawns the CLI is `run_cli` (`tests/test_torcha.py:5730`; no `run_module` exists),
and 28 of the 350 tests call it, once each: 28 spawns, 3.5 s, 4% of the suite.
Per-test CLI startup is real but small. The other ~78% is the same cost from the
other side: the stand-in binaries and `ps`, started by `src/torcha/herdr.py`
(`run_app`:27, `run_hc`:41, and `_parent_pid`:186 under `ancestor_pids`:196) on
every `init()`, `status`, `ls` and `start`, many times per run. `own_terminal()`
(`:206`, called from `live.own_tab`:142 and `commands/init.py:574`) walks the
parent chain with one `ps` per ancestor — six deep here — for every `hc ls` it
needs, which is why one `init()` pays 16 `ps` and 18 `hc`.

L8 (T2, the result of L6): the parent chain is asked once per run and the
terminal lookup once per run, both remembered only as answers — a failed `ps` or
an unreadable `hc ls` is asked again next time, and nothing survives the process,
which is the run. Measured with the same throwaway plugin on the same machine,
one `init()`:

| | total | `ps` | `hc` | `herdr-app` | `git` |
| --- | --- | --- | --- | --- | --- |
| before | 42 (40 in the body) | 16 | 18 | 5 | 3 |
| after | 28 (26 in the body) | 8 | 12 | 5 | 3 |

Whole suite, test bodies only: 4,875 → 3,536 spawns. Wall time with the same
350 tests: **86.66 s → 71.47 s**. With the three new tests, 353 pass in 73.03 s.

What is deliberately still expensive, and why: `hc get <terminal>` is still asked
twice per terminal in one `init()` (once by `own_terminal`, once by `init`
reading each tab's foreground pid, `commands/init.py:926`) — two different
questions about the same terminal, and the second is outside this unit's
surfaces. `herdr-app ls` still runs 3 times per `init()` because each re-reads
the workspace after a mutation, which is exactly the "workspace that has moved"
case that must not be cached.

L9 (the boundary, and the one place it is thinner than it looks): the memo is a
module global, so it is one run because a command is one process. The suite's
fixtures reload the module per test, which is why 353 tests share it without
diverging; two commands in one interpreter would reuse the first's answers, and
an entry point that ever does that needs an explicit reset. `test_a_new_run_asks_
the_tree_again` runs two real processes and holds today's boundary.

L10 (the verifier's finding, fixed): the memo claimed "only an answer is
remembered", and that was true of the walk but not of the answer built on it.
`ancestor_pids` correctly refused to remember an incomplete walk, but
`own_terminal` still stored the `None` that walk produced, so one failed `ps`
mid-walk made the process conclude for the rest of the run that it was outside
Herdr — and the setup tab stopped being excluded and labelled. The answer is now
remembered only when the walk finished; `_ancestors_broken` carries that, and
`test_a_broken_walk_does_not_freeze_the_terminal_for_the_run` was observed red
before the fix. The verifier also showed the absolute wall times in L8 are
machine-dependent (94.84 s → 79.82 s on its run): the ~15 s delta is what holds,
not the absolutes.
