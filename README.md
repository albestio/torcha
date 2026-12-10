# torcha

[![tests](https://github.com/albestio/torcha/actions/workflows/ci.yml/badge.svg)](https://github.com/albestio/torcha/actions/workflows/ci.yml)

Give your coding agents a team, a memory and a handover.

`torcha` coordinates a team of [Pi](https://pi.dev) coding agents living in
[Herdr](https://herdr.dev) tabs: it records who they are, brings them up, hands
one over to a successor, and reports what state each is in.

It is **agnostic about the model** — Pi can point at Anthropic, OpenAI, a local
server or anything else, and torcha neither reads nor configures that — and it is
coupled to **one program**: the `pi` binary and the flags it accepts.

`torcha init` prepares a workspace for the project in the current directory:
it creates or recovers a Herdr space, creates the configured tabs, starts one Pi
session per tab with a bootstrap prompt, and leaves the focus on the first tab.
Before the setup interview it offers to start the Pi sessions the tabs on screen
are missing, so a team you just named comes up instead of being ignored.

Before it hands the terminal to the setup Pi it asks Pi whether any stored
provider answers `pi auth check --provider <p> --no-refresh`. With nothing ready
it does not open an interview that could not write a role: it says so, names the
ways out, and carries on so the configuration is still written. On a machine
that looks like Claude Code it offers to install the bridge
(`pi install https://github.com/earendil-works/pi-claude-code`) in the scope you
choose, and reports only what the settings file of that scope declares — never
that the provider works, which only `/claude-code-status` inside Pi can say.

Two modes report instead of deciding. `torcha init --discover` prints the
evidence the interview starts from — every role the project declares and, with
`--live`, every tab Herdr has open — plus the `agents.json` that would follow,
and changes nothing: no repository, no space, no interview. And
`torcha init --template <name>` writes a bundled team without an interview,
while `torcha init --list-templates` names the ones that ship.

## Status

Early prototype: `init`, `status`, `doctor`,
`inspect`, `start`, `memory`, `snapshot`, `restore` and
`handoff` exist, in the order `torcha --help` lists them. It keeps no memory of
its own: durable knowledge belongs to Engram, `torcha memory` asks an agent to
write it, `doctor` reports whether Pi is wired to it and `init` offers to do it.
Do not expect stability.

[`docs/cli.md`](docs/cli.md) is the reference: every command, its exact usage,
what each flag and positional does and the exit codes it can return. This README
is the other half — when and why to reach for each command — and a test keeps the
reference from falling behind the code in silence.

## Quickstart

```bash
git clone https://github.com/albestio/torcha && cd torcha
uv tool install .          # the `torcha` command, a fixed copy
torcha --version
```

Then, with Herdr open and Pi authenticated:

```bash
cd /path/to/your/project
torcha init                # opens the setup interview and creates the team
torcha status              # the team you declared, against the tabs that exist
```

Three things must already be true, and each one fails with its own message
instead of a stack trace: **`herdr-app` on `PATH` with Herdr running**, **`hc`
on `PATH`**, and **`pi` on `PATH` with a provider `pi auth check` answers as
ready**. `torcha doctor` checks all three and says what is missing. The rest of
the requirements are below.

## Requirements

- Python 3.10 or newer
- `git` on `PATH` (the project must be a git repository; `init` offers `git init`)
- `herdr-app` on `PATH`, with the Herdr desktop app running
- `hc` on `PATH` (herdr-core, the second Herdr binary: torcha sends prompts
  through it and asks it whether an agent is alive)
- `pi` on `PATH`, for the bootstrap sessions, with a provider `pi auth check`
  answers as ready — or a provider environment variable such as
  `ANTHROPIC_API_KEY`

## Install

From PyPI, without cloning — the shortest path, and it needs no Python toolchain
beyond `uv`:

```bash
uv tool install torcha-cli
```

The same wheel is attached to every release, if you would rather pin a URL:

```bash
uv tool install https://github.com/albestio/torcha/releases/download/v0.9.0/torcha_cli-0.9.0-py3-none-any.whl
```

The distribution is `torcha-cli` and the command it installs is `torcha`. Bump the
version in that URL to the release you want; every tag publishes the wheel and
the sdist on its release page.

From a clone, which is what you want if you intend to read or change the code:

```bash
git clone https://github.com/albestio/torcha && cd torcha
uv tool install .
```

That installs a fixed copy: what you run does not change until you install again.
To work on torcha itself, do not add `--editable` — run the repository instead
(`uv run torcha …`). See CONTRIBUTING.md for why.

The PyPI distribution is `torcha-cli`, because `torcha` there belongs to an
unrelated project. Either way the command is `torcha` and the import is `torcha`.

Then, in any project directory:

```bash
torcha init
```

Use `--project <path>` to target another directory instead of the current one.

## What it creates

Only `.torcha/` in the target project:

```
.torcha/
├── .gitignore      # the machine-local entries of this directory (commit this)
├── agents.json     # the team: one entry per tab (commit this)
├── handoffs/       # the chain of handoffs, per role and author (commit this)
├── local.json      # this machine's answers, the author among them (do not commit)
├── registry.json   # Herdr ids for this machine (do not commit)
├── bootstrap/      # generated prompts (do not commit)
└── proposals/      # what the setup interview proposed (do not commit)
```

`init` writes `.torcha/.gitignore` with the machine-local entries, so the rule
travels with the directory: `registry.json`, `bootstrap/`, `proposals/`,
`last-ls.json`, `state/` and `local.json` are never committed, while
`agents.json` and `handoffs/` are the shared truth and the history a team does
commit. A pull then conflicts only when somebody actually touched the team. The
file is not rewritten when it already holds exactly that content.

With no `agents.json`, `init` opens the setup interview and the team is decided
there. When it cannot ask — `--plain`, or stdin not being a terminal, whatever
stdout is — no interview is opened and nothing is fetched from the network to
decide the
team: it writes what the evidence already names, the named live tabs first and
then the roles the project declares in files, and only when neither names anyone
does it write a single `orchestrator` role with an empty `role`, left pending
for the next interactive run. Editing `agents.json` afterwards is how the tabs,
their names and their roles change.

`init` finds the tab a role already has by the id `registry.json` records for it,
and only then by the configured name and then by the role slug. A tab whose id is
the recorded one is that role whatever it is called, so renaming a tab in Herdr
never costs a second tab; a recorded id whose tab is gone answers nothing and the
name rules decide, which is also what a project with no registry gets.

## Memory is optional

Engram is the durable memory the team's prompts use: the catch-up message and the
handoff prompt ask the agent to look its role up in Engram, and nothing torcha
writes survives a session on its own. It is optional — a team runs with no memory
at all — but without it every session starts from the repository and the handoff
files alone. That is why the prompts degrade instead of pretending: with nothing
in Engram for the role, the agent is told to say so and carry on rather than
report a history it could not read.

What makes it work is Pi having the memory tools, not the binary being installed:
`engram setup pi` declares Engram in `~/.pi/agent/mcp.json`, and that declaration
is what an agent reads. `torcha doctor` reports the three layers as one `memory`
check — Pi wired to Engram, an `engram` that Pi is not wired to, or neither — and
`torcha init` offers to wire it whenever Pi does not declare it. Without it,
nothing survives between sessions.

Two install routes, both of which verify their own downloads:

```bash
# macOS and Linux
brew install gentleman-programming/tap/engram
# or, with the Go toolchain (the version is stamped as `dev`)
go install github.com/Gentleman-Programming/engram/v3/cmd/engram@latest
```

Then `engram setup pi` to give Pi the tools. torcha does not download a release
archive for you: the project publishes no checksums, so there would be no way to
verify what arrived, and only a tool that verifies its own download is worth
running. Whether the daemon is up is `engram ps` — `torcha doctor` does not guess
it, and neither does `torcha init`.

## Migrating a project adopted before the rename

A project set up before the rename still keeps its data in `.agentorch/`. The
tool does not move it on its own: every command refuses that layout and points
at `torcha init --migrate`, which copies `.agentorch/` to `.torcha/`, verifies
the copy and leaves the original untouched. It is a flag rather than a command
of its own because `init` is the only thing that may run on a project in that
layout, and the refusal names the exact form that gets out. Run it once per
project, check that the tool works against `.torcha/`, and remove the old
directory yourself when you are satisfied.

That file is seeded from what is on screen — every tab you renamed, whether or
not a Pi is running in it, minus the setup tab and the tab running the command —
and after that `init` only reports. A named tab with no agent is the normal
state before the first run, so `init` offers to start one in each of them before
the interview: option 1 closes the tab and reopens it with that role's bootstrap
and a fresh session id (the tab id changes), and the interview then asks the
agents it just brought up. Option 2 is the default and touches nothing: the
roles stay pending, and the run names the way forward, `torcha start <role>
--replace` and then `torcha init` again. A run with `--plain`, or one whose
terminal is not interactive, never asks.

A named live tab with an agent that the configuration does not declare is named
at the end of every run, after the summary, with the role it would add: the key
that role name derives and the
live name verbatim, which is exactly what the skeleton would write. Nothing is
added to the file, no tab is created for it and the focus does not move; the edit
is yours. `torcha init --json` carries the same list, with the tab and
terminal ids, for a script. A named tab whose agent is gone is a different
warning, the one that points at `torcha start <role> --replace`, and the tabs
that are never roles — the setup tab, Herdr's bare numeric default and the tab
running the command — are not offered, started or reported at all.

## Configuration

```json
{
  "pi": { "executable": "pi", "bootstrap": "greet" },
  "max_tabs": 10,
  "max_handoffs": 5,
  "tabs": [
    { "key": "orchestrator", "name": "Orquestador", "role": "Coordinates the team." }
  ]
}
```

`max_tabs` is the maximum team size and defaults to 10. `init` writes it so it is
visible, and it can be raised or lowered. When the workspace holds more named tabs
than the limit allows, the ones left out are named on stderr
instead of disappearing silently. The setup tab (`Torcha`) and the tab the
command runs in never count as roles.

`max_handoffs` is how many `consumed` handoffs are kept per role and author, and
defaults to 5. `init` writes it too. It is a positive integer, validated like
`max_tabs`: anything else is refused with a message naming the field, not
ignored.

`pi.bootstrap` accepts `none`, `greet` or `recover`:

| Mode | What the agent receives | Cost |
| --- | --- | --- |
| `none` | No prompt at all | 0 calls |
| `greet` | Identity, role, project root; "wait for instructions" | 0 calls |
| `recover` | Engram lookup, handoff, repository inspection, `READY` | several calls |

The mode is not consulted at launch: `init` renders it into
`.torcha/bootstrap/<key>.md`, and that file is what `pi` reads as its first
message. The file is therefore authoritative. Editing `agents.json` from `greet`
to `recover` changes nothing until `torcha init` renders the file again, so
`torcha start` refuses to launch a role whose file does not hold exactly what
the mode it expects renders — or is missing — naming the file and the mode it was
written with, then leaving the tab, the registry and the file untouched.
`torcha doctor` and `torcha inspect` report a file that does not hold the mode
its role expects as a finding without failing a healthy project, and `torcha init`
is the way to reconcile it.

The one mode a file may legitimately hold against the configuration is `recover`,
and only for a successor: `handoff swap` renders `recover` for the role it
replaces — the new session is exactly the one that has to read the handoff — and
records that mode on the role's registry entry (`bootstrap_mode`) in the same
write that records the new session, saying in its output which mode it rendered.
The next launch compares the file against that recorded mode, so the state the
swap itself created is not refused. `torcha init` rebuilds the registry, so the
record is gone after it and `agents.json` is the truth again for every role. No
mode is guessed: a file holding neither rendered prompt is still refused.

The first tab must use `key: "orchestrator"`; it is the one that receives focus.

## The team skill, loaded everywhere

Every agent `torcha` launches receives the packaged team skill as well, with
`--skill <package>/skills/torcha/SKILL.md`, whatever `pi.bootstrap` says. It
teaches the agent what no command can do for it: how to catch up on its own from
its newest handoff, `git rev-parse HEAD` and Engram, and how to hand over — fill
the document torcha created, validate it with `torcha handoff validate`,
then ask the human or the orchestrator to run the swap, because neither the
swap nor `torcha handoff catch-up` can target the tab running the command. A
session that has to be relieved can also ask for that swap itself: `torcha
handoff request <role>` opens a tab that runs `torcha handoff swap <role>` —
or types the command into the tab `--tab` names, when its foreground is a
shell — and returns, and the memory ask and the `RELEVO` then arrive in its own
tab. The path comes from the package, so the target project needs nothing.
This costs tokens in every session, by design: a skill an agent must discover
on demand is one it can skip. With `pi.bootstrap: "none"` no session is
launched, so no skill is loaded either.

## Starting the agents

`torcha start` brings up the agents of the registered roles that are not
running. `torcha start <role>` touches only that role.

When an agent has died but its tab survives, the tab is replaced with
`tab.new --argv` and the session recorded in the registry is resumed; nothing is
ever typed into a shell. `start` has no `--fresh`: a role whose conversation must
be replaced is relieved with `torcha handoff swap <role>`, the only command
that mints a session on purpose.

When the tab or its terminal no longer exists, the role is reported as a failure
and nothing is created — unless `--replace` is given, which creates the tab
again with the recorded `session_id` and stores the new ids and pid. Closing a
tab therefore means parking that role: `torcha start` will not wake it, and
`--replace` is how you bring it back without re-adopting the whole project.

A terminal that exists but is running something that is not a shell is never
closed and never typed into, whatever the flags say: that tab may hold someone
else's work. The role is reported as a failure.

A run that started at least one agent ends by parking the tab it was run from at
the last position and putting the focus on the first tab of the space — whatever
sits there, role or not. A run that started nothing leaves the window alone, and
a tab that is a team role is never moved, because moving it would reorder the
team: the run says so in one line and still moves the focus.

Every flag of `torcha start`, what it does on each path and the exit codes are
in [`docs/cli.md`](docs/cli.md#torcha-start); the paragraphs above are the
workflow those flags implement.

## Catching a running agent up

`torcha handoff catch-up <role>` sends one short catch-up message to that role's
running agent: read your newest handoff (the newest file by modification time),
compare its `git.head` with `git rev-parse HEAD`, treat the working tree as the
source of truth, look the role up in Engram, and answer with what is done, what
is pending and what the repository contradicts. It is the read side of the same
protocol `torcha handoff prepare` writes, `torcha handoff swap` replaces the
session with and `torcha handoff validate` checks, and it
used to be a command of its own, `torcha recover`. The message names the project
and the role, and it has a branch for each empty source: with no handoff, or
with nothing in Engram for that role, the agent is told to say so and continue
instead of reporting a comparison it could not make.

It does not replace the session. No tab is created, closed, moved or focused,
the session id stays the same, the registry is not written and no handoff is
opened or written; the answer arrives in the agent's own tab. Nothing is sent
unless the target is that role's own tab: the terminal is looked up in the live
workspace and must belong to the tab id the registry records for it, and to the
same name when both sides report one — otherwise the run is refused, says which
tab it found and asks for `torcha start <role>`, because delivering one
role's handoff path to another agent is worse than not sending. A role with no
agent and an entry with no terminal are refused the same way, and the terminal
running the command is refused like the swap's guard. An agent that is mid-turn
is not reported as answered: the message is sent, queues behind its current
turn, and the run says so.

## Status: the team, the registry and the workspace

`torcha status` answers one question — do `agents.json`, `registry.json` and the
workspace agree about the team? — and rules on the answer. One line per declared
role, in declaration order, with its state; then any role the registry still
records that the file no longer declares; then the live tabs that are not in the
team; then the declared, adopted and alive counts.

A declared role that was never adopted shows `not adopted`; a registered role
whose tab, terminal, session or pid no longer matches is `missing` or `moved`;
a role the file dropped keeps its line and one sentence says the file no longer
declares it. Any of those disagreements exits 1, and `--json` gives the same
report to scripts. A role that is `down` is information, not a failure: not
every agent has to be running. It is read-only — it never creates, closes, moves
or focuses a tab and never writes the registry — and a source it cannot read is
refused with its reason, not papered over with a guess.

## Inspecting the team

`torcha inspect` opens the project's team in a browser at
`http://127.0.0.1:8756`: the team as one table — each role's state, its handoff
counts and its newest handoff — and a page per role with the role sentence and
instructions, the system prompt `pi` actually reads in both modes side by side,
the tab, terminal, pid and session the registry records, and every handoff the
role ever wrote, newest first, with its author, its status, its age and the whole
document. Reach for it when the question is "what is this role really told?" —
the prompt is rendered from `agents.json` here, the file `pi` reads is named
beside it, and the same drift sentence `start` refuses on is shown when the two
disagree — or "what has this role been doing?" without opening a session to ask.

It reads. The only two things it changes are its two buttons: Launch runs
`torcha start <role>` and Recover runs `torcha handoff catch-up <role>`, with
their rules and their refusals, and each form carries a token minted for that
run, so no
other page on the machine can press them. The surface is loopback-only — it
never listens on anything but `127.0.0.1`, refuses a request addressed to another
host, and reads only the project it was launched in. `torcha inspect --json`
prints the same model to a script and exits without binding a port.

## Asking an agent for its memory

A session that is replaced takes its conversation with it, and Engram is the only
place that survives it. `torcha memory <role>` asks one running agent to write
down what its session must not lose: the decisions it made, the state it is in
and the next steps it would take. It sends one short prompt and nothing else —
Engram is the only place to write, **no file is to be changed**, and the reply is
the keys written, one per line — and then it stops.

Without a role it asks every role of the registry, in the order the registry
stores them, and a role that cannot be asked does not stop the rest: the run
names each failure with its reason, says how many were asked and how many were
not, and exits 1.

Every send passes the four guards `torcha handoff catch-up` already applies,
because they are one primitive: a terminal recorded for the role, the project's
own configured agent in its foreground (a shell is not an agent, and a foreground
that cannot be read is a missing verdict rather than a permission), the tab id
the registry records for the role — the id is the identity and the tab's name is
only a label, so a renamed tab is reported and the message still goes to the
agent the id points at — and a terminal that is not the one running the command.
An agent that is mid-turn is asked anyway: the prompt queues behind its turn and
the run says so instead of reporting an answer nobody gave.

Every line reports **asked**, never **saved**. What an agent writes to Engram
cannot be verified from outside, and this command does not pretend otherwise: it
launches nothing, closes nothing, creates no tab, writes no file and does not
touch the registry.

## Saving the pinned set

In Herdr you pin the agents you supervise, across every project, and that pin is
a label on the terminal — not a field of the workspace listing. Labels die with
the terminal they are on, so being pinned today says nothing about tomorrow.
`torcha snapshot` copies the pinned set out before it can die: it reads
`hc ls --label herdr.pinned=1 --json`, adds what torcha knows about each
terminal, and writes one snapshot for the whole machine to
`$XDG_STATE_HOME/torcha/snapshot.json`
(`~/.local/state/torcha/snapshot.json` when that
variable is unset). The file lives outside every project because the pins span
projects, and it is written atomically, so a reader never sees half of it. A
`saved.json` left by 0.6.3 is still read — `restore` reads it and says which name
it found — but nothing writes that name again: the next `snapshot` writes
`snapshot.json`, and while that file exists it is the one that decides.

What torcha adds is the fact herdr-core does not have: a pinned terminal whose
`cwd` is a torcha project, whose registry records an entry with that exact
`terminal_id`, is that project's role — its key and the session it was last
launched with. Everything else is kept as a plain terminal, and the line says
why: `terminal only: not a torcha project`, or
`terminal only: no role of <project> records this terminal`. A role is never
worked out from a tab name or a directory name, because a pinned agent and a
pinned shell look the same from the outside and are not the same fact. The
command launches nothing and changes no file inside any project; `--json` prints
the exact snapshot that was written.

The snapshot is written, says where, and the command is over: it types into no
terminal. Asking a live agent for the memory its session must not lose is
`torcha memory`, a verb of its own — a command that writes one file outside every
project does not reach into the terminals it recorded. The run says where it is:
`no agent was asked: asking an agent for its memory is 'torcha memory'.`

An answer with no pinned terminals is a failure and no file is written: a
snapshot of nothing is not a smaller snapshot, it is one that would bring
nothing back while hiding why.

## Bringing the pinned agents back

`torcha restore` reads the snapshot `torcha snapshot` wrote and brings the pinned
agents back, project by project: for every entry that is a role of a project
that still exists, it makes sure that project's space is in Herdr, opens the
role's tab with its bootstrap and continues the conversation the snapshot
recorded, tab and session included. That is the point of snapshotting: five
projects supervised from one Pinned list come back without visiting five
workspaces.

Nothing is guessed and nothing is taken from a name. An entry with no role or no
session is skipped as `stored in the snapshot as a terminal only, nothing to
restore`; a project
whose directory is gone is skipped saying so; a project that still exists but
whose `agents.json` no longer declares that role is skipped too
(`project gba-server no longer declares role coach`). A role is never invented
from a stale record, and a session id is never minted: the one in the snapshot is
the conversation that comes back.

And an id is not a conversation: `pi --session-id <id>` on a session Pi no longer
has starts an *empty* one under that id, which looks like a continuation and is
the opposite of it. So before launching, the run checks that Pi's store still
holds the recorded session; if it does not, the entry is skipped with its reason
(`the recorded session is not in Pi's store: 01a1f453-…`), nothing is created or
closed, and the run exits 1. The launch itself carries the skill, the snapshot's
`--session-id` and the role's bootstrap — no handoff document, no `--fresh`.

A tab that holds a conversation is never closed to make room for the recorded
one. A role already running its recorded session is reported as
`already running` and left alone; a role whose tab runs a *different* session is
reported with both ids and skipped, tab and all. Only a terminal holding a shell
— no conversation at all — is replaced, which is the rule `torcha start` applies
to the same verdict.

Every entry re-reads its own project. The paths torcha works with are per
process, and the pinned set spans projects, so each entry re-points them and
reads that project's configuration, registry, bootstrap and workspace again: one
project's answer never decides another's.

The snapshot says when it was written and from which machine, and a pin that
died and was recreated is a different terminal even under the same address. The
run warns when the snapshot came from another machine and when none of the
terminals it names is live any more — a warning, not a refusal, because the role
and its session can still come back.

`--dry-run` prints the plan and touches nothing: no space, no tab, no registry
write. Its exit code is the one the real run would give, so it is how you check
five projects before trusting the command with them. The run exits 1 when an
entry that had a conversation is not back, and 0 when everything was restored,
already running, or had nothing to restore.

## Asking for a handoff

`torcha handoff prepare <role>` asks a running agent to write its handoff and
replaces nothing. It creates the document with the `git` block measured by
torcha, sends `RELEVO` — a prompt listing every field and the shape each one has
— waits for the agent to fill it in, and validates the result: the schema, the
ids, the secrets scan, and the `git.head` against the repository as it is now. A
document that declares a head the repository has moved past is refused with both
shas named, because a successor that compares the handoff with `git rev-parse
HEAD` would otherwise inherit a state that is no longer true. The document is
left `prepared` for whoever swaps later; a role that already has a valid one is
skipped, unless `--force` asks for a fresh one anyway.

The orchestrator is told what is true. After a `prepare` it hears that the
document is on disk and that the session it came from still holds the role —
`<role> prepared a handoff: read <path> for its state — the session still holds
the role, and nothing was replaced.` — because that agent is still alive in its
tab; only a `swap` may say a role handed off.

Every document says who wrote it, and the author is resolved in the order the
team agreed: `TORCHA_AUTHOR`, then `author` in `.torcha/local.json` (a
machine-local file, never committed), then `git config user.email`. The run
states which one answered — `author: ana (from TORCHA_AUTHOR)` — before it asks
the agent. With none of the three there is no handoff: the run is refused with a
message naming all three ways to provide one, and nothing is written. Reading
never needs an author, so every document already on disk stays readable.

A document lands at
`.torcha/handoffs/<role>/<author-slug>/<utc-timestamp>-<id8>.json`: one directory
per role and author, so two people in the same role cannot overwrite each other.
The slug is the author lowercased with every run of
anything that is not a letter or a digit collapsed into a single hyphen
(`Ana Núñez` writes under `ana-núñez`), and an author of punctuation only is
refused instead of becoming a directory called `-`. Documents written before
this layout stay flat in `.torcha/handoffs/<role>/` and keep being found: the
readers walk the role directory at any depth, and the `author` field is optional.

`torcha handoff swap <role>` is the common case: it asks for a **new** document,
and once it validates it closes the tab, relaunches the session with a new
session id and the `recover` bootstrap, and marks the accepted document
`consumed`, so the successor reads the document it was handed instead of being
greeted into an empty context. Whenever it asks for a new document, it asks the
same session for its memory first — `MEMORY_ASK`, the prompt `torcha memory`
sends — because a swap is the last opportunity of a session that is about to die.
They are two messages and in that order: one prompt forbids touching a file and
the other orders a file to be filled in, so they cannot be one. A memory send
herdr-core refuses is a note and never an abandoned swap, and nothing waits for
it: the one `--timeout` still bounds the whole wait for the document.

History is bounded, and bounded out loud. Writing a handoff prunes the older
`consumed` documents of the same role and author, keeping the newest five (the
`max_handoffs` of `agents.json`) and naming every deleted file in the output. A
`prepared` document is never pruned — it is the one a successor is about to read
— nor is a document of another author in the same role, nor a file that does not
follow the `<utc-timestamp>-<id8>.json` name, which is how the flat documents of
the old layout survive.

After a relief the document is already written and validated, so asking for it
again costs a turn and rewrites what was just agreed. `swap --use-existing`
relieves with the newest handoff that already validates and whose head still
holds instead: nothing is sent to the agent, no new document is created, and the
document is left exactly as written but for its status, which becomes `consumed`
so a second reuse does not spend it again. The run states the document's age in
words (`reusing the handoff written 2h ago`), so reusing something from last week
is visible rather than silent. No memory is asked on that path: nothing waits
there, so the ask would die with the tab it was sent to, and waiting for it would
be a second waiting rule.

Every flag of `torcha handoff prepare` and `torcha handoff swap` — including
`--all`, `--timeout` and `--force` — is in
[`docs/cli.md`](docs/cli.md#torcha-handoff-prepare); the paragraphs above are the
relief this implements.

Reuse is only as good as the document on disk, and `--use-existing` asks the same
question the skip path asks: is this document `prepared`, does it validate, and is
the commit it declares still the repository's? The newest document that answers
all three wins. The `git.head` check is not waived: a document the repository has
moved past is passed over even when it is the newest one, and the run names both
— the one it used and the one it passed over, with both shas — so an older valid
handoff is not hidden behind a stale one. The file is also validated again before
it is used, so one that stopped being `prepared`, or whose `agent_id` or `project`
no longer matches, is not eligible and an older valid document is chosen instead
of it. When nothing is usable and a document was refused for its head,
`--use-existing` refuses with the same sentence the skip path prints for that
document; when there is no prepared document at all, the run says it is falling
back to asking the agent — `no valid prepared handoff on disk; falling back to
asking the agent` — instead of quietly doing the other thing.

## Status: what decides a handoff

`torcha status` rules on divergence: per declared role it reports `alive`,
`down`, `missing`, `moved` or `not adopted`, prints a summary and exits 1 when
the configuration, the registry and the workspace disagree about a role. Those
states, that rule and the exit code are the command's contract. Under each role
line it adds the three facts that decide who needs a handoff:

```
  orchestrator  alive       pid 500
      handoff  2h ago · head 8eff889 · prepared
      drift    2 commit(s) since that head · 1 uncommitted file(s)
      tokens   176,283 tokens on the last turn · model demo-model · no percentage stated by Pi for this session
  worker_1      alive       pid 501
      handoff  no handoff: nothing to compare
      drift    nothing to compare: there is no handoff
      tokens   no session id in the registry: the tokens are unknown
2 of 2 role(s) alive
```

Where each number comes from (`[torcha] `, which prefixes every line, is
omitted here):

| Line | Source |
| --- | --- |
| `handoff` | The newest file under `.torcha/handoffs/<key>/`, at any depth, by modification time: its age from `created_at` (the file's mtime when the document has none) and the `git.head` the agent recorded. |
| `drift` | `git rev-list --count <handoff head>..HEAD` and `git status --porcelain`, measured in the project. A head that is no longer an ancestor of `HEAD` — a rebase, a rewritten branch — says so instead of printing a count it cannot count. |
| `tokens` | The last message of the role's Pi transcript that carries a `usage` block: `usage.totalTokens` — the bill for that turn, not how full the context is — the share Pi re-read from cache when the block carries `usage.cacheRead`, and the model name. The transcript is found by its session id under Pi's own session store (`$PI_CODING_AGENT_DIR`, default `~/.pi/agent`), never by a guessed path. |
| percentage | Only Pi's own figure. It comes from the role's **own** presence block in its transcript (`contextPct`) and from nowhere else: a percentage is printed when, and only when, Pi states one for this session. The last turn's tokens are never divided by a window, and a window from the catalogue is a size, never a divisor. |

Pi writes, beside each message, the figures its own status bar shows
(`contextPct`, `contextWindow`, `contextTokens`). That block is the number the
human already read, and it is the only source of a percentage: one is printed
when, and only when, Pi stated it for this session. The block must be
identified as this role's own — a transcript also stores the presence blocks of
**other** sessions, because an intercom tool result is recorded with the
sender's block inside it, and taking one of those paints this role with a
foreign percentage: a role at 473,271 tokens of a 1,000,000-token window read as
`about 6%` until the identity check was added. A block is accepted only when its
`id` equals the role's session id, and the last such block wins, as in the
`tokens` line, because a session can change models.

Without a block of its own there is no percentage, and the line says so:
`no percentage stated by Pi for this session`. The number it prints is the last
turn's bill — `<n> tokens on the last turn` — with the share Pi re-read from
cache named beside it (`861,184 of them cache re-read`), because most of a large
total is often cache and a total alone reads as occupancy. The catalogue window
— `models-store.json` first, then a hand-written `models.json`, keyed by model
id or name — remains available as a size, and is never divided into a
percentage: a bill is not an occupancy. A catalogue entry that is not a positive
integer is not an answer, and a window Pi states without stating a percentage is
named as `window 1,000,000 tokens as Pi states it` rather than used as a
divisor. A percentage Pi stated without stating the window is still shown, as
`about 6% of its context window` followed by `the window size is unknown`.

Every source is optional and read-only. A role with no handoff, no session id, no
readable transcript, an unreadable document, or a store that is not there is said
per role on its own line; none of them makes the command fail, and nothing is
written or sent to an agent. `--json` carries the same fields as `handoff`,
`drift` and `usage` objects per role, with the raw values (`age_seconds`, `head`,
`commits`, `ancestor`, `dirty`, `dirty_files`, `total_tokens`,
`context_window`, `percent`) next to the sentence that explains them.

Because `drift` reports what `git status` says, keep torcha's machine-local
state out of the tree — `.torcha/.gitignore`, written by `init`, is exactly that
rule — or every role will read as dirty. An adopted project commits
`agents.json` and `handoffs/`; this repository is the tool itself, so it ignores
`.torcha/` whole.

## What it is not

- **Not a runner for other agent CLIs.** It drives `pi`. Claude Code and Codex
  are different programs with different flags and their own session stores; using
  them would need an adapter, and none ships today.
- **Not a model or provider manager.** Choosing a model, holding a key and
  talking to an API are Pi's job. torcha launches a process and reads what that
  process leaves on disk.
- **Not a terminal multiplexer.** Herdr owns tabs, panes and focus; torcha asks
  it to create, close and select things.
- **Not a memory of its own.** Durable knowledge belongs to Engram; torcha keeps
  the registry, the bootstrap files and the handoff documents, nothing else.
- **Not automatic about migrations.** A project whose data still sits in the old
  directory is refused with instructions, never migrated on the quiet.

## Development

```bash
uv run --extra test ruff check .
uv run --extra test pytest -q --cov=torcha --cov-report=term-missing
```

The first command is the gate CI runs before the tests: ruff with its default
rule set (`E4`, `E7`, `E9`, `F`), the rules that fail on code which is *spare* —
an import nobody uses, a name that does not exist — rather than on code which is
merely unstylish. The second runs the suite and reports coverage, file by file
and with the line numbers never executed. Coverage is reported, never enforced:
there is no threshold, and a red suite is the only thing that stops a change.

The suite is hermetic: it runs against a fake `herdr-app`/`hc`/`pi` written in the
test file and needs no workspace, no terminal, no network and no real `~/.pi`. Someone cloning this
repository on a fresh machine gets a green run — a test that needs a real binary
skips.

[`CONTRIBUTING.md`](CONTRIBUTING.md) has the setup, the rules a change has to
meet, and where each piece lives. [`docs/cli.md`](docs/cli.md) is the reference
for every command and option, and a test fails when it falls behind the code.

## Security

It shells out to local binaries and sends prompts to running agents; what that
means, and how to report a problem privately, is in [`SECURITY.md`](SECURITY.md).

## License

Copyright (C) 2026 Alberto Linares

This program is free software: you can redistribute it and/or modify it under
the terms of the GNU General Public License as published by the Free Software
Foundation, either version 3 of the License, or (at your option) any later
version.

This program is distributed in the hope that it will be useful, but WITHOUT ANY
WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A
PARTICULAR PURPOSE. See the GNU General Public License for more details.

You should have received a copy of the GNU General Public License along with
this program. If not, see <https://www.gnu.org/licenses/>.

`LICENSE` holds the unmodified text of GPL-3.0, so tools and forges identify it
as such; the "or any later version" clause above is what makes this
GPL-3.0-or-later, and every source file carries it as
`SPDX-License-Identifier: GPL-3.0-or-later`.
