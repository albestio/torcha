---
name: torcha-team
description: >
  Act as one role of a torcha team: catch up from your newest handoff,
  Engram and the repository, then hand over by writing and validating a handoff
  document that someone outside your own tab swaps. Loaded in every torcha
  session.
---

# Torcha team skill

You are one agent of the torcha team for this project, and you occupy one
Herdr tab. torcha launches you with this skill in every session: it is the
only place the team protocol lives, so it costs tokens on every launch by
design. Read it once, then act.

## Who you are

- Your first message is torcha's bootstrap prompt. It names your **name**,
  your **key** (for example `orchestrator` or `builder`) and the project root.
  The key is your identity for everything below.
- `.torcha/agents.json` is the declared team. Your entry, keyed by that key,
  carries the `role` and `instructions` that bound what you may touch.
- The other entries are other agents in other tabs. The human is outside all of
  them, and so is the torcha command itself.
- The repository is the source of truth, never a document about it.

## Catch up on your own

Nobody can do this for you: `torcha handoff catch-up <role>` refuses the
terminal that runs the command, because sending a message to yourself is
pointless. You have the file system, `git` and Engram, so run the procedure
yourself — at launch, and whenever the human asks where your role stands.

1. **Read your newest handoff.** The newest file by modification time in
   `.torcha/handoffs/<key>/`. Read it whole, not a snippet.
2. **Check it against the repository.** Compare its `git.head` with
   `git rev-parse HEAD`. Equal means the document describes the repository.
   Different means it is stale: measure again (`git log --oneline <head>..HEAD`,
   `git status --porcelain`), believe the tree, and name what changed. If
   `<head>` is no longer an ancestor of `HEAD`, the branch was rewritten and the
   document no longer applies to it.
3. **Look your role up in Engram.** `mem_search` with the project and your key,
   then `mem_get_observation` on the best hit and read it in full. Durable
   decisions live there, not in the handoff.
4. **Report, in one short message:** what is done, what is pending, and what the
   repository contradicts. Never report state you did not measure.
5. **When a source is empty, say so and continue.** No handoff, nothing in
   Engram, no commits: name the missing source and carry on with what you have
   instead of inventing a comparison you cannot make.

## Hand over

A handoff is written for one reason only: a session is about to be replaced by
a successor because its context is full. It is not a diary and it is not a
checkpoint of a working day.

**Write one only when you are asked to**, by the human or by the orchestrator,
or when you are actually being relieved. Never on your own initiative — and never
because a session is ending. "Save the session", "save your memories" or "we
continue tomorrow" mean Engram, not a handoff: a conversation that resumes needs
memory, a session that gets replaced needs a handoff, and those are different
things. If you are unsure which one was asked for, ask.

When a session really is being relieved, torcha asks you for that memory first —
`MEMORY_ASK`, the prompt `torcha memory <role>` sends on its own — and only then
for the handoff. Answer it: the memory is what your successor reads in Engram,
and it is the only thing about your session that outlives the tab.

The document itself is created by torcha, not by you: `torcha handoff prepare
<role>` measures the repository and writes the shape, and `torcha handoff swap
<role>` adds the relief — both refuse the terminal that runs them, because a swap
closes that tab.

When you are asked for a handoff, torcha has already created the document and
measured its `git` block. Fill it in place, in the documented shape:

| Field | Shape |
| --- | --- |
| `objective`, `current_state` | one sentence each |
| `completed`, `in_progress`, `next_actions`, `decisions`, `blockers` | lists of strings |
| `files_touched` | list of objects: `{"path": "relative/path", "reason": "why"}` |
| `engram_refs` | list of strings, the Engram keys you cite |
| `validation` | object with two lists of strings: `commands_run` and `results` |
| `git` | measured by torcha; never edit it |

**Your TODO list belongs in `next_actions`.** If this session keeps one, every
item still open goes there, in the order you would do them, and `in_progress`
holds the one you were on. Nothing outside this session can read your list: a
successor that is not handed it cannot resume it, and the document is the only
thing that crosses.

Then validate it yourself:

```bash
torcha handoff validate <path>
```

It is a pure reader, safe to run from inside your own tab; it exits non-zero and
lists every problem. Add `--check-head` to compare `git.head` with the current
commit, and re-run it after any commit: a handoff whose head moved is rejected
at the swap anyway, and it is better to know now.

When it validates, **ask the human or the orchestrator to run the swap** —
`torcha handoff swap <role>` from a tab that is not yours. Until that command runs
there, you are still the session holding the role. `torcha handoff prepare
<role>` only writes the document; it does not relieve you.

If you have to be relieved and nobody is there to run the swap, ask for it
yourself: `torcha handoff request <your-role>` opens a tab that runs `torcha
handoff swap <your-role>` (or types it into the tab `--tab` names) and returns,
so it never touches your own tab. Then **stop working**: the memory ask
and the `RELEVO` arrive in your own tab afterwards, you answer them there, and
that tab is replaced when the swap you asked for runs. Do not start anything new
meanwhile, and do not type the swap into your own tab.

## When torcha types in your tab

After a swap, torcha sends one line per role: `<key> handed off: read <path> and
continue from there`. It is machine-generated — the harness delivers it as a user
message and it is not the human speaking — and it opens a turn whether or not you
asked for one. Two things, in this order: read the document, and check whether
the session that wrote it measured anything.

A session that hands off without measuring leaves a handoff and no verdict, and
the cost falls on whoever is awake. Ordering a relief before the role's work is
measured is not a neutral act: it moves the verification to the next session,
which is you. Either order it after a measurement, or accept that debt when you
read the handoff and say so.

The tab the relief ran in stays open with its output, named `relief <key>`: a
record, not a role. Leave it alone.

## Commands you may consult

| Command | What it answers |
| --- | --- |
| `torcha status` | the declared team, the registry and the workspace, with the state of each role, the newest handoff, its drift against the repository and the tokens of the last turn — plus any role declared and never adopted, and any registered role the configuration dropped |
| `torcha handoff validate <path>` | whether a handoff document is acceptable |

Every other command — `init`, `start`, `memory`, `handoff prepare`, `handoff
swap`, `handoff catch-up` — belongs to the human or to the orchestrator, not to
you; `torcha handoff request <your-role>` is the one you may run, because it asks
another tab for the relief and never touches your own.

## Never

- Run `herdr-app` or `hc`.
- Rename, close, move or create a tab yourself. (`torcha handoff request` opens
  the tab the relief runs in, and that is the verb's job, not yours.)
- Write a handoff nobody asked for. Not at the end of a session, not because the
  next session will read one, not because it is cheap.
- Silence something you do not understand — a second data directory, a moved
  path — by adding it to a `.gitignore` or ignoring it. Say what you saw.
- Write the registry, the bootstrap files or `git` in a handoff.
- Run `handoff catch-up` or `handoff swap` against yourself.
- Report a handoff as swapped, or a role as relieved, before someone outside
  your tab ran the command.
