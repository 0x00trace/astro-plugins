---
name: show
description: "Show where a GitHub project stands, what's waiting on the user, what's in progress or next, and what's out of sync on a Projects board. Use for a status report or an explicit request to reconcile the board."
---

# Show the board

Read [track](../track/SKILL.md) first, then run `board.py show` from the requested checkout. Use `--repo OWNER/NAME` for another repo and `--project NUMBER` for a selected board. For a folder of repos, keep the results separate. Use `gh pr list --json number,title,state,isDraft` and git for missing context.

Lead with the requested focus. Include the board link, unanswered questions and their links, blockers, work in progress, PRs ready for review, and the next eligible Todo. Include relevant milestones and the latest status update. Give each issue and PR its title and number. The board sorts by priority with blocked issues after work that can start. For a recommendation, use the eligibility rules in [start](../start/SKILL.md) without starting work.

Report discrepancies with a proposed fix. A report makes no changes. Apply a fix only when asked or as part of authorized tracking work.

| Board mark | Interpretation and action |
| --- | --- |
| `(closed)` or `(merged)` | For a single requested move use `board.py move N Done`. Use `board.py sync` only to reconcile the entire board. |
| `Not on the board` | For a single missing open issue use `board.py move N Todo` unless a reviewable PR closes it. For that issue or a reviewable PR without an open issue, use `board.py move N 'In Review'` (In Progress if the board lacks In Review). Use `board.py sync` for the entire board. |
| `(open)` at Done | Check whether work remains. Propose moving it to Todo or closing it. |
| `(PR #41 merged)` on an open issue | Check `gh pr view 41 --json baseRefName,state`. It may have merged into another branch. Verify the work reached the default branch before closing the issue with `gh issue close N` when authorized. If needed move it to Done. Use the PR's repo for the PR and the issue's repo for the issue. For `o/other#7` add `--repo o/other` to its `gh` command. |
| `(2 of 5 ticked)` or criteria outside a heading | Verify remaining criteria before using `board.py tick N 3 4`. Ask before repairing an unrecognized heading to `### Acceptance criteria`. |
| Waiting on you, blocked by an issue, or unresolved review threads | Surface the question, dependency or review. Use track's `answered`, `unblock` or `threads` process only when appropriate. |
| No type label | Suggest a type and wait for agreement before `board.py label N fix`. Offer [triage](../triage/SKILL.md) for gaps across issues. |
| Milestone marked done | Check with the user before `board.py close-milestone 'TITLE'`. |
| Missing statuses, views or labels, outdated views or workflows off | Offer [init](../init/SKILL.md) in the user's own repo. A rebuilt view gets a new URL. Off workflows need the board's Workflows settings. |

In another person's repo or a fork, follow track's limits. A missing board or setup check there is the maintainers' concern.
