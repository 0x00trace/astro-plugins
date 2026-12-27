---
name: show
description: Use in a repo with a GitHub remote, or a folder of such repos, before you say where a project stands, such as when the user asks what's in progress or what's on the board. When they ask what to work on next, load the next skill instead. Runs github-tracking's board.py show and says where the project stands - what's in progress, what's next, and what's out of step on the repo's GitHub Projects board, with the command that fixes each. When the repo has no board, it offers /github-tracking:init.
argument-hint: "[what to report on]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py *), Bash(python3 '${CLAUDE_PLUGIN_ROOT}/scripts/board.py' *), Skill(github-tracking:track)
---

# Say where a project stands

This skill was invoked with: `$ARGUMENTS`

Unless this session has loaded the track skill (`github-tracking:track`), load it first, on its own: it has the rules for issues and the board that the fixes below follow, and the plugin's hook holds back `gh issue` commands that change an issue until it's loaded.

Run `board.py show`, and say where the project stands: what's in progress, what's next, and anything `show` marks as out of step, with the command that fixes each. Words in the argument say what to report on, such as a milestone or an issue. `board.py` finds the board linked to the repo you're in: pass `--repo OWNER/NAME` to show another repo's board, and `--project NUMBER` when a repo has more than one.

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py show
```

Fix what `show` marks when the user asks, or when the track skill's rules call for it, such as after a merge. Read PRs with `gh pr view` and `gh pr list`, taking fields with `--json` alone, each as a command on its own: those run without a permission prompt outside plan mode.

## What show prints

`board.py show` prints the board's URL, its open milestones with how many of their issues and PRs are closed, the options of its Priority field when it has any, every item that isn't done grouped by status, the repo's open issues that aren't on the board, and the latest status update with its time, or when the board was made if it has none. On a board with a Priority field, each item shows its priority, as in `#25 [P0] title`, and each status lists its items in the order of the Priority field's options (P0, P1, P2 on the field `board.py priority` makes), then those with no priority, then closed items not yet at Done. Open issues an open issue blocks come after the items that can start, so the first item in Todo is the issue to start next. An item from a repo other than the board's is named by its repo, as in `o/other#41`: give it so to `move`, `priority`, `sub`, `block` and `unblock`, and add `--repo o/other` to a `gh` command for it, as in `gh issue close 41 --repo o/other`. Answer from it, with `gh pr list` and git, rather than opening issues one by one.

When you name an issue or PR to the user, in a reply or a status update, give its title with its number, as `show` does: `#263 bug-hunt: ask before a gh pr view …`, or in a sentence `merged #274 (github-tracking: put issues in milestones with board.py), which closed #270 (…)`. A number alone doesn't say what the item is, so the user would have to open it to know. That goes for an item you only mention in passing too, such as one the latest status update names: when you don't have its title, get it with `gh issue view N --json title` or `gh pr view N --json title` before you reply. `show`, and `gh pr list` and `gh issue list` with `--json number,title`, give titles too.

## What show marks

`show` also marks what's out of step:

