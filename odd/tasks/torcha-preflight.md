# Preflight: is this machine able to run the team?

Feature: stop `torcha init` from opening sessions that cannot answer, and say exactly what is missing.
Read this file until `## Log`, then work only on the task you were given.

## Specs

**S1 — `doctor` checks what a launch actually needs.** Alongside the existing checks it reports `hc` (torcha calls it to send prompts and to know whether an agent is alive, and the README never mentioned it) and a `credentials` check: which Pi providers have a stored credential, and whether the first of them answers `pi auth check --provider <p> --no-refresh` with exit 0. A missing `hc` fails; a provider that is absent or not ready warns, with the exact command that fixes it.
Observable: with no `~/.pi/agent/auth.json` the check warns and names `pi auth login <provider>`; with a provider whose token is expired it warns differently; with a ready one it reports the provider name. `doctor`'s exit-code contract does not change.

**S2 — `init` does not open an interview it cannot run.** Before handing the terminal to the setup Pi, `init` resolves credentials; when no provider is ready it does not open the interview, prints the ways out, and continues with the rest of the run so the configuration is still written.
Observable: with no credentials and pending roles, no `_run_interview` call happens, the message names the remedies, and the configuration file is still written.

**S3 — when it looks like Claude Code and nothing is ready, `init` offers to install the bridge.** The offer appears only when all of these hold: an interactive terminal, `pi` on PATH, no provider ready, `claude` on PATH or `~/.claude` present, and `.pi/settings.json` does not already declare `github.com/earendil-works/pi-claude-code`. It shows the command, that its usage counts against the Claude quota, that it is experimental, and the two scopes with their consequence: `-l` writes `.pi/settings.json` and only loads after project trust, without `-l` it writes `~/.pi/agent/settings.json` and affects every project. Default is No.
Observable: answering No prints the command and changes nothing; there is no prompt at all when the terminal is not interactive or a provider is ready.

**S4 — installing verifies only what is verifiable.** On Yes, `init` runs the chosen `pi install` form, then reads back the settings file that scope writes and reports what it found. A failed install warns and the run continues. It never claims the provider works: loading depends on project trust and on `claude` being logged in, and the message says so and points at `/claude-code-status` inside Pi.
Observable: a successful install reports the declaration and the two caveats and does not print any claim of a working provider; a refused or failing install leaves the run intact.

## Tasks

| ID | Specs | State | Commit | Task |
| --- | --- | --- | --- | --- |
| P1 | S1, S2 | pending | - | `hc` and credentials in `doctor`, and `init` refusing an interview it cannot run. |
| P2 | S3, S4 | pending | - | The interactive offer, both install scopes, and verifying only the declaration. |

## Log

**L1** (user, 2026-11-26): "Creo que estaría bien mostrar un selector interactivo donde le ofrezcamos ejecutar el comando desde el propio init, para que una vez instalado con success, continuamos de forma habitual", and chose that the prompt offers both scopes rather than torcha picking one.

**L2** (correction recorded): a `pi auth check` without `--provider` or `--model` errors, so the preflight cannot ask Pi without naming a provider; the provider candidates come from the keys of `~/.pi/agent/auth.json`, and `--no-refresh` keeps the check free of side effects.
