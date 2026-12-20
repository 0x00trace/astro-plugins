# Project PM

Ask for a quick status check or resume work across branches. Project PM checks the available evidence and recommends a next step. It starts no background jobs and needs no board or service.

Register the [marketplace](../../README.md) first. Install the plugin for your client and open a new chat in a checkout.

| Client | Install | Try |
| --- | --- | --- |
| Codex | `codex plugin add project-pm@astro-plugins` | `$project-pm:project-pm What needs my QA?` |
| Claude Code | `claude plugin install project-pm@astro-plugins` | `/project-pm:project-pm What needs my QA?` |

## Optional project guide

Keep project-specific instructions in the repository. Project PM reads applicable instructions including `AGENTS.md` and looks for `PROJECT_PM.md` at the repository root. The latter can describe where to find assignments, which commands show status, and how to verify results. Keep credentials and private records out of it.

For example, a repository could explain that its assignments live in an ignored local directory and that acceptance requires reopening an exported file. Ask which export was tested and who owns the remaining check. Without the guide, the skill uses available documentation, working files and revision history. It reports gaps when it cannot establish ownership or test results.
