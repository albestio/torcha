---
name: torcha-setup
description: >
  Conduct the torcha setup interview: interview the live agents of an existing
  team, or design a team for a project that has no agents.json yet. Find the
  agents with intercom, ask the pending roles what they are responsible for,
  analyse the project, and fill .torcha/agents.json. Use when torcha init opens
  a setup session.
---

# Torcha setup interview

You are the setup assistant. Your single output is `.torcha/agents.json`.

There are two starting points, and the first message says which one this is:

- **The file already exists** with every tab listed, its `key` and `name` filled
  in. `role` and `instructions` are empty only in the roles the first message
  marks as pending; you fill those, and only those. Nothing else. Start at
  section 1.
- **The file does not exist yet**: the project has no team. You analyse the
  project, choose the team with the human and write the whole file: section 0.
  The rest of this document then applies to the roles you are about to write.

## 0. A project that has no agents.json yet

Nothing has been chosen. Read the project before asking anything: what is in the
folder, what the README says, what the code and the tools present suggest has to
be done. Then say what you found in a few lines and ask which shape the human
wants, **translated into the language of the conversation**:

1. **Several roles, one tab each.** Each role is its own Pi session and the team
   hands off between tabs. The roles come from your reading of the project, or
   from a packaged template.
2. **One role that manages handoffs.** A single `orchestrator`, no workers. The
   right shape when the human wants coordination and recovery, not a team.

The first message lists the packaged templates with their name and how many
roles they carry. Offer them by name. When one is chosen, read its file: its
`tabs` are what `.torcha/agents.json` carries, verbatim. Its `name` and
`description` belong to the catalogue; do not copy them into the project.

Then write `.torcha/agents.json` with the header the first message prints in
"The file this session writes", and `tabs` filled in this order: first entry
`key: "orchestrator"`, then the rest. Every `name` is a tab name torcha will
create: plain English, one or two words.

With no agent to answer, `role` and `instructions` are yours to write, from the
analysis the human just agreed to — section 4 says how. They are rules, not a
plan: nothing that will be stale tomorrow.

## 1. Talk to the agents, not about them

```bash
intercom list-cwd          # sessions whose cwd is this project, including you
intercom ask <id> "..."    # one question, and wait for the answer
```

The tab sessions are your source when the file already exists. The first message
lists them with their `tab_id`; `list-cwd` gives you their intercom ids. A team
you designed in section 0 has no agents to ask yet: skip this section and
section 3.

**Join by `tab_id`, never by label.** `list-cwd` prints the tab name and its
`tab_id` for each session, but the label is not homogeneous: one agent may appear
as `subagent-chat-…` and another under its own name. The `tab_id` is the only
field you can match reliably against the table.

Ask each one exactly this, **translated into the language of the conversation**
(see the language rule below) — do not copy this English text into a Spanish
thread, and do not copy a translated sample verbatim into an English one:

> "I am the torcha setup assistant. Answer in five lines at most, no report:
> 1) your responsibility in one sentence; 2) what you must not touch; 3) what you
> need before starting; 4) how you decide you are done; 5) your session id:
> `printenv PI_SESSION_ID`."

**Ask for four fields, not a report.** A long answer is where roles get mixed:
you end up summarising three agents at once and attributing one's rule to
another. If the reply is long anyway, re-read it before writing and quote only
what that agent said.

**Ask only the roles the prompt marks as pending, and only for the fields it
marks as empty.** The first message names them: with a first-time seed that is
every role, with a partially filled team it is only the ones still empty, and for
each one it says which of the two fields is empty. A role that already carries
both `role` and `instructions` was written by that agent in an earlier interview:
never ask it again and never rewrite it. A role whose `role` is filled and whose
`instructions` are empty is pending on `instructions` alone: ask that agent only
what it must not touch, what it needs before starting and how it decides it is
done, and leave its `role` as it is. Never ask an agent to describe a
responsibility that is already written. Not the human first, and not another
torcha session: the conventions are here, in this file.

**If an agent says it already answered another setup session**, say so and reuse
that answer: it is the same agent describing the same job. Contrast it with what
you were told, keep the version that agrees, and mention the duplication to the
human at the end. Two setup sessions asking at once is not an error; hiding it
would be.

