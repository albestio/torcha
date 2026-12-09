# torcha JSON output

This file is for the program on the other side of the pipe: an agent, a script or
a dashboard that wants to know the state of a team without parsing prose. It
documents, command by command, the exact object each JSON surface emits — its
top-level shape, every field with its type and meaning, when a field is `null`
and why, and one realistic example — plus the framing rules a script depends on
and that change silently when they change: what lands on stdout, what lands on
stderr, the exit code, and whether the object is printed at all when the command
fails.

Options and exit codes per command are in [`cli.md`](cli.md); this file assumes
them and only restates what a JSON consumer needs.

Everything here was read from the source at the version this document ships
with. No payload is described from memory. None of these shapes is enforced by a
schema or a version field, and only `doctor` has a test that compares this file
with the payload it prints; the rest are kept true by reading them. What the *files* torcha writes is a different
matter: `agents.json` and a handoff document carry a schema version and are
refused by name when this torcha does not read it (see `cli.md`). This file
covers only what a command prints.

## Framing rules

### Which commands emit JSON

| Invocation | Payload printed | Payload also printed on failure |
| --- | --- | --- |
| `torcha init --json` | only when the run reaches its last step | no |
| `torcha init --discover --json` | always, once the report reaches its print | no (it only returns 0; a failure earlier is exit 1 with no payload) |
| `torcha init --discover` (no `--json`) | only when there is a proposal | no |
| `torcha status --json` | always, once the registry, `agents.json` and `herdr-app ls` were read | yes |
| `torcha doctor --json` | always | yes |
| `torcha inspect --json` | always, once the model was built — it is built before any socket | no (no `agents.json` is exit 1 with nothing on stdout) |
| `torcha init --list-templates --json` | only when at least one template was found | no |
| `torcha snapshot --json` | always, once the pinned set was read and the snapshot written | no (nothing is written, and no payload, when the pinned set cannot be read or is empty) |
| `torcha restore --json` | always, once the snapshot was read | yes (the payload is the report of a run that could not bring everything back) |
| `torcha handoff validate --json` | always, once the file was read | yes |

`--json` is **not** a global flag. It exists on exactly those seven command
lines. `torcha --json init --discover`, `torcha start --json`, `torcha handoff run
--json` and `torcha handoff catch-up --json` are
argparse usage errors: stderr, exit code 2, nothing executed, no payload.

`torcha init --discover` is the one surface that writes JSON **without** a flag:
with no `--json` its stdout is the `proposed` object alone, pretty-printed, or
nothing at all when there is nothing to propose (a note on stderr, exit 0).
Everything else it prints in that mode goes to stderr. `torcha handoff run` has no JSON at all:
its stdout is human lines (`author: … (from git config user.email)`,
`<key>: handoff written and validated (<file>)`), and a script that needs the
document reads the file it names.

### stdout, stderr, and the one object

On a successful JSON run stdout carries the object and nothing else. It is
written by one `print(json.dumps(payload, indent=2, ensure_ascii=False))`, so it
is UTF-8, indented by two spaces and terminated by a newline: parsing all of
stdout is the intended use.

stderr is **not** a quiet error channel. It carries any note the command had for
a human (`[torcha] ` prefix, from `note()`) and, on a caught failure or a
refusal, `[torcha] ERROR: <reason>` (from `error()`). A run started with
It also carries the engine's trace: one
`[torcha] Running: herdr-app …` line per Herdr call and one
`[torcha] Waiting for Pi to start: N/M` per poll of a wait. The single exception
is `torcha start` in a terminal, where the team view is drawn on stdout instead
of narrating the engine and the trace would desynchronise the frame; `--verbose`
— which only `torcha start` takes — asks for the trace and the lines there
instead of the view. Every other command, and `start` itself whenever stdout is
not a terminal, prints the trace it always printed. Under `--json`, `init` sends
its whole narration of what it did to stderr as well. Do not treat a non-empty stderr as a failure; the exit
code is the verdict.

One exception breaks the "stdout holds one object" rule for `torcha init --json`,
by writing to stdout with `log()` inside code shared with other commands:
`ensure_git_repo` prints `[torcha] Git repository initialised in <path>` to
stdout when it runs `git init` after the human answered the prompt.
`wait_for_apps` used to prefix the object with `[torcha] Waiting for Pi to
start: N/M` on every poll; that line is the engine's trace now — off unless a run
asks for it, on stderr — so a slow `pi` start no longer reaches stdout at all.

A consumer of `init --json` should decode the first JSON value it finds rather
than the whole stream (`json.JSONDecoder().raw_decode` over stdout is the same
technique torcha itself uses to read `herdr-app`). The other nine commands have
no such writer.

### Exit codes

The object does not change the exit code, and the exit code is what says whether
the content is a verdict or a list of complaints.

| Exit | Meaning for a JSON consumer |
| --- | --- |
| 0 | The payload was produced and nothing is wrong by that command's own rule. |
| 1 | The payload may be present and it is the finding: the team diverged (`status`), a precondition failed (`doctor`), the handoff is invalid (`handoff validate`). Or there is no payload at all because the run was refused (see below). |
| 2 | argparse: bad flag, bad value, unknown subcommand. No payload, nothing executed. |

`status` exits 1 when the configuration, the registry and the workspace
disagree about a role — one is `not adopted`, one is left in the registry after
`agents.json` dropped it, or one is `missing` or `moved` — not when one is
`down`. `doctor` exits 1 when any check is `fail`; a `warn` is still 0. `handoff
validate` exits 1 when `problems` is non-empty. `init` never prints a payload
together with a non-zero exit, on any of its runs: on a non-zero exit it prints
nothing.

### When there is no payload at all

A `TorchaError` escapes the command before its `print` and is caught once in
`cli.main()`, which writes `[torcha] ERROR: <reason>` to stderr and returns 1.
Nothing reaches stdout. This is the normal outcome for:

- `--project` naming a directory that does not exist, or any command but
  `init --migrate` on a project that still keeps its data under `.agentorch/`
  (that flag is the only run allowed there, and it has no payload);
- `init`: no `herdr-app` on `PATH`, no git repository and no answer to the
  prompt, more than one space claiming the project, the interview refusing the
  orchestrator, a role left unfilled by the interview, or any exception inside
  the reconciling body — which marks the registry `status: "partial"` and saves
  it, but only if this run had already written one;
- `init --discover`: `herdr-app ls` not running or not returning JSON, or an
  invalid `max_tabs` in `agents.json`;
- `status`: `load_registry()`, `herdr-app ls` or `agents.json` raising — this
  command has no in-band `errors` field and simply fails. A project with no
  `agents.json` is not a refusal: the registry is reported alone;
- `init --list-templates`: no template file was found (note on stderr, exit 1);
- `restore`: nothing lives at the snapshot path, the file is not JSON, or it is
  a JSON object with no `entries` list — the three ways a file is not the one
  `snapshot` writes (exit 1, one `ERROR` line). A run whose entries simply cannot
  be restored does print its payload: see `torcha restore --json` below;
- `handoff validate`: the file does not exist, is not valid JSON, or is not a
  JSON object.

An exception that is not a `TorchaError` (a registry that parses as an object but
whose `herdr` or `tabs` is not an object is the reachable case) is not caught:
Python prints a traceback to stderr, exits 1, and no payload is written.

### Absent versus null

No payload ever omits a key. Every object is built with all of its fields and the
missing value is `null`, so `payload["drift"]["commits"] is None` is always safe
and `"commits" in payload["drift"]` is always true. `null` always means "this
source has nothing to say", never "zero".

The one place in the codebase where a key is genuinely optional is a handoff
**document** on disk: `author` is written only when an author was resolved, and
older documents have no such key. That is a file, not a CLI payload, and the
`handoff` block of `status --json` always carries all ten of its fields.

## `torcha init --json`

Prints one object, once, after the space, the tabs, the registry and the focus
have all been dealt with, at the last step of the run. It is the only thing on
stdout except for the two leaks described above.

