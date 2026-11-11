# Cairn: guide for AI coding assistants

Cairn is an orchestrator whose own code, not the AI model, decides what each agent
does, so every run can be reproduced, audited, and explained. People mostly use it
through an assistant such as Claude Code. Two kinds of work happen here:

- **Running Cairn for a person** (planning, running, reporting, explaining): follow
  `cairn/data/operator.md`. `cairn install-skill` also installs it beside the `/cairn`
  skill, so it is available in every repository.
- **Changing Cairn itself:** follow the rest of this file.

## Layout

| Path | What is there |
|---|---|
| `cairn/run/` | The run loop (`orchestrate.py`), the session executor (`claude_code.py`), `sandbox.py`, `state.py`, `sizing.py`, `notify.py` |
| `cairn/planner/`, `cairn/router/` | Checklist and waves; versioned routing rules (`policy.py`) |
| `cairn/verify/`, `cairn/security/` | The gate; autonomy rules, quarantine, agent capabilities |
| `cairn/ledger/`, `cairn/durable/`, `cairn/explain/` | Signed decision record, journal, explanations |
| `cairn/integrations/`, `cairn/triggers/`, `cairn/discover/` | GitHub, Jira, Slack, Confluence; cron and webhooks; AWS |
| `cairn/cli.py`, `cairn/doctor.py` | Commands, the `/cairn` skill text |
| `tests/` | The suite; `test_isolation.py` holds every security exploit as a test |
| `docs/` | `DECISIONS.md` (why), `RESEARCH.md` (cited basis), `ROADMAP.md` (next) |
| `presentation/` | Deck builders; the `.pptx` files are generated from them |

## Run the tests

    .venv/bin/python -m pytest -q

All must pass before any change is done. The suite never calls a model. On a Mac whose
`/usr/bin/git` fails with an Xcode license message, put
`/Library/Developer/CommandLineTools/usr/bin` first on PATH, or accept the license.

## Rules that must not break

These are the design. A change that weakens one needs the author's explicit approval.

1. **No model decides control flow.** Planning order, routing, gating, and delivery are
   code. A model only writes code at a node or returns a verdict that code combines.
2. **Every decision is recorded before the action it allows**, signed and chained.
   Explanations are rendered from stored numbers by templates, never by a model.
3. **The author never approves itself.** A pass needs two kinds of checker; the writer's
   self-report is never a passing verifier.
4. **Agent-controlled code is contained.** Keep: state outside the repository; the
   sandbox policy (no credentials, no state, no network or local sockets, writes only to
   the worktree, temp, and Cairn's cache); the guarded journal; git pinned to the
   recorded worktree folder; the commit bound to the tree that was tested and reviewed;
   sessions with `--setting-sources user`, `--strict-mcp-config`, and no `--agent`.
   `cairn.toml` must never be able to weaken any of this.
5. **Merge, deploy, delete, and install always need a person.** Reversible steps
   (branch, push, draft PR, comment) only after the gate passes; changes to CI, hooks,
   or agent settings are never pushed automatically.
6. **Retry only what is transient**, charge every attempt to the budget, and never
   record a step that is still failing, so resume can try it again.

## Writing style

The suite lints this project's docs and tests. Write short, specific, human sentences:
no hype words, no filler, no em dashes in prose. In tests, avoid more than two bare
truthiness asserts per test and give comparisons a message.

## When behavior changes

Update, in the same change: the tests, `README.md`, `SECURITY.md` if containment
changed, `docs/DECISIONS.md` for a design decision, and the deck builders in
`presentation/` (then rebuild the decks). Documentation must describe only what is
built.

## Commits and safety

- Never push, rewrite history, or delete branches without the author asking.
- Do not add authorship, attribution, or co-author lines to files or commits; the
  author maintains `AUTHORS.md` and `LICENSE`.
- Never commit secrets, `.env` files, or anything from Cairn's state folder.

## License

Copyright (c) 2026 Jose Santiago Echevarria (jose.santiago.echevarria@outlook.com).
Research work, licensed to AidFinder under `LICENSE`; any other use requires a written
license agreement.
