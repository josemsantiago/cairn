# Cairn

@AGENTS.md
@cairn/data/operator.md

## In Claude Code

- `/cairn <task>` runs the full flow in any repository once `cairn install-skill` has
  installed the skill; the operator guide above is installed beside it.
- Start `cairn run` with the Bash tool in the background, then follow it with
  `cairn log`, rather than waiting on it.
- Claude Code asks the person to approve each `cairn run`; read the command back to
  them first, including every `--test-cmd`, `--check`, and `--setup`.
