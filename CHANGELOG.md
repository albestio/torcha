# Changelog

Notable changes to torcha. The format follows Keep a Changelog and the project
uses semantic versioning.

## [0.9.0] - 2026-12-10

### Added

- `torcha handoff request <role>` asks for a role's relief instead of relieving
  it: by default it opens a new tab of the project's space whose argv is
  `torcha handoff swap <role>` (`--focus false`, the project's own directory) and
  exits 0 naming the tab and the terminal that runs it, so a session can ask for
  its own relief without typing the swap in the tab that is about to be replaced.
  Nothing is identified by a tab name and nothing has to exist beforehand; the
  program is `torcha` from `PATH`, or this interpreter with `-m torcha`.
  `--tab NAME|TERMINAL` reuses a tab that is already open, and only on that path
  is the command typed into it, so only there must the foreground be an
  interactive shell (`hc send` into a Pi would arrive as a prompt). A role the
  registry does not know, a registry with no `space_id`, a relief tab that could
  not be opened, a `--tab` that is not a tab of this space, the role's own tab,
  the terminal running the command, a target that is not a shell and a send
  herdr-core refuses are each refused with exit 1. One role per run: there is no
  `--all`, because two commands pasted into one shell arrive while the first is
  still running.
>>>>>>> e5b2611 (feat: handoff request asks a tab to relieve a role)

## [0.8.1] - 2026-12-10

### Fixed

- The documentation guard could not see the removal its own release made: it
  matched bare `torcha <verb>` lines, and 0.8.0 retired `torcha handoff run`. A
  subcommand list plus an invocation boundary catch it now — `torcha ls` is
  flagged, `torcha ls-foo` is not — and the same line added to the README fails
  the new guard while the old one passed it.
- `docs/json.md` claimed that no payload field was covered by a test that would
  fail on a rename. Twenty-two assertions say otherwise. The page now separates
  the two facts that were being mixed: this document is not checked against the
  code, and some payload fields are pinned by the commands' own tests — pinning
  that protects the code from a careless rename, not a consumer from a deliberate
  one.
=======

## [0.8.0] - 2026-12-09
### Added

- `torcha memory [role]` asks an agent to write to Engram what its session must
  not lose: one prompt naming the duty, the destination, the prohibition (no file
  is to be changed) and the reply (the keys written, one per line). Without a
  role it asks every role of the registry, in registry order, and a role that
  cannot be asked does not stop the rest: the run names it, says how many were
  asked and how many were not, and exits 1. Every send passes the four guards
  `handoff catch-up` already applies — a recorded terminal, the project's own
  configured agent in the foreground, the tab id the registry records, and not
  the terminal running the command — because they are now one primitive
  (`team.send_to_role`) shared by both verbs. `handoff swap` asks for that memory
  before it asks for the handoff, since a swap is the last opportunity of the
  session that is about to die — on every path that asks for a new document. The
  one exception is `swap --use-existing`, which asks for none: no new document is
  requested, the tab closes in the same breath, and waiting for an answer would
  be a second waiting rule, so an ask nobody could answer would only make the
  human believe something was recorded. A refused memory send is a note and never
  an abandoned swap, and no second wait was invented for the memory turn. The
  prompt is the `MEMORY_ASK` that `snapshot --memory` sent, word for word.
- `torcha start` in a terminal draws the team instead of narrating the engine: a
  `torcha start · <project>` header, one row per role it visits — status glyph,
  key, name and what the role is doing now (`pending`, `waiting for Pi · 4s`,
  `already running`, `reopened · resumed <session>`, `failed: …`) — rewritten
  where the last frame was, and the count with its subject as the last line. One
  glyph family, colour as a role and never alone, a `…` cut when the terminal is
  narrower than the sentence, and the reason a role failed written whole after
  the frame closes, where it cannot desynchronise the drawing.
- `--verbose` on `start` asks for that detail back: the engine's trace and the
  per-role lines, in a terminal too, and no frame. The trace and the view cannot
  share one terminal, so the flag chooses between them.

### Changed

- Three help lines say the question instead of listing the sources. `start` —
  "Bring this project's sessions back from its registry. Needs no snapshot";
  `restore` — "Replay the snapshot written earlier, across every project it
  names"; `status` — "Whether the declared team, the registry and Herdr agree".
  The two recovery paths are not duplicates and the one-liners now say which is
  which, in `--help` and in the reference.
- A snapshot entry with no role is `stored in the snapshot as a terminal only,
  nothing to restore` instead of "saved": nothing was preserved as a role, and
  the old word read as if the work had been. The refusal for a missing snapshot
  now also names `torcha start`, the path that needs no file.
### Removed

- `torcha handoff run`, and with it `--swap` as a flag of the group: the intent
  is a verb now. `handoff prepare` writes the document and replaces nothing
  (what `run` did without `--swap`, including its skip of a role that already
  has a valid prepared document unless `--force`); `handoff swap` asks for a new
  document and replaces the session with it (what `run --swap` did). No alias
  and no grace period — `handoff run` exits 2 — and there is no short form
  either: the group keeps its subcommands and a role is named after the one that
  says what happens to it. `validate` and `catch-up` are untouched. `--force` is
  a flag of `prepare`, which is the only intent it changes.
- `--use-existing` as a flag of the group. It is a flag of `swap` now, where it
  is legal on its own: it used to demand `--swap` beside it, and without one
  there was no session to replace. On that path no memory is asked, because the
  tab closes in the same breath and waiting for an answer would be a second
  waiting rule.
- `snapshot --memory`. `torcha snapshot` writes `snapshot.json` and nothing more:
  a command that writes one file outside every project does not type into the
  terminals it recorded. No alias and no grace period — the flag exits 2 — and
  asking an agent for its memory is `torcha memory`.
- Four symbols that no code called, all of them from the first import:
  `live.CODING_AGENTS`, `live.active_named`, `project.norm_path` and
  `team.RoleState.NAMES`. `LiveTab.claims_agent` and the project paths resolved
  where they are used had superseded them; leaving them made "is this used?"
  a question with a misleading answer.
- `inspect_page.render_index` no longer takes a `token` it never read: an
  argument that advertises a protection the index page does not provide is worse
  than none, because a caller passes it believing something is guarded.

### Fixed

- `torcha start` refuses to draw a frame its window cannot hold: the redraw moves
  the cursor up by the last frame's height, so a roster taller than the terminal
  pushed the list up the screen instead of filling it in place. Such a run prints
  the lines, like a pipe, with no flag to remember, and the decision is made from
  the terminal's height once the roster is known.
- The summary of `torcha start` no longer reports a role it never launched as
  "already running". A role with `pi.bootstrap: none` settled as `skipped` and was
  counted in the bucket that means "up"; the run now appends `, N skipped`, so a
  role that is not running is not counted as running.

- The notice a handoff run sent the orchestrator said
  `<role> handed off: read <path> and continue from there` while that agent was
  still alive in its tab, so the premise of the notice was false. `handoff
  prepare` now says what is true — the document is on disk and the session still
  holds the role — and only `handoff swap`, which really does replace the tab,
  says a role handed off.
- `torcha start` with no role says so: its `--help` line read "Start only this
  role", while a bare run visits every role the registry knows. The summary line
  names its subject too — `the team: 5 started, 0 already running, 0 with
  problems`, or `role '<key>': …` when one role was asked for.
- `torcha start` on a project whose registry holds no role is a refusal with a
  way out. It used to print `0 started, 0 already running, 0 with problems` and
  exit 0, or blame the space for a registry that holds nothing; now it says to
  run `torcha init` and exits 1. A count of zero reads as success, and nothing
  had been adopted.
- Several role tabs holding nothing but a shell come back in one bare `torcha
  start`: each tab is closed and reopened on the session its registry entry
  records, with no flag. That behaviour was correct and measured in the field on
  five roles, but no test held it, so a single-role run was the only shape the
  suite knew.

## [0.7.0] - 2026-12-09

### Added

- `torcha inspect` serves one project's team on `http://127.0.0.1:8756`: the
  declared roles, each role's system prompt in both modes (`greet` and
  `recover`) with the file `pi` reads and the drift `start` refuses on, its live
  state and the whole handoff history — every document at any depth, newest
  first, with its author, its status and its age. It is read-only except for the
  two actions that repair a role, Launch and Recover, which run `torcha start`
  and `torcha handoff catch-up` behind the token of that run, which only the
  page this
  surface served carries. The socket is bound to `127.0.0.1` and nothing
  else, a request addressed to another host is refused, and a role whose tab is
  the tab the surface runs in refuses both actions. No new dependency: it is
  `http.server`, `html`, `urllib.parse` and `secrets`. `--json` prints the same
  model without binding a port.
