---
name: codex-review
description: Claude Code's /code-review with Codex as the reviewer. Same levels, targets and flags (--fix, --comment, --max-findings), and the same review recipes, rendered from Claude Code's own source; Codex runs the review, and Claude reports, posts and fixes the findings as /code-review does. Use when the user types /codex-review or asks for a Codex review.
argument-hint: "[low|medium|high|xhigh|max] [--fix] [--comment] [<pr#>|<branch>|<path>] [--max-findings <n>|all]"
---

# /codex-review

This is /code-review with one change: Codex runs the review instead of a Claude reviewer. The prompt
Codex gets is the one /code-review gives its forked reviewer, rendered from Claude Code's own source
(2.1.336) by `render.js`, with one paragraph added because Codex has no findings tool. Like
/code-review's, it has the reviewer follow the repository's REVIEW.md from the default branch (that part
is from 2.1.337). Everything around the review stays /code-review's: the arguments, the findings report,
`--comment` and `--fix`.

Codex's tiers stand in for Claude's: astra for Fable, sol for Opus, terra for Sonnet, luna for Haiku.
`render.js` picks the recipe /code-review would pick for the matching Claude model. Codex runs the
review at the typed level (`max` runs as `xhigh`, Codex's highest), and spawns its own subagents
where the recipe calls for them.

## 1. Read the arguments, as /code-review does

- The **level** comes first: `low`, `medium`, `high`, `xhigh` or `max`.
  - With none, reuse the level typed last time, kept in `${CLAUDE_PLUGIN_DATA}/state.json`.
    Tell the user in one short line: "No effort level given — reusing <level>, the level the user
    typed last time", and that typing a level (for example `/codex-review high`) changes it. With no
    level stored, use `medium`.
  - `ultra` is Claude's cloud review, which only `/code-review ultra` starts. Say so in one line, and
    run a local `max` review here.
  - A word that looks like a level but isn't one: "Ignoring unrecognized effort "<word>"; valid: low,
    medium, high, xhigh, max. Using <level>."
- `--fix` and `--comment`.
- `--max-findings <n>`, `all` or `default`. The choice stays until `default`: keep it in
  `state.json` with the level, and reuse it when none is given.
- The **target** is the rest: a pull request number or URL, a branch or a path. With none, the current
  diff.

Write the typed level and `--max-findings` to `${CLAUDE_PLUGIN_DATA}/state.json` (`{"level": ..., "maxFindings": ...}`),
making the folder if it is missing.

## 2. Render the review prompt

Take Codex's model from the `model` line of `~/.codex/config.toml`. Then, in the repository:

```
node "${CLAUDE_SKILL_DIR}/render.js" --model <model> --level <level> [--max-findings <x>] [--target <target>] [--fix] [--comment] > <scratchpad>/review.json
```

`review.json` holds `codexPrompt`, the `effort` to run Codex at, a `notice` about the findings
limit (tell the user in one short line when it isn't empty), `reviewMd` (whether the prompt has Codex
follow REVIEW.md: `followed`, `not followed`, `none`, or `error: ...`), and the `claude` sections for
steps 5 to 7. Write `codexPrompt` to `<scratchpad>/prompt.md`.

## 3. Run Codex

Run the Codex CLI itself, not the codex plugin's `review` command, which forces a read-only sandbox.
`~/.codex/config.toml` gives the CLI full access, so the reviewer can read files, run git and build.

```
codex exec -C <repo root> -c model_reasoning_effort="<effort>" -o <scratchpad>/codex-last.md - < <scratchpad>/prompt.md > <scratchpad>/codex-log.txt 2>&1
```

A review takes minutes, so give the command a long timeout (`$(cmd, 3600000)`). If the log says the
run was "flagged for possible cybersecurity risk", OpenAI's content filter stopped it: report that the
review is incomplete, and which part went unreviewed.

## 4. Report the findings

`codex-last.md` is Codex's final message. Its findings are the ```json block, or at low effort one line
each (`path:line — ...`), with `(none)` meaning none. If it opens with a sentence the prompt told the
reviewer to write word for word (the pull request's diff could not be read), pass that sentence on.

REVIEW.md: when `reviewMd` is `followed` or `not followed`, Codex's message has a line that begins
"Followed" and names REVIEW.md ("Followed REVIEW.md from the default branch at ...", or "Followed the
REVIEW.md of 2 folders ..." when only folders have one), or that begins "REVIEW.md wasn't followed".
Give it to the user word for word, above the findings. If the line is missing, and Codex's reply isn't only the sentence that the pull request's diff
could not be read, say in one short line that Codex didn't say whether it followed REVIEW.md. When `reviewMd` begins with `error:`, say in one short line that REVIEW.md wasn't followed
because it couldn't be read, with that message.

Call the ReportFindings tool once with `{level, findings}`, most severe first, keeping each finding's
`file`, `line`, `summary`, `short_summary` (write one of ≤60 characters if Codex gave none),
`failure_scenario`, `severity`, `category` and `verdict` as Codex gave them. With no findings, call it
with an empty array. The tool's `severity` is `important` (a bug this change adds or makes worse),
`pre_existing` (a bug that was there before it) or `nit` (one that harms nobody); where Codex used
other words, such as `high` or `low`, choose among these three by those definitions. Then give one
line per finding, `file:line — summary`.

## 5. With --comment

Follow `claude.comment` from `review.json`: it is /code-review's own `--comment` section.

## 6. With --fix

Follow `claude.fix`: /code-review's own `--fix` section. When the target is a pull request, apply a
fix only to a file that already has the diff's added lines, and list every other finding as skipped.

## 7. Afterwards

When `claude.fixedLater` isn't empty, it holds for the rest of the session. When `claude.outcomes`
isn't empty, follow it after any ReportFindings call with outcomes.
