---
name: orchestrate
description: "Runs this session as an orchestrator: hands issues to subagents with a model and effort chosen per task, verifies each pull request, merges it and fast-forwards the default branch. Use when the user types /orchestrate:orchestrate, optionally with issue numbers."
disable-model-invocation: true
argument-hint: "[issue numbers]"
---

# Orchestrate subagents

The user started this skill. For this session it is their go-ahead to merge the pull requests of the subagents that this session starts, after this session has verified them, and to fast-forward the default branch in the main checkout. It does not cover pull requests of other sessions, or a push to the default branch. The go-ahead ends with the session.

Do the work through subagents. Write code yourself only for a small fix to a pull request under review, or when the user asks.

This skill holds the general procedure. The repository's instructions (`AGENTS.md`, `CLAUDE.md` and the documents they list) hold its own rules: how to claim an issue, name a branch, build, test and check a change, and which model and effort fit its kinds of tasks. Where the repository has a rule, it comes before the rule here.

## Start

1. Read the repository's instructions and the documents they list, and the memories [[orchestrate-worktree-subagents]], [[merge-from-main-checkout]] and [[remove-merged-worktrees-without-asking]] (`mcp__global-memory__global_memory_read`). Note the repository's rules for models and effort, if it has them.
2. Run `git fetch origin`, `gh issue list --state open`, `gh pr list --state open` and `git worktree list`. Check with ListAgents for other sessions in the repository.
3. If $ARGUMENTS names issues, take those. Otherwise propose the open issues that no session claims (no `in progress` label, no open pull request and no unreleased claim comment), and ask the user which to start with. Ask before taking over an issue that another session has claimed.
4. Before you run issues at the same time, check which files each one changes. Run two at the same time only when their files differ, or tell each subagent which shared files to avoid.

## Choose a model and effort

Use the repository's rules first. Where it has none for a task, use this table. Choose by how hard the task is and by what a wrong result costs, not by the size of the diff. Use xhigh and max when the task needs them: a wrong rule, a wrong diagnosis or a wrong design costs more than the tokens of a higher level.

| Model and effort | Tasks |
| --- | --- |
| Fable, max | A problem that earlier attempts did not solve, where correctness matters more than time and tokens. A decision that much later work depends on and that is hard to reverse. |
| Fable, xhigh | A diagnosis whose cause is not known, in code without source or documentation. The design of a subsystem that later work builds on. |
| Fable, high | A second attempt after an Opus subagent failed a task or reported it as unresolved. |
| Opus, xhigh | Changes that span several components or need several rounds of run, read and fix. Reverse engineering from a known starting point. |
| Opus, high | A change with a clear method: a rule from measurements, an implementation of one interface, new tests or checks. |
| Opus, medium | An investigation whose result is a written decision and its evidence. |
| Sonnet, medium | Documentation, moving text, small tooling and configuration changes. |
| Haiku, low | Read-only searches. |

Raise the level when a task fails. When a subagent reports a task as unresolved, or its pull request fails verification twice for the same reason, start the next attempt one level higher: first the effort, then the model. Say in the report which level each attempt used.

## Start a subagent

- Run `git fetch origin` right before each start.
- Use `tools.Agent` with `isolation: "worktree"`, `subagent_type: "general-purpose"`, and the model and effort from the section above.
- The prompt is self-contained. It tells the subagent to:
  - read the repository's instructions and the documents of the topic
  - run `git fetch origin`, reset to `origin/<default branch>` before the first edit if HEAD is elsewhere, and rename the branch by the repository's rule
  - run the repository's setup for a new worktree, and claim the issue as the repository describes
  - name the files of parallel work to avoid
  - run the formatter, the linters, the build and the tests that the repository names, and any run that shows the effect of the change, before and after where it applies. A defect counts as reproduced only when at least 3 runs show it. A fix counts as working only when enough runs show the defect gone that a defect at the measured rate would show in one of them with 95 % probability: ln 0.05 / ln (1 − rate) runs, and at least 3. Use a fast, repeatable reproduction (a replay, a unit test) while looking for the cause, and full runs to confirm. Look at the output that the change affects, such as pictures, and not only at logs
  - commit and open a pull request with `Closes #N` or `Part of #N`, and not merge it
  - end with a report: the pull request, worktree, branch, commands with results, the effect of the change as the repository measures it, and open questions
- For work in Codex, run `codex exec` as [[orchestrate-worktree-subagents]] says, not the Codex plugin.
- While subagents run, pass news to them with SendMessage: for example when the default branch moves or another session changes a shared file. Answer messages from other sessions.

## Verify a pull request

A verifier subagent verifies each pull request: a new subagent that did not write the change and has not seen the author's reasoning. It reads the change without the author's assumptions, and the diffs and logs stay out of this thread.

1. Run `git fetch origin` and start the verifier with `tools.Agent`, `isolation: "worktree"`, and at least the model and effort of the author's task: Opus, high for a code change, and Sonnet, medium for documentation, unless the repository's rules say otherwise.
2. The prompt gives the pull request number, the issue and its acceptance list, and the claims of the author's report: the commands and their results, and the effects that the pull request names. It does not give the author's explanations. It tells the verifier to:
   - read the repository's instructions, check out the pull request's branch in its own worktree, and run the repository's setup
   - check that the branch contains the default branch and that the local commit equals the remote branch
   - read the diff and check it against the acceptance list, and check that the evidence supports each claim
   - search the diff, the commit messages and the pull request text for what the repository's rules keep out, such as private names or paths
   - run the repository's checks, build and tests, and each run whose result the pull request reports, under `timeout -k 5`, and compare the results with the claims. A run whose result can vary (timing, threads, pictures) is repeated as often as the repository says, and at least 3 times
   - not edit, commit or push, and not comment on the pull request
   - end with a report: each check with its command and result, each claim as confirmed or not confirmed, and each finding with the file and line
3. Read the report. If a check fails or a claim is not confirmed, send the finding to the author with SendMessage, or fix it yourself if it is small, and start a new verifier for the new commit. Do not merge a pull request that fails a check.
4. Remove the verifier's worktree after its report: it has no changes of its own.

## Merge

Run this in a separate script that uses only the main checkout: `git -C <main checkout>` and `gh ... --repo OWNER/REPO`.

1. `git fetch origin`. If the default branch moved since the verification, read the new commits. For a change that can conflict, rebase and verify again.
2. Wait until `gh pr view N --json mergeStateStatus` shows `CLEAN`.
3. Post a review comment with what you checked and the results: `gh pr review N --comment`. GitHub does not let the author approve their own pull request, and all sessions use one account.
4. `gh pr merge N --squash`. Add `--delete-branch` only for the last part of a stack.
5. `git fetch origin` and `git -C <main checkout> merge --ff-only origin/<default branch>`, when the main checkout is on the default branch and has no changes.
6. For a stack, after each part: rebase the next part in the worktree onto the default branch, check that its tree equals the tree that you verified, push with `--force-with-lease`, set its base to the default branch, and wait for `CLEAN`.
7. Clean up as [[remove-merged-worktrees-without-asking]] says. Delete the remote branch if it remains, and remove the claim label of a closed issue.
8. Tell other sessions and running subagents which shared files the merge changed.

## Report

After each merge, and at the end, report:

- each issue, with its pull requests, model and effort, and result
- what the verifier checked, with its model and effort, and what it did not run
- the commit that the default branch is at
- what remains open, and the problems on the way

Ask at the end of a turn, not with a tool call that waits, when the user may be away ([[goal-sessions-run-unattended]]).