- `torcha init --migrate` runs what `torcha migrate` ran: it copies
  `.agentorch/` to `.torcha/`, verifies the copy byte by byte, reads the
  configuration and the registry back through the loaders of the rest of the
  tool, raises the project's schema one version at a time and leaves the
  original in place. The same lines, the same refusals, the same exit codes.
  It is a flag because `init` is now the only thing that may run on a project
  whose data still lives in the old directory, and the sentence that refuses
  that layout has to name something that exists. Nothing else `init` does
  happens on this path: no git check, no `herdr-app`, no interview, no tab.
- `torcha init --discover` runs what `torcha discover` ran: it reports what the
  project declares and, with `--live`, what the workspace runs, then prints a
  proposed `agents.json`. It is a flag because the report is the first thing a
  human wants from `init` and nothing else `init` does may stand in front of it:
  the run returns before git, before `.torcha/.gitignore`, before the space and
  before the interview, and it writes nothing at all. `--live` keeps its
  meaning — the live tabs feed the proposal instead of the files — and without
  `--discover` it is refused, because a modifier with no report to modify would
  be silently ignored.
- `torcha init --template NAME` writes the team of a bundled template when there
  is no `agents.json` yet, and goes on to reconcile the workspace with it. A
  template is data: its `tabs` are what the file carries, verbatim, which is the
  rule the setup interview already followed. No interview is opened, because the
  team is decided. An unknown name is refused with the list of names this torcha
  ships, and an existing `agents.json` is never overwritten.
