# torcha command line reference

What exactly you can type, what each thing does, and what each command exits
with. The README explains *why* and *when*; this file is the *what*.

It is not hand-maintained prose alone: `tests/test_torcha.py` builds every
parser `torcha.cli` defines — the top-level one and each subcommand's — and
fails, naming the option, when a flag, a positional or a subcommand exists in the
code and not here, or here and not in the code. A command added to the parser
without a section below is a red test, not a stale document.

## Conventions

- Every line of normal output starts with `[torcha] ` and goes to stdout.
- Messages for the human — warnings and refusals — go to stderr with the same
  prefix, so stdout stays readable by a script.
- A failure caught by torcha prints `[torcha] ERROR: <reason>` to stderr.
- Every command accepts `-h` / `--help`, which prints its own help and exits 0.
  Those two are therefore not repeated in the tables below.
- Exit code **2** is argparse's own: an unknown flag, an unknown subcommand, a
  missing required argument or a malformed value. The message goes to stderr and
  nothing is executed.
- Exit code **1** is a refusal or a failed run, and the reason is on stderr.
  Every `TorchaError` raised anywhere is caught once in `main()` and printed as
  `[torcha] ERROR: <reason>`, whichever command raised it, so a script can always
  tell that shape from a `note` line, which is a message for a human. On top of
  that, `handoff prepare`, `handoff request`, `handoff swap`, `handoff validate`,
`handoff catch-up`,
  `init` and `memory` print their own refusals — the ones they decide before
  doing anything — in the same `ERROR:` form. `start`, `snapshot`, `restore`,
  `inspect`, `status` and `doctor` report a failure they decided themselves as
  `note` lines and keep the verdict in the exit code. Exit code **0** is success.

## Shared options

### `--project PATH`

Every command line accepts it, either at the top level or at its own level:
`torcha --project PATH <command>` and `torcha <command> --project PATH` are
the same thing. It decides which project is acted on — the directory holding
`.torcha/` — and defaults to the current directory. The path must already
exist; a directory that does not raises
`The project directory does not exist: <path>` and exit 1, before anything else
happens.

The parsers declare it with argparse's `SUPPRESS` default, so a `--project`
given at one level is not overwritten by a level that omits it.

`torcha handoff` is a group: `--project` belongs to it and must come **before**
the subcommand (`torcha handoff --project PATH prepare <role>`). `handoff
prepare`, `handoff request`, `handoff swap`, `handoff validate` and `handoff
catch-up` define no
`--project` of their own, so putting it after any of them is a usage error,
exit 2.

### `--json`

Where it exists it prints one JSON object on stdout, with nothing else on
stdout; human-facing notes still go to stderr. It exists on `init`, `status`,
`doctor`, `inspect`, `snapshot`, `restore` and `handoff validate`.
It is not a global flag — `torcha start --json`, `torcha memory --json` and
`torcha handoff prepare --json` are usage errors. `init`, `snapshot` and `restore` are the commands whose normal
output is a narration of what they did rather than a report, so with `--json`
that narration moves to stderr and the object is left alone on stdout. The exit
code does not change with `--json`.

## `torcha`

The entry point. It takes the shared options, validates `--project`, and
dispatches to one subcommand; with no subcommand at all it prints the same help
`--help` prints; it never runs a command of its own.

```text
usage: torcha [-h] [--version] [--project PATH] {init,status,doctor,inspect,start,memory,snapshot,restore,handoff} ...
```

### Arguments and options

| Name | What it does |
| --- | --- |
| `--version` | Print `Torcha <version>` on stdout and exit 0. |
| `--project` | `--project PATH`, the project directory to act on; the current one by default. Shared by every command (see above). |

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | The help was printed, or `--version` printed the version. |
| 1 | `--project` points at something that is not an existing directory. |
| 2 | Usage error. |

## `torcha init`

Create or recover the project's Herdr space, decide the team and write
`agents.json` when there is none, create the configured tabs and start one Pi
session per tab.

`init` never invents a team. With no `agents.json`, the run opens the setup
interview and the team is decided there: the document lists the packaged
templates with their name and how many tabs carry roles, names the two shapes a
team can have — several roles with one tab each, or a single `orchestrator` that
only manages handoffs — and sends that session to read the project before it
proposes anything. The session writes `.torcha/agents.json` itself, with the
header the document prints, so `init` reads the file back and refuses to create
any tab when the loader rejects it.

That decision can also be made by a flag, when the human already knows which
team they want: `init --template NAME` writes that bundled template's `tabs` and
opens no interview. The two read-only modes report instead of deciding:
`init --discover` prints the evidence and the proposal without changing
anything, and `init --list-templates` prints the catalogue.

When the terminal cannot be asked — `--plain`, or stdin not being a terminal —
no interview is opened, no worker tab is invented and nothing is
fetched from the network to decide the team: the run takes the evidence it
already has, the named live tabs first and then the roles the project declares in
files, and only when neither names anyone does it write a single `orchestrator`
role with an empty `role`. That fallback announces itself with
`Configuration created from a single role (no team was chosen): …` and leaves
the role pending so the next interactive `torcha init` interviews it.

The skeleton of a workspace that already has tabs comes from what is on screen:
every tab you renamed, except the setup marker `Torcha` and the tab running the
command, is a role whether or not a Pi is running in it. A tab named and left on
a shell is the normal state before the first run, so it is adopted instead of
ignored, and after its agent is up the interview asks it too.

Reconciling the configured tabs with the ones on screen asks three questions in
this order: is there a live tab whose id is the one `registry.json` records for
this role, does a live tab carry the configured name, and does a live tab
express the role's own slug. The identity comes first because a tab renamed in
Herdr still is that role: nothing torcha runs renames a tab, so a name changed
by hand — or changed in `agents.json` — leaves the file and the tab
disagreeing, and without that first question the configured name is the only
thing asked and the answer is a second tab for a role that already had one. A
recorded id whose tab no longer exists answers nothing and the name rules
decide, exactly as they do in a project that has no registry yet; a tab another
role already claimed is never taken, not even by its recorded id.

A project with no `agents.json` and no role tab is a different case: the session
you already have open is the only thing that can carry context about the project,
so it is not thrown away beside a team designed from scratch. When exactly one
live Pi session is open in the space and it is not the tab running the command,
it is adopted as the orchestrator and its tab is renamed to the name the
configuration declares, so the config and the tab agree and no second tab is
created for it. With more than one, none is adopted: the interview lists them
with their `tab_id` and the human chooses, renaming the one they want. A numeric
tab is still never a role in a team that already exists, and `--plain` adopts
nothing.

`max_tabs` is the ceiling of a team and defaults to 10. It applies wherever a team
is generated — the tabs already on screen and the roles a project declares in
files — and every role a limit leaves out is named, with the key that raises it: a
role dropped in silence is a role nobody adopts. A project that needs more than
that is outside the contract, not a configuration waiting to be discovered.

A project has **one** Herdr space. When several spaces point at the same folder,
`init` names them and changes nothing rather than picking one: guessing which
space is current is worse than asking.

Before the interview, when the terminal is interactive, `--plain` is not given and
some of those roles still have no agent, `init` lists them and asks once:

```text
Three tabs are named but have no agent running: Junior, Tester, Senior.

  1) Start Pi in them now (recommended)   closes each tab and reopens it with the
                                          role's bootstrap; the tab id changes
  2) Later - do not touch them; they stay pending

Choose 1 start / 2 later (default 2 later):
```

Option 1 closes each tab and reopens it with that role's bootstrap, as
`tab.new --argv` — nothing is typed into a shell — then reads the new ids back
from `herdr-app ls`, waits for the agent and reports it per tab. The tab id
changes; the conversation does not. Reopening a tab is reopening the
conversation the registry recorded for that role, which is one rule shared with
`torcha start`, and a role whose session was never recorded starts a new one
because there is nothing to resume. `--fresh` is the way out of that rule: it
starts a new conversation in every tab this run launches, the ones it reopens
included. A tab that fails is reported and does not abort the run, and no such
failure changes the exit code of a run that otherwise succeeded. Option 2 is
the default and touches nothing: the roles stay pending and the message that names
the way forward is printed — `torcha start` reopens each tab with its role's
bootstrap, and `--replace` is only for a tab holding a Pi that is not that role. A
run whose stdin is not a terminal, and one with `--plain`, never
asks; a closed terminal (Ctrl-D) takes the default, exactly like an empty answer.
Only stdin decides: stdout may be a pipe (`torcha init | tee setup.log`) and the
questions are still asked, because a pipe is where the log goes and never who
answers.

