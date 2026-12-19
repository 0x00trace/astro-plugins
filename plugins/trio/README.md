# trio

Links Claude Code, Codex and Antigravity (`agy`) on one machine, so each can hand the others work
and all three can talk. One MCP server, registered with all three, gives each agent the same seven
tools. You drive from whichever one you have open.

| Tool | What it does |
| --- | --- |
| `peers` | Who the other agents are, what to hand each, the rules, and what is running now. |
| `ask` | Puts a question, a review or research to a peer and returns its answer. The peer runs headless and read-only in `cwd`. |
| `assign` | Hands a peer a task that changes files in `cwd`. |
| `wait` | Waits for a job that `ask` or `assign` left running. |
| `cancel` | Stops a job and frees its write lock. |
| `post` | Puts a message on the repository's board. |
| `read` | Reads the board, and can wait for a newer message. |

## Install

For **Codex**, use the MCP server. Run the commands below from a checkout of this repository, then restart Codex and ask it to list its Trio peers. The `/trio:trio` skill belongs to Claude Code. The MCP server exposes the seven tools above to each registered client.

```
plugins/trio/scripts/trio install     # links ~/.local/bin/trio and registers the MCP server
trio doctor                           # checks all three
```

`install` runs `claude mcp add`, `codex mcp add` and `agy mcp add` for the harnesses it finds, and
sets `tool_timeout_sec = 600` on Codex's entry so one `wait` can outlast Codex's 60-second default.
One call waits at most 300 seconds in Claude Code and Codex and 150 in Antigravity, which stops an
MCP call at 180. A job that runs longer returns its id, and `wait` picks it up.
Open sessions get the tools after a restart. `trio uninstall` removes all of it. The link points
at the copy of the plugin that ran `install`, so run it again after you move or replace that copy.

In Claude Code the plugin adds `/trio:trio [task]`, which has Claude lead a task with the other
two. Claude also starts it without being asked when a second agent is worth the cost of an ask,
such as to find the cause of a bug two tries haven't explained or to compare answers on a choice
that is hard to undo. Claude reviews its own finished change with Claude Code's `/code-review`,
which follows the repository's `REVIEW.md`, and reads and tests a peer's change itself. Install
the plugin in Claude Code with:

```
/plugin install trio --marketplace 0x00trace/astro-plugins
```

## Who does what

The default split follows what each harness ships with, and the value of a second model checking
the first. It is a starting point, not a measurement.

| Agent | Role | Hand it |
| --- | --- | --- |
| `claude` | lead | Planning and building: changes across many files, and work that must follow your rules, memory and plugins. |
| `codex` | checker | A check by a different model: review, root cause, a second implementation. Its read-only mode is an OS sandbox. |
| `agy` | scout | Web research, driving a real browser, making images, and a third opinion when the other two disagree. |

`~/.config/trio/peers.json` overrides any field per peer: `role`, `hand_it`, `model`, `effort`,
`bin`, or `"disabled": true`.

```json
{ "codex": { "effort": "high" }, "agy": { "model": "gemini-4-neon-high" } }
```

## How the agents stay out of each other's way

- **One writer per checkout.** `ask` is read-only. An `assign` job holds a lock on its git
  worktree until it ends, and a second `assign` there is refused. Two writers at once each get
  their own worktree as `cwd`. A checkout inside another shares its lock, so a writer in the main
  checkout and one in a worktree under `.claude/worktrees` don't run together, and two such
  worktrees do.
- **Read-only, per harness.** Codex runs in its read-only sandbox, and Claude Code in plan mode.
  Antigravity has no read-only mode that still answers: its `--mode plan` writes a plan, and a
  deny rule (`write_file(*)`) stops its file tools but not its shell. So trio runs a read-only
  Antigravity inside bubblewrap, with the checkout and the repository's git data mounted
  read-only. Folders outside them stay writable. Without `bwrap`, or when the checkout holds your
  home folder, only the deny rule applies. An `assign` job runs with the
  permissions you gave that harness in its own config.
- **Nothing left running.** When a job ends, by itself, by `cancel` or by its time limit, trio
  stops what still runs in the peer's session, so a build left in the background can't write
  after the lock is free. A job that is cancelled, fails or runs out of time takes the jobs it
  started with it. So does an `ask` or `assign` call that the harness cancels or cuts off, as
  when you press Esc or quit during it: its job stops, because the caller never got its id. A
  process that started a session of its own is left alone: the harnesses' daemons detach that
  way, and they serve your other sessions.
