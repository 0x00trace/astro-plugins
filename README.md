# astro-plugins

[![CI](https://github.com/0x00trace/astro-plugins/actions/workflows/ci.yml/badge.svg)](https://github.com/0x00trace/astro-plugins/actions/workflows/ci.yml)
[![Licenses](https://img.shields.io/badge/licenses-MIT%20%7C%20Apache--2.0-blue.svg)](#license)

Six plugins run directly in both [Codex](#install-for-codex) and [Claude Code](#install-for-claude-code). The [Claude Code catalog](#claude-code-plugins) includes nine more. Long Run also runs in Antigravity, and Trio connects all three clients over MCP.

## Plugins for Codex and Claude Code

Install the plugin for your client, then type the example in a new chat. Each plugin name links to its full instructions.

| Plugin | Codex | Claude Code |
| --- | --- | --- |
| [brainstorm](plugins/brainstorm/README.md) | `$brainstorm:brainstorm Should we support offline editing?` | `/brainstorm:brainstorm Should we support offline editing?` |
| [bug-hunt](plugins/bug-hunt/README.md) | `$bug-hunt:hunt diff` | `/bug-hunt:hunt diff` |
| [drive-terminal](plugins/drive-terminal/README.md) | `$drive-terminal:drive Show me a Python REPL in kitty.` | `/drive-terminal:drive Show me a Python REPL in kitty.` |
| [gamecraft](plugins/gamecraft/README.md) | `$gamecraft:gamecraft Check the first minute of our Unity game.` | `/gamecraft:gamecraft Check the first minute of our Unity game.` |
| [github-tracking](plugins/github-tracking/README.md) | `$github-tracking:doctor` | `/github-tracking:doctor` |
| [project-pm](plugins/project-pm/README.md) | `$project-pm:project-pm What needs my QA?` | `/project-pm:project-pm What needs my QA?` |

- **Brainstorm** asks questions in rounds and recommends a plan. Codex can select it for open-ended design discussions. Explicit runs in a writable repo save the plan under `docs/plans/`.
- **Bug Hunt** reproduces findings. For a change, Codex inspects the diff directly and Claude Code starts `/code-review`. Omit `diff` for a whole-project hunt.
- **Drive Terminal** controls a dedicated kitty window on your desktop. You can watch it type, read output and test interactive programs.
- **Gamecraft** helps build, polish and test Godot, Unity, Unreal Engine and web games. Choose the player build separately from the engine. OpenGame publishing is optional.
- **GitHub Tracking** has [ten skills](plugins/github-tracking/README.md#choose-a-skill) for issues, PRs, milestones and boards. Start with `doctor` or `show` for a read-only check. See [permissions and hooks](plugins/github-tracking/README.md#permissions-and-hooks) before enabling the plugin.
- **Project PM** compares assignments with current work and test evidence, then identifies the next action. An optional `PROJECT_PM.md` describes local checks.

## Install for Codex

Register the [Codex marketplace](https://developers.openai.com/plugins/build/plugins) once. Choose the source you want.

| Source | Terminal command |
| --- | --- |
| Default branch on GitHub | `codex plugin marketplace add 0x00trace/astro-plugins` |
| Current checkout, from this repo's root | `codex plugin marketplace add "$PWD"` |

Install just the plugins you want. Then run `codex plugin list --marketplace astro-plugins` and open a new session.

```sh
codex plugin add brainstorm@astro-plugins
codex plugin add bug-hunt@astro-plugins
codex plugin add drive-terminal@astro-plugins
codex plugin add gamecraft@astro-plugins
codex plugin add github-tracking@astro-plugins
codex plugin add project-pm@astro-plugins
```

For GitHub Tracking, inspect the hook with `/hooks` in the Codex CLI. The trusted hook can pause `gh issue` while the skill loads its rules. It never grants permission or contacts GitHub. If you have a local port, enable only one copy.

## Install for Claude Code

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

## Claude Code plugins

All six [shared plugins](#plugins-for-codex-and-claude-code) also appear in the Claude Code marketplace. These nine additional plugins use Claude Code. The table identifies which ones can also work with another client.

| Plugin | What it does |
| --- | --- |
| [codex-review](plugins/codex-review/README.md) | `/codex-review:codex-review` runs in Claude Code and delegates the review to the signed-in Codex CLI. |
| [global-memory](plugins/global-memory/README.md) | Saves memories for every project under `~/.claude/memory`. Browse, read and delete them with `/global-memory`. |
| [long-run](plugins/long-run/README.md) | Keeps a session working toward a goal and reports token use. Also available as an Antigravity plugin. |
| [memory](plugins/memory/README.md) | `/memory:init` reviews Claude Code instructions, rules and saved memories and writes approved changes. |
| [orchestrate](plugins/orchestrate/README.md) | `/orchestrate:orchestrate` coordinates work on GitHub issues in separate worktrees and verifies PRs. It can hand tasks to the Codex CLI. |
| [plain-english](plugins/plain-english/README.md) | Guides Claude and its subagents to use clear, professional language. |
| [project-md](plugins/project-md/README.md) | Creates and maintains a committed `PROJECT.md` describing a project's purpose and scope. |
| [show-images](plugins/show-images/README.md) | Displays the images Claude reads in your terminal and shows recent ones in a pane with `/show-images`. |
| [trio](plugins/trio/README.md) | `/trio:trio` runs in Claude Code. Its [separate MCP server](plugins/trio/README.md#install) lets Claude Code, Codex and Antigravity exchange tasks and messages. |

## Requirements

- Use the CLI for your client to run the install commands above.
- Python 3.11+ runs the standard-library helpers for Bug Hunt, Drive Terminal, Gamecraft, GitHub Tracking, Long Run, Memory, Orchestrate and Trio. Gamecraft's guides also work without Python.

Check the extra requirements for your plugin.

| Plugin | Also needs |
| --- | --- |
| codex-review | The [Codex CLI](https://github.com/openai/codex), signed in, and Node.js |
| drive-terminal | A graphical desktop, kitty with `kitten` and KDE Spectacle for screenshots |
| gamecraft | The appropriate editor, runtime or player for the checks you want to run |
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
  .antigravity-plugin/plugin.json Antigravity manifest for long-run
  codex/                          Codex skills and optional hooks
  README.md                       what the plugin does and how to use it
  skills/ agents/ hooks/          Claude Code skills, agents and hooks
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
python3 .github/scripts/test_codex_marketplace.py
```

Run the Python tests one plugin at a time. A `unittest discover` over all of `plugins/` also finds the tests in `plugins/*/evals/fixtures/`, which fail on purpose.

Codex installs each plugin directory as a unit. Keep its skills in `codex/skills/` and link to shared helpers inside the same plugin. The manifest points Codex to its own skills and hooks so Claude Code can keep its defaults.

For a shared plugin, keep the commands in its README in sync with both skill folders. The Codex marketplace test compares the documented commands with the files in each client.

To try a local change in a fresh profile, register the checkout in Codex or load the plugin directory directly in Claude Code.

```sh
# Codex
codex plugin marketplace add "$PWD"
codex plugin add gamecraft@astro-plugins
codex plugin list --marketplace astro-plugins

# Claude Code
claude --plugin-dir plugins/gamecraft
```

Evals run real sessions and cost money: a full run of plain-english's suite costs about $10 to $20. Run them only on purpose. Each plugin with evals gives the command in its README.

CI runs on every pull request and every push to `main`. It runs the Python tests on Python 3.11, the oldest the scripts support, and on a current release, the TypeScript tests, `claude plugin validate --strict`, the manifest check, and ruff on every Python file but the eval fixtures. See [`.github/workflows/ci.yml`](.github/workflows/ci.yml).

## Making a change

1. Start from a GitHub issue, on a branch named `<type>/<issue>-<topic>`, such as `fix/48-editor-integers`.
2. Check the change with the commands above. [`AGENTS.md`](AGENTS.md) has the full rules, and [`REVIEW.md`](REVIEW.md) says what a review looks for.
3. Keep existing versions unchanged in the feature PR. For a requested release, follow the [release PR instructions](AGENTS.md#releasing) and match versions across all supported client manifests. Neither marketplace catalog contains versions.

## License

[MIT](LICENSE) except [Gamecraft](plugins/gamecraft/LICENSE), which uses Apache-2.0.
