---
name: trio
description: Work a task with the user's other coding agents, Codex and Antigravity, through the trio tools - hand each the part it is best at, have a different agent check each change, and compare answers on a decision that matters. Use when the user types /trio or asks to use, ask or involve Codex, Antigravity (agy), "the other agents" or "all three". Also use it without being asked when a second agent is worth the tokens an ask costs, such as to check a change where a missed bug costs the most, to find the cause of a bug two tries haven't explained, to compare answers on a choice that is hard to undo, for web research or a real browser, or to split a large task into separate parts. Do small tasks alone.
argument-hint: "[task]"
---

# /trio

You lead. The other two agents work for this task through trio's tools (`ask`, `assign`, `wait`,
`cancel`, `post`, `read`, `peers`; in Claude Code they are named `mcp__trio__ask` and so on).

If the tools are missing, run `"${CLAUDE_PLUGIN_ROOT}/scripts/trio" doctor`. When it reports trio
as not registered, run `"${CLAUDE_PLUGIN_ROOT}/scripts/trio" install` and tell the user that open
sessions get the tools after a restart. Until then the `trio` command does the same from a shell:
`trio ask codex --as claude --cwd "$PWD" "..."`, `trio read`, `trio --help`. Always pass
`--as claude` there: it tells trio who is asking, which is what stops the peer from asking you back.
If the user didn't ask for trio and `doctor` reports it as not registered, don't install it: do
the task alone and mention that trio isn't set up.

## 1. Read the roster

Call `peers` once. It says what each agent is best handed, the rules, and what is running now.
The user's `~/.config/trio/peers.json` can change the roster, so read it instead of assuming it.

## 2. Split the task

- Keep for yourself what needs this conversation, the user's rules or your plugins.
- Hand a peer what it is best at and what is separate enough to state in one prompt.
- Do a small task yourself. An ask costs the peer a cold start of 10k to 40k tokens.
- Hand a review of a change that you or the user made in this checkout to the codex-review skill
  when it is installed and the roster lists Codex, not to an `ask`: the Skill tool with skill
  `codex-review:codex-review` and a level as `args` (`low`, `medium`, `high` or `xhigh`, by the
  user's rule or the change's risk). It runs Claude Code's /code-review with Codex as the reviewer,
  on Codex's quota, with access to build and run the tests. Always pass a level: without one it
  reuses the last level typed. Run it before you push: at some levels it reviews
  `@{upstream}...HEAD`, which is empty once the branch is pushed. Keep `ask` for questions,
  causes and second opinions.

## 3. Ask

- The peer sees none of this conversation. Give it the goal, the paths, what you already know,
  and the form of the answer you want.
- Pass `cwd`: the directory the peer should work in.
- Use `ask` for questions, reviews and research: the peer is read-only. Use `assign` only to
  have the peer change files, and then stay out of that checkout until its job ends. For two
  writers at once, make each a git worktree by the repository's rules and pass each its own `cwd`.
- Use `thread` to continue a conversation with a peer, such as sending a reviewer the fix for
  its findings.
- To ask both peers at once, give each ask `wait_seconds: 0`, then `wait` for each job.
- `post` what you are changing when other sessions work in the repository, and `read` the board
  before you start.

## 4. Check and combine

- A different agent checks each change than wrote it: your change goes to Codex (through
  codex-review when it is installed), and a peer's change is yours to read and test.
- Treat an answer as a colleague's report. Verify a claim before you act on it, by the user's
  rule for what counts as proven.
- When the peers disagree on something that matters, say so to the user with each position,
  or put the question to the third agent.

## 5. Report

Tell the user which agent did what, what was verified and how, and what is still open.