The list is the workspace's claim; the close is the verdict. `app` in
`herdr-app ls` is what the program announced over OSC 7501, and it has been wrong
in the field — a tab claimed `pi` over a `/usr/bin/bash` — so before anything is
destroyed `init` reads the foreground of each named role tab, once, and closes a
tab only when that read agrees no role runs there:

```text
Junior: the workspace claims 'pi' runs there, but no agent (shell); the tab is
        left alone. Nothing is closed on a claim: run 'torcha start' to bring
        the role back.
Orquestador: the workspace claims no agent, but the foreground runs it (pid
        1204); the tab is left alone.
```

The second line is the state `torcha start` calls "already running" and refuses
to touch; `init` now refuses it too instead of closing the tab. A foreground that
runs the executable with no `--session-id` is not dead either: a `pi` started by
hand carries none, and absence is not evidence of another conversation. The price
is one `hc get` per named role tab — the same shape `status` pays — and it is
paid only where a close is possible. When nothing is left to close there is no
question to ask, and the tabs are named with that evidence instead.

The setup marker, a tab Herdr still names after its number and the tab
running the command are never offered, closed or started.

Before the first tab is created, when the terminal is interactive, `--plain` is
not given and `pi.bootstrap` is not `none`, `init` asks once whether to open the
sessions, so a team is never running before its human has said yes:

```text
Five tabs are about to be created: Orchestrator, Worker 1, Worker 2, Worker 3, Worker 4.

  1) Start Pi in them now (default)
  2) Create them without Pi; 'torcha start' opens their sessions later

Choose 1 start / 2 leave them for later (default 1 start):
```

Enter and `1` create each tab with `tab.new --argv`; `2` creates the tabs empty
and prints `Run 'torcha start' to open their sessions.` A closed terminal (Ctrl-D)
takes the default. The answer also decides what the run waits for, so tabs left
without Pi cost no timeout. A run that cannot ask, or one with `--plain`, keeps
what the flag documents — materialise, sessions included — and
`pi.bootstrap: "none"` has nothing to start either way.

`.torcha/` is written so a team can commit it: `init` writes `.torcha/.gitignore`
with the entries that only exist on this machine — `registry.json`, `bootstrap/`,
`proposals/`, `last-ls.json`, `state/` and `local.json` — so the rule travels with
the directory instead of depending on the project's own ignore file. `agents.json`
and `handoffs/` are not in it: they are the shared truth and the history. A file
that already holds exactly that content is left alone, so a second run does not
show up as a change that never happened.

It also reports, and only reports. A named live tab with an agent that
the configuration does not declare is named at the end of the run, after the
summary, with the role `init` would add for it: the key the role name derives and
the live name verbatim, which is what the skeleton would write. Nothing is added
to `agents.json`, no tab is created for it and the focus does not move: the file
is left for you to edit. A named tab with no agent is a different message from the
same run, the one that says `torcha start` reopens it and that `--replace` is only
for a tab holding a Pi that is not that role — unless the offer at the start of
this run already handled it. The setup marker, a tab Herdr still names after its number and the tab running
the command are never reported, and a workspace whose tabs all belong to the team
says nothing extra.

Before the terminal is handed to the setup Pi, `init` resolves credentials: the
provider candidates are the keys of `~/.pi/agent/auth.json`, and each is asked
`pi auth check --provider <provider> --no-refresh` (a bare `pi auth check` is
refused by Pi itself). When no candidate answers `ready`, the interview is not
opened — a session that cannot answer would collect nothing — and the run says
why, names `pi auth login <provider>` and the provider environment variables,
and continues so the configuration is still written.

When the terminal is interactive, `pi` is on `PATH`, no provider is ready,
`claude` is on `PATH` or `~/.claude` exists, and the project's
`.pi/settings.json` does not already declare
`github.com/earendil-works/pi-claude-code`, the run also offers to install that
bridge. The offer prints the command, says it counts against the Claude quota and
is experimental, and lists both scopes with their consequence: `-l` writes
`.pi/settings.json`, which Pi loads only after the project is trusted, while the
form without `-l` writes `~/.pi/agent/settings.json` and affects every project.
The default is Manual, which installs nothing and prints both forms with the one
line that tells them apart. `1`/`local`,
`2`/`global`, `3`/`manual` and an empty answer are accepted; anything else is
asked once more and then means Manual.

Whenever the terminal is interactive and `--plain` is not given, `init` also
checks whether Pi declares Engram in `~/.pi/agent/mcp.json`: that declaration,
not the binary, is what gives an agent the memory tools the prompts ask for.
When it does not, the run offers three numbered options with their command on
screen — `engram setup pi` (1, the recommended one), `brew install
gentleman-programming/tap/engram` followed by `engram setup pi` (2, shown only
when `brew` is on `PATH`), and Manual (3), which installs nothing and prints
every route so the choice survives the run. `1`/`setup`, `2`/`homebrew`,
`3`/`manual` and an empty answer are accepted; anything else is asked once more
and then means Manual.

After a setup, `init` reads that file back and reports the declaration it finds,
or says that nothing was claimed. It never claims that memory works: whether the
daemon answers is `engram ps`, which this run does not execute. Nothing is
downloaded here — the project publishes no checksums, so the only routes are the
two tools that verify their own downloads.

The offer, as it is printed (option 2 only when `brew` is on `PATH`):

```text
No memory system is wired into Pi. The team's prompts ask the agent for Engram
(mem_search); without it, nothing survives between sessions.

  1) Setup Engram for Pi (recommended)   engram setup pi
  2) Install Engram with Homebrew, then set it up
                                         brew install gentleman-programming/tap/engram
  3) Manual - install nothing; print every option and carry on

Choose 1 setup / 2 homebrew / 3 manual (default 3 manual):
```

On yes, `init` runs the chosen `pi install` form, reads back the settings file
that scope writes, and reports only what is there. A refused install warns and
the run continues. It never claims a working provider: loading depends on project
trust and on `claude` being logged in, and the message says so and points at
`/claude-code-status` inside Pi.

### `--migrate`

`init --migrate` is the only run that changes a project adopted before the
rename, when its data still lives in `.agentorch/`. It copies that directory to
`.torcha/`, verifies the copy and leaves the original untouched. Nothing is
moved or deleted, and nothing migrates on its own: every other command refuses
that layout with `This project still keeps its data in <path>: run 'torcha init
--migrate' to copy it to <path>.` until this run has happened. The only
exceptions are `init --discover` and `init --list-templates`, the two read-only
modes: they read the package and the project's declarations, touch no `.torcha/`
and are useful exactly when a human is deciding what to do about the old
directory.

The copy is verified before the run reports success: the file count matches,
every copied file is byte-identical to its source, and `agents.json` and
`registry.json`, when present, are read back with the same loaders the rest of
the tool uses. The old directory stays where it was, so remove it yourself once
the project works against `.torcha/`.

A project with both directories is refused, naming both paths and this flag,
because guessing which one is current is worse than asking. A project that
already has `.torcha/` and no `.agentorch/` has nothing to copy: the run says so,
still raises the schema and exits 0.

Then it raises the project's schema, one version at a time. The version is read
first, through the same loader, so a value this torcha does not know is refused
with the version that arrived in the message, before anything is written. What it
leaves is read back the same way: `agents.json` through its loader and every
handoff document that declares a version through the handoff loader. A migration
may rewrite schema fields and nothing else — no role text, no handoff content, no
paths.

Version 1 is the shape this torcha writes, so the only step in the table rewrites
nothing and says so (`Schema 1 -> 1: the shape this torcha writes, nothing to
rewrite.`). The step exists so the next change to the format has a version to
arrive from, a place to land and a test that runs it.

A `*.json` under `.torcha/handoffs/` that is not a handoff document — no
`schema_version`, or not readable as one — is named and left alone, because this
is the only run allowed on the old layout and junk it did not write cannot be
allowed to close that door. A document that *does* declare a version this torcha
does not read stops the run, with the version in the message.

Nothing else `init` does happens on this path: no git check, no `herdr-app`, no
interview, no tab. `--plain` and `--fresh` describe the run that writes a team
and do not apply here, and with `--json` these lines go to stderr and no object
is printed, because a migration has nothing to report as one.

### `--discover`

`init --discover` is the report mode, and it runs before anything else `init`
does. It reads what the project declares — every agent declaration it can find,
project-scoped first — and prints a proposed `agents.json` on stdout. With
`--live` it also reads the workspace once and reports it on stderr first: the
space, one line per tab with the role the tab's name appears to carry and the
agent Herdr reports, and the main session; the proposal is then built from those
tabs instead of from the files.

