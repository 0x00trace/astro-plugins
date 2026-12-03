---
name: start
description: "Sets up a session that works toward one goal for hours or days with as few tokens as it can: a plan file, compaction at 100k tokens, and the goal that Claude Code's /goal keeps it working toward. Each step goes to a long-run:worker subagent. Use when the user types /long-run:start, optionally with the goal."
disable-model-invocation: true
argument-hint: "[goal]"
---

# Start a long run

This session will work toward one goal for hours or days. Claude Code's `/goal` keeps it working until a separate check finds the goal's condition met. This skill keeps the tokens down.

Each turn reads the whole context again, so the tokens a long session uses grow with the size of its context, more than with the number of its turns. In a 15-hour session measured on 2026-12-02, subagents used 90% of the tokens, and 84% of their turns read more than 100k tokens. Keep every context small: this thread's and each worker's.

## Set up

1. Agree on the goal with the user. Start from $ARGUMENTS if it's given. Settle:
   - the condition that ends the session, which a separate reader can confirm from the conversation, best of all with a command whose output shows it, such as a test that passes
   - limits the user wants, if any: hours, steps or tokens
   - what a worker must not do without the user, beyond what the repository's rules and the user's CLAUDE.md already say
2. Name the run with a short word for the task and the first 8 characters of ${CLAUDE_SESSION_ID}, such as `fix-tests-1a2b3c4d`, so two sessions in one folder never share a plan. Write `.long-run/<name>.md` in the project folder from the template below. In a git repository, add `.long-run/` to the file that `git rev-parse --git-path info/exclude` names, and check with `git check-ignore` that the plan is ignored.
3. Check compaction. The workers compact at 100k tokens from their own definition, which needs Claude Code 2.1.296 or later: check `claude --version`. The main thread compacts at 100k tokens when Claude Code starts with `--autocompact 100000`, which lasts for that launch only. Tell the user before going on if:
   - the version is older than 2.1.296
   - `printenv DISABLE_COMPACT DISABLE_AUTO_COMPACT` prints a value, or `autoCompactEnabled` is `false` in `~/.claude/settings.json`, `.claude/settings.json` or `.claude/settings.local.json`: nothing compacts then
   - `printenv CLAUDE_CODE_AUTO_COMPACT_WINDOW` prints a value other than 100000 or 100k, which may set the main thread's window instead
4. If the plan has an hour limit, write the start time under "Limits". If it has a token limit, agree whether it counts input, output or both, and write the start under "Limits": the exact totals that `python3 "${CLAUDE_PLUGIN_ROOT}/skills/usage/scripts/usage.py" --session ${CLAUDE_SESSION_ID} --totals` prints.
5. Write the goal's condition: the condition from step 1, then "or `.long-run/<name>.md` records that a limit was reached or that only the user can remove what blocks the work". The goal then also ends when a limit is reached or the work needs the user.
6. Hand over to the user and end your turn. Give them the two lines to type, written out:
   - `claude <the options this session started with> --resume ${CLAUDE_SESSION_ID} --autocompact 100000`, to restart into this conversation with the main thread compacting at 100k tokens. A resumed session doesn't get back options such as `--plugin-dir`, `--settings` or `--disallowedTools`, so the user repeats them. If they started this session with `--autocompact 100000` already, or would rather not restart, they skip it: the workers compact at 100k tokens either way.
   - `/goal <condition>`. If you have the SetGoal tool, you may propose the condition with it instead.

Template for `.long-run/<name>.md`:

```markdown
# Goal

<the condition, as given to /goal>

## Limits

<hours, steps or tokens, or "none">

## Ask the user before

<what a worker must not do without the user, or "nothing beyond the repository's rules">

## How each step runs

- One task per long-run:worker subagent, with the model and effort the task needs. A new worker for each step and each round of fixes.
- Each worker's prompt repeats "Ask the user before".
- This thread reads reports, not logs, diffs or whole files.
- One journal line per step. Every 5 steps, run /long-run:usage.

## Journal
```

## Each step

1. If the plan has a limit, check it before each worker: for hours, compare the clock with the start time; for tokens, run the usage script with `--totals` and compare with the start written in the plan. A worker that is already running can pass the limit before it reports. Then pick the next step from the plan and the journal. A step is one task with one result: fix one failing test, measure one thing, write one part.
2. Hand it to a `long-run:worker` subagent, with the model and effort from the table below. The worker hasn't seen this conversation, so its prompt holds everything it needs: the task, the files and commands, what counts as done, what to report, and the plan's "Ask the user before" list, with the instruction to stop and report instead of doing any of it. Start a new worker for each step and for each round of fixes. A worker that already finished a task carries that task in its context, so each turn of a second task costs more.
3. Don't read logs, diffs or whole files in this thread. When you need something from them, ask a worker, or read a few lines.
4. Add one line to the journal: the step, the model and effort, the result, and the file that holds the details.
5. Stop what the step started and no longer needs: worktrees, background processes and servers.
6. Every 5 steps, run `python3 "${CLAUDE_PLUGIN_ROOT}/skills/usage/scripts/usage.py" --session ${CLAUDE_SESSION_ID}`. When one worker used far more than the others, or most worker turns read more than 100k tokens, make that kind of task smaller from then on.
7. When a limit from the plan is reached, or only the user can remove what blocks the work, write that as the last journal line, say why in your reply and end your turn. The goal's condition then holds, so the session stops. If you have the PauseGoal tool, you may pause the goal with it instead.

| Model and effort | Tasks |
| --- | --- |
| Haiku, low | Searches and reading that answer one question |
| Sonnet, medium | Documentation, small tooling and configuration changes |
| Opus, high | A change with a clear method, new tests or checks |
| Opus, xhigh | A change across several components, or several rounds of run, read and fix |
| Fable, xhigh | A diagnosis whose cause is unknown, or a design that later work builds on |

The repository's rules for models and effort come first. When a task fails twice, try it again one level higher.

## After compaction or a restart

The goal's condition names the plan file. Read it, then go on with the next step. If you have the GetGoal tool, it also gives the last reason the goal's check gave.

## At the end

When the goal ends, report the result, the steps from the journal, and what `/long-run:usage` shows for the session.
