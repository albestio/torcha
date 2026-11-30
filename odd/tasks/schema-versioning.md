# Schema versioning

Every file a team commits carries a schema version that torcha reads: a known
version is used, an unknown one is refused by name, and `torcha migrate` moves a
project from one version to the next. Branch: `feature/schema-versioning`.

## Specs

S1. `agents.json` carries an explicit schema version: `"schema": 1`.

S2. A handoff document carries its own: `"schema_version": 1`.

S3. A version torcha does not know is refused with an error that says **which
version arrived**: "Desconocido → error que dice qué versión llegó".

S4. `torcha migrate` raises a project from one version to another, and the result
is verified: "migrate → sube de 1 a N, verificado".

## Tasks

| ID | Spec | Route | Commit |
| --- | --- | --- | --- |
| T1 | S1, S3 | worker | `9166b25` |
| T2 | S2, S3 | worker | `9166b25` |
| T3 | S4 | worker | `9166b25` |
| T4 | S1-S4 | inline | `docs: describe the schema versions torcha reads and writes` |

## Log

L1 (the human, choosing a policy for the committed files, verbatim):

> Versionar y migrar los formatos
>
> ```text
> agents.json:  "schema": 1
> handoff:      "schema_version": 1
> Desconocido → error que dice qué versión llegó
> migrate → sube de 1 a N, verificado
> ```

L2 (evidence, what exists today): `handoff.py:25` defines `SCHEMA_VERSION = 1`
and `handoff.py:251-253` requires it to be exactly that, but the refusal does not
say what arrived. `config.load_config` (`config.py:109-167`) has no version field
at all. `registry.json` writes `"version": VERSION` (`registry.py:35`) and nothing
reads it. `commands/migrate.py` copies `.agentorch/` to `.torcha/`, verifies the
copy and refuses when both exist; it never touches a schema.

L3 (decision, a file with no version): a document without the field is version 1.
`career-ops`, `tabcabin` and `PORTAL` already have an `agents.json` and handoffs
written by 0.5.0, and refusing them for lacking a field they could not have
written is not a migration, it is a break. The field is written from now on, and
its absence means the only version that ever existed.

L4 (decision, the first upgrade is a no-op): version 1 is the current shape, so
the migration table starts with `1 -> 1` doing nothing but re-reading. The value
is the seam, not the step: the next change to the format has a place to land, a
version to arrive from, and a test that runs it.

L5 (decision, the unread `version` in the registry): a version field nobody reads
is a claim about compatibility that torcha does not make. `registry.json` stops
writing it, in T1, rather than growing a second versioning scheme. The registry is
machine-local and ignored by git, so nothing committed changes shape.

L6 (decision, what migrate may write): `migrate` may rewrite the schema fields of
`agents.json` and of the documents under `.torcha/handoffs/`, and nothing else: no
role text, no handoff content, no paths. A migration that changes meaning is a
different decision, not a version bump.

L7 (scope): the delivery policy — a fixed install instead of an editable one —
landed as its own documentation commit on `main` (`44a769b`) and is not part of
this document.

L8 (decision, what `migrate` may refuse): T1-T3 landed as one commit (`9166b25`)
because the tests of the three tasks live in one file and splitting them by hunks
buys nothing a reviewer can use; the slice is 528 authored lines over two
commits, beyond the ~400 the harness reports, so the review unit here is the
feature, not a task.

L9 (decision, my review of T3): the worker made `migrate` abort on any `*.json`
under `handoffs/` it could not read as a handoff. `migrate` is the only command
allowed on the old layout, so a stray or corrupt file nobody asked torcha to
manage would have closed the one door out of it. A file without `schema_version`
is now named and left alone; a file that *declares* a version this torcha does not
read is still refused by name, because that is a document written against a
format torcha is pretending to verify. The behaviour is pinned by
`test_migrate_leaves_a_json_that_is_not_a_handoff_alone`, observed red against
the previous tree.