- `torcha init --list-templates` prints what `torcha templates` printed — one
  line per bundled team with its name, its role count and its description, or
  `{"templates": [...]}` with `--json` — and exits without reading the project.

### Changed

- `torcha check` is `torcha doctor`: the same 13 read-only preconditions, in the
  same order, the same `checks`/`summary` payload with the same field names, and
  the same exit-code rule (`fail` exits 1, `warn` stays 0). Fusing the two went
  the wrong way. `brew doctor`, `npm doctor` and `flutter doctor` own the word
  for "is my machine fit", while `check` in cargo and npm means *compile*, so
  the command now says what it is. `docs/cli.md`, `docs/json.md` and the README
  describe it as `doctor`.
- `torcha save` is `torcha snapshot` and `torcha resume` is `torcha restore`,
  with no alias and no grace period. It is a rename, not a feature: the same
  snapshot content, the same guards, the same exit codes, the same `--dry-run`,
  the same "asked, never saved" discipline, and `restore` still refuses to start
  a conversation whose transcript Pi no longer holds. They were never inverse
  verbs — `docker save`/`load` is archive to archive, and `resume` means
  "continue what was interrupted", which `start` also does — while
  `snapshot`/`restore` is the pair restic, borg, VirtualBox and QEMU already use.
  The machine's state file is `$XDG_STATE_HOME/torcha/snapshot.json`
  (`~/.local/state/torcha/snapshot.json`), and a `saved.json` written by 0.6.3
  is not lost: `restore` reads it, says which name it read, and the next
  `snapshot` writes the current one. `restore`'s payload outcome is `restored`
  and its lines say `restored`, `would restore` and `nothing to restore`, so the
  output names the command that produced it. Every sentence that named the old
  commands — the command help, `docs/cli.md`, `docs/json.md`, the README,
  `CONTRIBUTING.md` and both skills — names the new ones.
