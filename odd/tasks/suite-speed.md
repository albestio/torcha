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
