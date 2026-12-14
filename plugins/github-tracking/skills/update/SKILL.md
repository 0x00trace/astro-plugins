---
name: update
description: Use in a repo with a GitHub remote after PRs merge, such as when the user says to merge, before you end a stretch of work that opened or merged PRs, and when the user asks for a status update. Says when to post the board's status update without being asked and how to write it from what changed since the latest one, and posts it on the repo's GitHub Projects board with board.py update.
argument-hint: "[on-track | at-risk | off-track | complete | inactive] [FILE]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py *), Bash(python3 '${CLAUDE_PLUGIN_ROOT}/scripts/board.py' *), Skill(github-tracking:track)
---

# Post a status update

This skill was invoked with: `$ARGUMENTS`

Unless this session has loaded the track skill (`github-tracking:track`), load it first, on its own: the plugin's hook holds back the `gh issue list` reads below until it's loaded.

When the user ran this skill with an argument, post the update they asked for: `update` posts with the status the user gave, even when nothing changed, or with one picked as below when they gave none. With a FILE the user names, read it and pass its text with `--body`. With no file, write the body as [Keep the status update current](#keep-the-status-update-current) says, from the lists it gives. Pass the body as text in single quotes, as the track skill says:

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py update on-track --body 'BODY'
```

## Keep the status update current

The board's newest status update is where the user reads what changed, so keep it current without being asked. In the user's own repos, post one with `board.py update`:

- after PRs merge, such as when the user says to merge: once, after the last merge they asked for;
- before you end a stretch of work that opened or merged PRs since the latest update, such as before your report on a set of issues you worked through.

First list what changed since the latest update, at the time `show` gives for it, such as `2026-12-10T23:34:59Z`, with the same `--repo` you gave `board.py`, if any:

```
gh pr list --state merged --search "merged:>TIME" --limit 1000 --json number,title,mergedAt,closingIssuesReferences
gh pr list --state all --search "created:>TIME" --limit 1000 --json number,title,state
gh issue list --state all --search "created:>TIME" --limit 1000 --json number,title,state
gh issue list --state closed --search "closed:>TIME" --limit 1000 --json number,title,stateReason
```

GitHub's search returns at most 1000, so when a list comes back with 1000, split the range at a time between, as in `merged:>TIME merged:<=MIDDLE` and `merged:>MIDDLE`, and list each part the same way. The first status update on a board, where `show` says `No status update yet (board made TIME)`, covers what changed since the board was made.

When no one asked for the update, post nothing if all four come back empty, as another session may have posted since. After a merge, run `show`, `move` to Done each item it marks `(closed)` or `(merged)`, as the board's workflows can take a moment to move them, and run `show` again. Leave an open issue it marks `(PR #41 merged)` where it is: its linked PR merged after it was last opened, but GitHub didn't close it, so the PR merged into another branch than the default, was linked after it merged, or merged in a repo that doesn't close issues that way. Check where the PR merged with `gh pr view 41 --json baseRefName`, and once the work is on the default branch, close the issue with `gh issue close N`, then `move` it to Done if the Item closed workflow is off. A PR that only mentions the issue doesn't count. `show` names an item from another repo than the board's by its repo, as in `o/other#7`: give each `gh` command for it that repo, as in `gh pr view 41 --repo o/other --json baseRefName` and `gh issue close 7 --repo o/other`. Then write the update from the lists and the last `show`: the PRs merged with the issues they closed, the PRs opened and the issues filed or closed otherwise, then what's in review, in progress and next. Name each issue and PR by its number and title, as the track skill says: `closingIssuesReferences` gives no titles, so take a closed issue's title from the fourth list. When no one gave its status, pick it from `show` and the work: `on-track` unless something puts what's next at risk, such as failing CI, a blocked issue or review findings still open, which is `at-risk`, or stops it, which is `off-track`. Say why in the body. Run the four lists again just before you post, and add what's new since you first ran them, moving to Done what a new merge left marked `(closed)` or `(merged)`: the next update starts at the time this one is posted.

In a repo that isn't the user's, post none: `board.py update` refuses one there, and when the user asks for one, say they can post it on the board's page. When the user's CLAUDE.md or the repo's says not to post status updates unless asked, follow it.
