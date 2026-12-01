# .torcha layout for a team

Feature: make `.torcha/` something a team can commit, with handoffs attributed and bounded.
Read this file until `## Log`, then work only on the task you were given.

## Specs

**S1 — a handoff says who wrote it, or it is not written.** The author resolves in this order: `TORCHA_AUTHOR` in the environment, `author` in `.torcha/local.json` (a local file, ignored), `git config user.email`. The run states which source it used. When none of them yields a name, writing a handoff is refused with a message naming the three ways to provide one; reading never needs an author, so every existing document stays readable.
Observable: with `TORCHA_AUTHOR=ana` a handoff lands under `ana`; with only `git config user.email` set it lands under that; with none, `handoff run` refuses and writes nothing. The local file wins over git, and the message says which one was used.

**S2 — one directory per role and author, and the old flat files keep working.** A document is written to `.torcha/handoffs/<role>/<author-slug>/<utc-timestamp>-<id8>.json` and carries an optional `author` field. Readers search the role directory recursively, so documents written before this change — flat, without an author — are still found, chosen by modification time as they are today. Their absence of `author` never fails validation.
Observable: two authors produce two directories and neither overwrites the other; `newest_handoff` and the `--use-existing` lookup find a flat legacy document and a nested new one alike; a document without `author` still validates.

**S3 — retention keeps five consumed documents per role and author.** Writing a handoff prunes that pair's older `consumed` documents beyond the fifth, newest first. It never touches `prepared` documents — the one a successor is about to read — and never touches files that do not follow the naming pattern. Each pruned file is named in the output, because deleting is never silent.
Observable: six consumed documents of one author leave five, the newest five; a `prepared` document among them survives; a document of another author in the same role is untouched; a flat legacy file is never pruned.

**S4 — `init` writes the `.gitignore` inside `.torcha/`.** The entries for machine-local state (`registry.json`, `bootstrap/`, `proposals/`, `last-ls.json`, `state/`) are written there, so the rule travels with the directory instead of depending on the project's root ignore file. `agents.json` and `handoffs/` stay committable.
Observable: after `init`, `git status` shows `.torcha/agents.json` as committable and the machine-local entries as ignored; the file is not rewritten when it already holds the right content.

## Tasks

| ID | Specs | State | Commit | Task |
| --- | --- | --- | --- | --- |
| L1 | S1, S2 | done | `9f7ba09` | Author resolution, nested per-author paths, recursive readers, optional author field. |
| L2 | S3, S4 | done | `16ec9b0` | Retention of five consumed documents per role and author, and the `.gitignore` written by `init`. |

## Log

**L1** (user decisions, 2026-11-26, asked with the trade-offs spelled out):
(a) "Campo local, con git como respaldo" — `TORCHA_AUTHOR` or `.torcha/local.json` first, `git config user.email` as the fallback, and the tool says which it used;
(b) "5 por rol y autor, poda al escribir" — five consumed documents kept per pair, pruned when a new one is written, announced each time.

Context for both: `.torcha/` mixes shared truth (`agents.json`), history (`handoffs/`) and machine state (`registry.json` with tab ids and pids, the rendered bootstraps, `last-ls.json`), so committing it as it stands guarantees a conflict on every pull even when nobody touches the team.

L2 (reconciled 2026-12-01): the table said `pending` for L1 and L2 while the code
had carried both for days — author resolution with nested per-author paths and
recursive readers (`9f7ba09`), retention of five consumed documents per role and
author, and the `.gitignore` `init` writes (`16ec9b0`). Both states are corrected
here rather than left as a document that disagrees with its own repository: a
`pending` line over finished work is how the next reader duplicates it.