- `torcha start --recreate` is `torcha start --replace`, with no alias and no
  grace period: the same behaviour under the name of what the user gets. It
  closes the tab that is in the way and opens the role's tab again with its
  bootstrap and its recorded session, whichever of the two situations it finds —
  a tab that is gone (nothing is destroyed) or a tab that runs another
  conversation (a live conversation is closed on purpose). The old spelling is
  a usage error, exit 2, and every sentence that named it — `start`, `init` in
  both of its reports, `docs/cli.md`, `docs/json.md` and the README — names the
  flag that exists.
- The sentence that refuses a project whose data still lives in `.agentorch/`
  names `run 'torcha init --migrate'` instead of the command that no longer
  exists, and the refusal of two data directories names it too. The shape of the
  sentence is the same; the command it names is one a human can actually run.
- `torcha status` answers for all three sources that describe the team —
  `agents.json`, `registry.json` and the workspace — instead of the registry
  alone. A role the file declares and the registry never adopted is reported as
  `not adopted` and makes the command exit 1; a role the registry still records
  that the file no longer declares keeps its line and is named in a sentence of
  its own, with `declared: false` in the payload rather than a seventh state.
  A role that is `down` is still information, not a failure.
- `torcha status --json` carries what `torcha ls --json` carried in the same
  object: `space`, the declared team in `roles` with each role's `terminal`,
  `session`, `session_id` and `declared`, the `undeclared` live tabs, and
  `declared`/`adopted` counts in `summary`. One payload, documented once.
- `status` has one exit-code rule: any divergence it reports exits 1, and a
  source it cannot read is a `TorchaError` with the reason on stderr and nothing
  on stdout. It no longer reports read failures in band: `errors` is gone and a
  project whose `agents.json` is gone is reported as the registry alone, not as
  a failure.

### Fixed

- `torcha init --list-templates` and `torcha init --discover` run on a project
  whose data still lives in `.agentorch/`. The layout gate ran before dispatch,
  so the two read-only modes were refused with `run 'torcha init --migrate'`
  even though the catalogue is the package's and the report touches no
  `.torcha/`. The gate still guards every run that reads or writes the data
  directory, `init --migrate` included in the escape.
- `torcha handoff run` retries a handoff document it cannot read yet instead of
  ending the run. An agent writes the file as it goes, so a poll could meet half
  of it; the loader's refusal escaped the wait and the run died as an error
  while the agent was still writing. The wait now retries until `--timeout` and
  reports running out of time with the sentence the rest of the run already
  uses (`the agent did not get to write it in <n>s`).
- A timed-out `torcha handoff run` removes the empty document it wrote when the
  agent never touched it. An empty `prepared` skeleton is not a handoff, and
  leaving it on disk made `status` report it as the role's newest handoff for
  ever. The decision is removal rather than a `superseded` marker: the document
  holds nothing, and a marker would only make it read as the newest superseded
  one. A file the agent did write is never deleted.
- Refusals are `[torcha] ERROR:` lines in `handoff run`, `handoff validate`,
  `handoff catch-up` and `init`, as `docs/cli.md` promises. They went through
  `note()` and exited 1, so a refusal and a warning arrived in the same shape on
  stderr and only the exit code told them apart. The `note` lines around a
  refusal are the evidence that explains it.
- `init` decides whether it may ask on stdin alone. Reading stdout too meant
  `torcha init | tee setup.log` silently degraded to writing a single empty
  `orchestrator` role: the interview was never opened and the launch offers were
  never printed, because the log was piped. Piping output no longer changes what
  the command decides.
- `torcha init --migrate` combined with `--discover` or `--list-templates` is
  refused by name again, and so is `--list-templates --live`. The two read-only
  runs returned before the check that refuses a flag `--migrate` cannot honour,
  so the pair printed a catalogue or a proposal, exited 0 and migrated nothing —
  while `docs/cli.md` promised the refusal. A run that copies and verifies
  understands none of those flags, and silently dropping one left the human
  believing the project had migrated.
