---
name: triage
description: Use in a repo with a GitHub remote when the user asks to triage issues, or to give open issues a priority, milestone or label. Finds each open issue with no priority, milestone or type label, or not on the board, and suggests what to give it in one table, with sub-issue links for issues that belong under one parent, likely duplicates and issues with no activity for 90 days. Changes nothing until the user says yes, then applies what they approved with board.py, and closes no issue without their yes.
argument-hint: "[FOCUS]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py *), Bash(python3 '${CLAUDE_PLUGIN_ROOT}/scripts/board.py' *), Skill(github-tracking:track)
---

# Triage open issues

This skill was invoked with: `$ARGUMENTS`

Words in the argument narrow what to triage, such as an area or a label. With none, triage every open issue.

1. Unless this session has loaded the track skill (`github-tracking:track`), load it first, on its own: its rules for issues, labels and milestones are the ones the suggestions follow, and the plugin's hook holds back `gh issue` commands until it's loaded.
2. Run `board.py show` and `board.py milestones`, and list the open issues with their labels, milestones, parents and when each last changed. The first line of `show` says whether the repo is the user's. `show` lists the board's priorities and its open items with each one's priority, marks an issue with none of the type labels `(no type label)`, and lists the open issues that aren't on the board under `Not on the board:`. `milestones` lists the repo's milestones. Neither says which milestone or parent an issue has, or when it last changed, so the `gh issue list` read does. If gh stops with `Unknown JSON field: "parent"`, it's too old to say an issue's parent: stop, and ask the user to update gh, as a suggestion made without parents could link an issue that already has one.

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py show
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py milestones
gh issue list --state open --limit 1000 --json number,title,labels,milestone,parent,updatedAt
```

Read an issue whose title doesn't say enough with `gh issue view N --json title,body`.

## Suggest

For each open issue that lacks one of these, suggest what to give it:

- A priority, one of the board's priorities, as `show` lists them, by how much the issue matters next to the others.- A milestone: the open milestone the issue gets to. An issue that fits none gets none, so suggest none for it, and don't suggest a new milestone here: `/github-tracking:plan` reviews the milestones.
- A type label, `feat`, `fix`, `docs`, `test`, `chore` or `refactor`, by what the issue changes, and the repo's other labels where they fit.

Also look for:

- Issues not on the board, when `show` lists any under `Not on the board:`. Suggest that as one row of its own: put the issues listed under `Not on the board:` on it with `board.py sync`, which puts each at Todo, or at In Review when an open PR closes it. `sync` puts every one of them on, whatever the focus, so the row names them all.
- Sub-issue links: open issues with no parent that belong under one, such as an existing issue that several others finish, or a group with one goal that no issue covers, for which suggest a new parent issue, written by the track skill's rules. Leave an issue that already has a parent under it.
- Likely duplicates: open issues that ask for the same change, by their titles and bodies. Suggest which to keep, usually the older one or the one with more detail, and closing the other as a duplicate of it.
- Stale issues: open issues whose `updatedAt` is more than 90 days ago. Suggest closing each as not planned, or keeping it with a priority when it still matters. Leave one that's at In Progress or In Review, or that an open PR closes: that work is still going.

Show the suggestions in one table, one row per issue, with a column each for its priority, milestone and label, a dash where it needs nothing, and a last column for a parent, a duplicate or stale. List a new parent issue the table suggests below it, with its title and the issues it would hold. Say plainly when there's nothing to triage.

Change nothing on GitHub until the user says yes: triage is a suggestion, and applying it changes many issues at once. Ask which suggestions to apply. Once the user says yes, or yes to part of it, apply only what they approved.

## Apply

Apply each change with `board.py`, giving several issues at once where a command takes them:

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py sync
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py priority 12 P1
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py milestone 12 13 'v1.2.0'
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py label 12 13 fix
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py sub 10 12 13
```

Run `board.py sync` only when the user said yes to that row, before you set any priority: `priority` adds an issue that isn't on the board but sets only its priority, which leaves it under no status. `label` makes the label if the repo lacks it. Make a new parent issue only when the user said yes to it: file it with `board.py file`, by the track skill's rules, then link its sub-issues to the number `file` prints with `sub`.

`board.py` closes no issue. Close each duplicate or stale issue the user said yes to with `gh issue close`, which asks first, as the skill doesn't pre-approve it:

```
gh issue close 14 --reason 'not planned' --comment 'Duplicate of #12'
gh issue close 15 --reason 'not planned'
```

A comment that starts `Duplicate of #12` marks the issue a duplicate on GitHub. Then tell the user what changed, each issue by its number and title.

## A repo that isn't the user's

When `show` starts with `Not yours:`, the repo's maintainers decide its priorities, milestones and labels. Show the suggestions, and change nothing there unless the user asks, by the repo's own process, as the track skill says: add `--not-mine` to a `board.py` command they asked for.

## Errors

- If `gh` says it lacks the `project` scope, ask the user to run `! gh auth refresh -s project`.
- If `board.py` says the repo has several boards, ask the user which one and pass `--project NUMBER` from then on.
- When no board is linked to the user's own repo, offer to set one up with `/github-tracking:init` before you apply anything.
