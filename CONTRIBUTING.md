# Contributing

Thanks for looking. This document is about getting a change merged without
wasting your time.

## What this is

`torcha` adopts a team of coding agents that already live in Herdr tabs,
writes down who they are, and lets them hand over to a successor without losing
what they knew. It shells out to `herdr-app` and `hc`; it never talks to a model
itself.

## Requirements

- Python 3.10 or newer.
- [`uv`](https://docs.astral.sh/uv/) is recommended, not required.
- To use it against a real workspace: Herdr (`herdr-app`, `hc`) and Pi (`pi`) on
  `PATH`. To work on the code: none of that is needed.

## Development setup

The installed `torcha` and the tree you are editing are two different things, on
purpose:

```bash
# The command you use against real projects: a fixed copy, installed from main.
git switch main && uv tool install --force .

# The code you are editing: run it from the repository, never installed.
uv run torcha --version
```

**Never install the global command with `--editable`.** An editable install makes
every project on the machine run your working tree: opening a branch changes the
behaviour of a tool you are not editing, and a half-finished change reaches a real
workspace the moment you run it. With a fixed install, working on a branch is
free, and updating what you use is one deliberate command after the merge.

`uv run torcha …` resolves this repository without touching the global command,
which is also why nothing here has to be reinstalled while you work. One trap
remains, and it bites silently: when the tree you install has a version uv has
already built, **uv serves the cached build** — the command finishes in
milliseconds and the installed code is the previous one. Install with `--no-cache`
whenever the source changed and `__version__` did not:

```bash
uv tool install --force --no-cache .
```

That is not a detail. A merged fix can be absent from the command you use, and
every check you run against it will have exercised the old copy — which is how a
`handoff prepare` in a real project appeared to ignore a feature that was already
on `main`.

Without `uv`, the equivalent is a virtual environment of your own
(`python -m pip install -e ".[test]"` inside it) and that venv's `torcha`;
never the one on your `PATH`.

The skill files travel with the install, so a fixed copy runs the skills of the
commit it was built from: another reason not to point the global command at a
branch. `test_the_wheel_carries_the_files_a_launch_depends_on` builds a wheel and
checks they ship.

## Releasing

A release is a tag, and the tag is what publishes: pushing `vX.Y.Z` runs
`.github/workflows/release.yml`, which checks that the tag matches
`__version__`, runs the suite on that revision, builds the wheel and the sdist,
asserts the wheel carries the packaged skills and templates, and attaches both
to the GitHub release with the `CHANGELOG.md` section of that version as its
notes. By default nothing goes to an index: the release carries the wheel and
the sdist alone, and what anyone installs comes from it. With the repository
variable `PUBLISH_TO_PYPI` set to `true` the same tag also publishes
`torcha-cli` to PyPI through OIDC trusted publishing — a name claimed once with
a pending trusted publisher and no token to store — as *Publishing to PyPI*
below describes.

The three steps, in order:

1. `__version__` in `src/torcha/__init__.py`, and a `## [X.Y.Z] - YYYY-MM-DD`
section in `CHANGELOG.md`. Both are checked; a tag without its section fails.
2. Merge to `main` and push it. `ci.yml` runs on every push and PR.
3. `git tag -a vX.Y.Z -m "torcha X.Y.Z" && git push origin vX.Y.Z`.

If the workflow fails half-way, fix the problem and tag a new patch version. A
published tag is never moved: re-pointing `vX.Y.Z` at another commit leaves two
different trees answering to a name people have already installed. It does not
fail `release.yml` either — every step there reads the commit the tag now names,
so a re-point that keeps the same `__version__`, a green suite and its
`CHANGELOG.md` section passes — and that is exactly the problem: what a moved tag
defeats is the guarantee that what people installed is what was tested.
Uploading artefacts over an existing release is allowed; moving the commit the
tag names is not.

Re-pushing a tag is a release, whatever the intention behind it. `release.yml`
triggers on `push: tags: ["v*"]`, so force-updating a tag that already exists
starts a new release run for it — and with `PUBLISH_TO_PYPI` set, that run also
publishes whatever version the tagged revision carries, which may not be the one
you meant to ship. If a tag re-push happens by accident, cancel the run: the
publish condition is read when the step runs, not when the workflow starts.

### Publishing to PyPI

The distribution name is `torcha-cli`, because `torcha` on PyPI belongs to an
unrelated project. The command is still `torcha` and the import is still
`torcha`; only the distribution differs. Nothing is published until somebody
configures it, and the workflow is written so that its absence cannot fail a
release:

1. On PyPI, *Your projects → Publishing → Add a pending trusted publisher*, with
   project `torcha-cli`, owner `albestio`, repository `torcha`, workflow
   `release.yml` and environment `pypi`. A pending publisher is how a name that
   does not exist yet gets claimed: the first successful upload creates it.
2. In the repository, *Settings → Secrets and variables → Actions → Variables*,
   add `PUBLISH_TO_PYPI` with the value `true`.

Until both exist, the publish step is skipped and the release carries the wheel
and the sdist from GitHub alone. Once they do, the next tag publishes to PyPI
with an OIDC token — no password, no token in secrets, nothing to rotate.

## Tests

```bash
python -m pytest -q
```

The suite is hermetic. It runs every command against a fake `herdr-app` and `hc`
built inside `tests/support.py`, so it needs no workspace, no terminal and
no network. A test that needs a real binary must **skip** when it is missing,
never fail: someone cloning this repository on a fresh machine must get a green
run.

Where a test goes is decided by its **subject**, not by the command it happens to
call:

| File | What it holds |
| --- | --- |
| `tests/support.py` | The fake binaries, the module loader, the `Project` class and every helper. Nothing here is a test. |
| `tests/conftest.py` | The fixtures, and only the fixtures. |
| `tests/test_init.py` | What `init` and the setup interview do. |
| `tests/test_commands.py` | What the other commands do: `status`, `start`, `handoff catch-up`, `doctor`, `handoff prepare\|swap\|validate`, and the `init` modes that report instead of writing (`--discover`, `--template`, `--list-templates`). |
| `tests/test_torcha.py` | The formats and modules themselves: config, registry, bootstrap, handoff documents, `herdr`, `live`, `discovery`, the JSON payloads, the docs drift, the packaging. |

So a test that runs `init` to produce a registry and then asserts the registry's
shape belongs in `test_torcha.py`, because the registry is its subject.

Two exceptions worth knowing:

- `test_the_wheel_carries_the_files_a_launch_depends_on` builds a wheel with `uv`
  and inspects it, because every launch passes `--skill <package>/skills/…` and
  an editable install hides a package that ships without it. It skips when `uv`
  is unavailable.
- Nothing in the suite reads your real `~/.pi` store: the fixture for it points
  at a temporary directory.

## What a change needs

- **Tests first** for a behaviour change: one failing test per rule, then the
  fix. A change that only moves text around says so and still runs the suite.
- **A documented option**: `torcha` has a test that fails when a parser
  option is not in `docs/cli.md`. Add the row or the suite will tell you.
- **The changelog**: `CHANGELOG.md` has an entry per release, grouped by added,
  changed and fixed. Add your line under the unreleased heading if there is one.
- **English** in code, messages, comments, prompts and documentation. Tab names
  and handoff documents belong to the agent that wrote them, so they are whatever
  they are.
- **A small diff.** One behaviour per pull request. If a change needs three
  unrelated fixes, that is three pull requests.

## Where things live

| Path | What |
| --- | --- |
| `src/torcha/` | the package; one module per concern, `commands/` per command |
| `src/torcha/skills/` | the two prompts packaged with the tool: the setup interview and the team skill every agent loads |
| `tests/test_torcha.py` | the formats and modules: config, registry, bootstrap, handoff documents, the JSON payloads, the docs drift, the packaging |
| `docs/cli.md` | every command, option and exit code |
| `docs/json.md` | every `--json` payload, field by field |
| `docs/design/` | design records kept for the reasoning they carry, never as a statement of what the code does today |

## Proposing something bigger

Open an issue before writing code when the change alters a contract — a flag's
meaning, the shape of `agents.json` or `registry.json`, what a prompt asks an
agent to do. Those are cheap to discuss and expensive to undo.

For a bug, the most useful report says what you ran, what happened, what you
expected, and the output of `torcha --version` and `torcha doctor`. Never
paste a handoff document or a session transcript without reading it first: they
carry whatever was in the conversation.
