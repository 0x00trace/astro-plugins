# Review guide

Keep this short. The reviewer reads all of it on every run, and short guides get followed.

Each folder in `plugins/` is a Claude Code plugin: skills, hooks, and the Python or TypeScript scripts they run. Some also ship Codex skills and hooks in `codex/`. Check that installed helper links stay inside the plugin and each host loads its own hooks.

## What failure looks like here
- A skill tells Claude to run a script, flag, tool or command that doesn't exist, or that works differently from what the skill says.
- A hook throws, hangs, or prints where Claude Code shows it, so every session with the plugin installed breaks or slows down.
- A script that writes the user's files (memories and their `MEMORY.md` index, settings) or their GitHub issues and boards loses or overwrites what was there, or writes outside what it owns.
- A Python script imports a package outside the standard library, or uses a feature newer than Python 3.11.
- A plugin's Claude Code, Codex or Antigravity manifests disagree on its version, or a marketplace entry gets a version.
- A pull request that changes a plugin's version without being a release. Versions change only in a release pull request, which changes nothing else.
- Two parts of a plugin contradict each other: a skill and its README, a skill and a hook, or two skills that claim the same trigger.

## Always check
- For PR reminder hooks, check the command boundary with a quoted multiline body followed by `--dry-run`, an apostrophe in a heredoc, and `&&` followed by a newline and another command. Single-line examples miss both skipped reminders and false positives.

## Skip
- `plugins/*/evals/fixtures/`: their bugs and failing tests are planted on purpose.
- The `graders/` symlinks in plain-english's eval cases. Review their targets in `evals/style-graders/`.

## Don't flag
- Style, formatting, naming, or cleanup. ruff and /simplify handle those.
- Wording in a skill or README, unless it makes Claude do the wrong thing or states something false.
- Missing tests for skill text. Skills are checked by running them; unit tests cover only the scripts a skill ships.
- Settings the user would have to make on purpose, such as an inherited `GIT_DIR`, a relative path in an environment variable, a session that leaves the plugin's own MCP server out, or a process killed from outside. Earlier reviews raised these and none reproduced in use. Still flag anything a file in the checkout can trigger.
- Behavior that comes from Claude Code, Codex or Antigravity themselves, or from prompt text copied from them unchanged.

## Evidence
- Cite file:line and the input or path that triggers each finding. Do not guess from a name.
- Flag a bug class once and list every instance, rather than one finding per instance.
