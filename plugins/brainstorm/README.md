# brainstorm

`/brainstorm:brainstorm <idea>` questions you about an idea until it understands what you want, then gives one recommendation and a plan.

## What it does

1. Reads what already exists first: CLAUDE.md, PROJECT.md, the README, open issues and related code, so it doesn't ask what it can look up.
2. Restates your idea and lists what's still unknown.
3. Asks questions in rounds with AskUserQuestion, up to 4 a round, each with the recommended option first. It asks about the real problem, who it's for, what "done" looks like, limits, what's out of scope and what already exists.
4. Pushes back on vague answers, contradictions and scope creep, and names existing tools that already do the job.
5. Stops when more answers wouldn't change its recommendation, or after about 5 rounds.
6. Writes a summary, one recommendation, what it left out, risks and a step-by-step plan to `docs/plans/<topic>.md`, or to the session's scratchpad outside a repo.
7. Offers `/github-tracking:plan` to turn the plan into issues, or to start building.

It changes no code and files nothing during the brainstorm. It runs only when you type it.

## Install

```sh
claude plugin install brainstorm --marketplace 0x00trace/astro-plugins
```
