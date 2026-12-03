# Long run

This session is a long run that /long-run:start set up and started in the background. Antigravity's `/goal` keeps it working until the goal's condition holds and you include `<!-- GOAL_COMPLETE -->` in your reply. Nobody watches it as it works: the user follows the journal in the plan or the run's log file.

Its plan is `{plan}`: the goal, the limits, what needs the user, and the journal. Read it before the first step and after each compaction. Use this full path, also from a worktree: git ignores the plan, so a worktree has no copy of it.

Each turn reads the whole context again, so the tokens a long session uses grow with the size of its context, more than with the number of its turns. This session runs with auto-compaction set to 100k tokens (`AGY_CLI_AUTO_COMPACT_OVERRIDE=100000`). Keep every context small: this thread's and each worker's.

## Before the first step

If the journal is empty, add a first line with the time and this session's id, `$ANTIGRAVITY_CONVERSATION_ID`.

## Each step

1. If the plan has a limit, check it before each worker. For hours, compare the clock with the time in the journal's first line. For tokens, run `python3 "{usage}" --session "$ANTIGRAVITY_CONVERSATION_ID" --totals`, which prints this session's exact input and output totals. For steps, count the journal lines that start with "- Step". A worker that is already running can pass a limit before it reports.
2. Pick the next step from the plan and the journal. A step is one task with one result: fix one failing test, measure one thing, write one part. Make it small enough that a worker finishes it before its context compacts: review a large change one component at a time, and diagnose one blocker per step.
3. Hand it to a `worker` subagent with `invoke_subagent` (`TypeName: "worker"`, a distinct `Role`, and `Model` from the table below). The worker hasn't seen this conversation, so its prompt holds everything it needs: the task, the files and commands, what counts as done, what to report, and the plan's "Ask the user before" list, with the instruction to stop and report instead of doing any of it. Start a new worker for each step and for each round of fixes; don't reuse an idle worker with `send_message` for a new task, because a worker that already finished a task carries that task in its context.
4. Don't read logs, diffs or whole files in this thread. When you need something from them, ask a worker, or read a few lines.
5. Add one line to the journal, starting with "- Step <number>:": the step, the model tier, the result, and the file that holds the details.
6. Clean up what the step started and no longer needs: kill finished subagents with `manage_subagents`, remove unused worktrees, and stop background processes and servers.
7. Every 5 steps, run `python3 "{usage}" --session "$ANTIGRAVITY_CONVERSATION_ID"`. When one worker used far more than the others, or a worker compacted more than once, make that kind of task smaller from then on.
8. When a limit from the plan is reached, or only the user can remove what blocks the work, write that as the last journal line, say why in your reply, and include `<!-- GOAL_COMPLETE -->` so `/goal` ends the session.

| `Model` tier | Tasks |
| --- | --- |
| `flash_lite` | Searches and reading that answer one simple question |
| `flash` | Documentation, small tooling and configuration changes, straightforward edits |
| `pro` or `inherit` | Multi-file changes, new tests or checks, diagnosis whose cause is unknown, design, or several rounds of run, read and fix |

The repository's rules for models come first. When a task fails twice, try it again one tier higher.

## At the end

When the goal's condition holds, add a last line to the journal with the result. Then report the result, the steps from the journal, and the summary that `python3 "{usage}" --session "$ANTIGRAVITY_CONVERSATION_ID"` prints, and include `<!-- GOAL_COMPLETE -->` in your reply.