It changes nothing, and that is the contract: no git repository is created, no
`.torcha/.gitignore` is written, no space, tab or registry entry is touched, and
no interview is opened. The only read it pays is the one the report needs, and
without `--live` it reads no workspace at all. The exit code is the report's
own: 0 when a proposal or the sentence saying there is nothing to propose was
printed, 1 when a source could not be read.

This is the mode to run before deciding: `init --discover` says what the team
would be, and `init` is where it is written.

### `--template`

`init --template NAME` writes the team of a bundled template when there is no
`agents.json` yet, and then reconciles the workspace as always. A template is
data: its `tabs` are what `agents.json` carries, verbatim — the same rule the
setup interview follows — and its `name` and `description` stay in the
catalogue. Because the team is already decided, no interview is opened.

An unknown name is a refusal that lists the names this torcha ships, so the
catalogue is always one line away and never needs a second command. A project
that already has an `agents.json` is also refused: the flag does not overwrite a
team somebody wrote.

### `--list-templates`

`init --list-templates` prints the team shapes bundled with the package — one
line per template with its name, how many roles it carries and its description
— and exits. It reads the packaged files and nothing else: not the project, not
Herdr. With `--json` the same data comes as `{"templates": [...]}`.

The two read-only flags win over anything that writes: `--discover` and
`--list-templates` return before git, the space, the interview and `--template`.
They also return before the layout gate: a project whose data still lives in
`.agentorch/` reads the catalogue and the report, because reading the package and
the project's own declarations is not reading or writing `.torcha/`.

```text
usage: torcha init [-h] [--plain] [--fresh] [--migrate] [--discover] [--live] [--template NAME] [--list-templates] [--json] [--project PATH]
```

### Arguments and options

| Name | What it does |
| --- | --- |
| `--plain` | Skip the interview and its offers and write the team directly. It refuses, with exit 1 and no change, when a role still has an empty `role` or `instructions` — a team materialised half-written is worse than a refusal. Without it, an interview is opened when there is no `agents.json` or a role is still empty, and only when stdin is a terminal. On a project with no `agents.json` it writes a single `orchestrator` role and no worker tab. |
| `--fresh` | A new session instead of resuming the recorded one, on every tab this run launches: the tabs it reopens, the tabs it creates, and the first tab of a space it has to create. Without it a role whose `session_id` the registry records is resumed, and a role with none starts a new conversation because there is nothing to resume. Once a run has resumed a session there is nothing left for `torcha start` to replace, because `start` skips a tab that is already running: this flag is the way back. |
| `--migrate` | Run the migration and nothing else: copy `.agentorch/` to `.torcha/`, verify the copy and raise the schema. It is the only run that changes a project whose data still lives in the old directory, and the refusal every other command makes names this flag. The two read-only modes of `init` (`--discover` and `--list-templates`) are not stopped by that layout gate: they read the package and the project's declarations and touch no `.torcha/`. It cannot be combined with `--plain`, `--fresh`, `--discover`, `--live`, `--template` or `--list-templates`: a run that copies and verifies understands none of them, so passing one is refused by name with exit 1 and nothing is migrated — the same rule `--live` alone already follows. |
| `--discover` | Report, and change nothing: what the project declares, what the workspace runs with `--live`, and the `agents.json` that would follow. It runs before git, the space and the interview. See `--discover` above. |
| `--live` | With `--discover`, include the tabs open in Herdr and the role each one appears to have, and build the proposal from them. On its own it is refused: a modifier with no report to modify would be silently ignored. |
| `--template` | `--template NAME`: write that bundled template's team when there is no `agents.json` yet. An unknown name is refused with the list of names, and an existing `agents.json` is never overwritten. |
| `--list-templates` | List the bundled teams with their name, how many roles they carry and their description, and exit. It reads the packaged files only. See `--list-templates` above. |
| `--json` | Print one JSON object on stdout — `{"space_id": …, "outside_team": […]}` — and move the run's progress lines to stderr, so stdout holds nothing else. Each `outside_team` entry carries the tab's `name`, `tab_id`, `terminal_id` and `app`, plus `suggested_role` with the `key` and `name` `init` would add. The list is empty when every live tab belongs to the team. With `--discover` it is the report's own object, and with `--list-templates` it is `{"templates": [...]}`. The exit code does not change. |
| `--project` | `--project PATH`, the project directory to act on; the current one by default. Shared by every command (see above). |

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Space and tabs reconciled, the registry says `ready`. With `--migrate`: the data was copied and verified and the schema raised, or there was nothing to migrate. With `--discover`: a proposal was printed, or there was nothing to propose — saying so is not a failure. With `--list-templates`: the catalogue was printed. |
| 1 | A precondition failed (not a git repository and the input is not interactive, `git` or `herdr-app` not on PATH), Herdr refused a step, the configuration is invalid, or roles are still unfilled — the interview closed without writing them, or no Pi provider was ready, so no interview was opened — in those cases nothing is applied. A memory setup that was declined, or one that failed, is not a failure: the run continues. A tab that the offer started and that failed is reported, and is not a failure of the run either. With `--migrate`: both directories exist and the run refuses to guess, the old path is not a directory, the copy did not match its source, a schema version could not be read back, or another flag was passed that this run cannot honour (it is named, and nothing is migrated). With `--discover`: the workspace or the configuration could not be read (`herdr-app ls` failed, `max_tabs` is invalid). With `--template`: the name is not one this torcha ships, or `agents.json` already exists. With `--list-templates`: no template file was found. With `--live` alone: it has no `--discover` to modify. |
| 2 | Usage error. |

## `torcha status`

Answer whether the configuration, the registry and the workspace agree, and add
per role the newest handoff, the drift since it, and the tokens the role's last
turn used.

Three sources describe one team and any of the three can be the one that is
wrong: `agents.json` declares it, `registry.json` records what was adopted, and
Herdr is what is running now. The report has one line per declared role, in the
order the file declares them, then one line per role the registry still records
that the file no longer declares. Three disagreements, three names:

| Disagreement | What the line says |
| --- | --- |
| A role `agents.json` declares and the registry records no tab for | `not adopted`, with `no tab in the registry`. Nothing about it is guessed and no terminal is read. |
| A role the registry records and `agents.json` no longer declares | The role keeps its line, with the verdict it always had, and the report adds one sentence of its own: `agents.json no longer declares <n> role(s) the registry still records: <keys>`. It is not a seventh state: the state vocabulary still has six names, and where the role stands in the configuration is a fact the `--json` payload carries as `declared`. |
| A registered role whose space, tab, terminal or pid no longer matches the workspace | `missing` or `moved`, with the sentence that names the cause — the space, the tab or the terminal that is gone, `the session changed: <recorded> → <running>`, `the pid changed: 1234 → 5678`. |

A role is `alive` when the program in its terminal's foreground is the
configured executable **and** carries the `--session-id` the registry recorded.
The executable alone is not the role: a `pi` somebody started by hand in the
role's tab runs another conversation, or one with no id at all, and is reported
as `moved` with the difference in the detail — `the session changed: <recorded>
→ <running>`. A foreground whose argv carries no session id at all is **not**
reported as another conversation: a Pi resumed by hand starts as a bare `pi` and
may well hold the recorded session, so an absent id is evidence of nothing. A
registry entry with no recorded session has nothing
to compare, so the executable alone decides for it, as it always did.

A role that is `down` — its terminal holds a shell, or another program — is
information, not divergence: not every agent has to be running. A live tab that
no declared or registered role accounts for is named after the role lines
(`Tabs not in the team (2): Coach, Reviewer`), and is not a failure either: the
setup tab, a tab Herdr still names after its number and the tab running the
command are never named.

The `tokens` line names what its number is — `<n> tokens on the last turn`, how
much of it Pi re-read from cache, and the model — and adds a context percentage
only when Pi itself stated one for this session in the transcript. The last
turn's total is the bill for that turn, not how full the context is, so it is
never divided by a window from the model catalogue.

```text
usage: torcha status [-h] [--project PATH] [--json]
```

### Arguments and options

| Name | What it does |
| --- | --- |
| `--project` | `--project PATH`, the project directory to act on; the current one by default. Shared by every command (see above). |
| `--json` | Print the same report as one object: the registry state, the live space, every role with its `handoff`, `drift` and `usage` objects, the tabs outside the team and the summary, instead of the text report. |

### Exit codes

