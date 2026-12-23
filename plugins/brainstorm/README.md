# brainstorm

Ask for a brainstorm when you need to make a decision. You get one recommendation and a plan you can verify step by step. Start it yourself: Claude never picks it on its own. Include your idea or describe it when prompted.

## Install and try it

Register the [marketplace](../../README.md#install) once. Then install the plugin in a terminal and try it in a new chat.

| Install in a terminal | Try in a new chat |
| --- | --- |
| `claude plugin install brainstorm@astro-plugins` | `/brainstorm:brainstorm Should the editor work offline?` |

## What happens

1. The skill reads the project instructions, README, existing plans and related code. It also checks for overlapping GitHub issues when the repo has a remote.
2. It restates the goal and asks what you want to decide. Each round covers up to four independent questions. Follow-ups wait for the answers they depend on. It asks with `AskUserQuestion`.
3. It keeps your decisions separate from proposals, checks assumptions and calls out contradictions or extra scope. If the work is too big for one piece, it proposes a smaller first piece. It also confirms with you what's in and out before it writes the plan. It stops when the decision is clear, you ask to wrap up, further answers would make no difference or you've had about five rounds.
4. The plan covers the goal, recommendation, deliverables with a check for each, exclusions, risks, steps with checks, remaining assumptions and a stopping point. The stopping point says which checks end the work, what you need to review and which ideas wait for later.
5. It stops and waits for your go-ahead. The brainstorm changes no code, opens no issues and makes no commits.

Only an explicit yes after the plan, such as "build it", starts the work. Answering its questions, saying the plan looks good or not replying doesn't.

## Where the plan goes

In a repository, look in `docs/plans/` for a new file such as `offline-sync.md`. An existing name gets a numeric suffix. Outside a repository the skill uses a session scratchpad when available or returns the plan in chat.
To start the work, say "build it" for the whole plan or ask for the first step only. To turn the plan into proposed issues with [GitHub Tracking](../github-tracking/README.md), use `/github-tracking:plan` and include the goal.
