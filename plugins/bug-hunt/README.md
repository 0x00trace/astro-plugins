# bug-hunt

Find bugs and check each one with a focused reproduction. Choose a change, component, symptom or whole project. The report separates confirmed bugs, suspicions and ruled-out findings. Fixes are a separate request.

## Install and try it

Register the marketplace for [Codex](../../README.md#install-for-codex) or [Claude Code](../../README.md#install-for-claude-code) once. Use the row for your client.

| Client | Install in a terminal | Try in a new chat |
| --- | --- | --- |
| Codex | `codex plugin add bug-hunt@astro-plugins` | `$bug-hunt:hunt diff` |
| Claude Code | `claude plugin install bug-hunt@astro-plugins` | `/bug-hunt:hunt diff` |

## Choose a target

| Scope | Codex | Claude Code |
| --- | --- | --- |
| Whole project, component by component | `$bug-hunt:hunt` | `/bug-hunt:hunt` |
| Paths | `$bug-hunt:hunt src/save src/io` | `/bug-hunt:hunt src/save src/io` |
| Area | `$bug-hunt:hunt the inventory system` | `/bug-hunt:hunt the inventory system` |
| Symptom | `$bug-hunt:hunt crash when a save has no slots` | `/bug-hunt:hunt crash when a save has no slots` |
| Branch changes and local edits | `$bug-hunt:hunt diff` | `/bug-hunt:hunt diff` |
| PR, branch, commit or range | `$bug-hunt:hunt 42` | `/bug-hunt:hunt 42` |
| Findings already in this conversation | `$bug-hunt:hunt confirm` | `/bug-hunt:hunt confirm` |

## How the clients differ

| Step | Codex | Claude Code |
| --- | --- | --- |
| Inspect a change | Reviews the patch and affected callers against the base. For `diff` it also checks staged, unstaged and relevant untracked files. | Starts Claude Code's [`/code-review`](https://code.claude.com/docs/en/code-review-local). If the session can't start it, run `/code-review TARGET` and then `/bug-hunt:hunt confirm`. |
| Inspect components | Reads them directly. It can use independent read-only reviewers when authorized and available. | Uses one read-only `bug-hunt:hunter` per component, up to six at once. Each has Read, Grep and Glob. |
| Save evidence | Uses a fresh run file in a writable checkout, a private temporary directory if needed or chat for a read-only review. | Keeps the run file in `.bug-hunt/` with a local ignore file. |

Both clients use [inventory.py](skills/hunt/scripts/inventory.py) to map files, tests and recent changes. They group code by responsibility, aim for components of about 3,000 lines and check the riskiest first. For a symptom they trace the affected path. In Claude Code the hunters handle whole projects and specific paths. The built-in review runs once for a change.

## What counts as confirmed

The reviewer checks the input is reachable and the expected behavior follows from the project or a dependency. It runs one focused reproduction at a time and checks that it failed for the predicted reason. If the relevant revision is missing or a test can't run safely, the finding stays suspected. A read-only review can use permitted existing checks.

A writable run records evidence as it goes in `.bug-hunt/<date>-<target>.md` when the folder is usable. It removes its own temporary reproductions and keeps the log. The report includes the test commands, failures, coverage and gaps so you can decide what to fix.

## Cost in Claude Code

Cost grows with the amount of code to read and the number of reproductions. Claude Code 2.1.322 reported these costs for two runs on Claude Opus.

| Target | Hunters | Findings | Time | Cost |
| --- | --- | --- | --- | --- |
| A 108-line sample repo, whole | 4 | 6 confirmed | 2 minutes | $1.14 |
| A 24,000-line Python and GDScript repo, whole | 10 | 40 confirmed, 9 suspected, 1 ruled out | 40 minutes | $32.82 |

The second run originally marked 44 findings as confirmed. Four lacked evidence of reachable input or expected behavior. The table counts those four as suspected under the current rules. To spend less, hunt only the paths you care about or use `diff`.

## Requirements

- Python 3.11 or later for the inventory. Both skills describe manual mapping when Python is unavailable.
- Git for change targets and recent commit counts. Path and whole-folder hunts can run outside Git.
- GitHub CLI (`gh`) for PR targets.

The Claude Code workflow is untested on Windows. It would need Git Bash and `python3` on the PATH.

## Tests

```sh
python3 -m unittest discover -s plugins/bug-hunt/tests
python3 .github/scripts/test_codex_marketplace.py
claude plugin validate --strict plugins/bug-hunt
```

### Claude Code evals

`evals/` holds four [`claude plugin eval`](https://code.claude.com/docs/en/plugin-evals) cases. Each copies `evals/fixtures/ledger` into an empty folder and runs the skill on it. The fixture is a 220-line expense ledger in Python with three planted bugs (a December report crashes, some amounts lose a cent, untagged entries load back with a blank tag) and one decoy (a division the code guards).

| Case | Prompt | Checks |
| --- | --- | --- |
| `whole-codebase` | `/bug-hunt:hunt` | The three bugs are confirmed by a repro that ran, the decoy isn't reported, the source is unchanged, and a run file and a hunter are used |
| `symptom` | `/bug-hunt:hunt` and a symptom | The symptom is traced to its cause in the store and confirmed |
| `hunt-plain-words` | A whole-codebase hunt asked for in plain words | The same as `whole-codebase`, with and without the plugin |
| `confirm-findings` | Four review findings to check, in plain words | The real one is confirmed; the wrong one, a rounding rule the docstring states and a crash on month 13 (which the CLI refuses) aren't |

Run the slash-command cases with the plugin only, since without it `/bug-hunt:hunt` isn't a command, and the plain-words cases with and without it:

```
mkdir -p "$HOME/.cache/claude-plugin-eval"
TMPDIR="$HOME/.cache/claude-plugin-eval" claude plugin eval plugins/bug-hunt --scaffold --allow-tools Bash Write Edit --judge-model claude-sonnet-5-5 --runs 1 --tag slash --ablation none
TMPDIR="$HOME/.cache/claude-plugin-eval" claude plugin eval plugins/bug-hunt --scaffold --allow-tools Bash Write Edit --judge-model claude-sonnet-5-5 --runs 1 --tag plain-words
```

- `--scaffold` lets each case copy the fixture into its folder.
- `--judge-model claude-sonnet-5-5` grades the replies with Sonnet. The default judge, Haiku, failed correct replies in 7 of the 21 runs it graded, three of them replies that called finding 3 "not a bug" in so many words. Sonnet passed all 3 reruns of that case unanimously and adds about $0.04 a run.
- `TMPDIR` moves the run folders out of `/tmp`. The eval sandbox denies Bash writes under `/tmp`, and with the default `TMPDIR` that includes each run's own folder, so the skill couldn't remove a repro it added.
- The sandbox denies git, so the fixture isn't a git repo. The evals cover the skill outside git. `diff`, PR and branch targets aren't covered.
- On Claude Opus 5.5 with Claude Code 2.1.325, one run of every case costs about $2.50: about $0.60 for each slash-command case, $0.55 and $0.30 for the plain-words cases with the plugin, and $0.25 and $0.20 without it.
- Results and an HTML report go to `evals/results/`, which git ignores.