- **`cwd` is required** in the MCP tools. A harness starts the server once, in the directory the
  session began in, and the session may have moved to a git worktree since.
- **Read-only sessions can ask.** `ask`, `wait`, `read` and `peers` are marked read-only, so an
  agent in Codex's read-only sandbox or Claude Code's plan mode can still call them. An agent
  that was asked read-only can't `assign`.
- **No loops.** A peer asked through trio can consult the third agent, and can't ask its caller
  back or itself. `TRIO_MAX_DEPTH` (2) sets how deep a chain of asks goes.
- **Limits.** At most `TRIO_MAX_JOBS` (4) jobs run at once, and a job is stopped after
  `TRIO_JOB_TIMEOUT` (1800) seconds.
- **One board per repository.** All worktrees of a repository share it, and other repositories
  don't see it. Each ask adds a line when it starts and when it ends.

## Conversations

`thread` names a conversation with a peer. Asking the same peer again with the same `thread` and
`cwd` resumes its session (`codex exec resume`, `claude --resume`, `agy --conversation`), so it
keeps what it already read. When the harness no longer has that session (Claude Code deletes old
ones), the ask fails once and says so, and the next ask on the thread starts fresh.

A thread can go from `ask` to `assign` and back. Codex resumes a session with the permissions it
last ran with, so an `assign` on a Codex thread forks the session (`codex exec fork`) instead: the
fork keeps the conversation and takes its permissions from your Codex config, and the thread goes
on from the fork.

## From a shell

```
trio ask codex "Review the diff of HEAD~1 for bugs. Report file, line and a failing input."
trio ask agy --thread research "What changed in the Vulkan 1.4 device-loss rules?"
trio assign codex --cwd .claude/worktrees/fix-lock "Fix the race in src/lock.rs and run the tests."
trio jobs --all
trio post --as steve "main is frozen until the release tag"
trio read --after 12 --wait 600
```

Pressing Ctrl-C while `trio ask` or `trio assign` waits cancels its job. An agent that uses the
command instead of the MCP tools passes `--as` with its own name (`--as claude`), so trio knows
who is asking.

`trio ask` and `trio assign` exit 0 with the answer, 1 when the job failed, 2 when trio refused
it, and 3 when `--wait` ran out first.

## State

Everything is in `~/.local/state/trio` (or `$TRIO_HOME`): `trio.db`, and a folder per job with the
prompt, the peer's raw output and `answer.md`. Jobs and messages older than 30 days are dropped.

## Cost

An ask starts the peer cold, about 12k tokens for Antigravity, 20k for Codex and 35k for Claude
Code before it reads anything, counted against that subscription. Ask for something specific.

## Requirements

Python 3.11 or later with the standard library, `git`, Linux (`/proc` is used to find a caller
whose harness hides the environment, and the processes of a peer's session), and whichever of
`claude`, `codex` and `agy` you have, each logged in. `bwrap` (bubblewrap) is optional: with it, a
read-only Antigravity can't write to the checkout.

## Tests

```
python3 -m unittest discover -s plugins/trio/tests
claude plugin validate plugins/trio
```

The unit tests run trio against stand-ins for the three CLIs (`tests/fake_peer.py`), so they spend
no quota.

Checked live on 2026-12-04 with Claude Code 2.1.337, Codex 0.174.0 and Antigravity 1.5.24:

- Each agent asked another through the MCP tools: Claude Code asked Codex, Codex asked
  Antigravity, and Antigravity asked Claude Code.
- An `ask` told to create a file left none behind in any of the three. Codex's sandbox blocked it,
  Claude Code in plan mode did not try, and Antigravity's file tool was denied. Run without the
  read-only instruction and without bubblewrap, Antigravity's `touch` went through. Inside
  bubblewrap its `touch` and its file tool both failed with "Read-only file system", and
  `git log` still ran.
- With each agent in turn as the one asked, it consulted the third agent, and was refused when it
  asked its caller back. Codex in its read-only sandbox calls MCP tools only when they are marked
  read-only, which is why `ask` and `assign` are separate tools.
- `assign` had Codex fix a file, and a second `assign` in the same checkout was refused while
  it ran.
- A `thread` resumed in all three.
- One tool call blocked for 310 seconds in Claude Code and in Codex. Antigravity stopped one at
  180 seconds.