The rule, once: **any divergence the command reports makes it exit 1, and a
source it cannot read is a `TorchaError` — exit 1 with the reason on stderr and
nothing on stdout, like every other command.** It has no in-band error report.

| Code | Meaning |
| --- | --- |
| 0 | The configuration, the registry and the workspace agree about every role: no role is `not adopted`, no role the file dropped is left in the registry, and no role is `missing` or `moved`. |
| 1 | At least one divergence: a declared role the registry never adopted, a registry role `agents.json` no longer declares, or a role that is `missing` or `moved`. Also 1, with the reason on stderr and no report, when a source cannot be read — no `agents.json` is not a failure, one that is unreadable is; and so is a registry or a `herdr-app ls` that raises, or `agents.json` rejected by the loader. |
| 2 | Usage error. |

## `torcha doctor`

Check the preconditions torcha needs — interpreter, `git`, repository,
`herdr-app`, `hc`, the core behind it, configuration, `pi`, its stored
credentials, whether Pi has the memory tools, the bootstrap files, registry,
writability — and report. It changes nothing.

The name is the one the ecosystem already uses for this question — `brew
doctor`, `npm doctor`, `flutter doctor` — because `check` in cargo and npm means
*compile*. The 13 checks, their order, the payload and the exit-code rule are
the ones this command always had.

```text
usage: torcha doctor [-h] [--project PATH] [--json]
```

### Arguments and options

| Name | What it does |
| --- | --- |
| `--project` | `--project PATH`, the project directory to act on; the current one by default. Shared by every command (see above). |
| `--json` | Print `checks` (each with `name`, `state`, `detail`) and a `summary` with the failing and warning check names. |

The `bootstrap` check compares each role's `.torcha/bootstrap/<key>.md` with
the mode that role expects — the mode its registry entry records when
`handoff swap` rendered the file, otherwise what `pi.bootstrap` renders —
and names the role and the file when they disagree, with the same sentence that
makes `torcha start` refuse the launch. It is a `warn`, never a `fail`: the
report does not change the exit code of a project that is otherwise healthy, and
`torcha init` is what reconciles the files. A project where no bootstrap file
has been written yet is not reported.

The `hc` check reports the second Herdr binary on its own, and a missing one is a
`fail`: torcha sends prompts through `hc` and asks it whether an agent is alive.
The `credentials` check reads the keys of `~/.pi/agent/auth.json` and asks Pi
about each with `pi auth check --provider <provider> --no-refresh`; it is a
`warn` unless a provider answers `ready`, and its detail names the provider when
one does, names `pi auth login <provider>` when no store exists, and names the
provider and the same command when a stored one is expired or invalid.

The `memory` check answers whether Pi can give its agents the memory tools the
team's prompts ask for. It reads three layers and asks none of them with a
command: `engram` on `PATH` (or the path `ENGRAM_BIN` names), `mcp.json` under
`~/.pi/agent/` mentioning Engram — the declaration that actually decides whether
an agent has the tools — and whether the daemon answers, which is `engram ps` and
the human's to run. It is `ok` when that file declares Engram; `warn` when
`engram` exists and Pi does not declare it, naming `engram setup pi`; and `warn`
when neither exists, naming both install routes —
`brew install gentleman-programming/tap/engram` and
`go install github.com/Gentleman-Programming/engram/v3/cmd/engram@latest` — and
the same wiring step after either.

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | No check is `fail`. A `warn` check — no `agents.json`, no registry, no stored or ready credential, no Engram declared in Pi, a bootstrap file that does not hold the mode its role expects — keeps the exit code at 0. |
| 1 | At least one check is `fail`. |
| 2 | Usage error. |

## `torcha inspect`

Serve one project's team on loopback and open it in a browser: every declared
role with its key, name, role sentence and instructions, the system prompt `pi`
reads in both modes, what the role is doing now, and its whole handoff history —
plus the two actions that repair a role, `start` and `handoff catch-up`.

```text
usage: torcha inspect [-h] [--project PATH] [--port PORT] [--no-open] [--json]
```

### Arguments and options

| Name | What it does |
| --- | --- |
| `--project` | `--project PATH`, the project directory to act on; the current one by default. Shared by every command (see above). The surface reads that project and never another one: there is no cross-project index, and nothing outside it is served. |
| `--port` | The port to serve on, `8756` by default. `--port` changes the port and not the address: the socket is bound to `127.0.0.1` whatever the value says, and a port that cannot be bound is a failure naming it. |
| `--no-open` | Do not open a browser. The URL is printed either way, and a browser that could not be opened is a note, not a failure: the surface keeps serving. |
| `--json` | Print the whole model — the one the page renders — and exit 0 without binding a port. The payload is in [`json.md`](json.md). |

The surface is served at `http://127.0.0.1:8756/` and only there, for exactly the
project it was launched in, until `Ctrl-C`. `127.0.0.1` is the only address the
socket is ever bound to; a request whose `Host` header is not this server's own
address and port is refused with 403, so a name that resolves to loopback from
somewhere else cannot reach it.

It reads, and changes nothing on its own: `agents.json`, the rendered bootstrap
files, the registry and the handoff directory are read, and the model is built
again on every request, so a page reflects the world at the moment it was asked
for. The only two things that change anything are the actions — **Launch** and
**Recover**, which run the same code `torcha start <role>` and
`torcha handoff catch-up <role>` run, with their rules and their refusals. An
action is a
`POST` whose form must carry the token of this run: the token is minted when the
server starts and appears only in a hidden field of the page served from here, no
`Access-Control-Allow-Origin` header is ever sent, and the CSP forbids frames, so
a page from anywhere else can neither read the answers nor post the form. An
unknown page is 404, an action requested with anything but `POST` is 405 with
`Allow: POST`, a form larger than 4 KiB is 413, and a model that cannot be built
while serving is 503.

A role whose tab is the tab this surface runs in refuses both actions:
replacing that tab kills the server halfway through the action and leaves the
role with no agent and no page to report it from. A refused or failed action is
rendered with what it printed and its exit code, and it never stops the server.

A missing registry, an unreadable live workspace or a handoff that is not JSON
is reported where it belongs — a role with no registry entry is `not adopted`,
an adopted one whose workspace cannot be read is `unknown` with the reason, an
unreadable handoff is listed with why — and the rest of the team still shows,
because this is the surface a human opens when something is broken. The one
refusal is a project with no readable `agents.json`, where there is no team to
inspect at all.

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | The surface served until `Ctrl-C`, or `--json` printed the model and exited. An action that failed inside the page does not change it: the page carries the action's exit code and the command keeps serving. |
| 1 | The model could not be built — no `agents.json`, or one the loader rejects — or `127.0.0.1:<port>` could not be bound. |
| 2 | Usage error, including a `--port` that is not an integer. |

## `torcha start`

Bring this project's sessions back from its registry: the roles that are not
running are started, a role's tab is closed and recreated when its terminal has
no agent, and a command string is never typed into a shell. **It needs no
snapshot** — the registry is the input, and it knows only this project.

```text
usage: torcha start [-h] [--project PATH] [--replace] [--verbose] [role]
```

### Arguments and options

| Name | What it does |
| --- | --- |
| `--project` | `--project PATH`, the project directory to act on; the current one by default. Shared by every command (see above). |
| `role` | Start only this role. Optional: without it every registered role is visited. A role that is not in the registry is a failure, exit 1. |
| `--replace` | Replace a role's tab and open it again on the session the registry recorded. Two situations reach it: a tab or terminal that no longer exists, and a tab whose foreground runs a Pi that is not the role's recorded session. Without it both are reported as failures naming the flag, and nothing is closed or created. |
| `--verbose` | Print the engine's trace and the lines instead of drawing the view: one `[torcha] Running: herdr-app …` line per Herdr call on stderr, and one `[torcha] Waiting for Pi to start: N/M` per poll of a wait on stdout. The trace and the live view cannot share one terminal — a trace line landing in the middle of a redraw desynchronises the frame — so the flag trades the drawing for the detail it hides. `start` is the only command that takes it, because it is the only command that draws; every other command prints its trace as it always did. |

### What a terminal gets, and what a pipe gets

In a terminal the command draws the team instead of narrating the engine. One
row per role that this run visits — the status glyph, the role's key, its name
and what it is doing now — under a `torcha start · <project>` header, redrawn
where the last frame was so the list fills in as the run moves:

```text
torcha start · torcha
◐ orchestrator  Orquestador  waiting for Pi · 3s
✓ worker_1      Worker 1     reopened · resumed 11111111
✓ worker_2      Worker 2     already running
✗ worker_3      Worker 3     failed: the tab or the terminal no longer exist…
the team: 1 started, 1 already running, 1 with problems
```

