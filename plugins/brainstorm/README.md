# brainstorm

Ask for a brainstorm when you need to make a decision. You get one recommendation and a plan you can verify step by step. Codex can select the skill automatically for open-ended design discussions. You can also start it explicitly in either client. Include your idea or describe it when prompted.

## Install and try it

Register the marketplace for [Codex](../../README.md#install-for-codex) or [Claude Code](../../README.md#install-for-claude-code) once. Use the row for your client.

| Client | Install in a terminal | Try in a new chat |
| --- | --- | --- |
| Codex | `codex plugin add brainstorm@astro-plugins` | `$brainstorm:brainstorm Should the editor work offline?` |
| Claude Code | `claude plugin install brainstorm@astro-plugins` | `/brainstorm:brainstorm Should the editor work offline?` |

## What happens

1. The skill reads the project instructions, README, existing plans and related code. Codex uses local sources unless you request a GitHub issue search or project instructions require one. Claude Code checks for overlapping issues when available.
2. It restates the goal and asks what you want to decide. Each round covers up to four independent questions. Follow-ups wait for the answers they depend on. Claude Code uses `AskUserQuestion`. Codex uses its available question tool or asks in chat.
3. It keeps your decisions separate from proposals, checks assumptions and calls out contradictions or extra scope. It stops when the decision is clear, you ask to wrap up, further answers would make no difference or you've had about five rounds.
4. The plan covers the goal, recommendation, exclusions, risks, steps with checks and remaining assumptions. The brainstorm changes no code, opens no issues and makes no commits.

Codex includes deliverables, observable acceptance criteria and a stopping point. It waits for your go-ahead before implementation.

## Where the plan goes

When Codex selects the skill automatically, the plan stays in chat unless you ask to save it. In a writable checkout for an explicit run or save request, look in `docs/plans/` for a new file such as `offline-sync.md`. An existing name gets a numeric suffix. Outside a repository the skill uses a session scratchpad when available or returns the plan in chat. Codex also keeps the plan in its reply in Plan mode or a read-only session.

You can then ask to build the first step. To turn the plan into proposed issues with [GitHub Tracking](../github-tracking/README.md), use `$github-tracking:plan` in Codex or `/github-tracking:plan` in Claude Code and include the goal.
