# orchestrate

`/orchestrate:orchestrate` runs a Claude Code session as an orchestrator for a repository's GitHub issues. The session hands each issue to a subagent in its own git worktree, with a model and effort chosen for the task. A second subagent, which did not write the change, verifies each pull request. The session then merges the pull request and fast-forwards the default branch in the main checkout.

```
/plugin install orchestrate --marketplace 0x00trace/astro-plugins
```

## Use

```
/orchestrate:orchestrate            # propose open issues to start with
/orchestrate:orchestrate 12 15      # work on issues 12 and 15
```

Claude runs the skill only when you type the command. Typing it gives the session the go-ahead to merge the pull requests of the subagents it starts, after it has verified them, and to fast-forward the default branch in the main checkout. The go-ahead does not cover pull requests of other sessions or a push to the default branch, and it ends with the session.

| Step | What Claude does |
| --- | --- |
| Start | Reads the repository's instructions, fetches, and lists open issues, pull requests, worktrees and other Claude sessions. With issue numbers, it takes those issues. Without them, it proposes the issues that no session has claimed and asks which to start with. |
| Choose | Picks a model and effort for each task. The repository's own rules come first. Where it has none, the skill's table chooses by how hard the task is and what a wrong result costs. A task that fails is retried one level higher. |
| Hand off | Starts each subagent in its own worktree with a self-contained prompt: reset to the default branch, claim the issue, run the repository's checks and tests, open a pull request without merging it, and report. Two issues run at the same time only when they change different files. |
| Verify | Starts a new subagent for each pull request. It reads the diff without the author's reasoning, runs the repository's checks and the runs the pull request reports, and reports each claim as confirmed or not. It does not edit or push. |
| Merge | Waits until GitHub reports the pull request as mergeable, posts a review comment with what was checked, merges, fast-forwards the default branch and removes the worktree. |
| Report | Lists each issue with its pull requests, model and effort, what the verifier checked, the commit the default branch is at, and what remains open. |

The repository's instructions (`AGENTS.md`, `CLAUDE.md` and the documents they list) come before the skill's own rules: how to claim an issue, name a branch, build, test, and choose a model for a kind of task.

## Requirements

- `git` and `gh`, logged in to an account that can push to the repository and merge its pull requests.
- The [global-memory](../global-memory) plugin, for the memories the skill reads at the start: `orchestrate-worktree-subagents`, `merge-from-main-checkout` and `remove-merged-worktrees-without-asking`.
- The Codex CLI, only for tasks handed to Codex.

## Tests

```
claude plugin validate plugins/orchestrate
```

The plugin has no scripts, so it has no unit tests. The skill was checked in a live session: `/orchestrate:orchestrate` appears in the command menu with its description, and running it loads the skill from the plugin and starts its first step.