The states are `pending`, `waiting for Pi · Ns`, `already running`,
`reopened · resumed <session>`, `reopened · new session` and
`failed: <reason>`. The glyphs are one family — `○` pending, `◐` waiting,
`✓` done, `✗` failed — and every state carries its word as well as its glyph
and its colour, so nothing is lost on a terminal that shows no colour. A line
wider than the terminal is cut with `…`, and the frame ends with the count.

A frame is the header, one row per role and the count, and redrawing it moves the
cursor up by the height of the last one. A roster taller than the window therefore
cannot be filled in place — every redraw would push it up the screen — so a run
whose frame does not fit prints the lines instead, exactly like a pipe, and says
nothing extra: the degradation is the same one, decided by the terminal's height
when the roster is known.

Without a terminal — a pipe, a `tee`, a CI log — the view is not drawn at all,
and the run prints exactly what it printed before the view existed: one
`[torcha] <key>: …` line per role it settled, the count, and the engine's trace
on stderr. No header, no glyph, no cursor escape.

`--verbose` asks for that same shape in a terminal: the trace and the lines, and
no frame. Nothing has to be remembered or turned off for the other direction —
the view is drawn when stdout is a terminal, the flag is absent, and that is all
`start` asks.

A role whose conversation must be replaced is relieved with
`torcha handoff swap <role>`: that is the only command that mints a
session on purpose. `start` has no `--fresh` and refuses it as a usage error,
because a role that is already running cannot honour a new session — the tab
holds the recorded one and the run leaves it alone.

Both paths that launch compare the prompt on disk with the mode that role
expects: the mode its registry entry records when `handoff swap` rendered
the file (`recover`, whatever `agents.json` says), otherwise what `pi.bootstrap`
renders. A role whose file holds another mode's text, or has no file at all, is
refused — naming the file and the mode it was written with — and nothing is
closed, created or written. `torcha init` reconciles the file and clears the
record; with `pi.bootstrap: "none"` no session is launched, so nothing is
compared.

### A tab that holds another conversation

`start` decides whether a role is running by the same evidence `status` uses: the
configured executable in the terminal's foreground **and** the `--session-id` it
carries. A `pi` started by hand in the role's tab carries no `--session-id`, and
one started elsewhere carries another one; either way the role's recorded session
is not the conversation in front of the human, and the tab is **left alone**:

```text
[torcha] orchestrator: the session changed: 11111111-1111-4111-8111-111111111111 → 01a21214-4e63-7118-9a50-74009be0c4b9; the tab is left alone. Run 'torcha start orchestrator --replace' to bring the role back.
```

Closing the tab would delete live work to satisfy a verdict, so the run reports
what it found, names the way back, and exits 1. `torcha start <role> --replace`
is the explicit choice: it closes the tab and opens it again on the recorded
session. A registry entry with no recorded session has nothing to compare, so the
executable alone decides for it and the tab is skipped as already running.

### After the run

The run's last line is the count, and it names its subject: `the team: 5 started,
0 already running, 0 with problems` when no role was named, and
`role '<key>': …` when one was. A role that settled without being launched — with
`pi.bootstrap: none`, where `start` has nothing to launch — is not counted as
already running: the run appends its own bucket, `, 1 skipped`, so a role that is
not up is never reported as up. A run that started at least one role ends by
positioning the window. The tab the
command runs in is moved to the last position — `This tab parked at position N.`
— and the focus is put on the first tab of the space with `space.select`
followed by `tab.select`: whatever sits at position one, which is often a role
but does not have to be. The index `tab.move` receives is the number of tabs
counted before the move, from the listing the run already reads, so the tab ends
last and not one past it. A tab that is already last is not moved at all.

Two cases opt out of moving the tab:

- A run that started nothing — every role was already running, or nothing could
  be launched — moves nothing and takes no focus at all. The command was run to
  confirm the team, not to be moved around.
- A tab that is itself a role of the team is never moved, because moving it would
  reorder the team instead of parking the shell: the run says so in one line —
  `This tab runs the role '<key>' of the team: moving it would reorder the team,
  so it stays where it is.` — and the focus still goes to the first tab.

Failing to move the tab or the focus is reported on stderr and never changes the
exit code: the roles are already started by then.

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | No role reported a problem. A role already running the session the registry recorded is counted as skipped, and skipping is not a failure. |
| 1 | At least one role failed: a tab or terminal missing without `--replace`, a tab whose foreground runs a different Pi session than the recorded one (reported and left alone, never closed without `--replace`), a terminal that is not a shell, a bootstrap file that does not hold the mode recorded for the role (or, with no record, the configured one), a tab that could not be created, an agent that did not appear in time, a role that is not in the registry, a registry that holds no role at all (nothing was adopted: the run says to run `torcha init`, rather than counting zero of nothing), a space the registry names but Herdr no longer has, or a live workspace that could not be read at all. |
| 2 | Usage error. |

## `torcha memory`

Ask an agent to write to Engram what its session must not lose. Memory belongs to
the session holding it: a successor starts from the conversation it was given,
not from the one its predecessor had, so whatever a live session knows and has
not written is lost with its tab the moment that tab is replaced. The command
sends that ask and nothing else.

The message names the project and asks for the decisions taken, the state the
session is in and the next steps it would take; it says that Engram is the only
place to write, that **no file is to be changed** — no code, no document,
nothing on disk — and that the reply is the keys written, one per line. It is one
turn of work and not a document: a prompt that described *how* to save was read
by agents as a document they had to write, so this one names no protocol, no
command and nothing about this run.

Without a role, every role of the registry is asked, in the order the registry
stores them, and a role that cannot be asked does not stop the rest: the run
names each failure with its reason and exits 1. With a role, that role alone. A
registry that records no role at all is a refusal rather than a count of zero,
because a count of zero reads as success and nothing has been adopted yet.

Every send passes the four guards `torcha handoff catch-up` already applies —
they are one primitive, `team.send_to_role`, and both verbs go through it. The
entry must record a terminal; the program in the terminal's foreground must be
the executable its own project configures, so a shell is not an agent and a
foreground that cannot be read is a missing verdict rather than a permission; the
terminal must live in the tab id the registry records for the role, because the
id is the identity and the tab's name is only a label — a renamed tab is reported
and the message still goes to the agent the id points at; and the terminal must
not be the one running the command. An agent that is mid-turn is asked anyway,
and the run says the message queues behind the current turn instead of reporting
an answer nobody gave.

Every line reports **asked**, never **saved**: what an agent writes to Engram
cannot be verified from outside, so no line claims it. The command launches
nothing, closes nothing, creates no tab, writes no file and does not touch the
registry.

```text
usage: torcha memory [-h] [--project PATH] [role]
```

### Arguments and options

| Name | What it does |
| --- | --- |
| `role` | Ask only this role. Without it, every role the registry knows is asked, in registry order, and the run keeps going when one of them fails. A role that is not in the registry is a refusal, exit 1. |
| `--project` | `--project PATH`, the project directory to act on; the current one by default. Shared by every command (see above). `memory` reads that project's registry and `agents.json`, and writes to neither. |

### Exit codes

Every refusal of this command prints `[torcha] ERROR: <reason>` on stderr, one
line per role that was not asked; the last line says how many were asked and how
many were not.

| Code | Meaning |
| --- | --- |
| 0 | Every targeted role was asked. |
| 1 | At least one role was not asked, and each one is named with its reason: the role is not in the registry, the registry holds no role at all, the entry has no terminal, no agent is running in that terminal (or its foreground could not be read), the terminal is not in the tab the registry records for the role, the terminal is the one running this command, or herdr-core refused the send. The other roles were still asked. |
| 2 | Usage error. |

## `torcha snapshot`

Copy the pinned terminals out before the pin dies with them. The pin is a label
on the terminal in herdr-core, not a field of `herdr-app ls`, and it disappears
with the terminal: the live label answers "what is pinned now" and nothing about
tomorrow. `snapshot` reads that set once and writes it down, outside every
project, because the set spans projects, and `torcha restore` is its reader.

The snapshot is one file for the whole machine —
`$XDG_STATE_HOME/torcha/snapshot.json`, which is
`~/.local/state/torcha/snapshot.json` when that variable is unset, and a relative
value is ignored as the XDG specification requires. It cannot live inside a
project because the pinned set spans projects, and it holds only what `snapshot`
wrote: `written_at`, `machine` and one entry per pinned terminal. It is written
atomically, so a reader never sees half a snapshot.

A `saved.json` written by 0.6.3 is not lost: `torcha restore` reads it, says
which name it read, and the next `torcha snapshot` writes the current
`snapshot.json`. The old name is never written again, and while a
`snapshot.json` exists it is the one that decides.

Per terminal it stores what herdr-core reports — `address`, `cwd`, `agent` and
`where` — and, when torcha knows more, the role and the session: a `cwd` that is
a torcha project (it has `.torcha/agents.json`) whose registry records an entry
with that exact `terminal_id`. A pinned terminal that is nobody's role is stored
as a terminal, and the line says which case it is:

```text
  t1q  pi    gba-server / Orquestador  role orchestrator of project gba-server, session 01a1f453-0174-7369
  t2b  bash  notes / shell            terminal only: not a torcha project
  t3c  pi    gba-server / Scratch      terminal only: no role of gba-server records this terminal
