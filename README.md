# astro-plugins

[![CI](https://github.com/0x00trace/astro-plugins/actions/workflows/ci.yml/badge.svg)](https://github.com/0x00trace/astro-plugins/actions/workflows/ci.yml)
[![Licenses](https://img.shields.io/badge/licenses-MIT%20%7C%20Apache--2.0-blue.svg)](#license)

My plugins for Claude Code. Install the ones you want, then type the example in a new chat. Each name links to its full instructions.

## Plugins

| Plugin | What it does | Try it |
| --- | --- | --- |
| [brainstorm](plugins/brainstorm/README.md) | Asks questions in rounds, recommends a plan and saves it under `docs/plans/` | `/brainstorm:brainstorm Should we support offline editing?` |
| [bug-hunt](plugins/bug-hunt/README.md) | Finds bugs and reproduces each one. Omit `diff` to hunt the whole project | `/bug-hunt:hunt diff` |
| [drive-terminal](plugins/drive-terminal/README.md) | Runs a program in its own kitty window while you watch it type, read output and test interactive programs | `/drive-terminal:drive Show me a Python REPL in kitty.` |
| [gamecraft](plugins/gamecraft/README.md) | Helps build, polish and test Godot, Unity, Unreal Engine and web games | `/gamecraft:gamecraft Check the first minute of our Unity game.` |
| [github-tracking](plugins/github-tracking/README.md) | Keeps GitHub issues, PRs, milestones and a Projects board up to date. See its [permissions and hooks](plugins/github-tracking/README.md#permissions-and-hooks) before enabling it | `/github-tracking:doctor` |
| [global-memory](plugins/global-memory/README.md) | Saves memories for every project under `~/.claude/memory` | `/global-memory` |
| [long-run](plugins/long-run/README.md) | Keeps a session working toward a goal and reports token use. Also available as an Antigravity plugin | `/long-run:start` |
| [memory](plugins/memory/README.md) | Reviews Claude Code instructions, rules and saved memories and writes approved changes | `/memory:init` |
| [orchestrate](plugins/orchestrate/README.md) | Coordinates work on GitHub issues in separate worktrees and verifies PRs | `/orchestrate:orchestrate` |
| [plain-english](plugins/plain-english/README.md) | Guides Claude and its subagents to use clear, professional language | Works on its own |
| [project-md](plugins/project-md/README.md) | Creates and maintains a committed `PROJECT.md` describing a project's purpose and scope | `/project-md:init` |
| [project-pm](plugins/project-pm/README.md) | Compares assignments with current work and test evidence, then names the next action | `/project-pm:project-pm What needs my QA?` |
| [show-images](plugins/show-images/README.md) | Displays the images Claude reads in your terminal | `/show-images` |

## Install

Register the [Claude Code marketplace](https://code.claude.com/docs/en/plugins/install) once. Choose the source you want.

| Source | Terminal command |
| --- | --- |
| Default branch on GitHub | `claude plugin marketplace add 0x00trace/astro-plugins` |
| Current checkout, from this repo's root | `claude plugin marketplace add "$PWD"` |

Install a plugin by name, then open a new session. For example, to install Bug Hunt, run `claude plugin install bug-hunt@astro-plugins` in a terminal. You can also do both steps inside Claude Code.

```text
/plugin marketplace add 0x00trace/astro-plugins
/plugin install bug-hunt@astro-plugins
```

The shell shortcut `claude plugin install bug-hunt --marketplace 0x00trace/astro-plugins` adds the GitHub marketplace if needed. To get a new release, update the marketplace and plugin, then restart Claude Code.

```sh
claude plugin marketplace update astro-plugins
claude plugin update bug-hunt@astro-plugins
```

## Requirements

- Python 3.11+ runs the standard-library helpers for Bug Hunt, Drive Terminal, Gamecraft, GitHub Tracking, Long Run, Memory and Orchestrate. Gamecraft's guides also work without Python.

Check the extra requirements for your plugin.

| Plugin | Also needs |
| --- | --- |
| drive-terminal | A graphical desktop, kitty with `kitten` and KDE Spectacle for screenshots |
| gamecraft | The appropriate editor, runtime or player for the checks you want to run |
| github-tracking | The GitHub CLI (`gh`), signed in with the `project` scope |
| global-memory | `mkdir`, `mv` and `rm` on the `PATH`. Windows isn't supported. |
| long-run | The Antigravity CLI (`agy`), to run in Antigravity |
| show-images | A terminal that draws images (kitty, Ghostty, or iTerm2 3.5 or later), and `ffmpeg` for images that aren't PNGs |
| orchestrate | `git` and `gh`, signed in to an account that can push and merge |

## Repository layout

```
.claude-plugin/marketplace.json   the marketplace
plugins/<name>/
  .claude-plugin/plugin.json      manifest and version
  .antigravity-plugin/plugin.json Antigravity manifest for long-run
  README.md                       what the plugin does and how to use it
  skills/ agents/ hooks/          skills, agents and hooks
  scripts/                        shared helpers, where present
  tests/                          unit tests for the scripts and hooks
  evals/                          cases for claude plugin eval
.github/                          CI and its scripts
AGENTS.md                         how to check and release a change
REVIEW.md                         what a code review of a change looks for
```

## Development

Use Python 3.11+, Node.js and Claude Code for the repository checks. Run the relevant commands from the repository root. Substitute the plugin you changed in these examples.

```sh
# Python tests, one plugin at a time
python3 -m unittest discover -s plugins/gamecraft/tests

# TypeScript tests for hooks modules
claude plugin test plugins/long-run

# Validate the marketplace and each plugin
claude plugin validate --strict .
claude plugin validate --strict plugins/gamecraft

# Check that the manifests agree
python3 .github/scripts/check_manifests.py
```

Run the Python tests one plugin at a time. A `unittest discover` over all of `plugins/` also finds the tests in `plugins/*/evals/fixtures/`, which fail on purpose.

To try a local change, load the plugin directory directly:

```sh
claude --plugin-dir plugins/gamecraft
```

Evals run real sessions and cost money: a full run of plain-english's suite costs about $10 to $20. Run them only on purpose. Each plugin with evals gives the command in its README.

CI runs on every pull request and every push to `main`. It runs the Python tests on Python 3.11, the oldest the scripts support, and on a current release, the TypeScript tests, `claude plugin validate --strict`, the manifest check, and ruff on every Python file but the eval fixtures. See [`.github/workflows/ci.yml`](.github/workflows/ci.yml).

## Making a change

1. Start from a GitHub issue, on a branch named `<type>/<issue>-<topic>`, such as `fix/48-editor-integers`.
2. Check the change with the commands above. [`AGENTS.md`](AGENTS.md) has the full rules, and [`REVIEW.md`](REVIEW.md) says what a review looks for.
3. Keep existing versions unchanged in the feature PR. For a requested release, follow the [release PR instructions](AGENTS.md#releasing) and match the version in the Antigravity manifest when there is one. The marketplace catalog contains no versions.

## License

[MIT](LICENSE) except [Gamecraft](plugins/gamecraft/LICENSE), which uses Apache-2.0.
