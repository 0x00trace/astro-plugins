# codex-review

`/codex-review:codex-review` is Claude Code's `/code-review` with Codex as the reviewer. It takes the same levels, targets and flags, and gives Codex the same review recipe that `/code-review` gives its forked reviewer, rendered from Claude Code's own source (2.1.336) by `render.js`. Claude then reports, posts and fixes the findings as `/code-review` does.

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

If OpenAI's content filter stops a run ("flagged for possible cybersecurity risk"), the skill reports the review as incomplete and names the part that went unreviewed.
