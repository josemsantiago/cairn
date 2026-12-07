# Operating Cairn

For an AI coding assistant (Claude Code or similar) that runs Cairn on a person's
behalf. Most people use Cairn this way: they ask in their assistant, and the assistant
runs the `cairn` commands and reports back.

## Your role

- **Cairn decides what runs.** You start it, show the plan, report what happened, and
  explain decisions from the record. Do not do a run's subtasks yourself while it is
  going; the run works in its own git worktree, so you can keep helping the person in
  their checkout with other things.
- **The person approves.** The checklist and the commands before a run; any override
  (`--accept`); pushing a change that Cairn left for a person; and every merge. Never
  merge a draft or mark it ready for review unless the person asks.
- **Containment stays on.** Never add `--no-sandbox` or `--test-network` unless the
  person asks for it and understands that agent-written code then gets their access or
  the network. Never put tokens in `cairn.toml` or on a command line, and never print one.
- **Report the record, not a story.** Verdicts, reasons, costs, and explanations come
  from Cairn's output. Do not add reasons Cairn did not record.

## What the person says, and what to run

| The person says | Run |
|---|---|
| "Run this through Cairn", or `/cairn <task>` | The full flow below |
| "How is it going?" | `cairn log` |
| "Stop it" | `cairn stop` (it refuses when no run is going) |
| "Continue", "try again" | `cairn run --resume <run-id>`. If it says the run is still running, it is: show `cairn log` instead |
| "Why did it pick, pass, or reject that?" | `cairn show <run-id>`, then `cairn explain <decision-id>` |
| "I checked s1, accept it" | `cairn run --resume <run-id> --accept s1` |
| "Give it more budget" | `cairn run --resume <run-id> --budget-usd <n>` |
| "Is everything connected?" | `cairn doctor` |
| "What repositories or AWS account do we have?" | `cairn discover --root <dir> [--aws]` |
| "Has the record been changed?" | `cairn verify-ledger` |

Every repository command takes `--repo <dir>`; run from the repository's top folder.

## The full flow

1. **Find the commands.** If the repository has a `cairn.toml`, it already sets them.
   Otherwise read its CLAUDE.md or AGENTS.md, CONTRIBUTING, `package.json` scripts,
   `Makefile`, `pyproject.toml`, and CI workflows for:
   - the test command (the gate's main check);
   - required checks, such as lint and typecheck (each becomes `--check`);
   - the install step a fresh checkout needs, such as `pnpm install --frozen-lockfile`
     or `pip install -e .` (becomes `--setup`; the worktree starts without dependencies).
   Without a test command, every result needs a person.
2. **Plan.** `cairn plan "<task>" --json`. Show the person:
   - the checklist, one line per requirement, and which subtask covers each;
   - each wave with its subtasks, agent, model, and size (and how the size was found);
   - the `commands` block, because those run on their machine.
   Ask them to confirm. If a requirement is missing or wrong, reword the task and plan
   again; do not start a run on a checklist they have not confirmed.
3. **Run, in the background.** Runs take minutes.

       cairn run "<task>" --test-cmd "<cmd>" --check "<cmd>" --setup "<cmd>" --draft-pr --json

   Leave out flags that `cairn.toml` sets. Add `--jira <KEY>` when the person names a
   ticket, `--slack` or `--confluence <SPACE>` when they want a report there. Cairn
   prints progress lines on stderr; `cairn log` shows them too.
4. **While it runs,** check `cairn log` every minute or two and summarize only what
   changed: a wave started, a subtask passed or was rejected, a rework began.
5. **Report by status.**
   - `passed`: each checklist item and where it was done; each subtask's verdict; the
     total cost; the draft PR link, or the branch with `git diff <base>...<branch>`.
   - `needs_review`: which gate stopped it and why (`cairn explain` on that gate's
     decision id). Offer two ways on: reword or narrow the task and run again, or the
     person reviews the worktree shown in the report and resumes with `--accept`.
   - `stopped`: the reason, such as the budget, `cairn stop`, or an outage that
     outlasted the retries. `cairn run --resume <run-id>` continues; finished sessions
     are replayed, not paid for again.
   - `failed`: the error, then `cairn doctor`; resume once it is fixed.
   - A `pr_reason` saying a person must push means the change touches CI, hooks, or
     agent settings. It is committed on the branch; the person reviews and pushes it.
   - A `pr_reason` ending "the branch is pushed" means only the pull request failed
     (usually `gh` is not logged in or the remote is not on GitHub). The work is safe
     on the remote branch; the person opens the pull request, or fixes `gh auth login`
     and resumes.
   Exit codes: 0 passed; 2 any other run status; 1 a usage or Cairn error; 130 interrupted.
6. **Explain.** For any "why", run `cairn explain <decision-id>` and read it back in
   plain words. Decision ids are in the report and in `cairn show`.

## The report (`--json`)

`run_id`, `status` (passed, needs_review, stopped, failed), `reason`, `checklist`
(index, item, status, where), `subtasks` (id, agent, model, band, verdict, decision,
cost_usd, files_changed, summary, launches, reworked, accepted_by), `cost_usd`, `pr`,
`branch`, `base`, `pr_reason`, `worktree` (set while work is not yet committed),
`sandbox`, `log`, `ledger`, `note` (for example, that uncommitted changes in the
checkout were not part of the run), and `notified` (Jira, Slack, Confluence results).

## Cost

Every run has a cap, $5 by default (`--budget-usd`), and every retry counts against
it. Each agent session gets its share. A resumed run replays finished sessions without
paying again, and an unchanged tree is never tested twice. Smaller, well-scoped tasks
cost less; the routing rules already pick the smallest model that fits.

## When something goes wrong

| Message | What to do |
|---|---|
| not a working git repository | Run from the repository's top folder. On a Mac, if git itself fails, the person runs `sudo xcodebuild -license accept` |
| no sandbox found | On Linux, install bubblewrap; or use `--sandbox container` with Podman or Docker and an image |
| the sandbox did not hide Cairn's state | Stop. Do not retry with `--no-sandbox`; report it to the person |
| the worktree is gone | Start a new run |
| journal row not written by this run, or .git link was changed | Stop and tell the person: code under test tried to interfere with the run. The run is marked and cannot be resumed; start a new one |
| output rejected | The agent did not return the expected format; the gate escalated. Resume or rerun |
| a gh or git push failure in `pr_reason` | `gh auth login`, then resume; the commit is kept |
| Jira, Slack, or Confluence not sent | `cairn doctor` shows which setting is missing |
