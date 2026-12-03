# long-run

Keeps the tokens down in a Claude Code session that works toward one goal for hours or days. Claude Code's `/goal` keeps such a session working until a separate check finds the goal met; this plugin makes each of its turns cheaper.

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
| `/long-run:start [goal]` | Agrees on the goal's condition, limits and what needs you, and writes them to `.long-run/<name>.md` (kept out of git). It checks that nothing turns compaction off, and gives you two lines to type: `claude --resume <session id> --autocompact 100000`, which restarts into the conversation with the main thread compacting at 100k tokens for that launch only, and the `/goal` line. The goal's condition also holds when a limit is reached or the work needs you, so the session stops then. The session hands each step to a worker, with what needs you, keeps one journal line per step, checks a token or hour limit before each worker, and checks its token use every 5 steps. |
| `long-run:worker` | The subagent for each step. It compacts its context at 100k tokens, keeps long output in files and searches them, and ends with a report of at most 150 words. |
| `/long-run:usage [session]` | Reports where a session's tokens went: the main thread and each subagent, with turns, tokens read, average and peak context, compactions, and the tool output that filled the context. Without an argument it reports the current session. |

`/goal` itself does the rest: it keeps the session working, restores the goal after compaction and after `claude -c`, waits out a usage limit, and shows the elapsed time, turns and tokens.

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

Python 3.11 or later for the report script, which uses only the standard library and only reads transcripts. Claude Code 2.1.296 or later, for `/goal` and `autoCompactWindow` in a subagent's definition. The report's worker numbers are exact for transcripts written by 2.1.307 or later: earlier versions wrote placeholder usage for streamed subagent replies.

## Tests

```
python3 -m unittest discover -s plugins/long-run/tests
claude plugin validate plugins/long-run
```

The tests cover the report script. The skills and the worker were checked in a live session.
