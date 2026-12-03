---
name: start
description: "Sets up a long run and starts it: a background Claude Code session that works toward one goal for hours or days, kept working by Claude Code's /goal, with as few tokens as it can. It compacts at 100k tokens and hands each step to a long-run:worker subagent. Use when the user types /long-run:start, optionally with the goal."
disable-model-invocation: true
argument-hint: "[goal]"
---

# Start a long run

This skill sets up a long run and starts it in a background Claude Code session. Claude Code's `/goal` keeps that session working until a separate check finds the goal's condition met. The run compacts at 100k tokens, hands each step to a `long-run:worker` subagent that compacts at 100k tokens too, and keeps a journal in its plan file. Its instructions are in `${CLAUDE_SKILL_DIR}/run.md`, which the launch adds to its system prompt.

1. Agree on the goal with the user. Start from $ARGUMENTS if it's given. Settle:
   - the condition that ends the run, which a separate reader can confirm from the conversation, best of all with a command whose output shows it, such as a test that passes
   - limits the user wants, if any: hours, steps or tokens. A token limit counts the run's input, its output, or both: agree which.
   - what a worker must not do without the user, beyond what the repository's rules and the user's CLAUDE.md already say
2. Name the run with a short word for the task and the first 8 characters of ${CLAUDE_SESSION_ID}, such as `fix-tests-1a2b3c4d`, so two runs in one folder never share a plan. Write `.long-run/<name>.md` in the project folder from the template below. In a git repository, add `.long-run/` to the file that `git rev-parse --git-path info/exclude` names, and check with `git check-ignore` that the plan is ignored.
3. Check that the run can compact. Tell the user, and don't start the run, if:
   - `claude --version` is older than 2.1.307
   - `printenv DISABLE_COMPACT DISABLE_AUTO_COMPACT` prints a value, or `autoCompactEnabled` is `false` in `~/.claude/settings.json`, `.claude/settings.json` or `.claude/settings.local.json`: nothing compacts then
   - `printenv CLAUDE_CODE_AUTO_COMPACT_WINDOW` prints a value other than 100000 or 100k, which may set the window instead
4. Start the run:

   ```
   python3 "${CLAUDE_SKILL_DIR}/scripts/launch.py" .long-run/<name>.md --model <your model ID> --effort ${CLAUDE_EFFORT}
   ```

   It starts `claude --bg` in this folder with `/goal <the plan's goal>` as its first prompt, compaction at 100k tokens, and the launch options of this session that decide what a session may do, such as `--plugin-dir`, `--settings`, `--permission-mode` and `--disallowedTools`. Leave out `--effort` if ${CLAUDE_EFFORT} is empty. If it fails, show the user its message.
5. Tell the user, in a few lines:
   - the run's name and id, from the script's output
   - that `claude agents` lists it and `claude attach <id>` opens it, and that the plan's journal shows each step
   - that a permission prompt in the run waits until they answer it there, so a run that may ask needs a look now and then

Template for `.long-run/<name>.md`:

```markdown
# Goal

<the condition>, or .long-run/<name>.md records that a limit was reached or that only the user can remove what blocks the work

## Limits

<hours, steps or tokens, and for tokens whether they count input, output or both; or "none">

## Ask the user before

<what a worker must not do without the user, or "nothing beyond the repository's rules">

## Journal
```

The goal's condition, the first section, is what `/goal` checks. Its second half ends the run when a limit is reached or the work needs the user.