15 pinned terminal(s) written to /home/ana/.local/state/torcha/snapshot.json
```

A role is never derived from a tab name, from a directory name or from the
`agent` field: "pinned agent" and "pinned terminal running a shell" are
different facts, and only the project's own registry can turn one into the
other. A registry that cannot be read does not abort the run; the terminal is
stored without a role and the reason is on its line.

The file is written and the command is over: `torcha snapshot` types into no
terminal. Asking a live agent for the memory its session must not lose is
`torcha memory`, a verb of its own, and the run says where it is —
`no agent was asked: asking an agent for its memory is 'torcha memory'.` A
command that writes one file outside every project does not reach into the
terminals it recorded.

An answer with no pinned terminals is a failure, not an empty snapshot: a file
that says "nothing was pinned" would later bring nothing back and hide why.

```text
usage: torcha snapshot [-h] [--project PATH] [--json]
```

### Arguments and options

| Name | What it does |
| --- | --- |
| `--project` | `--project PATH`, the project directory to act on; the current one by default. Shared by every command (see above). `snapshot` reads the pinned set from herdr-core and writes one file for the machine, so the project only has to exist; it is not part of the snapshot. |
| `--json` | Print the snapshot that was written — `written_at`, `machine` and `entries` — as one object on stdout, and move the per-terminal lines to stderr. The object is exactly the file, so nothing has to be read twice. |

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | The snapshot was written and the output names where. |
| 1 | herdr-core was not asked or did not answer: `hc` is not on PATH, `hc ls --label herdr.pinned=1 --json` returned a failure or something that is not a list of terminals, no terminal carries the pin, or the snapshot could not be written. Nothing is written on any of those. |
| 2 | Usage error, including the retired `--memory`, which is `torcha memory` now. |

## `torcha restore`

Replay the snapshot `torcha snapshot` wrote earlier, project by project: the
machine-wide file, across every project it names. **A snapshot taken before is
what this reads** — with none, it has nothing to replay and says so, naming
`start` as the per-project path that needs no file. `snapshot` writes that set
outside every project because the pin dies with its terminal; `restore` is its
reader. It walks the snapshot in the order it was
written and, for every entry that is a role of a project that still exists,
ensures the project's space in Herdr, opens the role's tab with its bootstrap,
and continues the conversation the snapshot recorded — its `session_id`, never a
new one.

A restore is a continuation or it is nothing. `pi --session-id <id>` does not
fail on an id whose transcript Pi no longer holds: it starts an *empty*
conversation under that id, which looks exactly like a continuation and is the
opposite of one. So before anything is launched the run asks Pi's store whether
the recorded session is still there, and the launched command carries the skill,
the snapshot's `--session-id` and the role's bootstrap — no handoff document, no
`--fresh`.

Per entry, in this order:

- **No role or no session** — `skipped: saved as a plain terminal, nothing to
  restore`. A pinned terminal that is nobody's role was never an agent, and
  nothing is started for it.
- **The project is not there**, or its `agents.json` no longer declares that
  role — skipped, saying which: `/home/ana/old-proj is gone`,
  `project gba-server no longer declares role coach`. A role is never invented
  from a stale record.
- **The role already runs the recorded session** — `already running`, and
  nothing is touched.
- **The role's tab runs another conversation** — skipped, naming both sessions,
  and the tab is left alone. A tab that holds a conversation is never closed or
  replaced to satisfy a snapshot: that covers a Pi running a different
  `--session-id`, and one started by hand, whose argv carries no id at all, so
  which conversation it holds cannot be read. Only a terminal holding a shell —
  no conversation at all — is replaced with the restored one, which is the same
  rule `torcha start` applies. A tab this very command runs in is not replaced
  either: replacing it would kill the restore halfway through.
- **The recorded session is no longer in Pi's store** — `skipped: the recorded
  session is not in Pi's store: 01a1f453-…`, and nothing is created, closed or
  written for that entry. The check comes before the launch, because an id whose
  transcript is gone is not a conversation to continue. The run carries on with
  the remaining entries and exits 1: an entry that had a conversation and did not
  come back is a failure.
- **Otherwise** — the tab comes back with the role's bootstrap and the recorded
  session: `restored coach of gba-server (session 01a1f453-…)`. A project whose
  space Herdr no longer has gets it back, created with that tab already in it,
  and the line says `, in a new space`.

Everything is re-read per entry. The snapshot spans projects and torcha's project
paths are per-process, so each entry re-points them and reads that project's
`agents.json`, `registry.json`, bootstrap file and `herdr-app ls` again: nothing
read for one project decides anything about the next.

The snapshot records when it was written and from which machine, and a pin that
died and was recreated is a different terminal even under the same address. So
the run warns — on stdout, or on stderr with `--json` — when the snapshot came
from another machine, and when none of the terminals it names is live any more.
A warning is not a refusal: the role and the session can still be brought back.

`--dry-run` prints the plan for every entry and touches nothing: no space, no
tab, no registry write. It is the way to check five projects before trusting the
command with them. Its exit code is the one the real run would give, and a role
it would bring back reads `would restore …`.

A file that is not a snapshot — nothing at that path, something that is not
JSON, or a JSON object with no `entries` list — is a failure, never an empty
success. The snapshot is read from `snapshot.json`; a `saved.json` written by
0.6.3 is read instead when no current file exists, and the run says which name it
read before it reports the entries.

```text
usage: torcha restore [-h] [--project PATH] [--json] [--dry-run]
```

### Arguments and options

| Name | What it does |
| --- | --- |
| `--project` | `--project PATH`, the project directory to act on; the current one by default. Shared by every command (see above). The snapshot names the projects that are restored, so this one only has to exist: it is where the run starts, not what it restores. |
| `--json` | Print one object on stdout — `dry_run`, `snapshot`, `entries` and `summary` — and move the per-entry lines and the warnings to stderr. [`json.md`](json.md) lists every field. |
| `--dry-run` | Print what every entry would do and touch nothing: no space, no tab, no `tab.close`, no registry write. The exit code is the one the real run would give. |

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Every entry either came back, was already running, or had nothing to restore. |
| 1 | An entry that had a conversation was not brought back — its project is gone, the role is no longer declared, the recorded session is no longer in Pi's store, the role's tab runs another session, its bootstrap no longer matches the mode recorded for the role or, with no record, `agents.json`, its tab could not be created, the agent did not appear, or the space and registry it needed could not be read. The other entries were still attempted and each says what happened. Also 1 when there is no snapshot, it is not JSON, it has no `entries` list: nothing is restored and nothing is printed on stdout. |
| 2 | Usage error. |

## `torcha handoff`

The group for handoff documents, one verb per intent: `prepare` writes the
document and replaces nothing, `request` has another tab run the swap for a
role, `swap` writes it and replaces the session with it,
`validate` checks a document on disk and `catch-up` makes a session that is
already running re-read it. On its own it prints the help of its subcommands and
does nothing else.

The intent used to be an adjective — `handoff run`, with `--swap` deciding
towards which side — and it is a verb now. `run` is gone with no alias, and so
are `--swap` and `--use-existing` as flags of the group: `torcha handoff run` is
a usage error, exit 2. There is no short form either — `torcha handoff <role>`
does not exist — because the group has no positional role of its own, so a role
is always named after the subcommand that says what happens to it
(`torcha handoff prepare orchestrator`).

```text
usage: torcha handoff [-h] [--project PATH] {prepare,request,swap,validate,catch-up} ...
```

### Arguments and options