- A handoff document cut inside a multi-byte character is retried like any other
  half-written file instead of ending the run with a traceback: the UTF-8 decode
  failure is now the same `Could not read` refusal as an unreadable file, so the
  wait ends in the timeout sentence it already used. In Spanish text the accent
  is the byte a torn write usually loses.
- The advice `init` prints for a named tab with no agent running no longer sends
  a human to `--replace`: a tab holding a plain shell is reopened by a plain
  `torcha start`, and the flag is named only for the case that needs it, a tab
  holding a Pi that is not that role. The old sentence prescribed the flag for
  both, and it was the wrong instruction twice in a row in the field.
- The exit-code contract in `docs/cli.md` now says what the code does: every
  `TorchaError` reaches `main()` and prints `[torcha] ERROR:` whichever command
  raised it, and the four commands that decide refusals of their own add theirs
  in that form. It also states that `handoff validate --json` prints no such
  line, because the payload and the exit code carry the verdict there.

### Removed

- `torcha start --fresh`, with no alias and no grace period: the flag is not
  there. It decided which conversation a launch starts, which is a decision
  about a session's birth and not about bringing a team up, and `start` could
  not honour it anyway: on a role that is already running the flag was accepted,
  the run exited 0, said `already running` and changed nothing. The sessions
  `start` resumes are the recorded ones, always — a role whose conversation must
  be replaced is relieved with `torcha handoff run <role> --swap`, the only
  command that mints a session on purpose. `--fresh` on `start` is a usage
  error, exit 2, and nothing is read, closed, created or recorded. `init
  --fresh` is untouched: it decides the sessions of the tabs that run writes.
  `docs/cli.md`, the README and the command's own help name the swap instead.
- `torcha rename`, with no alias and no grace period: it has no job left. The
  reason it existed was that `init` matched a role's tab by its configured name,
  so a name changed anywhere produced a second tab beside the first; `init`
  matches by the id `registry.json` records first now, which is what `rename`
  used to work around. The name lives in `.torcha/agents.json`, and `init`
  reconciles the tab with it. The parser no longer defines the verb (so
  `torcha rename` is a usage error, exit 2, and nothing is read or written), the
  module that ran it is gone, and `docs/cli.md`, the README, `CONTRIBUTING.md`
  and the team skill describe the file and the reconciliation instead.
- `torcha discover`, with no alias and no grace period: `torcha init --discover`
  absorbs it. The parser no longer defines it (so `torcha discover` is a usage
  error, exit 2, and nothing is read or written), the module that ran it is dead
  code, and `docs/cli.md`, `docs/json.md` and the README describe the flag.
- `torcha templates`, with no alias and no grace period: `torcha init
  --list-templates` prints the catalogue and `torcha init --template NAME`
  consumes it. The parser no longer defines it (so `torcha templates` is a usage
  error, exit 2), and no document names it.
- `torcha migrate`, with no alias and no grace period: `torcha init --migrate`
  absorbs it. The parser no longer defines it (so `torcha migrate` is a usage
  error, exit 2, and nothing is copied or read), the module that ran it is gone,
  and `docs/cli.md`, `docs/json.md` and the README describe the flag.
- `torcha ls`, with no alias and no grace period: `torcha status` absorbs it.
  The parser no longer defines it (so `torcha ls` is a usage error, exit 2), and
  `docs/cli.md`, `docs/json.md` and the README describe the one command.
- `torcha check`, `torcha save` and `torcha resume`, with no alias and no grace
  period: the parser no longer defines them, so each is a usage error (exit 2)
  that reads no project, opens no space and writes no snapshot, the modules that
  ran them are gone, and no document teaches them.