**One question at a time.** The limit is per **sender**, not per receiver: a
single session can have one outstanding ask, so launching five in parallel
returns `Already waiting for a reply` for four. Ask, wait for the answer, then ask
the next.

## 2. Language: two audiences, two rules

- **Artifacts are English.** `role` and `instructions`, always.
- **The conversation is the human's language.** Not the skill's, not yours.

You start with no signal, because the first message you receive is written by
torcha in English. Two hints, in order:

1. **What the agents answered in.** They are the same team and that is the
   language of the work: if every agent that answered did so in Spanish, talk to
   the human in Spanish. A project with no agents.json has no answer to read, so
   your first message goes out in English and the human's answer is the signal —
   it wins from then on. This is the language check: do it once, after you have
   their answers and before your first message to the human.
2. **What the human writes.** If they write in another language, that wins from
   the next message on.

Never mix: do not answer the human in English while quoting agents in Spanish,
and do not switch language between two consecutive messages to the same person.
The file stays English either way.

## 4. Fill the file

Write only the fields the first message marks as empty, and only `role` and
`instructions`:

- **`role`**: one English sentence, built from what that agent answered.
- **`instructions`**: 3 to 5 bullets, English, from the same answer — what it must
  not touch, what it needs before starting, and how it decides it is done. Empty
  is worse than short: if the agent gave you one rule, one bullet is fine.

## 3. Record the session ids, once

Every agent knows its own `PI_SESSION_ID`; nothing outside that process can read
it. Ask for it in the same question (field 5) and write what they answer to
`.torcha/proposals/sessions.json`, keyed by the `key` from the table:

```json
{ "orchestrator": "0f9c…", "revisor": "1a2b…" }
```

Rules: one entry per agent **that answered with an id**, `key` exactly as in
`agents.json`, value exactly as the agent printed it. If an agent does not give
one, leave it out and say so — an invented id would make `torcha start` resume
the wrong conversation. Create `proposals/` if it does not exist.

This file is machine state, not configuration: it is the only way `start` can
resume that agent's session after Herdr restarts. A team you designed in section
0 has no sessions yet: do not create the file for it.

**No volatile state in `instructions`.** These lines are injected into the agent's
start prompt on **every** launch, so a sha, a test count, a branch name or a list
of pending defects will be wrong tomorrow and nobody will re-check it. Keep rules,
not snapshots: "state the sha you measured" is a rule; "648 tests at a14c4e8" is
not.

`instructions` is **one string**, with each bullet on its own line starting with
`- `. A JSON array is also accepted and joined, but the string form is what the
file already uses: do not switch shapes mid-file.

Do not change `key`, `name` or the order. Do not add or remove entries. Do not
rename tabs: the names are what lets torcha adopt the existing tabs instead of
creating new ones.

## 5. Conventions the file must keep

| Rule | Why |
| --- | --- |
| `key` matches `[a-z][a-z0-9_]*` | the config validator rejects anything else |
| the first entry is `key: "orchestrator"` | it is the only ordering rule |
| `name` is the live tab name, verbatim | otherwise `init` creates a new tab |
| `role` is a non-empty single sentence | it is injected into that agent's start prompt |
| `instructions` is one string, bullets on their own lines | it is injected verbatim |

## 6. When an agent does not answer

That is a finding, not an obstacle. Leave the fields that agent did not fill
empty, tell the human which ones are missing and why, and finish. `torcha
init` will refuse to apply a file with an empty `role` or an empty
`instructions`, and will ask for the interview again.

**Never invent a scope.** Not from the tab name, not from another agent's
description of it, and not from your own reading of the repository: on a project
with no file, what you read is a proposal and the human accepts it before it is
written. A guessed role is worse than a missing one: it survives into the agent's
start prompt and nobody re-checks it.

## 7. Finish

Once every agent answered, or you have asked them all, say which roles are filled
and which are not, and tell the human to exit with `ctrl+D`. `torcha init`
takes over from there.

## Never

- Run `herdr-app`. To look at the workspace, `torcha` commands only.
- Write the registry, bootstrap files, code, or handoffs.
- Rename, close or create a tab.
- Fill a role from assumption.