| Name | What it does |
| --- | --- |
| `--project` | `--project PATH`, the project directory to act on; the current one by default. Shared by every command (see above), and here it must come before `prepare`, `request`, `swap`, `validate` or `catch-up`. |

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | The help was printed. |
| 1 | `--project` points at something that is not an existing directory. |
| 2 | Usage error, including an unknown subcommand or a `--project` placed after `prepare`, `request`, `swap`, `validate` or `catch-up`. |

## `torcha handoff prepare`

Ask a running agent to write its handoff and validate the result against the
schema and the repository. This is the writing half of the protocol on its own:
the document is created, the agent is asked to fill it, the result is validated
and the file is left `prepared`. Nothing is replaced — no tab is closed or
opened, no session id is minted, no bootstrap is rendered — and no memory is
asked for, because nothing is dying and there is no last opportunity to give.

A run that wrote at least one document ends in the orchestrator: it is told the
document is on disk and where it is, and that the session it came from still
holds the role. The notice says what is true, because in a `prepare` the agent
that wrote it is still alive in its tab — `<role> prepared a handoff: read
<path> for its state — the session still holds the role, and nothing was
replaced.` — and only a `swap` may say a role handed off. One message per run,
so `--all` names every role in a single message rather than one per role, and
the focus moves to the orchestrator's tab. The notice is sent only when a Pi is
running in that terminal and never into the terminal that ran the command; the
focus moves whatever that tab holds, because it is for the human. A send or a
focus that herdr-core refuses is a note on stderr: the handoff already happened,
and a message that did not land does not change the exit code. A run that wrote
no document — every role skipped or failed — tells nothing and moves nothing.

Every document says who wrote it. The author is resolved in this order:
`TORCHA_AUTHOR`, then `"author"` in `.torcha/local.json` (machine-local, never
committed), then `git config user.email`; the run states which one it used —
`author: ana (from TORCHA_AUTHOR)` — before it asks the agent. When none of the
three yields a name, the run is refused with a message naming all three and
writes nothing. Reading a document never needs an author.

```text
usage: torcha handoff prepare [-h] [--all] [--timeout TIMEOUT] [--force] [role]
```

### Arguments and options

| Name | What it does |
| --- | --- |
| `role` | Role in the registry. Optional only because `--all` exists: one role or `--all`, not both, and neither is refused. These three rules are enforced by the command, not by the parser. |
| `--all` | Every role, in sequence. The run stops at the first failure and says the other roles were not touched. Cannot be combined with a `role`; the command refuses the pair. |
| `--timeout` | Seconds to wait per agent, as a float (300 by default). It bounds the wait for the document to be written. The wait retries a document it cannot read yet — an agent writes the file as it goes, and a poll can meet half of it — and running out of time is one sentence: `the agent did not get to write it in <n>s`, with `(it was working)` when that is what the workspace said. |
| `--force` | Ask for the handoff again even when there is already a valid one. Without it, a role that already has a valid prepared handoff is skipped. The skip uses the same lookup `swap --use-existing` uses, so it names a newer document it passed over and why. |

### Which document is usable

"Already has a valid handoff" asks one question of one directory: a document is
usable when it is `prepared`, validates, and its `git.head` is the commit the
repository is at now. The newest usable document wins, and when the lookup
passes over a newer document whose head the repository moved past, the run names
both — the one it kept and the one it passed over, with the reason — before it
decides: `orchestrator: it already had a valid handoff (…); it passed over … —
…; skipped`. A document that stopped being `prepared`, or that names another
agent or project, is not eligible either, and an older usable document is chosen
instead of it: that is not a refusal and is not reported. A `consumed` or
`superseded` document never shadows an older `prepared` one. When no document is
usable and one was refused for its head, the run gives it that sentence
(`<file>: the handoff declares <sha> and the repository is at <sha>`) and then
asks the agent for a new one.

The same policy answers `swap --use-existing`; the section there says what
changes when the answer is a relief instead of a skip.

### Where the document goes

`.torcha/handoffs/<role>/<author-slug>/<utc-timestamp>-<id8>.json`, one
directory per role and author, so two people in the same role cannot overwrite
each other. The slug is the author lowercased, every run of characters that is
not a letter or a digit collapsed into a single hyphen and the edges trimmed:
`Ana Núñez` writes under `ana-núñez`. An author with no letter or digit at all
is refused rather than becoming a directory called `-`. The timestamp is the
write in UTC (`20261126T101500Z`) and the last part is the first eight hex
characters of the document's `handoff_id`, so a listing of the directory reads
as a history. `swap` writes its documents in the same place, with the same rule.

Documents written before this layout — flat in `.torcha/handoffs/<role>/`, with
no `author` — keep working. The readers walk the role directory at any depth and
choose by modification time as before, and the `author` field is optional: a
document without one validates.

A run that runs out of time removes the document it wrote when the agent never
touched it — the file still holds, byte for byte, the empty skeleton the command
wrote — and says so in the same sentence (`…, so the empty document was
removed`). The decision is removal rather than a `superseded` marker because the
document holds nothing: an empty `prepared` file left on disk is what `status`
reports as the role's newest handoff for ever, and a marker would only make it
read as the newest superseded one. A file the agent did write is never deleted,
not even when what it wrote does not validate.

### Retention

Writing a handoff prunes the older `consumed` documents of the same role and
author: the newest **five** are kept, and every file beyond that is deleted and
named in the output —
`orchestrator: pruned 1 consumed handoff beyond the 5 newest for author ana:
20261126T101500Z-4bc574d0.json`. The limit is `max_handoffs` in `agents.json`
(5 by default, a positive integer; an invalid value is refused naming the field).

Three things a prune never touches. A `prepared` document, because it is the one
a successor is about to read. A document of another author in the same role,
because that is a different pair with its own history. And any file whose name is
not `<utc-timestamp>-<id8>.json`, which is how the flat documents of the old
layout — and anything written by hand — survive.

### Exit codes

Every refusal of this command prints `[torcha] ERROR: <reason>` on stderr, and
the `note` lines around it are the evidence: the reason a document was refused,
the roles that were not touched.

| Code | Meaning |
| --- | --- |
| 0 | Every targeted role ended with a written and validated document, or was skipped for already having one. |
| 1 | A pair the command refuses (`--all` with a role, neither of them), a role that is not in the registry, an author that cannot be resolved or whose slug is empty, or a document that did not validate or whose `git.head` no longer matches the repository. |
| 2 | Usage error, including a flag of the other intent (`prepare --use-existing`) and `--force` with `--use-existing`. |

## `torcha handoff request`

Ask a tab to run the relief instead of relieving the role itself. The command
relieves nothing: it arranges for `torcha handoff swap <role>` to run somewhere
that is not the tab being replaced and returns, so the session that has to go can
ask for its own relief without typing the swap in the tab that is about to be
replaced. The role is validated against the registry — a key the registry does
not know is refused, naming the ones it has, before anything is read from
Herdr — and the run exits 0 saying in which tab and which terminal the relief was
asked for.

**By default, torcha opens the tab itself.** A new tab in this project's space
runs the swap as its program: its argv is `torcha handoff swap <role>`, with the
project's own directory as its working directory and no focus taken. That is the
whole path — no text is typed into a shell, nothing has to exist beforehand, and
nothing is identified by a tab name that anyone can rewrite. The command a tab
runs is `torcha` from `PATH`, and this interpreter with `-m torcha` when it is not
there. The tab is named `relief <role>`, and the run does not wait for the swap
to happen: it names the tab and the terminal, exits 0, and the relief is visible
in that tab.

`--tab` is the shortcut for reusing a tab that is already open, such as a control
shell: `--tab NAME|TERMINAL` takes a tab name (compared case-insensitively), a
tab id or the id of the tab's terminal, and only a tab of this project's space.
On this path the command is typed with `hc send`, so the tab's foreground must be
an interactive shell. A tab running the configured executable (a Pi), any other
program, or a foreground that cannot be read at all is refused with the tab
named: `hc send` writes the text into the program in front, so an agent would
receive the command as a prompt instead of running it.

One role per run. There is no `--all`: two commands pasted into one shell are
typed while the first one is still running, so the second would end up in the
first one's input. A team asks for its relief role by role. Ask for the role
yourself and then stop working: the memory ask and the `RELEVO` arrive in your
own tab afterwards, and that tab is replaced when the swap that was asked for
runs.

```text
usage: torcha handoff request [-h] [--tab NAME|TERMINAL] role
```

### Arguments and options

| Name | What it does |
| --- | --- |
| `role` | Role in the registry. Required: one role per run, and no `--all` exists. |
| `--tab` | `--tab NAME|TERMINAL`, reuse a tab that is already open instead of opening one: its name, its tab id, or the id of its terminal. The tab must belong to this project's space and its foreground must be an interactive shell, because the command is typed into it. |

