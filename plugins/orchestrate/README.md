# orchestrate

`/orchestrate:orchestrate` runs a Claude Code session as an orchestrator for a repository's GitHub issues. The session hands each issue to a subagent in its own git worktree, with a model and effort chosen for the task. A second subagent, which did not write the change, verifies each pull request. The session then merges the pull request and fast-forwards the default branch in the main checkout.

```
/plugin install orchestrate --marketplace 0x00trace/astro-plugins
```

## Use

```
/orchestrate:orchestrate            # propose open issues to start with
/orchestrate:orchestrate 12 15      # work on issues 12 and 15
/orchestrate:orchestrate 12 15 18 --max 2   # at most 2 subagents at a time
```

Claude runs the skill only when you type the command. Typing it gives the session the go-ahead to merge the pull requests of the subagents it starts, after it has verified them, and to fast-forward the default branch in the main checkout. The go-ahead does not cover pull requests of other sessions or a push to the default branch, and it ends with the session.

| Step | What Claude does |
| --- | --- |
| Start | Reads the repository's instructions, fetches, and lists open issues, pull requests, worktrees and other Claude sessions. With issue numbers, it takes those issues. Without them, it proposes the issues that no session has claimed and asks which to start with. |
| Choose | Picks a model and effort for each task. The repository's own rules come first. Where it has none, the skill's table chooses by how hard the task is and what a wrong result costs. A task that fails is retried one level higher. |
| Hand off | Starts each subagent in its own worktree with a self-contained prompt: reset to the default branch, claim the issue, run the repository's checks and tests, open a pull request without merging it, and end with a short report. Two issues run at the same time only when they change different files. |
| Verify | Starts a new subagent for each pull request. It reads the diff without the author's reasoning, runs the repository's checks and the runs the pull request reports, and reports each claim as confirmed or not. It does not edit or push. |
| Merge | Waits until GitHub reports the pull request as mergeable, posts a review comment with what was checked, merges, fast-forwards the default branch and removes the worktree. |
| Report | Lists each issue with its pull requests, model and effort, what the verifier checked, the commit the default branch is at, and what remains open. |

## Tokens

The session runs at most 3 subagents and Codex runs at a time, or the number after `--max`. Authors, verifiers and authors sent a fix all count. The rest wait in a queue, and a free place goes first to work that finishes an open pull request, then to a new issue.

A 15-hour run of an earlier version on 2026-12-02 read 1.47 billion tokens with up to 11 subagents at a time. Most of it came from contexts that grew past 200k tokens and were read again each turn: the main thread took 656 turns, many of them checking on subagents and Codex runs. So the skill also keeps each turn small:

- The main thread waits for each subagent's report instead of checking on it, waits for a pull request to become mergeable in one loop, keeps diffs and logs in files, and keeps the state of the work in a file that it reads after a compaction.
- Each author reviews its commits with Claude Code's `/code-review`, at a level chosen by the user's rules or the change's risk, before it opens the pull request, so the review runs in the author's context. Without that skill, it uses the review that the user's or the repository's rules name.
- Subagents run as `long-run:worker` when the [long-run](../long-run) plugin is installed. It compacts before 100k tokens and keeps long output in files. Otherwise they run as `general-purpose` with the same rules in their prompt.
- Verifiers run at Opus, high for code and Sonnet, medium for documentation, and at the author's level only for a task that the skill's table puts at Fable.

## Repository rules

The repository's instructions (`AGENTS.md`, `CLAUDE.md` and the documents they list) come before the skill's own rules: how to claim an issue, name a branch, build, test, and choose a model for a kind of task.

## Requirements

- `git` and `gh`, logged in to an account that can push to the repository and merge its pull requests.
- The Codex CLI, only for tasks handed to Codex.

## Tests

```
claude plugin validate plugins/orchestrate
```

The plugin has no scripts, so it has no unit tests. The skill was checked in a live session: `/orchestrate:orchestrate` appears in the command menu with its description, and running it loads the skill from the plugin and starts its first step.

The limit was checked on 2026-12-03 in a live session on a sandbox repository with a local stand-in for `gh`: `/orchestrate:orchestrate 1 2 3 --max 2`. It started the authors of issues 1 and 2, then the verifiers of both pull requests before the author of issue 3, never ran more than 2 subagents at a time, and merged all three. Its subagents ran as `long-run:worker`, and its main thread took 19 turns and peaked at 73k tokens of context. A second run, `/orchestrate:orchestrate 1 3 --max 1`, ran one subagent at a time, and each author reviewed its commits with the `codex-review` skill before opening its pull request (with a stand-in for the Codex CLI). Both runs predate 0.3.0, which has authors review with `/code-review` instead. That step was checked on 2026-12-05 outside a full run: a `general-purpose` subagent with `isolation: "worktree"` committed a change and called `/code-review low`, which ran in the background in that worktree, reviewed the commit, and sent its findings back as a task notification about 7 seconds later.
