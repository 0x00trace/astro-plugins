---
name: update
description: Use in a repo with a GitHub remote after PRs merge, such as when the user says to merge, before you end a stretch of work that opened or merged PRs, and when the user asks for a status update. Says when to post the board's status update without being asked and how to write it from what changed since the latest one, and posts it on the repo's GitHub Projects board with board.py update.
argument-hint: "[on-track | at-risk | off-track | complete | inactive] [FILE]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py *), Bash(python3 '${CLAUDE_PLUGIN_ROOT}/scripts/board.py' *), Skill(github-tracking:track)
---

# Post a status update

This skill was invoked with: `$ARGUMENTS`

Unless this session has loaded the track skill (`github-tracking:track`), load it first, on its own: it has the rules the update follows, such as how to name issues and PRs.

When the user ran this skill with an argument, post the update they asked for: `update` posts with the status the user gave, even when nothing changed, or with one picked as below when they gave none. With a FILE the user names, read it and pass its text with `--body`. With no file, write the body as [Keep the status update current](#keep-the-status-update-current) says, from the lists it gives. Pass the body as text in single quotes, as the track skill says:

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py update on-track --body 'BODY'
```

## Keep the status update current

The board's newest status update is where the user reads what changed, so keep it current without being asked. In the user's own repos, post one with `board.py update`:

- after PRs merge, such as when the user says to merge: once, after the last merge they asked for;
- before you end a stretch of work that opened or merged PRs since the latest update, such as before your report on a set of issues you worked through.

First list what changed since the latest update with `board.py changes`, with the same `--repo` you gave `board.py`, if any. It lists from the time of the board's latest status update, or from when the board was made when it has none, and its first line gives that time and the time it read at:

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py changes
```

It prints the PRs merged, each with the issues it closed, or `links #N title, still open` for one it left open, the PRs opened, the issues filed, and the issues closed, with `(not planned)` after one closed that way, each as `#N title`, or `Nothing changed since TIME.` It reads every item, however many. `--since TIME` lists from another time. The first status update on a board, where `show` says `No status update yet (board made TIME)`, covers what changed since the board was made, which is where `changes` lists from then.

When no one asked for the update, post nothing if `changes` says nothing changed, as another session may have posted since. After a merge, run `board.py sync`, which moves to Done each closed issue and merged PR the board's workflows haven't moved yet, as they can take a moment, then run `show`. `sync` leaves an open issue whose linked PR merged where it is, and names it, as `show` marks it `(PR #41 merged)`: its linked PR, or a PR into another branch whose description closes it on a line that starts with a closing word, merged after it was last opened, but GitHub didn't close it, so the PR merged into another branch than the default, was linked after it merged, or merged in a repo that doesn't close issues that way. Check where the PR merged with `gh pr view 41 --json baseRefName`. The PR goes by the repo the mark names it in: a bare `#41` is in the board's repo, and `PR o/other#41` takes `--repo`, as in `gh pr view 41 --repo o/other --json baseRefName`, whatever repo the issue is in. Once the work is on the default branch, close the issue with `gh issue close N`, adding `--repo` when `show` names the issue in another repo, as `gh issue close 7 --repo o/other` for `o/other#7`, then `move` it to Done if the Item closed workflow is off. A PR that only mentions the issue doesn't count. Then write the update from what `changes` lists and the last `show`: the PRs merged with the issues they closed, the PRs opened and the issues filed or closed otherwise, then what's in review, in progress and next. Name each issue and PR by its number and title, as the track skill says: `changes` gives each one's title. When no one gave its status, pick it from `show` and the work: `on-track` unless something puts what's next at risk, such as failing CI, a blocked issue or review findings still open, which is `at-risk`, or stops it, which is `off-track`. Say why in the body. Run `board.py changes` again just before you post, and add what's new since you first ran it, running `board.py sync` again after a new merge: the next update starts at the time this one is posted.

In a repo that isn't the user's, post none: `board.py update` refuses one there, and when the user asks for one, say they can post it on the board's page. When the user's CLAUDE.md or the repo's says not to post status updates unless asked, follow it.
