---
name: usage
description: Reports where a Claude Code session's tokens went - the main thread and each subagent, with turns, tokens read, context size and compactions, and the tool output that filled the context. Use when the user asks what a session cost, why it used so many tokens or which subagent used the most, and every few steps of a /long-run:start session.
argument-hint: "[session id or transcript path]"
---

# Report a session's token use

Run the report. For this session:

```
python3 "${CLAUDE_SKILL_DIR}/scripts/usage.py" --session ${CLAUDE_SESSION_ID}
```

If $ARGUMENTS names another session, pass its id with `--session`: the whole id, or the start of it, such as the short id that `claude agents` shows for a background session. Or pass a path to its `.jsonl` transcript with `--transcript`.

Put the whole report in your reply, in a code block, since the user may not see the command's output. Then say in a few lines what it points to:

- **Input** counts every token a turn read, from the cache or not. Each turn reads its whole context, so input grows with the context size times the number of turns.
- When most turns read more than 100k tokens, the context is the cost: compaction at 100k tokens (`autoCompactWindow`) and smaller tasks per subagent bring it down.
- When one subagent used far more than the others, its task was too large for one subagent, or it kept working after its task was done.
- When most tool output came from outputs over 10,000 characters, the large outputs belong in files that the subagent searches.
