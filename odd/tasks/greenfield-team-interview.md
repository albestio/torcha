# Greenfield team interview

`torcha init` on a folder with no `agents.json` must interview instead of
materialising a team, and it must never open worker tabs nobody asked for.
Branch: `feature/greenfield-team-interview`.

## Specs

S1. On a project with no `.torcha/agents.json`, `torcha init` opens the setup
interview instead of writing a team by itself. It never reports a team nobody
chose: "no se inició la entrevista para ofrecerme templates ... y pasó a abrir
tabs de Orquestador y Workers, sin definir ni preguntar roles". The interview is
the only path: "Hay que iniciar la entrevista".

S2. The interview lists the packaged templates with their **name and how many
tabs carry roles**: "Debería listar opciones de templates (nombre, número de
tabs con roles)". A listing with neither number nor name does not satisfy it.

S3. The interview gives the option of starting the Pi session: "dar la opción de
iniciar sesión de Pi". Torcha does not start one without that answer.

S4. The interview begins with an analysis of the project to detect roles: "con
análisis de proyecto para detectar roles (se haría al inicio de la entrevista
interactiva)".

S5. Torcha never opens worker tabs as the default: "Nunca abrir tabs con workers
como default". No run may create a worker tab that no answer asked for.

S6. The interview offers the choice between several roles in several tabs and a
single role that only manages handoffs: "dar la opción al usuario de si quiere
varios roles con tabs o solo gestión de handoff en único rol".

S7. A project with no team adopts the Pi session that is already open instead of
creating a new tab beside it: "Se debería haber integrado esa sesión abierta como
orquestador, ya que es la única que podía tener cierto contexto inicial sobre el
proyecto en su sesión".

S8. With more than one live session and no role, the interview lists them and the
human decides: "Una sola sesión viva: se adopta como orquestador sin preguntar.
Varias: la entrevista las lista con su tab_id y decide el humano."

## Tasks

| ID | Spec | Route | Commit |
| --- | --- | --- | --- |
| T1 | S1, S5 | inline | `5c98c15` |
| T2 | S2, S4 | inline | `c0da63d` |
| T3 | S6 | inline | `f49d47b` |
| T4 | S3 | inline | `9364806` |
| T5 | S1-S6 | inline | `docs: describe what init does on a new project` |
| T6 | S7, S8 | worker | `fix: a new project adopts the session that is already open` |
| T7 | S1-S8 | inline | `docs: describe what init does with a session that is already open` |

## Log

L1 (the human, original request, verbatim):

> He iniciado Torcha en una carpeta nueva, con la intención de montar un equipo
> basado en uno de los templates de Torcha. Tenía una tab abierta con una sesión
> de Pi vacía, y otra tab donde corrí Torcha init.
>
> [torcha] Configuration created from default team: /home/albestio/Code/PORTAL/.torcha/agents.json
> [torcha] Startup prompts prepared in /home/albestio/Code/PORTAL/.torcha/bootstrap (mode greet)
> [torcha] Existing space recovered: sp1102853d0d56a94453f650275974362c
> [torcha] Tab renamed to 'Torcha' so it can be identified while debugging.
> [torcha] Creating tab: Orchestrator
> [torcha] Creating tab: Worker 1
> [torcha] Creating tab: Worker 2
> [torcha] Creating tab: Worker 3
> [torcha] Creating tab: Worker 4
> [torcha] Pi started in 5 tab(s): orchestrator, worker_1, worker_2, worker_3, worker_4
>
> El problema es que no se inició la entrevista para ofrecerme templates, solo me
> preguntó por la instalación de git, y pasó a abrir tabs de Orquestador y
> Workers, sin definir ni preguntar roles. No es normal

L2 (the human, what it should do instead, verbatim):

> Debería listar opciones de templates (nombre, número de tabs con roles), y dar
> la opción de iniciar sesión de Pi, con análisis de proyecto para detectar roles
> (se haría al inicio de la entrevista interactiva)

L3 (the human, on the default team, verbatim):

> Nunca abrir tabs con workers como default. Hay que iniciar la entrevista, y dar
> la opción al usuario de si quiere varios roles con tabs o solo gestión de
> handoff en único rol