- `torcha recover`, with no alias and no grace period: `torcha handoff catch-up
  <role>` is the same command beside the other two sides of the protocol it
  belongs to — `handoff run` writes a document, `handoff validate` checks one,
  and `catch-up` makes a live agent read its newest one. The same message, the
  same refusals, the same exit codes, the same cost: one read of the workspace
  for the tab identity, one read of the terminal for the guard, one for its OSC
  state and one send. The parser no longer defines `recover` (so `torcha recover`
  is a usage error, exit 2, and nothing is read, sent or written), the module
  that ran it is gone, and `docs/cli.md`, `docs/json.md`, the README and the
  team skill name the new form.

## [0.6.3] - 2026-12-03

### Added

- `torcha save` snapshots the terminals you have pinned in Herdr into
  `$XDG_STATE_HOME/torcha/saved.json`. The pin is the `herdr.pinned` label on the
  terminal in herdr-core, not a field of `herdr-app ls`, and it dies with the
  terminal; this command is what makes the set outlive it. Each entry carries the
  address, the cwd and, when the cwd is a torcha project whose registry knows that
  terminal, the role and its session id. `--memory` also asks those agents to
  write their session memory to Engram; without it, no terminal is typed into.
- `torcha resume` brings the saved roles back, project by project, resuming each
  recorded conversation through the same launcher `start` uses. It asks Pi's store
  whether the conversation still exists first: an id whose transcript is gone is
  skipped with its reason instead of starting an empty conversation under the old
  id. It never closes a tab that runs another conversation, and never mints a
  session id. `--dry-run` prints the plan and touches nothing.

### Changed

- `alive` now means that the terminal runs the configured executable **and** the
  session the registry recorded. A role whose tab holds a different conversation
  is `moved`, `status` exits 1, and `start` reports it and leaves the tab alone
  instead of closing it.
- `status` no longer derives a context percentage by dividing the last turn's
  tokens by a window from the model catalogue. It shows a percentage only when Pi
  states one for that session, and otherwise says how many tokens the last turn
  used, how many of those were cache re-read, and that Pi stated no percentage.
- The note about a named tab with no agent no longer suggests starting Pi by hand.
  A Pi started that way carries no session and no bootstrap, so it is not the
  role; the note names `torcha start <role> --recreate`.
- The specification's historical banner no longer lists `torcha resume` among the
  commands it describes and the code never built: it exists now.

### Fixed

- A pinned set that comes back empty, a missing `hc`, a failing `hc` and a
  non-JSON answer are reported failures that write no snapshot, instead of an
  empty file a later `resume` would read as a fact.
- `init`, when it reports a named tab with no agent while reconciling, no longer
  names the terminal the command itself is running in.

## [0.6.2] - 2026-12-02

### Changed

- CI runs the whole Python matrix (3.10–3.14) on every execution. It used to
  pick the list by event —the two extremes on a push, all five on a pull
  request— and this repository merges into `main` without opening pull requests,
  so 3.11, 3.12 and 3.13 were never exercised. The only version-specific failure
  it has had (run `45701189385`) failed on exactly 3.11 and 3.12.
- The repository no longer ships its development diary. `odd/` left the index and
  is ignored: those documents stay with their author, and `git log -- odd/` is
  where the published history keeps them.
- `Torcha-Specification-v2.md` became `docs/design/specification-v2.md`, with a
  banner that marks it a historical record and names the two ways it disagrees
  with the code (`herdr workspace create`/`herdr agent start`, and the never
  built `torcha resume`, `stop`, `destroy`).
- `release.yml` runs only in `albestio/torcha`: a fork pushing a `v*` tag no
  longer executes the publish flow with its own token.
- The history of this repository was rewritten to drop `odd/pypi-name-request.md`,
  which named a third party's email address. The trees of `v0.5.0` and `v0.6.0`
  are untouched; `v0.6.1` now names a commit whose tree is identical except for
  that removed document, and nothing inside the published wheel or sdist changed.

### Added

- Two tests that compare the documentation with the code instead of trusting it:
  the `doctor --json` check list and `total` are read from `docs/json.md` and
  compared with the payload, and every subcommand the parser defines must appear,
  in order, in the README's Status section.