`torcha init --migrate --json` prints **no** payload: a migration reports what it
copied and verified, and it has no object to describe. Its lines go to stderr,
exactly as the rest of the `init` narration does under `--json`, and stdout stays
empty. The exit code is the one the table above gives `init`.

`init --discover --json` prints the report's own object instead, documented as
`torcha init --discover --json` below, and `init --list-templates --json` prints
the catalogue, documented as `torcha init --list-templates --json`. Neither
writes anything, so neither has a failure of its own beyond a source it could not
read.

2 top-level fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `space_id` | string | The Herdr space this run created or recovered. Never null: the run aborts before printing if it could not resolve one. |
| `outside_team` | array of object, possibly empty | Live tabs that are named, carry an agent, and that `agents.json` does not declare. This is a **report**: nothing was added to the file, no tab was created, the focus did not move. Empty when every agent-bearing live tab belongs to the team. |

Each `outside_team` entry has 5 fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `name` | string | The live tab name, verbatim. |
| `tab_id` | string\|null | Herdr's id for the tab, as `herdr-app` reported it. |
| `terminal_id` | string\|null | The id of the tab's first terminal. |
| `app` | string | The agent Herdr detected in that terminal (for example `pi`). Never null here: a tab with no agent is a different report (the "named tab with no agent" note on stderr, which names `torcha start` for an empty shell and `--replace` for a tab holding a Pi that is not that role). |
| `suggested_role` | object | The role this tab would become, 2 fields: `key` (string) — the config key the name derives, made unique against the keys already taken, and `name` (string) — the live name verbatim, which is exactly what the skeleton would write, because a config that renamed the tab would make `init` create a second tab instead of adopting this one. |

`suggested_role.name` is always identical to the sibling `name`; it is repeated
because it is the value that would be written into `agents.json`.

The exclusions are the shared role predicate: the setup tab (`Torcha`, and the
legacy `Agentorch`), a tab Herdr still names after its number, the tab running
the command, and any tab the team already accounts for — by id or by name.

What the payload does **not** contain: the team that was written, the ids of the
tabs torcha created, the registry path, or the `space_id` of a space it did not
touch. Read `.torcha/agents.json`, or `torcha status --json`, for the resulting team.

```json
{
  "space_id": "sp01",
  "outside_team": [
    {
      "name": "Coach",
      "tab_id": "tb-06",
      "terminal_id": "t-06",
      "app": "pi",
      "suggested_role": {
        "key": "coach",
        "name": "Coach"
      }
    }
  ]
}
```

Two behaviours a driver should know:

- `--plain` forbids the interview, and the interview is opened only when stdin
  is a terminal and the configuration is missing or has an unfilled role
  (stdout may be a pipe: it is where the log goes, never who answers).
  `--json --plain` is therefore the deterministic combination.
  With `--json` on an interactive terminal and no `--plain`, the setup interview
  can still open and the child `pi` inherits stdout.
- `--json` alone does not silence stderr; this run's narration (`Torcha <version>`,
  `Creating tab: …`, `Initialisation and reconciliation complete.`) is there.

## `torcha init --discover --json`

4 top-level fields. What goes into `live` and where the proposal comes from
depends on whether `--live` was passed.

| Field | Type | Meaning |
| --- | --- | --- |
| `project` | object | 2 fields: `name` (string) — the directory name of the project, and `path` (string) — its resolved absolute path. |
| `live` | object\|null | `null` unless `--live` was passed. |
| `candidates` | array of object, possibly empty | Every agent declaration found in files. Always present; empty when the project declares none and the user configuration has none either. |
| `proposed` | object\|null | The team a human would write next, or `null` when nothing could be proposed. |

`candidates` entries have 6 fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `key` | string | The key derived from `name` (non-alphanumerics to `_`, lowercased). |
| `name` | string | The `name` of the declaration's frontmatter. |
| `role` | string | The declaration's `description`, whitespace-collapsed and cut at 300 characters with a trailing `…`. |
| `source` | string | Which convention was read: `pi`, `claude`, `copilot`, `cursor`, `agents` or `ai-specs`. |
| `scope` | string | `project` or `user`. Project declarations shadow user ones with the same name. |
| `path` | string | Absolute path of the declaration file. |

`live` has 5 fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `space` | string\|null | The name Herdr reports for the project's space; `null` when there is no space for this project. |
| `space_id` | string\|null | That space's id; `null` together with `space`. |
| `main_session` | string\|null | **The name of the tab** designated as the main session, or `null` when nothing could be designated. It is not a session id — see the hazards below. |
| `hint` | string\|null | A sentence naming a space that has the project's name but points to a different folder, when there is one; `null` otherwise. It is a diagnostic, not a state. |
| `tabs` | array of object, possibly empty | Every tab in the space, in Herdr's order. Empty when there is no space. |

`live.tabs` entries have 9 fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `tab_id` | string\|null | Herdr's tab id. |
| `terminal_id` | string\|null | The id of the tab's first terminal. |
| `name` | string | The tab label. Empty string when Herdr reports none. |
| `renamed` | boolean | `false` when the name is empty or purely digits — Herdr's untouched default — and `true` otherwise. |
| `active` | boolean | Herdr's own active flag for the tab. |
| `app` | string\|null | The agent Herdr detected, `null` for a bare shell. |
| `status` | any\|null | Whatever `herdr-app ls` puts in the terminal's `status` field, passed through unvalidated: it is only tested for truthiness. In practice a short state word (`idle`, `working`). Do not assume a type. |
| `role` | string\|null | The **key** of the declaration whose words account for every token of the tab name, or `null` when no declaration matches (or the tab was not renamed, in which case nothing is even tried). |
| `is_main` | boolean | Whether this is the tab `main_session` names. |

`proposed` has 2 fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `pi` | object | 2 fields, both **literal constants**, not read from `agents.json`: `executable` (`"pi"`) and `bootstrap` (`"greet"`). |
| `tabs` | array of object | The proposed team, 3 fields each: `key` (string), `name` (string) and `role` (string — a description, not a key). Always starts with `orchestrator`. |

Which source feeds `proposed.tabs`:

- `--live` was passed **and** the space has at least one tab that can be a role:
  the proposal is built from the live tabs. Named tabs with an agent come first,
  the tab the limit cuts is named on stderr, and a tab whose name no declaration
  matches gets the role text `Not declared in the repository; describe it.`
- Otherwise, if declarations were found: every tab comes from the files —
  project-scoped ones alone when there is at least one, all of them (user scope
  included) when the project declares nothing. The orchestrator is whichever
  declaration claims the role (by name first, then by description); when none
  does, the plausibly generic `Coordinates the team, assigns work and verifies
  results.`
- Otherwise `null`.

The team limit applies in both live and file mode: `max_tabs` in `agents.json`,
10 when the project does not set one. When the resulting list would be empty,
`proposed` is `null` — never an object with an empty `tabs`.

```json
{
  "project": { "name": "career-ops", "path": "/home/ana/projects/career-ops" },
  "live": {
    "space": "career-ops",
    "space_id": "sp01",
    "main_session": "Orquestador",
    "hint": null,
    "tabs": [
      {
        "tab_id": "tb-01",
        "terminal_id": "t-01",
        "name": "Orquestador",
        "renamed": true,
        "active": true,
        "app": "pi",
        "status": "idle",
        "role": "orchestrator",
        "is_main": true
      },
      {
        "tab_id": "tb-07",
        "terminal_id": "t-07",
        "name": "7",
        "renamed": false,
        "active": false,
        "app": null,
        "status": null,
        "role": null,
        "is_main": false
      }
    ]
  },
  "candidates": [
    {
      "key": "orchestrator",
      "name": "Orchestrator",
      "role": "Coordinates the team, delegates the work and verifies before committing.",
      "source": "pi",
      "scope": "project",
      "path": "/home/ana/projects/career-ops/.pi/agents/orchestrator.md"
    }
  ],
  "proposed": {
    "pi": { "executable": "pi", "bootstrap": "greet" },
    "tabs": [
      {
        "key": "orchestrator",
        "name": "Orchestrator",
        "role": "Coordinates the team, delegates the work and verifies before committing."
      }
    ]
  }
}
```

