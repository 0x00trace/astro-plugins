# long-run

Starts a Claude Code or Antigravity session that works toward one goal for hours or days, in the background, and keeps its tokens down. `/goal` keeps the session working until its condition holds; this plugin sets it up, starts it, and makes each of its turns cheaper.

## Install

**Claude Code:**

```
/plugin install long-run --marketplace astrosteveo/astro-plugins
```

**Antigravity:**

```bash
agy plugin install ./plugins/long-run
```

Or load it directly from a local checkout in `~/.gemini/config/plugins.json` so edits take effect without reinstalling:

```json
{
  "entries": [
    {
      "path": "/path/to/astro-plugins/plugins",
      "include_only": ["long-run"]
    }
  ]
}
```

## Why

Each turn reads the whole context again, so a long session's tokens grow with the size of its context more than with its number of turns. A 15-hour session measured on 2026-12-02 read 1.47 billion tokens. Its 45 subagents read 90% of them, and 84% of their turns read more than 100k tokens, because their context grew to about 367k before it compacted. The same work with every context kept under 100k tokens reads about half as much.

## Use

```
/long-run:start make the parser accept every file in samples/
/long-run
/long-run:usage
```

| Part | What it does |
| --- | --- |
| `/long-run:start [goal]` | Agrees on the goal's condition, limits and what needs you, writes them to `.long-run/<name>.md` (kept out of git), and checks that compaction and `/goal` work. Then it starts a background session in the same folder with `/goal <condition>`, a compaction window of 100k tokens, and the launch options of the session that started it. It waits until `/goal` takes the condition. |
| The run | Follows [run.md](skills/start/run.md) (Claude Code) or [run-antigravity.md](skills/start/run-antigravity.md) (Antigravity). It hands each step to a fresh worker subagent with what needs you, keeps one journal line per step in the plan, checks the plan's limits before each worker, and checks its token use every 5 steps. When a limit is reached or the work needs you, it records that in the plan and stops. |
| `worker` (`long-run:worker` in Claude Code) | The subagent for each step. It compacts its context before 100k tokens (at about 67k in Claude Code), keeps notes and long output in files and searches them, and ends with a report of at most 150 words. |
| `/long-run` (Claude Code) | Opens the **Long runs** pane beside the chat. It lists the runs going in every folder, marked with their folder, and the runs in this folder's `.long-run/`. The button at its top (or `s` while the pane has the keyboard) switches between **All folders** and **This folder**, as `/long-run all` and `/long-run here` do, and the choice holds in later sessions. For each run it shows the state (working, needs you, stopped, done, failed, or not running), how long it has run, its step count, its last journal entry, and the workers it has going now with their model and last activity. Select a run (ctrl+x tab, then Enter) to see its newest journal entries, its goal, and the `claude attach` and `/long-run:usage` commands for it. The pane checks every 5 seconds with `claude agents --json`; while that command fails it keeps the states it last reported, and shows runs as unknown until it has answered once. It opens by itself when a session starts while a run is going, or when a run starts. A toast tells you when a run the pane lists starts, needs you, or stops, and a desktop notification tells you when one needs you or stops. A session that is itself a run stops checking, and a session with nobody to show the pane to (`claude -p`, the SDK) checks only when you run `/long-run`. |
| `/long-run:usage [session]` | Reports where a Claude Code or Antigravity session's tokens went: the main thread and each subagent, with turns, tokens read, average and peak context, compactions, and the tool output that filled the context. Without an argument it reports the current session. Give it a run's id (or prefix) to report the run. |

### Runtime details

| Behavior | Claude Code | Antigravity |
| --- | --- | --- |
| Background launch | `claude --bg --autocompact 100000` with `--append-system-prompt`; with `--lean`, also `--strict-mcp-config`, a short `--tools` list and the plugins the run doesn't need off, so each turn starts at about 15k tokens instead of 33k | Detached `agy -p --output-format stream-json` with `AGY_CLI_AUTO_COMPACT_OVERRIDE=100000` |
| Forwarded options | `--plugin-dir`, `--settings`, `--permission-mode`, `--disallowedTools`, etc. | `--mode`, `--sandbox`, `--dangerously-skip-permissions`, `--settings`, `--add-dir`, `--project`, `--agent` |
| Follow or open | The `/long-run` pane, `claude agents`, `claude attach <id>`, `.long-run/<name>.md` | `agy conversations list`, `.long-run/<name>.md`, `.long-run/<name>.log`, `kill <pid>`, `agy -r <id>` |
| Permissions | Prompts pause until answered in `claude attach` | Headless `agy -p` cannot pause; tools needing interactive approval are soft-denied unless allowed by settings or flags |
| Worker subagent | `long-run:worker` (`autoCompactWindow: 100000`) | `worker` (`subagent: true`, `mainAgent: false`; inherits `AGY_CLI_AUTO_COMPACT_OVERRIDE=100000`) |

## Measured

Three Claude Code sessions read the same 140k tokens in a subagent, one part per turn:

| Setup | Context of each subagent turn (k tokens) |
| --- | --- |
| `long-run:worker`, with `autoCompactWindow: 100000` in its frontmatter | 20, 46, 70, 47, 71, 24, 48 |
| a general-purpose subagent, with `autoCompactWindow: 100000` in the settings | 20, 47, 70, 48, 72, 24, 49 |
| a general-purpose subagent, without the setting | 20, 46, 70, 94, 118, 142, 169 |

All three answered correctly. The setting applies to subagents as well as to the main thread. A settings file created during a session takes effect only at the next start.

## Limits of the report

- It counts the calls recorded in the transcripts. `/goal`'s checks and other background calls leave no message there, so a session's real total is somewhat higher.
- With `/advisor` in Claude Code, one message's input adds up several model calls, so its context is overstated.

## Requirements

- Python 3.11 or later for the scripts, which use only the standard library.
- **Claude Code** 2.1.307 or later (`--autocompact` and `autoCompactWindow` need 2.1.304 and 2.1.296, and earlier versions wrote placeholder usage for streamed subagent replies).
- **Antigravity CLI (`agy`)** 1.5.19 or later (`AGY_CLI_AUTO_COMPACT_OVERRIDE` across eligible models needs 1.5.15, and `agy conversations list` 1.5.19).
- The launch reads the starting session's options from `/proc`. Where it can't, as on macOS, the skill asks you before it starts the run without them.

## Tests

```
python3 -m unittest discover -s plugins/long-run/tests
claude plugin test plugins/long-run
claude plugin validate plugins/long-run
agy plugin validate --strict plugins/long-run
```

The tests cover the report and launch scripts for both runtimes, and the pane: what it lists, its run view, and when it tells you a run changed. The skills, the run, the worker and the pane were checked in live sessions.

The pane is a hooks module (`hooks/register.tsx`) that `.claude-plugin/hooks.json` names. That file is outside `hooks/` because Antigravity reads `hooks/hooks.json` as its own hooks file. Antigravity has no pane, so an Antigravity run shows in the pane of a Claude Code session in the same folder, as working while its process lives.