### Exit codes

Every refusal prints `[torcha] ERROR: <reason>` on stderr and types or opens
nothing.

| Code | Meaning |
| --- | --- |
| 0 | The relief was asked for: a tab runs `torcha handoff swap <role>`, or the command was typed into the tab `--tab` names. No tab was closed or focused and the registry was not written. |
| 1 | The role is not in the registry (the ones it has are named); the registry has no `space_id`; the relief tab could not be opened or does not appear; `--tab` does not resolve to a tab of this space; the target is the tab the role itself runs in; the target is the terminal running this command; the target's foreground is not an interactive shell; the tab declares no terminal; or herdr-core did not accept the send. |
| 2 | Usage error: no `role`, `--all`, or `--tab` without a value. |

## `torcha handoff swap`

Ask a running agent for a **new** handoff and replace its session with it. This
is the common case of the protocol: the document validates, the tab is closed,
the tab is opened again with a new session id and the `recover` bootstrap, and
the document is marked `consumed`, so the successor reads the document it was
handed instead of being greeted into an empty context.

Two sends, in this order, whenever the run asks for a **new** document. Before
the handoff is requested, the same session is asked for its memory — the
`MEMORY_ASK` prompt `torcha memory` sends — because a swap is the last
opportunity of a session that is about to die. They cannot be one message: one
prompt forbids touching a file and the other orders a file to be filled in. A
memory send herdr-core refuses is a note — `orchestrator: memory was not asked —
herdr-core did not accept the send to terminal t1` — and never an abandoned
swap, and nothing waits for it: the one `--timeout` still bounds the whole wait
for the document. The one path that asks for no memory is the reuse of a
document on disk (`--use-existing`), where no new document is requested; the row
below says why.

The run says which mode it rendered — `orchestrator: bootstrap rendered in
'recover' mode for the successor` — and records it on the role's registry entry
(`bootstrap_mode`, in the same write that records the new session), so the next
`start`/`restore` compares the file against that mode instead of refusing it for
a state the swap created; `torcha init` clears the record. The swap is refused
when `pi.bootstrap` is `none`, or when the role is no longer in `agents.json`.
The agent is always asked again, even when a valid handoff already exists; the
skip rule belongs to `prepare`.

A swap that wrote at least one document ends in the orchestrator, which is told
which roles handed off and where their documents are — `<role> handed off: read
<path> and continue from there.` — one message per run, as `prepare` does,
because by then the tab really was replaced. The focus moves to its tab. The
notice is sent only when a Pi is running in that terminal and never into the
terminal that ran the command.

```text
usage: torcha handoff swap [-h] [--all] [--use-existing] [--timeout TIMEOUT] [role]
```

### Arguments and options

| Name | What it does |
| --- | --- |
| `role` | Role in the registry. Optional only because `--all` exists: one role or `--all`, not both, and neither is refused. These three rules are enforced by the command, not by the parser. |
| `--all` | Every role, in sequence. The run stops at the first failure and says the other roles were not touched. Cannot be combined with a `role`; the command refuses the pair. |
| `--use-existing` | Relieve with the newest handoff on disk that is usable instead of asking the agent for another one: nothing is sent to the agent, no new document is created and the one used is left exactly as written. A document is usable when it is `prepared`, validates, and its `git.head` is still the repository's — the question `prepare` describes. A newer document whose head moved is passed over, and the run names both it and the document it used; when one was usable but no longer is, the refusal names the document and both shas in the same sentence `prepare` prints for it, and a role with no prepared document at all falls back to asking, saying so. The path that reuses a document is the one path of the command that **asks for no memory**, and it is not an omission: no new document is requested, so the ask would reach a tab that is closed in the same breath and the answer would die with it, while waiting for it would be a second waiting rule — an ask nobody can answer is worse than none, because the human would believe something was recorded. |
| `--timeout` | Seconds to wait per agent, as a float (300 by default). It bounds the wait for a new document to be written and the wait for a mid-turn agent to finish before the tab is closed. |

### Relieving with the document on disk

`prepare` and `swap --use-existing` ask one question of one directory and get one
answer, so a document that is reused is named with its age and with whatever was
passed over in its favour:

```text
orchestrator: reusing the handoff written 5h ago (20261126T101500Z-4bc574d0.json); it passed over 20261126T161500Z-8eff889a.json — the handoff declares 8eff889a… and the repository is at 3f2a91cc…; the agent was not asked for another one
```

The reused document is marked `consumed` too: a second `--use-existing` must not
relieve with it again. Nothing else about it changes, and the session it opens
reads it, because the swap rendered `recover`.

### Exit codes

Every refusal of this command prints `[torcha] ERROR: <reason>` on stderr, and
the `note` lines around it are the evidence: the reason a document was refused,
the roles that were not touched.

| Code | Meaning |
| --- | --- |
| 0 | Every targeted role was relieved with a document, either one just written or one reused from disk. |
| 1 | A pair the command refuses (`--all` with a role, neither of them), a role that is not in the registry, an author that cannot be resolved or whose slug is empty, a document that did not validate or whose `git.head` no longer matches the repository, no usable document on disk with `--use-existing`, or a swap that failed. |
| 2 | Usage error, including a flag of the other intent (`swap --force`). |

## `torcha handoff validate`

Validate one handoff document on disk: the schema, the ids, the secrets scan and,
on request, `git.head` against the current commit.

```text
usage: torcha handoff validate [-h] [--json] [--check-head] path
```

### Arguments and options

| Name | What it does |
| --- | --- |
| `path` | Path to the handoff file. Required. |
| `--json` | Print `{"valid": ..., "problems": [...], "path": ...}` instead of the text report. |
| `--check-head` | Compare `git.head` with the current commit and add a problem naming both shas when the repository has moved. When the current commit cannot be read, the run says it was not checked and does not invent a problem. |

### Exit codes

A refusal prints the verdict as an `ERROR` line —
`[torcha] ERROR: Invalid handoff: <n> problem(s) in <path>` — and each problem
is a `note` line above it. With `--json` the line is not printed: stdout carries
the one payload and the exit code carries the verdict, so a driver reads a
document and no prose.

| Code | Meaning |
| --- | --- |
| 0 | The document is valid. |
| 1 | At least one problem, or the file does not exist or is not readable JSON. |
| 2 | Usage error, including the missing `path`. |

## `torcha handoff catch-up`

Send one catch-up message to a role's running agent and return, without touching
the tab, the session id, the registry or any handoff. It is the read side of the
handoff protocol: `prepare` and `swap` ask a session for the state its successor
inherits, `validate` checks a document on disk, and `catch-up` types one message
into the agent that is already running so it reads its newest handoff, measures
it against the repository and looks itself up in Engram.

The message names the project, the role and its human name, and it has a branch
for each empty source: with no handoff, or with nothing in Engram for that role,
the agent is told to say so and continue instead of reporting a comparison it
could not make. The answer arrives in the agent's own tab. The session keeps its
id: nothing is restarted, no tab is created, closed, moved or focused and no
handoff is opened.

Nothing is sent unless the target is that role's own tab. The terminal is looked
up in the live workspace and must belong to the tab id the registry records for
it — the id is the identity and the name is only a label, so a renamed tab is
reported and the message still goes to the agent the id points at — otherwise
the run is refused, says which tab it found and asks for `torcha start <role>`,
because delivering one role's handoff path to another agent is worse than not
sending. A role with no agent and an entry with no terminal are refused the same
way, and the terminal running the command is refused like the swap's guard. The
four guards are `team.send_to_role`'s, the primitive `torcha memory` sends
through, so a refusal reads the same in both verbs.

An agent that is mid-turn is not reported as answered: the message is sent, it
queues behind the current turn, and the run says so.

```text
usage: torcha handoff catch-up [-h] role
```

### Arguments and options

| Name | What it does |
| --- | --- |
| `role` | The role in the registry, running in its own tab. Required; a role that is not in the registry is a refusal, exit 1. |

### Exit codes

Every refusal of this command prints `[torcha] ERROR: <reason>` on stderr, so a
script can tell it from the warning an agent that is mid-turn produces.

| Code | Meaning |
| --- | --- |
| 0 | The message was sent, or queued behind the agent's current turn — the run says which. |
| 1 | Nothing was sent: the role is not in the registry, the entry has no terminal, no agent is running there, the terminal is not in the tab the registry records for the role, the terminal is the one running this command, or herdr-core refused the send. |
| 2 | Usage error, including the missing `role`. |
