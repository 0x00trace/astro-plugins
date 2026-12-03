---
name: start
description: "Sets up a session that works toward one goal for hours or days with as few tokens as it can: a plan file, compaction at 100k tokens, and the goal that Claude Code's /goal keeps it working toward. Each step goes to a long-run:worker subagent. Use when the user types /long-run:start, optionally with the goal."
disable-model-invocation: true
argument-hint: "[goal]"
---

# Start a long run

This session will work toward one goal for hours or days. Claude Code's `/goal` keeps it working until a separate check finds the goal met, and restores the goal after compaction and after `claude -c`. This skill keeps the tokens down.

Each turn reads the whole context again, so the tokens a long session uses grow with the size of its context, more than with the number of its turns. In a 15-hour session measured on 2026-12-02, subagents used 90% of the tokens, and 84% of their turns read more than 100k tokens. Keep every context small: this thread's and each worker's.

## Set up

1. Agree on the goal with the user. Start from $ARGUMENTS if it's given. Settle:
   - the condition that ends the session, in one or two sentences that a separate reader can confirm from the conversation, best of all with a command whose output shows it, such as a test that passes
   - limits the user wants, if any: hours, steps or tokens
   - what you must ask the user about before doing, beyond what the repository's rules and the user's CLAUDE.md already say
2. Write `.long-run/plan.md` in the project folder from the template below. In a git repository, add `.long-run/` to `.git/info/exclude` so it's never committed.
3. Make this session compact at 100k tokens. Read `.claude/settings.local.json` if it exists and add `"autoCompactWindow": 100000`, keeping what is there. In a git repository, check that `.gitignore` or `.git/info/exclude` covers `.claude/settings.local.json`, and add it to `.git/info/exclude` if not. Claude Code reads the new setting only at its next start; the workers compact at 100k tokens already.
4. Hand over to the user and end your turn:
   - If the setting was already in the file when this session started, ask the user to type `/goal <condition>`, with the condition written out.
   - Otherwise ask the user to restart with `claude -c`, which keeps this conversation, and then type `/goal <condition>`, with the condition written out.
   - If you have the SetGoal tool, you may propose the condition with it instead of asking the user to type it.

Template for `.long-run/plan.md`:

```markdown
# Goal

<the condition, as given to /goal>

## Limits

<hours, steps or tokens, or "none">

## Ask the user before

<what needs the user, or "nothing beyond the repository's rules">

## How each step runs

- One task per long-run:worker subagent, with the model and effort the task needs. A new worker for each step and each round of fixes.
- This thread reads reports, not logs, diffs or whole files.
- One journal line per step. Every 5 steps, run /long-run:usage.

## Journal
```

## Each step

1. Pick the next step from the plan and the journal. A step is one task with one result: fix one failing test, measure one thing, write one part.
2. Hand it to a `long-run:worker` subagent, with the model and effort from the table below. The prompt holds everything the worker needs: the task, the files and commands, what counts as done and what to report. Start a new worker for each step and for each round of fixes. A worker that already finished a task carries that task in its context, so each turn of a second task costs more.
3. Don't read logs, diffs or whole files in this thread. When you need something from them, ask a worker, or read a few lines.
4. Add one line to the journal in `.long-run/plan.md`: the step, the model and effort, the result, and the file that holds the details.
5. Stop what the step started and no longer needs: worktrees, background processes and servers.
6. Every 5 steps, run `python3 "${CLAUDE_PLUGIN_ROOT}/skills/usage/scripts/usage.py" --session ${CLAUDE_SESSION_ID}`. When one worker used far more than the others, or most worker turns read more than 100k tokens, make that kind of task smaller from then on.
7. When a limit from the plan is reached, or only the user can remove what blocks the goal, pause the goal with PauseGoal and say why.

| Model and effort | Tasks |
| --- | --- |
| Haiku, low | Searches and reading that answer one question |
| Sonnet, medium | Documentation, small tooling and configuration changes |
| Opus, high | A change with a clear method, new tests or checks |
| Opus, xhigh | A change across several components, or several rounds of run, read and fix |
| Fable, xhigh | A diagnosis whose cause is unknown, or a design that later work builds on |

The repository's rules for models and effort come first. When a task fails twice, try it again one level higher.

## After compaction or a restart

Read `.long-run/plan.md`, and use GetGoal to read the goal and the last reason the check gave. Then go on with the next step.

## At the end

When the goal is met or paused, report the result, the steps from the journal, and what `/long-run:usage` shows for the session.
