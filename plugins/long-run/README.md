# long-run

Starts a Claude Code session that works toward one goal for hours or days, in the background, and keeps its tokens down. Claude Code's `/goal` keeps the session working until a separate check finds the goal met; this plugin sets it up, starts it, and makes each of its turns cheaper.

```
/plugin install long-run --marketplace astrosteveo/astro-plugins
```

## Why

Each turn reads the whole context again, so a long session's tokens grow with the size of its context more than with its number of turns. A 15-hour session measured on 2026-12-02 read 1.47 billion tokens. Its 45 subagents read 90% of them, and 84% of their turns read more than 100k tokens, because their context grew to about 367k before it compacted. The same work with every context kept under 100k tokens reads about half as much.

## Use

```
/long-run:start make the parser accept every file in samples/
/long-run:usage
```

| Part | What it does |
| --- | --- |
| `/long-run:start [goal]` | Agrees on the goal's condition, limits and what needs you, writes them to `.long-run/<name>.md` (kept out of git), and checks that nothing turns compaction off. Then it starts the run with `claude --bg`: a background session in the same folder whose first prompt is `/goal <condition>`, which compacts at 100k tokens, and which keeps the launch options of the session that started it, such as `--plugin-dir`, `--settings`, `--permission-mode` and `--disallowedTools`. It waits until the run's `/goal` takes the condition. `claude agents` lists the run and `claude attach <id>` opens it. |
| The run | Follows [run.md](skills/start/run.md), which the launch adds to its system prompt. It hands each step to a worker, with what needs you, keeps one journal line per step in the plan, checks the plan's limits before each worker, and checks its token use every 5 steps. The goal's condition also holds when a limit is reached or the work needs you, so the run stops then. |
| `long-run:worker` | The subagent for each step. It compacts its context at 100k tokens, keeps long output in files and searches them, and ends with a report of at most 150 words. |
| `/long-run:usage [session]` | Reports where a session's tokens went: the main thread and each subagent, with turns, tokens read, average and peak context, compactions, and the tool output that filled the context. Without an argument it reports the current session. Give it the run's id, which `/long-run:start` and `claude agents` show, to report the run. |

`/goal` itself does the rest: it keeps the session working, restores the goal after compaction and after `claude -c`, waits out a usage limit, and shows the elapsed time, turns and tokens. A permission prompt in the run waits until you answer it in `claude attach`.

## Measured

Three sessions read the same 140k tokens in a subagent, one part per turn:

| Setup | Context of each subagent turn (k tokens) |
| --- | --- |
| `long-run:worker`, with `autoCompactWindow: 100000` in its frontmatter | 20, 46, 70, 47, 71, 24, 48 |
| a general-purpose subagent, with `autoCompactWindow: 100000` in the settings | 20, 47, 70, 48, 72, 24, 49 |
| a general-purpose subagent, without the setting | 20, 46, 70, 94, 118, 142, 169 |

All three answered correctly. The setting applies to subagents as well as to the main thread. A settings file created during a session takes effect only at the next start.

## Limits of the report

- It counts the calls recorded in the transcripts. `/goal`'s checks and other background calls leave no message there, so a session's real total is somewhat higher.
- With `/advisor`, one message's input adds up several model calls, so its context is overstated.

## Requirements

Python 3.11 or later for the scripts, which use only the standard library. Claude Code 2.1.307 or later: `--autocompact` and `autoCompactWindow` in a subagent's definition need 2.1.304 and 2.1.296, and earlier versions wrote placeholder usage for streamed subagent replies. The launch reads the starting session's options from `/proc`. Where it can't, as on macOS, the skill asks you before it starts the run without them.

## Tests

```
python3 -m unittest discover -s plugins/long-run/tests
claude plugin validate plugins/long-run
```

The tests cover the report and launch scripts. The skills, the run and the worker were checked in live sessions.
