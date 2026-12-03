---
name: usage
description: Reports where a Claude Code or Antigravity session's tokens went - the main thread and each subagent, with turns, tokens read, context size and compactions, and the tool output that filled the context. Use when the user asks what a session cost, why it used so many tokens or which subagent used the most, and every few steps of a /long-run:start session.
argument-hint: "[session id or transcript path]"
---

# Report a session's token use

Run the report for this session:

- In Claude Code:

  ```
  python3 "${CLAUDE_SKILL_DIR}/scripts/usage.py" --session ${CLAUDE_SESSION_ID}
  ```

- In Antigravity (using `scripts/usage.py` in the same folder as this `SKILL.md`):

  ```
  python3 "<skill-dir>/scripts/usage.py" --session "$ANTIGRAVITY_CONVERSATION_ID"
  ```

  Without `--session` or `--transcript`, the script reads `$CLAUDE_CODE_SESSION_ID`, or `$ANTIGRAVITY_CONVERSATION_ID` when that is unset.

If the user named another session (`$ARGUMENTS` in Claude Code, or the text after `/long-run:usage` in Antigravity), pass its id with `--session`: the whole id, or the start of it, such as the short id that `claude agents` or `agy conversations list` shows. Or pass a path to its `.jsonl` transcript with `--transcript`.

Put the whole report in your reply, in a code block, since the user may not see the command's output. Then say in a few lines what it points to:

- **Input** counts every token a turn read, from the cache or not. Each turn reads its whole context, so input grows with the context size times the number of turns.
- When a subagent compacted more than once, its task was larger than one context: a compaction summary can drop details the subagent then has to find again. Smaller tasks, and a notes file the subagent keeps, avoid that.
- When most turns read more than 100k tokens, the context is the cost: compaction at 100k tokens (`autoCompactWindow` in Claude Code, `AGY_CLI_AUTO_COMPACT_OVERRIDE=100000` in Antigravity) and smaller tasks per subagent bring it down.
- When one subagent used far more than the others, its task was too large for one subagent, or it kept working after its task was done.
- When most tool output came from outputs over 10,000 characters, the large outputs belong in files that the subagent searches.