- `(closed)` or `(merged)` after an item that isn't at Done: `board.py sync` moves each to Done. `(open)` after an open item at Done: move it to Todo with `move` if work is left, or close it.
- `done` after an open milestone's count, as in `v1 (4 of 4 closed, done)`: it has issues or PRs and they're all closed. Check that the result its description names is reached, as work may be left that no issue covers yet, and tell the user what's missing. The user may plan more work in it too, so ask before you close it, and once they agree, close it with `board.py close-milestone 'v1'`.
- `(PR #41 merged)` after an open issue at In Progress or In Review whose linked PR merged after it was last opened, or a PR into another branch than the default whose description closes it on a line that starts with a closing word, such as `Closes #12`, which GitHub doesn't link. GitHub closes an issue when its linked PR merges into the default branch, so this PR merged into another branch, was linked after it merged, or merged in a repo that doesn't close issues that way. Check where the PR merged with `gh pr view 41 --json baseRefName`. The PR goes by the repo the mark names it in: a bare `#41` is in the board's repo, and `PR o/other#41` takes `--repo`, as in `gh pr view 41 --repo o/other --json baseRefName`, whatever repo the issue is in. Once the work is on the default branch, close the issue with `gh issue close N`, adding `--repo` when `show` names the issue in another repo, as `gh issue close 7 --repo o/other` for `o/other#7`, then `move` it to Done if the Item closed workflow is off. A PR that only mentions the issue doesn't count.
- `(2 of 5 ticked)` after an open issue at In Review: its acceptance criteria, the boxes under its Acceptance criteria heading, or every box in its body when it names no acceptance criteria, have items left unticked. Check each against the work and tick the ones that pass with `board.py tick N 3 4`, and tell the user which are left, as they check the issue before its PR merges. `(criteria not under a heading)` means the body names them in a line that isn't a heading, such as `**Acceptance criteria**`, so `tick` can't find them: make that line a `### Acceptance criteria` heading with `gh issue edit`, after the user agrees, or tick them on GitHub.
- `Waiting on you:` comes first, before Todo: the issues that wait on the user's answer, each with `(question: URL)`, a link to the question `board.py ask` posted on it. Tell the user each question. One without a link was moved there by hand. Once the user answers, `board.py answered N` moves it to In Progress, or `--status` to another.
- `(no type label)` after an open issue of the repo's: it has none of the type labels `feat`, `fix`, `docs`, `test`, `chore` or `refactor`, such as one filed on GitHub's site. Read it and suggest the one that fits, and once the user says yes, add it with `board.py label N fix`, as `board.py` runs without a prompt. `/github-tracking:triage` suggests labels for every such issue at once.
- `(blocked by #5)` after an open issue: GitHub's blocked-by link says it can't start or finish until #5, still open, is done. `show` lists blocked issues after the items that can start, so the first item in Todo is the one to start next. A closed blocker doesn't count. When the dependency no longer holds, remove the link with `board.py unblock N --by 5`.
- `(2 unresolved review threads)` after an item at In Review: its PR, or the open PR that closes the issue, has review threads not resolved, such as the comments the user left on its lines. List them with `board.py threads N` on the PR, and fix or answer each with `board.py reply`, as the track skill says.
- `Not on the board:` the repo's open issues that aren't on the board, such as ones filed on GitHub's site or by a bot, and then, as `PR #41 title`, its open PRs that wait for review with no place on it: those that aren't drafts and that GitHub links to no open issue, so they show in no issue's row, such as a trivial fix or a PR into another branch. `board.py sync` puts the issues on it, at Todo, or at In Review when an open PR closes one, and the PRs at In Review, or at In Progress on a board without it.
- `Workflows off:` the board's Item closed, Pull request merged and Auto-add sub-issues to project workflows that are switched off. It leaves out the others GitHub makes off, such as Auto-archive items.
- `Views missing:` the board's views of open work, milestones and recently done issues that it lacks. `/github-tracking:init` adds them, and only them.
- `Views to update:` the board's views of open work, milestones and recently done issues that `/github-tracking:init` would make again, such as those made before they showed each issue's priority, or an Open work made before its Done column showed the issues closed in the last two weeks but for those closed as not planned, before it showed the PRs that close no issue, or with a filter GitHub's filter bar flags as invalid, or remove an old copy of. A view made again gets a new URL.
- `Labels to set up: make test, refactor; describe chore; fold in bug as fix`: the repo lacks type labels, has some with no description, or has GitHub's stock labels that mean what a type label means. `/github-tracking:init` sets them up with `board.py labels`. A stock label the user keeps on purpose, such as one their issue forms file with, stays listed: leave it.
- `Statuses missing: Waiting on you, In Review`: the board's Status field lacks the statuses named. `/github-tracking:init` adds them, Waiting on you before Todo and In Review between In Progress and Done, and every item keeps its status.

## A repo that isn't the user's

`board.py` counts a repo as the user's when they're its admin and it isn't a fork, or, when it says `Signed in as your own account`, when the login it gives owns the repo and you can write to it. Any other repo's `show` starts with `Not yours:`, and leaves out the board's workflows and views and the repo's open issues that aren't on the board, as those are its maintainers' choice. Report on it, and change nothing there that the user didn't ask for, as the track skill says.

## Errors

- If `gh` says it lacks the `project` scope, ask the user to run `! gh auth refresh -s project`.
- If `board.py` says the repo has several boards, ask the user which one and pass `--project NUMBER` from then on.

## A repo with no board

When `board.py` says no board is linked to the user's own repo, offer to set one up. If the user says yes, set it up with the init skill (`/github-tracking:init`). If they say no, save that in the project's memory, and don't offer again in that repo. When it says your own account can write to no board, tell the user what it says instead, and set none up.
