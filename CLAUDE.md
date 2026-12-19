# CLAUDE.md

## Checking a change

- For a Codex plugin, run `python3 .github/scripts/test_codex_marketplace.py`. The Codex catalog is `.agents/plugins/marketplace.json`. Keep Codex skills and hooks under each plugin's `codex/` folder. Share helper scripts within the same plugin. The marketplace test also checks the Codex and Claude Code command examples in shared plugin READMEs.

- For plugins with Python tests, run `python3 -m unittest discover -s plugins/<name>/tests`. To run one file, use `python3 plugins/<name>/tests/<file>.py`. The tests folders aren't packages, so a dotted module path fails.
- TypeScript tests (global-memory, long-run, plain-english, project-md): `claude plugin test plugins/<name>`. Validate every plugin with `claude plugin validate --strict plugins/<name>` and the marketplace with `claude plugin validate --strict .`, and plugins with `.antigravity-plugin/plugin.json` with `agy plugin validate --strict plugins/<name>`.
- Don't run `unittest discover` over all of `plugins/`: it also finds the eval fixtures' tests, and some fail on purpose.
- CI (`.github/workflows/ci.yml`) runs these on every pull request, except `agy plugin validate`, which needs Antigravity. It also runs `.github/scripts/check_manifests.py`, and ruff on every Python file but the eval fixtures, which `ruff.toml` leaves out. Raise its pinned Claude Code and ruff versions on purpose, in a pull request of their own, and keep ruff's version the same in the PostToolUse hook in `.claude/settings.json`. main requires only its `CI passed` job, which needs every other job, so add a new job to that job's `needs`: that job runs `.github/scripts/check_ci_gate.py`, which fails it when one is missing.
- Running a skill in a real session with try-plugin or the plugin's evals is optional. Unit tests can check scripts and documented commands. They don't evaluate a live response.
- Run `claude plugin eval` only when asked: plain-english's suite costs about $10 to $20 a run. The README of each plugin with evals gives the command.

## Code

- Python scripts run on Python 3.11 with only the standard library: skills run them with the user's `python3`, and nothing installs packages.
- The eval fixtures in `plugins/*/evals/fixtures/` have planted bugs and failing tests. Don't fix them.
- In plain-english, edit graders in `evals/style-graders/`. Each case's `graders/` folder holds symlinks to them, and Edit and Write refuse to write through a symlink.

## Releasing

- Pull requests don't change a plugin's version. Installs from GitHub get a change only when `"version"` in `plugins/<name>/.claude-plugin/plugin.json` goes up, so it goes up only in a release pull request that changes nothing else, when the user asks for one. A release also changes `plugins/<name>/.antigravity-plugin/plugin.json` and `.codex-plugin/plugin.json` when present, and is tagged `<name>--v<version>` with `claude plugin tag`.
- `.claude-plugin/marketplace.json` has no versions. Change it only to add or remove a plugin, or to change its owner.