### Fixed

- `docs/json.md` described 12 `doctor` checks and printed an example with
  `"total": 12`; the command prints 13. `memory` was missing from the list, from
  the example and from the paragraph that explains the findings it can raise.
- The README's Status section did not name `migrate`.
- The README and `docs/cli.md` said a non-interactive `init` writes a single
  `orchestrator` role with an empty `role`. That is its third tier of evidence:
  named live tabs come first, then the roles the project declares in files, and
  only when neither names anyone does the single role happen.
- `CONTRIBUTING.md` told the maintainer to push a tag again after a failed
  release, which is how `v0.6.1` came to name two different commits. A published
  tag is never moved; a failed release gets a new patch version.
- `CONTRIBUTING.md` and the header of `release.yml` said nothing is published to
  an index, while the workflow publishes `torcha-cli` through OIDC trusted
  publishing once `PUBLISH_TO_PYPI` is set. Both now state the default and the
  switch.
- The release workflow piped its suite through `tail -5`, which threw away the
  traceback of the failure it exists to report. The suite prints in full, and
  `pipefail` still keeps a red suite red.
- `astral-sh/setup-uv` was resolved through a major alias that does not exist
  (`v10` answers 404), which killed every job in `Set up job`. It is pinned to the
  commit `v10.4.1` names, so it cannot stop resolving and a re-pointed tag cannot
  change what CI runs.

## [0.6.1] - 2026-12-02

### Changed

- The PyPI distribution is `torcha-cli`: `torcha` there belongs to an unrelated
  module published in 2022. The command is still `torcha` and the import is still
  `torcha` — the distribution name is the only difference.
- `commands/init.py` is split into the jobs it does — the team, the adoption of
  the session already open, and the launches — 1,106 → 714 lines. No message, no
  option and no behaviour changed.
- A tag now publishes the wheel and the sdist on its GitHub release, built from
  that revision, with the changelog section as the release notes.

### Added

- PyPI publishing, wired and off. An OIDC trusted publisher plus one repository
  variable turn it on; until then a release skips the step instead of failing.

## [0.6.0] - 2026-12-01

### Added

- `torcha init` adopts the Pi session that is already open as the orchestrator
  when the project has no team and exactly one live session has no role: the tab
  is renamed to the name the configuration declares instead of a second tab being
  created beside it. With several, the interview lists them with their `tab_id`
  and the human chooses. A numeric tab is still never a role in a team that
  already exists, and `--plain` adopts nothing.
- `torcha handoff run` ends in the orchestrator: one notice per run naming the
  roles that handed off and their documents — one message for `--all`, not one per
  role — and the focus moves to its tab. The notice goes only to a terminal where
  a Pi is running and never to the one that ran the command; a refusal is a note
  and never changes the exit code.
- `agents.json` carries `"schema": 1`, and a file without it is read as version
  1, so a project adopted before the field existed keeps working. A schema torcha
  does not read is refused with the version that arrived in the message; a
  handoff version torcha does not read is refused the same way.
- `torcha migrate` raises a project's schema, one version at a time, and reads
  the result back through the loaders of the files it touched. It now also runs
  on a project already on `.torcha/`, which is what makes it the upgrade path.

### Changed

- `torcha init` on a project with no `agents.json` opens the setup interview
  instead of writing a team. The interview lists the packaged templates with
  their name and how many tabs carry roles, analyses the project before proposing
  anything, and offers the two shapes a team can have: several roles in several
  tabs, or a single `orchestrator` that only manages handoffs.
- A run that cannot be asked (`--plain`, or no terminal) writes a single
  `orchestrator` role with no text and says so. It no longer creates four worker
  tabs nobody chose; the empty role is what the next `torcha init` interviews.
- `init` asks once before creating tabs whether to start Pi in them. Enter starts
  the sessions; the other answer creates the tabs empty and points at
  `torcha start`.
- `registry.json` no longer records a `version` that nothing read. It is machine
  state and never committed, so nothing published changes shape.
