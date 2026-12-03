---
name: start
description: "Sets up a long run and starts it: a background Claude Code or Antigravity session that works toward one goal for hours or days, kept working by /goal, with as few tokens as it can. It keeps each context under 100k tokens by compacting, and hands each step to a worker subagent. Use when the user types /long-run:start, optionally with the goal."
disable-model-invocation: true
argument-hint: "[goal]"
---

# Start a long run

This skill sets up a long run and starts it in a background Claude Code or Antigravity session. `/goal` keeps that session working until the goal's condition holds. The run keeps each context under 100k tokens (Claude Code compacts its 100k window at about 67k), hands each step to a worker subagent (`long-run:worker` in Claude Code, `worker` in Antigravity), and keeps a journal in its plan file. Its instructions are in `run.md` (Claude Code) or `run-antigravity.md` (Antigravity), both beside this `SKILL.md`.

1. Agree on the goal with the user. Start from the text after `/long-run:start` (`$ARGUMENTS` in Claude Code) if it's given. Settle:
   - the condition that ends the run, which a separate reader can confirm from the conversation, best of all with a command whose output shows it, such as a test that passes
   - limits the user wants, if any: hours, steps or tokens. A token limit counts the tokens the run's transcripts record: its input, its output, or both, so agree which. `/goal`'s own checks aren't in the transcripts, so the real total is somewhat higher.
   - what a worker must not do without the user. The run reads the repository's rules and the CLAUDE.md files itself, but not this conversation, so write in every restriction the user gave here, such as "ask me before committing", as well as new ones
2. Name the run with a short word for the task and the first 8 characters of this session's id (`${CLAUDE_SESSION_ID}` in Claude Code, `$ANTIGRAVITY_CONVERSATION_ID` in Antigravity), such as `fix-tests-1a2b3c4d`. No file in `.long-run/` may have the name already: another run may still use it, so add `-2`, `-3` and so on. Write `.long-run/<name>.md` in the project folder from the template below. In a git repository, add `.long-run/` to the file that `git rev-parse --git-path info/exclude` names, and check with `git check-ignore` that the plan is ignored.
3. Check that the run can compact and run `/goal`. Tell the user, and don't start the run, if:
   - **In Claude Code**:
     - `claude --version` is older than 2.1.307
     - `printenv DISABLE_COMPACT DISABLE_AUTO_COMPACT` prints a value, or `autoCompactEnabled` is `false` in `settings.json` in `$CLAUDE_CONFIG_DIR` (`~/.claude` when it's unset), in `.claude/settings.json` or `.claude/settings.local.json`, or in a `--settings` file or JSON in this session's command line: nothing compacts then. Don't print the command line, since inline `--settings` or `--mcp-config` JSON can hold secrets: `tr '\0' '\n' < /proc/$CLAUDE_PID/cmdline | grep -o '"autoCompactEnabled" *: *false'` finds the setting in inline JSON, and `tr '\0' '\n' < /proc/$CLAUDE_PID/cmdline | grep -A1 -x -e --settings | grep -v -x -e --settings -e -- -e '{.*'` lists the `--settings` files to search the same way
     - `printenv CLAUDE_CODE_AUTO_COMPACT_WINDOW` prints a value other than 100000 or 100k, which may set the window instead
   - **In Antigravity**:
     - `agy --version` is older than 1.5.19 (`AGY_CLI_AUTO_COMPACT_OVERRIDE` needs 1.5.15, and `agy conversations list` 1.5.19)
     - `disableSlashCommands` is `true` in `~/.gemini/antigravity-cli/settings.json`, or in a `--settings` file or JSON this session was started with (it disables `/goal` in print mode)
4. Start the run with `scripts/launch.py` in this skill's directory:
   - In Claude Code:

     ```
     python3 "${CLAUDE_SKILL_DIR}/scripts/launch.py" .long-run/<name>.md --model <your model ID> --effort ${CLAUDE_EFFORT} --lean --runtime claude
     ```

     Leave out `--effort` if `${CLAUDE_EFFORT}` is empty. `--lean` cuts what every turn of the run and its workers reads before any work from 33k tokens to about 14k: no MCP servers, no plugin but long-run, and only the built-in tools Bash, Read, Edit, Write, Glob, Grep, Agent and TaskStop. If the work needs a plugin's skills or agents, such as gdh for a Godot game, add `--keep-plugin <plugin id>` for each one (`claude plugin list` shows the ids). If it needs MCP servers, add `--keep-mcp`, and `--keep-plugin` for a plugin that provides one.
   - In Antigravity (using `scripts/launch.py` in the same folder as this `SKILL.md`):

     ```
     python3 "<skill-dir>/scripts/launch.py" .long-run/<name>.md --runtime antigravity
     ```

     Pass `--model <slug>` and/or `--effort <level>` if the user wants a model or effort different from the calling session's defaults (use slugs from `agy models`).

   The script starts a background session in this folder with `/goal <the plan's goal>`, a compaction window of 100k tokens, and the launch options of this session that decide what a session may do, then waits until `/goal` takes the condition.
   - Exit 2: it didn't start the run. Show the user its message. If it couldn't read this session's launch options, ask whether to start the run without them, and only then rerun it with `--without-launch-options`. A plugin this session loaded only through `--plugin-dir` is then missing from the run too, long-run included: tell the user.
   - Exit 3: the run started, but `/goal` didn't confirm the condition. Show the user the message, plus `claude attach <id>` (Claude Code) or the `.long-run/<name>.log` file and `agy -r <id>` (Antigravity).
5. Tell the user, in a few lines:
   - the run's name and id (and pid/log path in Antigravity), from the script's output
   - how to follow and manage it:
     - **Claude Code**: `claude agents` lists it, `claude attach <id>` opens it, the plan's journal shows each step, and `/long-run:usage <id>` reports its tokens. Note that a permission prompt in the run waits until they answer it in `claude attach`.
     - **Antigravity**: `agy conversations list` lists it, the plan's journal and `.long-run/<name>.log` show its progress, `/long-run:usage <id>` reports its tokens, `kill <pid>` stops it, and `agy -r <id>` opens it interactively once stopped. Note that headless `agy -p` cannot pause for interactive approval, so any tool not allowed by settings or flags is soft-denied.

Template for `.long-run/<name>.md`:

```markdown
# Goal

<the condition>, or .long-run/<name>.md records that a limit was reached or that only the user can remove what blocks the work

## Limits

<hours, steps or tokens, and for tokens whether they count input, output or both; or "none">

## Ask the user before

<what a worker must not do without the user, or "nothing beyond the repository's rules">

## Journal
```

The goal's condition, the first section, is what `/goal` checks. Its second half ends the run when a limit is reached or the work needs the user.
