# Plugin development

- Keep Python scripts compatible with Python 3.11 and the standard library. Skills call the user's `python3` without installing dependencies.
- Keep Codex skills and hooks in each plugin's `codex/` directory and share helpers within that plugin. The Codex catalog is `.agents/plugins/marketplace.json`.
- Preserve the planted bugs and failing tests in `plugins/*/evals/fixtures/`. Edit plain-english graders in `evals/style-graders/` since case directories contain symlinks.

## Checking a change

- For Codex plugins, run `python3 .github/scripts/test_codex_marketplace.py`. This also checks both clients' command examples in shared READMEs.
- Run Python tests per plugin with `python3 -m unittest discover -s plugins/<name>/tests`. Discovery across all plugins picks up intentionally failing fixtures. For one file use `python3 plugins/<name>/tests/<file>.py` because test directories aren't packages.
- Run `claude plugin test plugins/<name>` for TypeScript tests in global-memory, long-run, plain-english and project-md.
- Validate the marketplace with `claude plugin validate --strict .` and each plugin with `claude plugin validate --strict plugins/<name>`. For plugins with `.antigravity-plugin/plugin.json`, also run `agy plugin validate --strict plugins/<name>` locally. CI lacks Antigravity.
- Run `python3 .github/scripts/check_manifests.py`. Set `RUFF_VERSION` to the pin in `.github/workflows/ci.yml` and run `uvx "ruff@$RUFF_VERSION" format --check .` and `uvx "ruff@$RUFF_VERSION" check .`. Keep the fixture exclusions in `ruff.toml`.
- Unit tests cover scripts and documented commands. For optional live checks, load the local plugin in a separate test session with a scratch directory and permission prompts enabled. Verify the result and check for unintended file changes before closing the test session. Run `claude plugin eval` only on explicit request. The plain-english suite costs about $10–20 per run. See each plugin's README for commands.

## CI maintenance

Update Claude Code and ruff pins in dedicated PRs. Add every new workflow job to the required `CI passed` job's `needs` list in `.github/workflows/ci.yml`. The gate runs `.github/scripts/check_ci_gate.py` to detect omissions.

## Releasing

GitHub installs pick up changes when the plugin version increases. In a requested version-only release PR, update `plugins/<name>/.claude-plugin/plugin.json` and match the version in `.antigravity-plugin/plugin.json` and `.codex-plugin/plugin.json` when present. Use `claude plugin tag` for the `<name>--v<version>` tag.

Keep versions out of both marketplace catalogs. Edit `.claude-plugin/marketplace.json` only for plugin additions, removals or ownership changes.