### `torcha init --discover` without `--json`

There is no envelope: the same `proposed` object, alone on stdout, when there is
one. The live report and every note are on stderr, and the exit code is 0. When
nothing can be proposed, stdout stays empty, stderr says
`There is nothing to propose a team from yet.`, and the exit code is 0 — an empty
stdout is not a failure here.

## `torcha status --json`

5 top-level fields. One command answers for the three sources that describe the
team — `agents.json`, `registry.json` and Herdr — so this payload carries the
declared team and the live tabs outside it as well as the verdict.

| Field | Type | Meaning |
| --- | --- | --- |
| `registry` | object | 2 fields: `status` (string\|null) — the registry's own state, one of `initializing`, `ready`, `partial`, or `null` when the file carries none; and `space_id` (string\|null) — the space the registry recorded. The registry's `error` string is **not** in the payload even when `status` is `partial`; `doctor --json` and the text report are where it is readable. |
| `space` | object\|null | 2 fields: `id` (string\|null) and `name` (string\|null), as `herdr-app` reports them. `null` when the registry's recorded space is not among the live spaces — a deleted space, or a registry that records none. |
| `roles` | array of object | The team, in one list: one entry per role `agents.json` declares, in declaration order, then one entry per role the registry still records that the file no longer declares (in the registry's order). |
| `undeclared` | array of object | Live tabs that a human would count as the team and that neither source accounts for. |
| `summary` | object | 5 fields, always all five: `total` (integer) — the number of roles the registry records; `declared` (integer\|null) — how many roles `agents.json` declares, `null` when there is no file; `adopted` (integer\|null) — how many of those the registry records a tab for, same nullability; `alive` (integer) — how many reported roles are `alive`; and `diverged` (boolean) — whether the three sources disagree about a role, which is exactly the condition for exit code 1. |

Each `roles` entry has 11 fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `role` | string | The role key: the key in `agents.json` when it declares the role, else the key the registry recorded. |
| `name` | string\|null | The tab name the registry recorded, or the name `agents.json` declares when the registry records no tab for the role. |
| `terminal` | string\|null | The terminal id the **registry** recorded, `null` when the role was never adopted. It is not checked against the live workspace here: a stale terminal id stays visible and the `state` says `missing`. |
| `state` | string | One of `alive`, `down`, `missing`, `moved`, `not adopted`, `unknown`. `alive` means the foreground runs the configured executable **and** the `--session-id` that program carries is the session the registry recorded; a registry entry with no recorded session has nothing to compare, so the executable alone decides. `down` is information, not divergence: the terminal exists and its foreground is not the configured executable (a shell, or another program). `missing` covers a space, tab or terminal that no longer exists; `moved` an alive terminal that is not what the registry recorded — a foreground carrying another `--session-id`, or none at all, while the registry has one, or a pid that changed; `not adopted` a role `agents.json` declares and the registry records no tab for; `unknown` means the verdict could not be taken, because herdr-core did not report the terminal's foreground process. |
| `detail` | string | The sentence behind the state: `pid 1234`, `no pid`, `no agent (shell)` — or `no agent (<program>)` when the foreground is another program, such as `no agent (vim)` —, `no tab in the registry` for `not adopted`, `the space no longer exists`, `the tab no longer exists`, `the terminal no longer exists`, `the foreground process could not be read`, `the session changed: <recorded> → <running>` (only when the foreground's argv carries a session id that differs; an absent id is no evidence and is never reported), or `the pid changed: 1234 → 5678` possibly followed by `, renamed to 'X'`. |
| `session` | string\|null | The first eight characters of the recorded Pi session id, for a line width. |
| `session_id` | string\|null | The full recorded Pi session id, `null` when the registry holds none or holds a non-string. |
| `declared` | boolean\|null | Whether `agents.json` still declares the role. `false` is the role the file dropped and the registry keeps: it is **not** a state, it is where the role stands in the configuration, and it is one of the divergences that make the command exit 1. `null` when there is no `agents.json` to compare with. |
| `handoff` | object | The newest handoff of the role. Always 10 fields, always present. |
| `drift` | object | How far the repository has moved since that handoff. Always 6 fields, always present. |
| `usage` | object | The tokens of the role's last turn. Always 7 fields, always present. |

`handoff` — 10 fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `present` | boolean | Whether any document exists for the role. `false` means every other field here is `null` except `detail`. |
| `path` | string\|null | Where the newest document is on disk (its field, not its meaning: the folder layout is torcha's business and changes). `null` when `present` is `false`. |
| `handoff_id` | any\|null | The document's `handoff_id`, passed through unvalidated — normally a UUID string. `null` when there is no document, or when the newest one could not be read. |
| `status` | string\|null | The document's own status: `prepared`, `consumed` or `superseded`. `null` when absent or unreadable. |
| `created_at` | string\|null | The document's ISO-8601 `created_at`, as written. |
| `age_seconds` | integer\|null | Seconds since `created_at`, or since the file's modification time when the document states none. Not clamped: a `created_at` in the future yields a negative number. `null` only when the file could not be stat'ed. |
| `age` | string\|null | The same age for a human: `45s ago`, `12m ago`, `2h ago`, `3d ago`, or `age unknown` when `age_seconds` is `null`. |
| `head` | string\|null | The `git.head` the document recorded — what the agent saw, **not** the repository now. `null` when the document records none. |
| `branch` | string\|null | The `git.branch` the document recorded. |
| `detail` | string | One line: `<age> · head <7 chars>` (or `no git.head recorded`) `· <status>`. When there is no document it is `no handoff: nothing to compare`; when the newest one cannot be read, `the newest handoff could not be read: <reason>`. |

`drift` — 6 fields. Every measurement is independent and `null` means "could not
be measured", never zero:

| Field | Type | Meaning |
| --- | --- | --- |
| `head` | string\|null | The repository's **current** HEAD. The document's head is `handoff.head`; these are two different commits and the code never swaps them. `null` when HEAD cannot be read. |
| `commits` | integer\|null | Commits between the handoff's head and HEAD. `null` when there is no handoff, when the handoff records no head, when HEAD cannot be read, when the recorded head is not an ancestor of HEAD (a rebase or a rewritten branch — a count would be a lie), or when `git rev-list` fails. |
| `ancestor` | boolean\|null | Whether the handoff's head is an ancestor of HEAD. `false` is a real answer (rewritten history) and suppresses `commits`; `null` when it could not be checked, or when there was nothing to check. |
| `dirty` | boolean\|null | Whether the working tree has uncommitted changes. `null` when `git status` could not be run — which is **not** the same as clean. |
| `dirty_files` | integer\|null | How many files `git status --porcelain` listed. Same nullability as `dirty`. |
| `detail` | string | The sentence behind the numbers: it ends with the tree state (`the working tree is clean`, `3 uncommitted file(s)`, or `the working tree could not be inspected`) whenever there is a document, even one with no `git.head`; with no document at all it is exactly `nothing to compare: there is no handoff`. |

`usage` — 7 fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `session_id` | string\|null | The Pi session id the registry recorded for the role. |
| `transcript` | string\|null | Absolute path of the Pi transcript found for that session id, or `null` when none was found. Never a guessed path: the id must match `[A-Za-z0-9._-]{4,}` and the file must exist under one of Pi's session roots. |
| `model` | string\|null | The model of the last message that carries a usage block, else the model the last presence record names. |
| `total_tokens` | integer\|null | `usage.totalTokens` of that message — what that turn cost, not how full the context is. `null` when there is no transcript, no such message, or no session id. |
| `context_window` | integer\|null | The role's own presence record (`contextWindow`) when the transcript has one for this session, else the model's `contextWindow` from Pi's catalogue. `null` when neither states it. This is a size, never a divisor for a percentage. |
| `percent` | integer 0–100\|null | The percentage Pi itself wrote in this session's own presence record, or `null`. It is never derived: `total_tokens` divided by a window from the catalogue is a bill, not an occupancy, so no percentage Pi did not state is printed. |
| `detail` | string | The sentence. Without a Pi percentage it says what the number is — `176,283 tokens on the last turn · model demo-model · no percentage stated by Pi for this session` — and names the cache re-read when the usage block carries it above zero: `865,487 tokens on the last turn · 861,184 of them cache re-read · model deepseek-v4.1-flash · no percentage stated by Pi for this session`. With a Pi percentage it is `176,283 tokens on the last turn · model deepseek-v4.1-flash · about 47% of a 1,000,000-token window`. It can also be one of the honest refusals (`no session id in the registry: the tokens are unknown`, `no transcript for session 3f2a91cc: the tokens are unknown`, `no message of the transcript carries a usage block: the tokens are unknown`); `model unknown` and `window 1,000,000 tokens as Pi states it` join the sentence when those are what the transcript says. |
`undeclared` entries have 4 fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `name` | string | The live tab name. |
| `tab_id` | string\|null | Herdr's tab id. |
| `terminal_id` | string\|null | The id of the tab's first terminal. |
| `app` | string\|null | The agent Herdr detected. **`null` is possible here** — a named tab where no agent runs is still undeclared; `init`'s `outside_team` excludes exactly those, so the same idea has different nullability in the two payloads. |

The exclusions are the shared role predicate (setup tab, bare numeric name, the
tab running the command) plus any tab the team already accounts for by id or
name. Empty when there is no space to inspect.

None of the `handoff`, `drift`, `usage` or `undeclared` blocks can fail the
command. A missing handoff, session id, transcript, window or git answer is
stated per role, and the exit code depends only on divergence.

```json
{
  "registry": { "status": "ready", "space_id": "sp01" },
  "space": { "id": "sp01", "name": "career-ops" },
  "roles": [
    {
      "role": "orchestrator",
      "name": "Orquestador",
      "terminal": "t-01",
      "state": "alive",
      "detail": "pid 500",
      "session": "3f2a91cc",
      "session_id": "3f2a91cc-7b21-4a8e-9c11-5d0b2a1e77fe",
      "declared": true,
      "handoff": {
        "present": true,
        "path": "/home/ana/projects/career-ops/.torcha/handoffs/…/20261125T101500Z-22222222.json",
        "handoff_id": "22222222-2222-4222-8222-222222222222",
        "status": "prepared",
        "created_at": "2026-11-25T10:15:00+00:00",
        "age_seconds": 7200,
        "age": "2h ago",
        "head": "8eff889a1c2b3d4e5f60718293a4b5c6d7e8f901",
        "branch": "main",
        "detail": "2h ago · head 8eff889 · prepared"
      },
      "drift": {
        "head": "3c1d0e9f8a7b6c5d4e3f2a1b0c9d8e7f6a5b4c3d",
        "commits": 2,
        "ancestor": true,
        "dirty": true,
        "dirty_files": 1,
        "detail": "2 commit(s) since that head · 1 uncommitted file(s)"
      },
      "usage": {
        "session_id": "3f2a91cc-7b21-4a8e-9c11-5d0b2a1e77fe",
        "transcript": "/home/ana/.pi/agent/sessions/career-ops/2026-11-25T08-00-00-3f2a91cc.jsonl",
        "model": "demo-model",
        "total_tokens": 176283,
        "context_window": 200000,
        "percent": null,
        "detail": "176,283 tokens on the last turn · model demo-model · no percentage stated by Pi for this session"
      }
    },
    {
      "role": "auditor",
      "name": "Auditor",
      "terminal": null,
      "state": "not adopted",
      "detail": "no tab in the registry",
      "session": null,
      "session_id": null,
      "declared": true,
      "handoff": {
        "present": false,
        "path": null,
        "handoff_id": null,
        "status": null,
        "created_at": null,
        "age_seconds": null,
        "age": null,
        "head": null,
        "branch": null,
        "detail": "no handoff: nothing to compare"
      },
      "drift": {
        "head": "3c1d0e9f8a7b6c5d4e3f2a1b0c9d8e7f6a5b4c3d",
        "commits": null,
        "ancestor": null,
        "dirty": true,
        "dirty_files": 1,
        "detail": "nothing to compare: there is no handoff"
      },
      "usage": {
        "session_id": null,
        "transcript": null,
        "model": null,
        "total_tokens": null,
        "context_window": null,
        "percent": null,
        "detail": "no session id in the registry: the tokens are unknown"
      }
    }
  ],
  "undeclared": [
    { "name": "Coach", "tab_id": "tb-06", "terminal_id": "t-06", "app": "pi" }
  ],
  "summary": { "total": 1, "declared": 2, "adopted": 1, "alive": 1, "diverged": true }
}
```

`diverged` is `true` in that example because `auditor` is declared and never
adopted, and the exit code is 1 with it. A source that cannot be read is not in
this payload at all: `load_registry()`, `herdr-app ls` or an `agents.json` the
loader rejects raises, `cli.main()` writes `[torcha] ERROR: <reason>` to stderr,
stdout stays empty and the exit code is 1. A project with **no** `agents.json` is
not a refusal: `declared` and `adopted` are `null`, every role in `roles` has
`declared: null`, and the registry is reported alone.

## `torcha doctor --json`

2 top-level fields. It only reports; it never fixes.

| Field | Type | Meaning |
| --- | --- | --- |
| `checks` | array of object | Exactly 13 entries, always in this order and always all present: `python`, `git`, `repository`, `herdr-app`, `hc`, `herdr-core`, `config`, `pi`, `credentials`, `memory`, `bootstrap`, `registry`, `permissions`. |
| `summary` | object | 3 fields: `total` (integer, always 13), `failures` (array of string — the **names** of the checks whose state is `fail`) and `warnings` (array of string — the names whose state is `warn`). |

Each `checks` entry has 3 fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `name` | string | The check's name, from the list above. |
| `state` | string | `ok`, `warn` or `fail`. Only `fail` affects the exit code. |
| `detail` | string | What the check found, always a string: a path (`/usr/bin/git`), a version line, a count (`4 tab(s), bootstrap=greet, pi=pi`), or the reason (`not on PATH`, `there is no registry; run 'torcha init'`, `state 'initializing'`). Never null, but never guaranteed to be prose either. |

The states that matter to a driver:

- `git` and `hc` report only whether the binary is on `PATH`; `herdr-app` also
  reports the output of `herdr-app --version`.
- `herdr-core` runs `hc ls` and fails when it does not answer.
- `config` is `warn` — not `fail` — when there is no `agents.json` at all, since
  `init` creates one; it is `fail` when the file exists and the loader rejects it,
  and its `detail` is then the loader's message.
- `credentials` is `warn` when no stored provider answers as ready, and
  `permissions` is `fail` when the runtime directory is not writable.
- `memory` is a finding, never a failure: it reports whether the MCP file Pi
  reads declares the memory tools the team's prompts ask for, not whether the
  daemon answers.
- `bootstrap` is a finding, never a failure: it compares the files `pi` reads
  against `pi.bootstrap` and lists the disagreements.

```json
{
  "checks": [
    { "name": "python", "state": "ok", "detail": "3.12.4 (requires >=3.10)" },
    { "name": "git", "state": "ok", "detail": "/usr/bin/git" },
    { "name": "repository", "state": "ok", "detail": "/home/ana/projects/career-ops" },
    { "name": "herdr-app", "state": "ok", "detail": "0.9.1 (/usr/local/bin/herdr-app)" },
    { "name": "hc", "state": "ok", "detail": "/usr/local/bin/hc" },
    { "name": "herdr-core", "state": "ok", "detail": "4 live terminal(s)" },
    { "name": "config", "state": "ok", "detail": "4 tab(s), bootstrap=greet, pi=pi" },
    { "name": "pi", "state": "ok", "detail": "/usr/local/bin/pi" },
    { "name": "credentials", "state": "warn", "detail": "no stored credential in /home/ana/.pi/agent/auth.json: run 'pi auth login <provider>'" },
    { "name": "memory", "state": "ok", "detail": "Pi has the memory tools: /home/ana/.pi/agent/mcp.json names 'engram'" },
    { "name": "bootstrap", "state": "ok", "detail": "4 file(s) match bootstrap=greet" },
    { "name": "registry", "state": "ok", "detail": "ready, space sp01" },
    { "name": "permissions", "state": "ok", "detail": "/home/ana/projects/career-ops/.torcha" }
  ],
  "summary": {
    "total": 13,
    "failures": [],
    "warnings": ["credentials"]
  }
}
```

## `torcha inspect --json`

The model the inspection page renders, printed instead of served: the team, each
role's system prompt in both modes and its whole handoff history. `--json` never
binds a socket, so this is the same data a browser would show at the moment it
was asked for.

9 top-level fields, always all 9.

| Field | Type | Meaning |
| --- | --- | --- |
| `schema` | integer | The shape of the model. Always `1`: a surface that changes the payload adds one, never renames a field. |
| `generated_at` | string | When the model was read, ISO-8601 in UTC to the second: `2026-12-08T00:08:23+00:00`. |
| `project` | object | 2 fields: `name` (string) and `path` (string, the absolute project root). The one project the surface reads; there is no cross-project index. |
| `config` | object | What `agents.json` declares, as the loader normalised it: `path` (string, the file, relative when it is inside the project), `schema` (integer, always `1`), `max_tabs` (integer), `max_handoffs` (integer) and `pi` (object with `executable`, a string, and `bootstrap`, one of `greet`, `recover` or `none`). |
| `registry` | object | 5 fields: `present` (boolean), `error` (string\|null, why it could not be read), `status` (string\|null, the registry's own status, `ready` when it is), `updated_at` (string\|null) and `space_id` (string\|null). With no registry at all, `present` is `false`, `error` is the reason and the other three are `null`. |
| `live` | object | 2 fields: `available` (boolean, whether `herdr-app ls` answered) and `error` (string\|null, why it did not). With no registry at all, `error` is exactly `there is no registry to compare against`. |
| `repository` | object | 4 fields: `head` (string\|null, `null` when git reports no commit), `branch` (string\|null, `unknown` when git could not name one), `status_summary` (string\|null, `clean tree` or `<n> file(s) uncommitted`) and `error` (string\|null, the reason git could not be run at all, which makes the other three `null`). |
| `roles` | array of object | One entry per tab declared in `agents.json`, in declaration order — at least one, because a file whose `tabs` is empty or not a list is rejected before the payload is printed. |
| `summary` | object | 5 fields: `roles` (integer), `alive` (integer), `diverged` (boolean, whether any role is `missing` or `moved`), `handoffs` (integer, every role's documents added up) and `roles_with_handoffs` (integer). None of them is ever null: an unreadable workspace makes roles `unknown`, it does not make a count disappear. |

Each `roles` entry has 9 fields.

| Field | Type | Meaning |
| --- | --- | --- |
| `key` | string | The key in `agents.json`. |
| `name` | string | The name in `agents.json`. |
| `role` | string | The role's sentence, trimmed. The loader falls back to the role's `name` when the file declares none. |
| `instructions` | string | The per-role instructions as one block, `""` when the file declares none. |
| `state` | string | `alive`, `down`, `missing`, `moved`, `not adopted` or `unknown`. The first four are the verdict `role_state` gives, the same one `status` rules on, so the two commands cannot disagree. `not adopted` is the role having no entry in the registry at all, the state `status` also reports, and `unknown` is the verdict that could not be given, with the reason in `detail`. |
| `detail` | string | The sentence behind the state: `pid 500`, `no agent (shell)`, `the tab no longer exists`, `the session changed: <recorded> → <running>`, `no tab in the registry` — and for `unknown`, whatever could not be read: `live.error`'s sentence when the workspace itself failed, or `the foreground process could not be read`. |
| `registry` | object | The recorded entry: 6 fields — `name`, `tab_id`, `terminal_id`, `pane_id` and `session_id` (strings or `null`) and `pid` (integer or `null`). It is `{}`, an empty object, when the role has no entry, which is exactly the case `state` calls `not adopted`. |
| `prompt` | object | 7 fields, below: the prompt `pi` reads as its first message. |
| `handoffs` | object | 4 fields, below: the role's whole history. |

Each `prompt` has 7 fields. Both modes are rendered here by the same
`bootstrap_text` `torcha init` writes the file with, so the page never shows a
prompt `pi` could not be given.

| Field | Type | Meaning |
| --- | --- | --- |
| `configured_mode` | string | What `pi.bootstrap` configures: `greet`, `recover` or `none` (no session is launched, so nothing is compared). |
| `path` | string | The file `pi` reads: `.torcha/bootstrap/<key>.md`, relative when it is inside the project. |
| `exists` | boolean | Whether that file was read as text just now. |
| `read_error` | string\|null | Why an existing file could not be read (`exists` then says `false`); `null` otherwise, including for a file that is simply not there. |
| `on_disk_mode` | string\|null | Which rendered prompt the file holds, compared character for character: `greet`, `recover`, or `null` when the file does not exist or holds neither. It never says `none`: that mode renders no prompt. |
| `drift` | string\|null | The sentence `bootstrap_disagreement` gives — the one `torcha start` refuses the launch on, not a second rule about it — comparing the file with the mode that role expects: the mode its registry entry records when `handoff run --swap` rendered the file, otherwise `pi.bootstrap`. The sentences are `the bootstrap file <path> does not exist`, `the bootstrap file <path> cannot be read: <reason>`, `the bootstrap file <path> holds the 'greet' prompt, but agents.json configures the 'recover' mode`, `the bootstrap file <path> holds neither the 'greet' nor the 'recover' prompt, but agents.json configures the 'recover' mode`, and — for a role whose swap-recorded `recover` is the truth — `the bootstrap file <path> holds the 'greet' prompt, but the registry records the 'recover' mode for it`. `null` when the file holds the mode that role expects, including the `recover` a swap rendered on purpose, and `null` whenever `configured_mode` is `none`. |
| `modes` | object | 2 fields, `greet` and `recover`, always both, each the full text of that prompt as one string. They are rendered even when `configured_mode` is `none`, so a human can read what a mode would say before choosing it. |

Each `handoffs` has 4 fields.

| Field | Type | Meaning |
| --- | --- | --- |
| `total` | integer | How many documents the role has, at any depth under `.torcha/handoffs/<key>/`. |
| `counts` | object | 4 fields, always all four: `prepared`, `consumed` and `superseded` (integers) and `other`, which counts a document whose `status` is missing, unreadable or none of those three. |
| `documents` | array of object | Every document, newest first by the order `handoff_recency` decides — the order `status` reads the newest handoff with, so the two agree about which one is last. |
| `newest` | object\|null | The first entry of `documents`, or `null` when there is none: the same object, never a summary of it. |

Each document has 25 fields, always all 25; a field the run could not learn is
`null`. It is a document read from disk and reported as it is, so an invalid one
is still visible instead of hidden.

| Field | Type | Meaning |
| --- | --- | --- |
| `file` | string | The document's path, relative to the project. |
| `author` | string | The directory the document sits in — the layout's way of naming an author. |
| `readable` | boolean | Whether it could be read as JSON at all. |
| `error` | string\|null | Why it could not, in `load_handoff`'s words; `null` when it could. |
| `handoff_id`, `status`, `project`, `agent_id`, `role_text`, `author_field`, `created_at`, `source_pi_session_id`, `objective`, `current_state` | string\|null | The document's own fields, trimmed, `null` when missing, blank or not a string. `role_text` is its `role` and `author_field` its `author`: the subdirectory name is what this object calls `author`, so the two that come from the file are named apart. `status` is not validated here — it is reported as written, and counted as `other` when it is not one of the three. |
| `completed`, `in_progress`, `next_actions`, `decisions`, `blockers`, `engram_refs` | array of string | The document's lists with anything that is not a string dropped, `[]` when the list is missing. |
| `files_touched` | array of object | The document's own entries, unchanged; `[]` when missing. |
| `validation`, `git` | object | The document's own blocks, unchanged; `{}` when missing or not an object. |
| `age_seconds` | integer\|null | How old the document is: from its `created_at` when that parses, otherwise from the file's mtime; `null` when neither can be read. |
| `age` | string | `age_seconds` as a human reads it — `45s ago`, `12m ago`, `5h ago`, `12d ago` — or exactly `age unknown`. |

```json
{
  "schema": 1,
  "generated_at": "2026-12-08T00:08:23+00:00",
  "project": { "name": "career-ops", "path": "/home/ana/projects/career-ops" },
  "config": {
    "path": ".torcha/agents.json",
    "schema": 1,
    "max_tabs": 10,
    "max_handoffs": 5,
    "pi": { "executable": "pi", "bootstrap": "greet" }
  },
  "registry": {
    "present": true,
    "error": null,
    "status": "ready",
    "updated_at": "2026-11-25T09:40:12+00:00",
    "space_id": "sp01"
  },
  "live": { "available": true, "error": null },
  "repository": {
    "head": "8eff889a1c2b3d4e5f60718293a4b5c6d7e8f901",
    "branch": "main",
    "status_summary": "clean tree",
    "error": null
  },
  "roles": [
    {
      "key": "orchestrator",
      "name": "Orquestador",
      "role": "Coordina el equipo.",
      "instructions": "- Reparte el trabajo.",
      "state": "alive",
      "detail": "pid 500",
      "registry": {
        "name": "Orquestador",
        "tab_id": "tb1",
        "terminal_id": "t1",
        "pane_id": "p1",
        "pid": 500,
        "session_id": "3f2a91cc-7b21-4a8e-9c11-5d0b2a1e77fe"
      },
      "prompt": {
        "configured_mode": "greet",
        "path": ".torcha/bootstrap/orchestrator.md",
        "exists": true,
        "read_error": null,
        "on_disk_mode": "greet",
        "drift": null,
        "modes": {
          "greet": "# Torcha bootstrap — Orquestador\n\nYou are **Orquestador** …",
          "recover": "# Torcha bootstrap — Orquestador\n\nYou are **Orquestador** …"
        }
      },
      "handoffs": {
        "total": 1,
        "counts": { "prepared": 1, "consumed": 0, "superseded": 0, "other": 0 },
        "documents": [
          {
            "file": ".torcha/handoffs/orchestrator/ana/20261125T080000Z-3f2a91cc.json",
            "author": "ana",
            "readable": true,
            "error": null,
            "handoff_id": "3f2b1c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
            "status": "prepared",
            "project": "career-ops",
            "agent_id": "orchestrator",
            "role_text": "Coordina el equipo.",
            "author_field": "ana@example.com",
            "created_at": "2026-11-25T08:00:00+01:00",
            "source_pi_session_id": "3f2a91cc-7b21-4a8e-9c11-5d0b2a1e77fe",
            "objective": "Cerrar el formato del handoff.",
            "current_state": "Módulo escrito, tests pendientes.",
            "completed": ["escrito handoff.py"],
            "in_progress": ["tests"],
            "next_actions": ["pasar la suite"],
            "decisions": ["el handoff es JSON"],
            "blockers": [],
            "files_touched": [
              { "path": "src/torcha/handoff.py", "reason": "módulo nuevo" }
            ],
            "validation": { "commands_run": ["pytest"], "results": ["77 passed"] },
            "git": {
              "branch": "main",
              "head": "8eff889a1c2b3d4e5f60718293a4b5c6d7e8f901",
              "status_summary": "clean tree"
            },
            "engram_refs": ["career-ops/handoff/orchestrator"],
            "age_seconds": 1098503,
            "age": "12d ago"
          }
        ],
        "newest": { "file": ".torcha/handoffs/orchestrator/ana/20261125T080000Z-3f2a91cc.json", "author": "ana", "readable": true, "error": null, "handoff_id": "3f2b1c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d", "status": "prepared", "project": "career-ops", "agent_id": "orchestrator", "role_text": "Coordina el equipo.", "author_field": "ana@example.com", "created_at": "2026-11-25T08:00:00+01:00", "source_pi_session_id": "3f2a91cc-7b21-4a8e-9c11-5d0b2a1e77fe", "objective": "Cerrar el formato del handoff.", "current_state": "Módulo escrito, tests pendientes.", "completed": ["escrito handoff.py"], "in_progress": ["tests"], "next_actions": ["pasar la suite"], "decisions": ["el handoff es JSON"], "blockers": [], "files_touched": [{ "path": "src/torcha/handoff.py", "reason": "módulo nuevo" }], "validation": { "commands_run": ["pytest"], "results": ["77 passed"] }, "git": { "branch": "main", "head": "8eff889a1c2b3d4e5f60718293a4b5c6d7e8f901", "status_summary": "clean tree" }, "engram_refs": ["career-ops/handoff/orchestrator"], "age_seconds": 1098503, "age": "12d ago" }
      }
    },
    {
      "key": "auditor",
      "name": "Auditor",
      "role": "Revisa lo implementado.",
      "instructions": "- Revisa y reporta.",
      "state": "not adopted",
      "detail": "no tab in the registry",
      "registry": {},
      "prompt": {
        "configured_mode": "greet",
        "path": ".torcha/bootstrap/auditor.md",
        "exists": false,
        "read_error": null,
        "on_disk_mode": null,
        "drift": "the bootstrap file .torcha/bootstrap/auditor.md does not exist",
        "modes": {
          "greet": "# Torcha bootstrap — Auditor\n\nYou are **Auditor** …",
          "recover": "# Torcha bootstrap — Auditor\n\nYou are **Auditor** …"
        }
      },
      "handoffs": {
        "total": 0,
        "counts": { "prepared": 0, "consumed": 0, "superseded": 0, "other": 0 },
        "documents": [],
        "newest": null
      }
    }
  ],
  "summary": { "roles": 2, "alive": 1, "diverged": false, "handoffs": 1, "roles_with_handoffs": 1 }
}
```

The `…` in `prompt.modes` stands for the rest of the rendered prompt, which is
the whole bootstrap text `pi` is given; the `newest` above is the same document
as `documents[0]`, abbreviated here for width and never by torcha.

Nothing in this payload is a refusal except one: a project with no readable
`agents.json`. Everything else degrades and is still printed — no registry makes
`registry.present` `false` and every role `not adopted`, an unreadable workspace
makes the adopted ones `unknown` with `live.error`'s reason, and a handoff that
is not JSON is one `documents[]` entry with `readable: false` and its `error`.
The model is built before anything else happens, so this is the one payload that
is printed whenever it exists at all; without an `agents.json` there is nothing
to build, stderr carries `[torcha] ERROR: <reason>`, the exit code is 1 and
stdout stays empty.

## `torcha init --list-templates --json`

1 top-level field: `templates`, an array of the bundled teams, sorted by file
name, skipping any file that is not a JSON object with a `tabs` list.

| Field | Type | Meaning |
| --- | --- | --- |
| `name` | string | The template's `name`, or the file stem when it states none. |
| `description` | string | The template's `description`; an empty string when it has none. |
| `tabs` | integer | How many tabs the template declares. A **count**, not a list — unlike `proposed.tabs` in `init --discover`. |
| `path` | string | Absolute path of the template file inside the installed package. |

```json
{
  "templates": [
    {
      "name": "software-team",
      "description": "Four roles for a project where one person coordinates, one writes, one measures and one judges.",
      "tabs": 4,
      "path": "/home/ana/.local/share/uv/tools/torcha/lib/python3.12/site-packages/torcha/templates/software-team.json"
    }
  ]
}
```

When no template was found there is no payload: a note on stderr and exit code 1.

## `torcha snapshot --json`

3 top-level fields, always all three, and they are **exactly the file that was
written** — `$XDG_STATE_HOME/torcha/snapshot.json`, or
`~/.local/state/torcha/snapshot.json` when that variable is unset. Nothing was
read back from disk to build the object, so what stdout prints is what the next
reader of the file gets. A `saved.json` written by 0.6.3 is still read by
`restore`, but nothing writes that name again.

| Field | Type | Meaning |
| --- | --- | --- |
| `written_at` | string | When the snapshot was written, ISO-8601 in UTC (`datetime.now(timezone.utc).isoformat()`), the same clock `registry.json`'s `updated_at` uses. |
| `machine` | string | The hostname that wrote it (`socket.gethostname()`). A snapshot comes from one machine, and a pin that died and was recreated is a different terminal even under the same address. |
| `entries` | array of object | One entry per pinned terminal, in the order `hc ls --label herdr.pinned=1 --json` reported them. |

Each entry has six fields, always all six; `role` and `session_id` are `null`
together when the terminal is nobody's role, and are never guessed.

| Field | Type | Meaning |
| --- | --- | --- |
| `address` | string | herdr-core's address of the terminal — the thing a terminal is addressed by, and the only field `restore` could launch on. Never null. |
| `cwd` | string or null | The directory the terminal's foreground is in, as herdr-core reports it. A terminal with no foreground reports `null`. |
| `agent` | string or null | What herdr-core calls the program in the terminal (`pi`, `bash`). It **is not** the role: an agent in a pinned terminal that is nobody's registry entry stays a terminal. |
| `where` | string or null | herdr-core's human locator for the terminal (`<space> / <tab>`), kept because it is what the human recognises, never parsed. |
| `role` | string or null | The role **key** whose registry entry in that `cwd`'s project records this exact `terminal_id`. `null` when the `cwd` is not a torcha project, or no entry of its registry names this terminal. |
| `session_id` | string or null | The `session_id` of that same registry entry; `null` when the entry recorded none. Never a session id read from the terminal's argv. |

The per-terminal narration of a human run — `role worker_1 of project other,
session 1111…` and `terminal only: not a torcha project` — goes to stderr under
`--json`, as does the final `N pinned terminal(s) written to <path>` line, so
stdout holds the object and nothing else.

**The asks are not in the object.** After the file is written, `snapshot --memory`
asks the pinned agents of torcha projects to write their session memory to
Engram, and narrates each outcome — `asked worker_1 of other`, `not asked: the agent is
working`, `not asked: no agent in the foreground`, `ask failed: herdr-core did
not accept the send` — on stderr, never in the payload. The file is written
before the first ask, so there is no field that could report one, and no field
claims an agent wrote anything: what an agent writes to Engram cannot be
verified from outside. Without `--memory` the run writes exactly the same object
and asks nobody. A refused send does not remove the snapshot, and it is the only `snapshot`
failure that leaves a file behind: the exit code is 1 and the object is printed.

```json
{
  "written_at": "2026-12-03T09:15:42.117000+00:00",
  "machine": "ana-laptop",
  "entries": [
    {
      "address": "t1q",
      "cwd": "/home/ana/projects/career-ops",
      "agent": "pi",
      "where": "career-ops / Coach",
      "role": "orchestrator",
      "session_id": "01a1f453-0174-7369-9a50-74009be0c4b9"
    },
    {
      "address": "t2b",
      "cwd": "/home/ana/notes",
      "agent": "bash",
      "where": "notes / shell",
      "role": null,
      "session_id": null
    }
  ]
}
```

An answer with no pinned terminals, `hc` missing from `PATH`, and a
`hc ls --label herdr.pinned=1 --json` that failed or answered something that is
not a list of terminals are all failures with **no payload**: stderr carries
`[torcha] ERROR: <reason>`, the exit code is 1, and no file is written — an
empty snapshot would be read as "there was nothing pinned" later.

## `torcha restore --json`

4 top-level fields, always all four. `restore` reports what it did with every
entry of the snapshot, so the object is the report and not a summary of a file:
the payload is printed whichever way the run went, and the exit code (1 when an
entry that had a conversation was not brought back) is the verdict.

| Field | Type | Meaning |
| --- | --- | --- |
| `dry_run` | boolean | The flag that was given. When it is `true`, nothing was created, closed or written, and each entry says what the run *would* do. |
| `snapshot` | object | The two facts of the file that was read: `written_at` (ISO-8601 string or `null`) and `machine` (hostname string or `null`). Both come from the snapshot, never from the clock of this run. |
| `entries` | array of object | One entry per snapshot entry, in the order the snapshot stored them. |
| `summary` | object | `restored`, `already_running`, `skipped` and `not_restored`, all integers. `not_restored` is the count that decides the exit code: entries that had a role and a session and are not back. An entry with nothing to restore (a plain terminal) is `skipped` and is **not** counted there. In a `--dry-run` the three outcome counts are the plan's, and `not_restored` is what the real run would exit 1 over. |

Each entry has nine fields, always all nine; a field the run could not learn is
`null`.

| Field | Type | Meaning |
| --- | --- | --- |
| `address` | string or null | The terminal address the snapshot recorded. `null` only when the entry was not an object. |
| `project` | string or null | The directory name of the project the entry belongs to, as the project was re-pointed: `null` for an entry with nothing to restore. |
| `role` | string or null | The role **key** the entry was stored as. |
| `session_id` | string or null | The session the entry restores. For a `restored` entry it is the snapshot's id, which is also what the registry now records: `restore` never mints one. |
| `outcome` | string | One of `restored`, `already running`, `skipped`. The three the human lines use. |
| `reason` | string or null | The sentence after `skipped:` when `outcome` is `skipped`; `null` otherwise. This is the text the human line carries, so a script never has to parse the line. One of the reasons is `the recorded session is not in Pi's store: <id>`: the entry had a role and a conversation, but Pi's store no longer holds that transcript, so launching would start an empty conversation under that id. An entry skipped for it is counted in `not_restored`, and the id appears in `session_id` unchanged — `restore` never mints one. |
| `performed` | boolean | Whether this entry changed something: `true` only for a `restored` entry of a real run. A `--dry-run` reports `false` everywhere, and `already running` is `false` because nothing was touched. |
| `tab_id` | string or null | The tab the role ends up in: the new one when it was created, the recorded one when it was `already running`. `null` when the tab is unknown. |
| `terminal_id` | string or null | The terminal inside that tab, from `herdr-app ls`, never from the echo of `tab.new`. |

The per-entry narration (`restored coach of gba-server (session 01a1f453-…)`,
`skipped: /home/ana/old-proj is gone`) and the staleness warnings go to stderr
under `--json`, so stdout holds the object and nothing else. A snapshot found
under the 0.6.3 name `saved.json` is read the same way, and the line naming that
file also goes to stderr.

```json
{
  "dry_run": false,
  "snapshot": {
    "written_at": "2026-12-03T09:15:42.117000+00:00",
    "machine": "ana-laptop"
  },
  "entries": [
    {
      "address": "t1q",
      "project": "career-ops",
      "role": "orchestrator",
      "session_id": "01a1f453-0174-7369-9a50-74009be0c4b9",
      "outcome": "restored",
      "reason": null,
      "performed": true,
      "tab_id": "tb12",
      "terminal_id": "t12"
    },
    {
      "address": "t2b",
      "project": null,
      "role": null,
      "session_id": null,
      "outcome": "skipped",
      "reason": "saved as a plain terminal, nothing to restore",
      "performed": false,
      "tab_id": null,
      "terminal_id": null
    }
  ],
  "summary": {
    "restored": 1,
    "already_running": 0,
    "skipped": 1,
    "not_restored": 0
  }
}
```

A snapshot that does not exist, is not JSON, or has no `entries` list is a
`TorchaError` before the first entry: stderr carries `[torcha] ERROR: <reason>`,
the exit code is 1 and **nothing** reaches stdout — an empty payload would be
read as "there was nothing to restore".

## `torcha handoff validate --json`

3 top-level fields, always all three.

| Field | Type | Meaning |
| --- | --- | --- |
| `valid` | boolean | `not problems`: the exact negation of a non-empty `problems`. |
| `problems` | array of string | Every problem found, as an English sentence. Empty means valid, and validity is also exit code 0. |
| `path` | string | The path **exactly as given on the command line**, not resolved and not normalised. `docs/x.json` stays `docs/x.json`. |

`problems` is filled in validation order — `schema_version`, the required
non-empty strings, `handoff_id` as a UUID, `created_at` as ISO-8601, `author`
when present, `status` in the allowed set, the required string lists,
`files_touched` objects with a `path` and a `reason`, `validation.commands_run`
and `validation.results`, the `git` object with `branch`, `head` and
`status_summary` and a `head` that is a 40- or 64-character sha, then `project`
and `agent_id` when they can be compared, then the credential-looking values —
with the `--check-head` problem appended last: `the repository moved since the
handoff: <recorded> → <current>`. A document with several bad fields yields
several sentences, and nothing deduplicates them.

Two checks can be weaker than `valid: true` suggests, and both are deliberate:

- **`--check-head` could not run.** When the current commit cannot be read, the
  command writes `could not read the current commit: git.head was not checked`
  to **stderr** and adds **no** problem. `valid` is then `true` and the head was
  never compared.
- **The `project` check was skipped.** A file outside the project directory is
  validated without comparing `project` at all, because comparing it against the
  current directory would invent an error. `valid: true` then says nothing about
  which project the document belongs to.

Without `--check-head` the recorded `git.head` is only checked for shape, never
against the repository, and no check ever compares `source_pi_session_id` with a
live session. `status` is only checked for membership in
`prepared`/`consumed`/`superseded`.

```json
{
  "valid": false,
  "problems": [
    "'objective' is missing or is not a non-empty string",
    "'files_touched[0].reason' is missing",
    "the repository moved since the handoff: 8eff889a1c2b3d4e5f60718293a4b5c6d7e8f901 → 3c1d0e9f8a7b6c5d4e3f2a1b0c9d8e7f6a5b4c3d"
  ],
  "path": "./relief-handoff.json"
}
```

The `path` in that example is a caller's argument echoed back, not a shape
torcha chose: `torcha handoff validate ./relief-handoff.json` reports exactly
that string. Likewise the `…` in `status`'s example above stands for wherever
torcha currently keeps documents; where they live is not part of this contract,
only the field that names one.

A file that cannot be read at all — missing, not JSON, or not an object — is not
a payload: stderr carries `[torcha] ERROR: The handoff does not exist: <path>`,
`Could not read <path>: <reason>` or `The handoff is not a JSON object: <path>`,
and the exit code is 1.

## Hazards when consuming more than one payload

These are real disagreements between payloads that emit overlapping data. They
are stated rather than smoothed over, because a consumer that assumes symmetry
will misread a field silently.

**The role identifier has two names.** `status.roles[].role` and
`live.tabs[].role` of `init --discover` both hold the same kind of value — a role
key — under two different names, and `init` calls it
`outside_team[].suggested_role.key`.
`status` reads both the declaration and the registry, so a role key it reports is
the same key the discovery proposes.

**`role` means two different things inside one `init --discover --json` payload.**
`live.tabs[].role` is a candidate **key** (`orchestrator`, `coach`), while
`candidates[].role` and `proposed.tabs[].role` are the role's **description
text**. A tab and a candidate that agree about the role therefore do not share a
`role` value.

**`head` is two different commits in `status --json`.** `drift.head` is the
repository's HEAD now; `handoff.head` is what the agent recorded before. They are
the same field name at different depths with opposite meanings, and swapping them
inverts every reading of drift.

**`name` and session fields are not what their names suggest.**
`init --discover`'s `live.main_session` is a **tab name**, not a session id.
`status.roles[].session` is an eight-character prefix while `session_id` is the
full id, and `usage.session_id` repeats the same id one level down.
`status.roles[].name` comes from the registry, or from `agents.json` for a role
the registry records no tab for; `live.tabs[].name` in `init --discover` comes
from Herdr.
Two sources, one name.

**`state` has two vocabularies.** `status`, `inspect` and `init` share the six
role states (`alive`/`down`/`missing`/`moved`/`not adopted`/`unknown`, one
function in `team.py`); `doctor.checks[].state` uses `ok`/`warn`/`fail` with no
relation to them. Where a role stands in `agents.json` is **not** one of the six:
`status.roles[].declared` carries it, so a role the file dropped is reported
without inventing a seventh state.

**`summary` has two shapes and no shared meaning.** `status.summary` is
`total`/`declared`/`adopted`/`alive`/`diverged`, where `total` counts the roles
the registry records and `declared`/`adopted` count the configuration's;
`doctor.summary` is `total`/`failures`/`warnings` where `total` counts checks and
the other two are arrays of names, not counts. A loop that reads `summary.alive`
or `summary.total` uniformly will produce wrong numbers without erroring.

**No payload reports a read failure in band.** Every command that cannot read a
source raises, and `cli.main()` writes `[torcha] ERROR: <reason>` to stderr with
nothing on stdout; `status` is no exception, and `status.registry` has no `error`
field even when the registry says `partial`. A payload that is printed is a
report, and its exit code is 1 only when the report itself is a divergence.

**`path` is absolute in one payload and verbatim in another.**
`status.roles[].handoff.path` is the path of a file torcha found;
`handoff validate`'s `path` is the argument echoed back unchanged;
`templates[].path` and `candidates[].path` of `init --discover` are absolute
paths inside the package or the project.

**`snapshot.entries[].agent` is not a role, and `role` is not a name.** The `agent`
field is herdr-core's name for the program in the terminal, and a pinned `pi`
that is nobody's registry entry is stored with `role: null`. The `role` field is
a key from that project's `registry.json`, so it matches `status.roles[].role`
— when the project's registry was readable at snapshot time.

**`app` is never null in `init.outside_team` and can be null in
`status.undeclared`.** The two lists answer a similar question — which live tabs
are not in the team — under different inclusion rules: `init` requires an agent,
`status` does not.

**`proposed.pi` is a constant.** `executable` and `bootstrap` are the literals
`"pi"` and `"greet"`, not the project's configured values, so they cannot be used
to learn what a project is configured with. `agents.json` or `doctor --json`'s
`config` detail is where that lives.

## Stability

These shapes are **pre-1.0 and not stable**. The project says so in the README
("Early prototype … Do not expect stability"), and nothing here changes that.
What a consumer can rely on is narrower than the document above:

- A field may be renamed, retyped, given a new meaning, or removed in a **minor**
  version. `CHANGELOG.md` is where such a change is recorded, under the release's
  `Changed` section (the project follows Keep a Changelog and semantic
  versioning). No test enforces that entry, and nothing here may be read as a
  promise that a shape survives a minor release.
- There is no deprecation window, no schema version and no version field in any
  payload — a consumer cannot detect a shape change from the object itself. (The
  files are not payloads: `agents.json` carries `schema` and a handoff carries
  `schema_version`, both read and refused by name when unknown.)
- New fields may appear in a minor version without notice beyond the changelog;
  ignore unknown keys rather than rejecting the object.
- No field here is covered by a test that would fail on a rename. `docs/cli.md`
  has a test that notices an undocumented *parser option*; it reads only that
  file, so it says nothing about this one. Accuracy of this document rests on
  review, not on a check.

Pin the torcha version you generate payloads with, and read `CHANGELOG.md` before
moving that pin.
