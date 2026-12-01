# The scale contract

Ten tabs is the ceiling, and it is a contract rather than a constant nobody
documented. What breaks below it gets fixed; what would only matter above it is
left alone on purpose. Branch: `feature/scale-contract`.

## Specs

S1. No cut is silent, whichever way the team was generated: "Mantener max_tabs=10
como contrato. Arreglar: cut silencioso".

S2. One space per project, and the command that finds two says so instead of
guessing: "un space por proyecto".

S3. The ceiling is documented, not discovered: "10 es el techo: documentarlo".

## Tasks

| ID | Spec | Route | Commit |
| --- | --- | --- | --- |
| T1 | S1 | inline | `fix: the declared-roles limit names what it leaves out` |
| T2 | S3 | inline | `docs: ten tabs is the ceiling, and one space per project` |

## Log

L1 (the human, choosing the scale decision, verbatim): "10 es el techo:
documentarlo" — "Mantener max_tabs=10 como contrato. Arreglar: cut silencioso, un
space por proyecto. No tocar deadlines ni paralelizar status."

L2 (evidence): the two ways a team is generated did not agree. `live._cut_by_limit`
(`live.py:181`) already names the tabs it leaves out — "Silent truncation is the
defect this exists to stop" — but `discovery.choose` (`discovery.py:234`) broke at
`max_tabs` and said nothing, so a project whose declared roles exceeded the limit
lost one without a word. S1 is that asymmetry, not a new feature.

L3 (decision, the message): the two paths now say the same thing in the same
shape — how many roles were left out, which ones, and the key that raises the
limit. One message per generation, not one per role.

L4 (decision, what is *not* fixed): the deadlines (`wait_for_apps`' single 20 s
budget per space), the sequential `hc get` per role in `status`, and the one
`space_id` in the registry all matter only above the ceiling. The human chose not
to touch them, so this unit does not: a limit nobody intends to cross does not
need a rewrite behind it.

L5 (decision, "one space per project"): it is already enforced where it can be —
`init` refuses when several spaces point at the same folder, names their ids and
changes nothing (`There are several spaces associated with … resolve the duplicate
by hand`). What was missing was the sentence in the documentation, which is what
S3 adds. Making the registry hold several spaces would be the opposite decision,
and L1 rules it out.
