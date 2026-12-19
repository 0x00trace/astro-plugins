# astro-plugins

[![CI](https://github.com/0x00trace/astro-plugins/actions/workflows/ci.yml/badge.svg)](https://github.com/0x00trace/astro-plugins/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Five plugins for [Codex](https://developers.openai.com/plugins/build/plugins) and fourteen for [Claude Code](https://code.claude.com/docs/en/plugins/overview) share this repository. They help make games, keep a project's memory and GitHub board up to date, find and reproduce bugs, review changes with Codex, keep long sessions within a token budget, and let Claude Code, Codex and Antigravity hand each other work.

## Install for Codex

From a checkout of this repository, register the local marketplace with `codex plugin marketplace add "$PWD"`. To use the published repository instead, run `codex plugin marketplace add 0x00trace/astro-plugins` once the Codex catalog is on its default branch.

Install the plugins you want, then open a new session.

```sh
codex plugin add brainstorm@astro-plugins
codex plugin add bug-hunt@astro-plugins
codex plugin add drive-terminal@astro-plugins
codex plugin add gamecraft@astro-plugins
codex plugin add github-tracking@astro-plugins
codex plugin list
```

| Try in Codex chat | What to expect |
| --- | --- |
| `$brainstorm:brainstorm Should we support offline editing?` | Ask questions in rounds and save a plan to `docs/plans/`. Invoke this skill explicitly. |
| `$bug-hunt:hunt diff` | Review the changes, try focused reproductions and separate confirmed bugs from suspicions. Omit the target for the whole project. |
| `$drive-terminal:drive Show me a Python REPL in kitty and print 6 * 7` | Open a dedicated terminal, type, wait for output and close the window. Requires a graphical desktop. |
| `$gamecraft:gamecraft Check the first minute of our Unity game on Linux.` | Choose the player build, test real controls and report what the evidence shows. |
| `$github-tracking:doctor` or `$github-tracking:show` | Check the setup or summarize the board without changing it. Also includes `track`, `start`, `file`, `update`, `plan`, `triage`, `init` and `migrate`. |

GitHub Tracking needs a signed-in GitHub CLI with the `project` scope. Review its pre-issue hook with `/hooks` in the Codex CLI. With a readable session transcript, the trusted hook can pause `gh issue` until Codex reads the tracking rules. It never approves commands or contacts GitHub. The `track` skill covers PR follow-up without an automatic post-PR reminder. If you already have a local port, enable only one copy to avoid duplicate skills and hooks.

## Install for Claude Code

Add the marketplace in Claude Code, then install the plugins you want:

```
/plugin marketplace add 0x00trace/astro-plugins
/plugin install bug-hunt@astro-plugins
```

From a shell, one command adds the marketplace when needed and installs the plugin:

```sh
claude plugin install bug-hunt --marketplace 0x00trace/astro-plugins
```

An installed plugin changes only when its version goes up. To get a new release, update the marketplace and the plugin, then restart Claude Code:

```sh
claude plugin marketplace update astro-plugins
claude plugin update bug-hunt@astro-plugins
```

Some plugins need more setup. For example, trio registers its MCP server with a command of its own. Each plugin's README gives its steps.

## Claude Code plugins

| Plugin | What it does |
| --- | --- |
| [brainstorm](plugins/brainstorm/README.md) | `/brainstorm:brainstorm` questions you about an idea in rounds, pushes back on scope creep, and ends with one recommendation and a plan. |
| [bug-hunt](plugins/bug-hunt/README.md) | `/bug-hunt:hunt` finds bugs and reproduces each one before it reports it: in a whole codebase one component at a time, in a path or area, or in a change that Claude Code's `/code-review` reviews first. |
| [codex-review](plugins/codex-review/README.md) | `/codex-review:codex-review` is Claude Code's `/code-review` with Codex as the reviewer, with the same levels, targets and flags. |
| [drive-terminal](plugins/drive-terminal/README.md) | Runs a program in its own kitty window on your screen and drives it like a person would, with screenshots, so you can watch: for TUIs, interactive CLIs and test sessions of Claude Code. |
| [gamecraft](plugins/gamecraft/README.md) | `/gamecraft:gamecraft` builds, tunes and tests games in Godot, Unity, Unreal Engine and browsers, from a first playable to gameplay footage and distribution. |
| [github-tracking](plugins/github-tracking/README.md) | Keeps a repository's GitHub issues, milestones and Projects board up to date while Claude works. Sets up the board and its views, and moves a repository's corkboard items onto it. |
| [global-memory](plugins/global-memory/README.md) | Memories that apply in every project, kept in `~/.claude/memory` and loaded into each session, with a `/global-memory` menu to browse, read and delete them. |
| [long-run](plugins/long-run/README.md) | Keeps token use down in a session that works toward one goal for hours or days: compaction at 100k tokens, a worker subagent for each step, and a report of where the tokens went. Also runs in Antigravity. |
| [memory](plugins/memory/README.md) | `/memory:init` sets up and reviews CLAUDE.md files, rules and saved memories by the rules in Anthropic's documentation, and writes only what you approve. |
| [orchestrate](plugins/orchestrate/README.md) | `/orchestrate:orchestrate` works through a repository's GitHub issues: a subagent for each issue in its own worktree, a second subagent to verify each pull request, then the merge. |
| [plain-english](plugins/plain-english/README.md) | Makes Claude write plain language as ISO 24495-1 defines it, in a professional, neutral tone, in the main conversation and in every subagent. |
| [project-md](plugins/project-md/README.md) | Creates PROJECT.md, a committed description of a project's purpose and scope, loads it into every session, and reviews it against recent work. |
| [show-images](plugins/show-images/README.md) | Draws the images Claude looks at in the terminal, under the tool call that loaded them, and `/show-images` opens the recent ones in a pane. |
| [trio](plugins/trio/README.md) | Links Claude Code, Codex and Antigravity on one machine through one MCP server: each agent can hand another a task, and all three share a message board. |

## Requirements

- Codex or Claude Code for the five shared plugins. The other nine use Claude Code, and long-run also supports Antigravity.
- Python 3.11 or later for the plugins that run Python scripts: bug-hunt, drive-terminal, gamecraft, github-tracking, long-run, memory and trio. The scripts use only the standard library, so there is nothing to install.

Some plugins also need these:

| Plugin | Also needs |
| --- | --- |
| codex-review | The [Codex CLI](https://github.com/openai/codex), signed in, and Node.js |
| drive-terminal | kitty, and KDE's `spectacle` for screenshots |
| github-tracking | The GitHub CLI (`gh`), signed in with the `project` scope |
| global-memory | `mkdir`, `mv` and `rm` on the `PATH`. Windows isn't supported. |
| long-run | The Antigravity CLI (`agy`), to run in Antigravity |
| show-images | A terminal that draws images (kitty, Ghostty, or iTerm2 3.5 or later), and `ffmpeg` for images that aren't PNGs |
| orchestrate | `git` and `gh`, signed in to an account that can push and merge. The Codex CLI for tasks handed to Codex. |
| trio | Linux, `git`, and each of `claude`, `codex` and `agy` that you use, signed in |

## Repository layout

```
.agents/plugins/marketplace.json  Codex marketplace
.claude-plugin/marketplace.json   Claude Code marketplace
plugins/<name>/
  .claude-plugin/plugin.json      Claude Code manifest and version
  .codex-plugin/plugin.json       Codex manifest with the same version, where supported
  codex/                          Codex skills and optional hooks
  README.md                       what the plugin does and how to use it
  skills/ agents/ hooks/          what Claude Code loads, with the scripts that skills run
  tests/                          unit tests for the scripts and hooks
  evals/                          cases for claude plugin eval
.claude/skills/try-plugin/        a skill to try a plugin in a second Claude Code session
.github/                          CI and its scripts
CLAUDE.md                         how to check and release a change
REVIEW.md                         what a code review of a change looks for
```

## Development

You need Python 3.11 or later, Node.js and Claude Code. Run the checks from the repository root:

```sh
# Python tests, one plugin at a time
python3 -m unittest discover -s plugins/<name>/tests

# TypeScript tests for hooks modules
claude plugin test plugins/<name>

# Validate the marketplace and each plugin
claude plugin validate --strict .
claude plugin validate --strict plugins/<name>

# Check that the manifests agree
python3 .github/scripts/check_manifests.py
python3 .github/scripts/test_codex_marketplace.py
```

Run the Python tests one plugin at a time. A `unittest discover` over all of `plugins/` also finds the tests in `plugins/*/evals/fixtures/`, which fail on purpose.

Codex installs each plugin directory as a unit. Keep its skills in `codex/skills/` and link to shared helpers inside the same plugin. The manifest points Codex to its own skills and hooks so Claude Code can keep its defaults.

To try a change in a real session, start Claude Code with the plugin loaded from your checkout:

```sh
claude --plugin-dir plugins/<name>
```

Evals run real sessions and cost money: a full run of plain-english's suite costs about $10 to $20. Run them only on purpose. Each plugin with evals gives the command in its README.

CI runs on every pull request and every push to `main`. It runs the Python tests on Python 3.11, the oldest the scripts support, and on a current release, the TypeScript tests, `claude plugin validate --strict`, the manifest check, and ruff on every Python file but the eval fixtures. See [`.github/workflows/ci.yml`](.github/workflows/ci.yml).

## Making a change

1. Start from a GitHub issue, on a branch named `<type>/<issue>-<topic>`, such as `fix/48-editor-integers`.
2. Check the change with the commands above. [`CLAUDE.md`](CLAUDE.md) has the full rules, and [`REVIEW.md`](REVIEW.md) says what a review looks for.
3. Release it with a last commit that changes only `"version"` in the plugin's `plugin.json` files, with the subject `chore(<name>): release X.Y.Z so installs get <what changed>`. Raise the patch number for a fix or a wording change, and the minor number for new behavior. `marketplace.json` has no versions.

## License

[MIT](LICENSE) except [Gamecraft](plugins/gamecraft/LICENSE), which uses Apache-2.0.
