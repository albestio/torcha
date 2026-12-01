# A handoff ends in the orchestrator

When a handoff finishes, the orchestrator is told about it and the focus moves to
its tab, so the human can keep working where the work continues.
Branch: `feature/handoff-focus`.

## Specs

S1. When a handoff finishes, the orchestrator is told which role handed off and
where the document is: "se le comunicara al orquestador", "El orquestador recibe
un prompt con qué rol relevó y dónde está el documento".

S2. When a handoff finishes, the focus moves to the orchestrator's tab: "torcha
pasara el foco al orquestador, para que el usuario esté listo para comunicarse y
seguir trabajando".

S3. The notice is injected only when there is a live agent in the orchestrator's
tab, and never into the terminal that ran the command: "Con guardas: solo si hay
agente vivo y no es el terminal donde lanzaste el comando".

## Tasks

| ID | Spec | Route | Commit |
| --- | --- | --- | --- |
| T1 | S1, S3 | worker | `feat: a finished handoff tells the orchestrator what happened` |
| T2 | S2 | worker | `feat: a finished handoff leaves the focus in the orchestrator` |
| T3 | S1-S3 | inline | `docs: describe what a finished handoff does to the focus` |

## Log

L1 (the human, original request, verbatim):

> Acabo de probar a hacer un handoff en una carpeta, y he notado que al finalizar
> el handoff no hay un cambio de foco. Sería interesante que cuando hay un
> handoff se le comunicara al orquestador, y torcha pasara el foco al
> orquestador, para que el usuario esté listo para comunicarse y seguir
> trabajando

L2 (the human, choosing the channel, verbatim): "Inyectarle el aviso, y foco" —
"El orquestador recibe un prompt con qué rol relevó y dónde está el documento;
luego el foco salta a su tab. Con guardas: solo si hay agente vivo y no es el
terminal donde lanzaste el comando."

L3 (evidence): `commands/handoff.py` has no `tab.select`, `space.select` or
`send_text` call aimed at the orchestrator. `entries["orchestrator"]` is always
resolvable (`config.py:198-199` refuses a config whose first key is not
`orchestrator`), and its `tab_id`/`terminal_id` are in the registry the command
already loaded. The focus idiom exists verbatim at `init.py:955-956`
(`space.select` then `tab.select`), and `send_text` to an agent is already what
`_prepare` does at `handoff.py:182` with `RELEVO`.

L4 (decision, both shapes): a plain `handoff run` and one with `--swap` both end
in the orchestrator. The human said "cuando hay un handoff", and the moment they
care about is the end of the command, not whether a tab was recreated. A plain
run changes nothing in the workspace, so the notice says a document was written
and nothing else — it must not read like a session change.

L5 (decision, one notice per run, not per role): with `--all` the command can
hand off several roles. The orchestrator gets **one** message after the loop,
naming the roles that handed off and their documents, and the focus moves
**once**, at the end. Interleaving a notice and a focus jump per role would make
the last role win and hide the others; and a run that is still working has no
business moving the human's view.

L6 (decision, the guards and their source): the notice is gated on
`agent_running(terminal_id, config["pi"]["executable"])`, the same predicate
`_prepare` already uses, not on `is_shell`: what must be true is that a Pi is
there to read it. `runs_inside` guards the case where the command was launched
from the orchestrator's own terminal, which would otherwise prompt the session
that is running the command.

L7 (decision, failures are reported, never fatal): the handoff itself succeeding
is what the exit code means. A terminal that cannot be written to, or a focus
move Herdr refuses, is a `note` on stderr and the run keeps its exit code. A
finished handoff cannot be turned into a failed command by a message that did not
land.

L8 (decision, the message): English, a rule and not a report. It names the role
key, the document path and what to do with it (read it, continue), and says
nothing about state the command has not measured. No sha, no counts, no
paragraph.

L9 (the verifier's advisory, fixed): the notice was gated on `agent_running`
alone, and that predicate compares the foreground program with the configured
`pi.executable`. Configure torcha with a shell as its executable and a bash looks
like an agent, so the notice would have been typed into it — the one thing `hc
send` does not forgive. `is_shell` is now the second question, and
`test_the_notice_is_never_typed_into_a_shell` fails without it.

L10 (the verifier's advisory, accepted and documented): when herdr-core reports no
foreground pid for a terminal, `runs_inside` cannot tell whether the command is
running there, so the self-guard is off for that terminal and the notice may be
injected into the session that launched the command. There is nothing to measure
in that state, and refusing to notify whenever a pid is missing would silence the
notice on every terminal whose agent does not report one. Recorded as a known
limit, not fixed.