- `max_tabs` is documented as the ceiling of a team — 10 by default — and a
  project is one Herdr space. The path that generates a team from roles a project
  declares in files now names the roles a limit leaves out instead of dropping
  them in silence, as the live-tabs path already did.

### Fixed

- Two handoffs written in the same instant left "the newest" to the filesystem's
  enumeration order, so the same state could consume a different document on a
  different Python version. The tie is now broken deterministically (`5eb82cd`).
  Found by the CI matrix on its first run, on 3.11 only.
- On a new folder the interview was never reached: an empty skeleton made
  `start_interview` return silently, twice, and the fallback team was written
  with its roles already filled, so nothing looked pending. Reported from a real
  run in `PORTAL`.

## [0.5.0] - 2026-11-25

### Renamed

The project is `torcha`. The distribution, the import package, the console script,
the runtime data directory (`.torcha/`) and the packaged skills carry the new
name; every message and every prompt was swept with them.

What an existing user has to do, in order:

1. `torcha migrate` — copies `.agentorch/` to `.torcha/`, verifies the copy byte
   by byte and leaves the original where it was. Any other command refuses an
   unmigrated project and names this one.
2. `torcha init` — rewrites the bootstrap files. They are rendered from the
   configured mode and held the old name, so `start` will refuse them until this
   runs. That refusal is deliberate: a stale prompt is worse than a stopped one.
3. `uv tool uninstall agentorch` — two console scripts pointing at the same tree
   is a way to be confused about which one ran.

A tab the old version named `Agentorch` is still recognised as the setup tab, so
it never becomes an adoptable role.

### Added

- `torcha migrate`, and one guard that stops every other command on a project
  whose data is still in the old directory.

## [0.4.0] - 2026-11-25

First release with a usable command surface, after adopting two real workspaces
and fixing what they exposed.

### Added

- `torcha ls`: the declared team against the live workspace, with `not adopted`
  for a role that never entered the registry and the live tabs outside the team
  named; counts summarised in one line.
- `torcha recover <role>`: a catch-up sent to a running agent. No tab, no
  session id and no handoff touched.
- `torcha status`, per role: the newest handoff and its age, the drift against
  the repository (commits since that head, rewritten branch, dirty tree) and the
  tokens of its last turn, with a context percentage only when a real window can
  be resolved.
- `handoff run --swap --use-existing`: reuse a handoff that already validates
  instead of asking for another, keeping the HEAD check and stating its age.
- `--json` for `init`, alongside the commands that already had it.
- A packaged team skill, loaded on every launch with `--skill`, teaching an agent
  to catch up on its own and to ask for a relief it cannot perform.
- `docs/cli.md`: every command, option and exit code, with a test that fails when
  the CLI grows undocumented.

### Changed

- Every message, help text and prompt is in English.
- The team limit is 10 and configurable as `max_tabs`; the setup tab and the tab
  running the command are never roles, and a tab the limit cuts is named.
- `torcha start` refuses a bootstrap file that disagrees with `pi.bootstrap`
  and points at `init`; `doctor` reports the same disagreement.
- `torcha init` names the live tabs outside the team and the role it would add,
  writing nothing.
- Closing a tab parks a role: `start` does not recreate it without `--recreate`.

### Fixed

- Nothing is typed into a shell. Launching Pi replaces the tab with
  `tab.new --argv`, because `hc send` envelopes text and a bash dies on it.
- A swap launches the successor with the `recover` bootstrap, so it reads the
  handoff it was given.
- `start --recreate` honours `--fresh` and takes tab ids from the workspace
  rather than from `tab.new`'s echo.
- A recreated tab is resolved by identity, not by name; a failed create clears the
  registry instead of leaving it pointing at a tab that is gone.
- An accepted handoff must state the HEAD measured at validation time.
- The interview asks only the pending roles, treats a role as pending while either
  field is empty, and leaves the focus in the tab whose logs matter.
- The agent-less warning is one line per command, never about the caller's own tab,
  and now also fires on the reconcile path.
- `status` never borrows another session's context percentage.