L4 (evidence, the defect): the interview was never reached. `init.py:611`
scanned an empty folder, `role_tabs` (`live.py:120,148-159`) needs
`renamed and has_agent` and excludes the caller's own tab, so the skeleton came
out empty; `start_interview` returns silently at `init.py:509-511` and again at
`init.py:534-535`, and `initial_tabs` fell to `DEFAULT_TABS` (`init.py:72`) whose
roles are pre-filled (`config.py:39-48`), so `unfilled_roles()` was empty and
`init.py:652` had nothing to refuse. On a new folder this is guaranteed, not a
race: the only tab the human has there is unnamed (Herdr's numeric default) or is
the tab running `init`.

L5 (evidence, the missing feature): `templates.load()` is called nowhere in
`src/torcha`; `templates.py:5-6` says "`init --template <name>` will consume it;
today it is only listed". The interview the human expected did not exist, and
`docs/cli.md:87-91` never mentions a default team.

L6 (decision, replacing the fallback): `DEFAULT_TABS` stops being reachable. The
non-interactive path (`--plain`, or no TTY) writes a single `orchestrator` tab
with an empty `role`, so nothing is invented and nothing is opened. Rationale:
the only team that needs no choice is the one without workers (L3), and an empty
role is the existing signal `unfilled_roles()` already reports.

L7 (decision, who writes the team): the interview keeps writing
`.torcha/agents.json` through the packaged setup skill, so the analysis (S4)
stays in the session that can read the repository. `init` validates the file
afterwards and refuses to create any tab when the loader rejects it, so a bad
write cannot leave a half-built team.

L8 (decision, template shape): a template is consumed as its `tabs` only. The
`name`/`description` in `software-team.json` are a catalogue entry, not part of
the project's configuration.

L9 (decision, the default answer to "start Pi"): Enter starts the sessions. The
human has just decided the team in the interview, and a tab with no session is a
half-built team; deferring is option 2 and is printed with the command that opens
them later. A run that cannot ask keeps what `--plain` documents, so no script
that runs `torcha init --plain` in CI changes what it creates.

L10 (slice boundary): the branch is 498 authored lines over five commits, so the
commit — not the branch — is the review slice, and the whole change is meant to
be reviewed commit by commit. Reported by the harness at `9364806`.

L11 (verification finding, fixed): independent verification found that
`_start_pi_now` gated on the terminal alone, so `torcha init --plain` on a tty
opened the start-Pi question — against the flag's own row in `docs/cli.md` and
against the rule the suite already states at `tests/test_torcha.py:6377` — and a
Ctrl-D at that new prompt ended the run with exit 1 and an empty `ERROR: `
message, where the same command exited 0 before. `plain` is now part of the gate
and EOF takes the default. Both symptoms are pinned by tests that are red without
the fix; the recovered-space branch was already right and is now pinned too.
Independent verification of the other four tasks found nothing.

L12 (follow-up, asked for by the human: "arregla"): the same Ctrl-D defect existed
in the four remaining questions — the call-up offer in `init` and the two offers
in `preflight.py`, each of which asks twice. They now all read the terminal
through `preflight.read_answer()`, which turns EOF into an empty answer, so every
site keeps the default it already documented instead of ending the run with an
empty `ERROR: `. The call-up offer was the one the verification found reachable;
the memory and install offers had the same shape and the same crash.

L13 (the human, reporting the defect in a real run, verbatim):

> Tenía en una carpeta un proyecto sin iniciar Torcha. Tenía abierta una sesión
> en Pi vacía, y abrí otra tab para lanzar el torcha init. La entrevista ocurrió
> en la tab de Torcha, pero al decidir los roles, no se aprovechó la sesión que
> estaba abierta (no se le asignó el rol de orquestador), y se abrieron varios
> tabs, dejando una tab con pi abierto y vacío.
> Se debería haber integrado esa sesión abierta como orquestador, ya que es la
> única que podía tener cierto contexto inicial sobre el proyecto en su sesión

L14 (the human, choosing how the session is picked, verbatim): "Automático si
hay una; si hay varias, pregunta" — "Una sola sesión viva: se adopta como
orquestador sin preguntar. Varias: la entrevista las lista con su tab_id y decide
el humano. Cero adivinación."

L15 (evidence, two separate faults): (1) `role_tabs` (`live.py:120`) is
`tab.renamed and tab.has_agent`, and `is_renamed` (`live.py:52-56`) is false for
Herdr's numeric default name, so a live session nobody renamed is never a
candidate — the rule that keeps Herdr's default tab out of a team also throws away
the one session that has context. (2) Even with the predicate relaxed the
interview could not use it: the greenfield branch of `_interview_prompt` prints no
tab table at all, although `live_payload` (`commands/discover.py:44-50`) already
carries `tab_id`, `terminal_id`, `renamed` and `app` for every tab. Both must be
fixed in the same unit: relaxing the predicate without showing the session leaves
the interview unable to assign it a role.

L16 (decision, scope of the relaxed rule): `role_tabs` keeps its meaning for
teams that already exist — a numeric tab must not become a role in `career-ops`
again. The exception is narrow and named: when there is no `agents.json` and no
role tab, a live session with no role is a candidate for the orchestrator slot,
and the tab is renamed to `Orchestrator` so the config and the tab agree, exactly
as `init` renames its own setup tab. A session that was never renamed is not
promoted to any other role, and nothing about `discover` changes.
