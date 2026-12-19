# codex-review

Install this plugin in **Claude Code**. It starts the Codex CLI as a reviewer. For a review directly in Codex, use the CLI's own `codex review` command.

`/codex-review:codex-review` is Claude Code's `/code-review` with Codex as the reviewer. It takes the same levels, targets and flags, follows the repository's `REVIEW.md` as `/code-review` does, and gives Codex the same review recipe that `/code-review` gives its forked reviewer, rendered from Claude Code's own source (2.1.336) by `render.js`. Claude then reports, posts and fixes the findings as `/code-review` does.

```
/plugin install codex-review --marketplace 0x00trace/astro-plugins
```

It needs the [Codex CLI](https://github.com/openai/codex) (`codex`) on the `PATH`, logged in, and Node.js for `render.js`.

## Use

```
/codex-review:codex-review                 # review the current diff at the level used last time
/codex-review:codex-review high            # review at high effort
/codex-review:codex-review medium 42       # review pull request 42
/codex-review:codex-review --fix           # review, then apply the fixes
/codex-review:codex-review --comment 42    # post the findings as inline comments on pull request 42
/codex-review:codex-review --max-findings all
```

| Argument | What it does |
| --- | --- |
| `low`, `medium`, `high`, `xhigh`, `max` | The effort level. Without one, the skill reuses the level typed last time, or `medium`. `max` runs Codex at `xhigh`, its highest. `ultra` is Claude's cloud review, so the skill runs a local `max` review instead. |
| `--fix` | Applies the findings to the working tree after the review, as `/code-review --fix` does. |
| `--comment` | Posts the findings as inline comments on the pull request. |
| `--max-findings <n>`, `all`, `default` | How many findings to report. The choice stays until `default`. |
| a pull request number or URL, a branch or a path | What to review. Without one, the current diff. |

The level and `--max-findings` are kept in `state.json` in the plugin's data folder (`${CLAUDE_PLUGIN_DATA}`).

## How it works

1. `render.js` renders `/code-review`'s reviewer prompt for the Codex model named in `~/.codex/config.toml`. Codex's tiers stand in for Claude's (astra for Fable, sol for Opus, terra for Sonnet, luna for Haiku), so Codex gets the recipe `/code-review` would pick for the matching Claude model. One paragraph is added because Codex has no findings tool: it returns the findings as JSON.
2. The skill runs `codex exec` with that prompt. It runs the Codex CLI itself, not the codex plugin's `review` command, so the reviewer has the access `~/.codex/config.toml` gives and can fetch, build and run tests.
3. Claude reads Codex's final message and reports the findings with the ReportFindings tool, then follows `/code-review`'s own `--comment` and `--fix` sections.

## REVIEW.md

Like `/code-review`, the review follows the repository's `REVIEW.md`: `render.js` adds `/code-review`'s own REVIEW.md section to Codex's prompt, from Claude Code 2.1.337's source. It reads `REVIEW.md` from the default branch (`origin/HEAD`), never from the working tree or the diff, plus the files its `@` lines name and, for a review of a range or of the current branch, the `REVIEW.md` files of the folders above the changes. It may add checks and raise severity, and the root file may also lower severity, leave out paths or kinds of finding, and cap minor findings, but never for a security problem. Codex's reply, and Claude's report, open with "Followed REVIEW.md from the default branch at <commit>" or "REVIEW.md wasn't followed: <why>".

It is followed only where `/code-review` would follow it: in the repository that the Claude Code session started in, and only if that repository was there before the session began. The skill learns both from the session's process (`CLAUDE_PID`, which Claude Code gives its commands). Three things differ from `/code-review`:

- `/code-review` doesn't follow `REVIEW.md` in a session that loads no project settings or CLAUDE.md. A skill's script can't see which settings the session loads, so the skill follows it there too.

- Claude Code's Read deny rules don't keep any `@` file out. Codex runs with the access `~/.codex/config.toml` gives and isn't bound by them.
- `REVIEW.md` is read in chunks of 16,000 bytes, since Codex shows the model at most 10,000 tokens of a command's output. `/code-review` uses chunks that fit Claude Code's Bash output limit.

If OpenAI's content filter stops a run ("flagged for possible cybersecurity risk"), the skill reports the review as incomplete and names the part that went unreviewed.
