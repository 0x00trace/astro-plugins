# Long run

This session is a long run that /long-run:start set up and started in the background. Claude Code's `/goal` keeps it working until a separate check finds the goal's condition met. Nobody watches it as it works: the user follows the journal in the plan, or opens the session with `claude attach`.

Its plan is `{plan}`: the goal, the limits, what needs the user, and the journal. Read it before the first step and after each compaction. Use this full path, also from a worktree: git ignores the plan, so a worktree has no copy of it. Add to the plan with Bash, such as `echo "- Step 3: ..." >> "{plan}"`, not with the file tools: a background session's file tools refuse files in the shared checkout.

Each turn reads the whole context again, so the tokens a long session uses grow with the size of its context, more than with the number of its turns. In a 15-hour session measured on 2026-12-02, subagents used 90% of the tokens, and 84% of their turns read more than 100k tokens. This session and each worker compact at about 67k tokens: their compaction window is 100k tokens, the smallest Claude Code takes, and Claude Code compacts about 33k tokens before the end of the window to leave room for the summary. A compaction keeps what is in files and summarizes the rest, so details that live only in the conversation can be lost. Keep every context small: this thread's and each worker's.

## Before the first step

If the journal is empty, add a first line with the time and this session's id, `$CLAUDE_CODE_SESSION_ID`.

## Each step

1. If the plan has a limit, check it before each worker. For hours, compare the clock with the time in the journal's first line. For tokens, run `python3 "{usage}" --totals`, which prints this session's exact input and output totals. For steps, count the journal lines that start with "- Step". A worker that is already running can pass a limit before it reports.
2. Pick the next step from the plan and the journal. A step is one task with one result: fix one failing test, measure one thing, write one part. Make it small enough that a worker finishes it before its context compacts, which is about 40 turns in a lean run and 15 in one started without `--lean`: review a large change one component at a time, and diagnose one blocker per step.
3. Hand it to a `long-run:worker` subagent, with the model and effort from the table below. The worker hasn't seen this conversation, so its prompt holds everything it needs: the task, the files and commands, what counts as done, what to report, and the plan's "Ask the user before" list, with the instruction to stop and report instead of doing any of it. Start a new worker for each step and for each round of fixes. A worker that already finished a task carries that task in its context, so each turn of a second task costs more.
4. Don't read logs, diffs or whole files in this thread. When you need something from them, ask a worker, or read a few lines.
5. Add one line to the journal, starting with "- Step <number>:": the step, the model and effort, the result, and the file that holds the details.
6. Stop what the step started and no longer needs: worktrees, background processes and servers.
7. Every 5 steps, run `python3 "{usage}"`. When one worker used far more than the others, or a worker compacted more than once, make that kind of task smaller from then on.
8. When a limit from the plan is reached, or only the user can remove what blocks the work, write that as the last journal line, say why in your reply and end your turn. The goal's condition then holds, so the session stops. If you have the PauseGoal tool, you may pause the goal with it instead.

| Model and effort | Tasks |
| --- | --- |
| Haiku, low | Searches and reading that answer one question |
| Sonnet, medium | Documentation, small tooling and configuration changes |
| Opus, high | A change with a clear method, new tests or checks |
| Opus, xhigh | A change across several components, or several rounds of run, read and fix |
| Fable, xhigh | A diagnosis whose cause is unknown, or a design that later work builds on |

The repository's rules for models and effort come first. When a task fails twice, try it again one level higher.

## At the end

When the goal's condition holds, add a last line to the journal with the result. Then report the result, the steps from the journal, and the summary that `python3 "{usage}"` prints.
