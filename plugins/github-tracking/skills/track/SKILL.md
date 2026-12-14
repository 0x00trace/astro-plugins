---
name: track
description: Use in a repo with a GitHub remote, or a folder of such repos, before you start a change, before you open, start, file or finish an issue or PR, after PRs merge, before you end a stretch of work, and before you say where a project stands. Load it on its own before your first gh command for any of these, such as when asked to start an issue by its number, since the plugin's hook denies gh issue commands until it is loaded. Says which work gets an issue and how to write one, how the repo's issues, milestones and GitHub Projects board work, and how its script files issues onto the board, moves items, sets their priority and milestone, makes milestones and sub-issues and posts status updates, so the board stays true as you work. When the repo has no board, it offers /github-tracking:init.
argument-hint: "[show | file DESCRIPTION | start ISSUE | move ITEM... STATUS | priority ITEM PRIORITY | sub PARENT ISSUE... | update STATUS [FILE]]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py *), Bash(python3 '${CLAUDE_PLUGIN_ROOT}/scripts/board.py' *)
---

# Track work on GitHub

This skill was invoked with: `$ARGUMENTS`

A repo's work on GitHub is its issues, its milestones, and a Projects board linked to the repo. Each issue and PR on the board has a Status: Todo, In Progress, In Review or Done. An issue waits at In Review while its PR is open, so the user sees there what's ready for them to review and check. The user reads the board to see where the project stands, so keep it true as you work. An issue still at In Progress a day after its PR merged misleads them.

`board.py` makes the board's API calls through `gh`, and files issues onto it. It finds the board linked to the repo you're in and that board's Status field, so no CLAUDE.md needs to keep a project's ids. Pass `--repo OWNER/NAME` to work on another repo's board, and `--project NUMBER` when a repo has more than one.

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py show                    # where the board stands
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py file 'TITLE' --body 'BODY' --label fix --priority P1   # file an issue with that body, onto the board at Todo
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py move 12 'In Progress'   # an issue or PR, by number, OWNER/NAME#N or URL
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py move 31 40 Todo         # several at once
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py priority 12 P1         # its priority; a board with no Priority field gets one with P0, P1 and P2
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py sub 10 11 12 13         # 11, 12 and 13 become sub-issues of 10
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py update on-track --body 'BODY'    # a status update with that body
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py milestones   # the repo's open milestones and the closed ones, last closed first, with their due dates and, in the user's own repos, their descriptions
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py milestone 12 13 'v1.2.0'   # put issues or PRs in an open milestone, by its title; file takes --milestone 'v1.2.0'
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py new-milestone 'v1.2.0' --description 'TEXT' --due 2027-01-31   # make a milestone; leave --due out when no date is set
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py close-milestone 'v1'    # close an open milestone by its title, once its issues and PRs are all closed
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py merging    # how the repo merges: whether auto-merge is on and the checks its default branch requires
```

Pass an issue's or a status update's body as text with `--body`: `board.py` reads no file for it. Give it in single quotes, as in `--body '### Problem…'`, with its lines as they are and each `'` in it written as `'\''`. In Code Mode's REPL, keep the body in a variable and splice it in, as in ``$`python3 ${board} file ${title} --body ${body}` ``, which quotes it that way. Don't give it in double quotes, a heredoc or `$(…)`: the plugin's hook approves a `board.py` command only when nothing in it can expand or run, so those ask the user first, as reading a file into `--body` does. A body that starts with `-` and has no space goes as `--body='…'`, as `board.py` would read it as an option.

Read issues and PRs with `gh issue view`, `gh issue list`, `gh pr view` and `gh pr list`, which run without a permission prompt outside plan mode when they stay on github.com and in the terminal. Take fields with `--json` alone: a read with `--jq`, `--template` or `--web`, or that names another host than github.com with `-R` or a URL, asks first, as gh's jq and templates can read the environment, such as `GH_TOKEN`. Run each read as a command on its own, not after `cd … &&` or into a pipe, which ask first too, and reach another repo with `--repo OWNER/NAME`. The skill pre-approves no other `gh` command, so the user's permission mode and settings decide whether one asks first.

Run `show` first in a repo, before you act on the rules below: its first line says whether the repo is the user's.

## A repo that isn't the user's

`board.py` counts a repo as the user's when they're its admin and it isn't a fork. Any other repo is one they contribute to: someone else's, or a fork whose work goes to its parent. There `show` starts with `Not yours:`, and:

- Follow the repo's own process for issues, labels, PRs and its board: its CONTRIBUTING, CLAUDE.md, issue forms and the way its maintainers use the board. The rules for issues below are the user's, for their own repos.
- Change nothing on GitHub that the user didn't ask for: file no issue, make no label, move nothing on the board, and don't offer `/github-tracking:init`. How the board is set up, such as workflows that are off, is its maintainers' choice.
- When the user asks for a change there, make only that change, by the repo's process. `/github-tracking:track file` files the issue by the repo's issue forms with `gh issue create`, and leaves putting it on the board to the maintainers, unless the user asks for that too. Add `--not-mine` to a `board.py` command the user asked for: without it, `move`, `priority`, `sub`, `milestone`, `views` and `close-milestone` refuse a repo that isn't the user's. `file`, `update` and `new-milestone` refuse one even with it, as they post text: the issue goes by `gh issue create`, the user posts a status update there on the board's page, and the repo's maintainers make its milestones. `milestones` takes no `--not-mine`: it only reads, and lists such a repo's milestones by title, as `show` does, without their descriptions, since you make no milestone there to write like them.

## Run it with an argument

When the first word of the skill's argument is one of these operations, do what its row says. The argument is the user's request, so don't ask before changing GitHub, except where a row says to.

| Argument | What to do |
| --- | --- |
| `show` | Run `board.py show`, and say where the project stands: what's in progress, what's next, and anything `show` marks as out of step, with the command that fixes each. Words after `show` say what to report on. |
| `file DESCRIPTION` | Write an issue from the description by the rules below and file it with `board.py file`, which makes the labels the repo lacks and puts it on the board at Todo, with `--priority` by the rules below. Give its number, title and URL. Ask first only when the description doesn't say what's wrong or what to change. |
| `start ISSUE` | Read the issue with `gh issue view`, move it to In Progress, and start work on it by the user's own rules for branches and plans. If this session already has an issue in progress, finish it, move it to In Review once its PR is open, or move it back to Todo first. Leave other issues at In Progress as they are, and don't ask about them: other sessions may be working on them. |
| `move ITEM... STATUS`, `priority ITEM PRIORITY`, `sub PARENT ISSUE...` or `update STATUS [FILE]` | Run that command of `board.py` with the rest of the argument. `update` posts with the status the user gave, even when nothing changed. With a FILE the user names, read it and pass its text with `--body`. With no file, write the body as [Keep the status update current](#keep-the-status-update-current) says, from the lists it gives. |

With no argument, or one whose first word isn't an operation, do what the user asked by the rest of this skill.

## Which work gets an issue, and how to write one

These are the user's rules in every repo of theirs. Where a repo's own rules say otherwise, such as its CLAUDE.md or its issue forms, follow the repo.

- Every change you commit gets an issue, except a trivial fix such as a typo or a one-line change. File it with `board.py file`, move it to In Progress on the board when you start it, and move it to In Review when you open its PR. On a board with no In Review status, which `show` says under `Statuses missing:`, leave it at In Progress.
- When `show` lists the board's `Priorities:`, give each new issue one of them with `board.py file --priority`, or `board.py priority` for an issue already filed. On a board without them, leave priority out unless the user asks for it, since both add the field.
- When `show` lists an open milestone that fits a new issue, file the issue in it with `board.py file --milestone`, or `board.py milestone` for one already filed. An issue that fits none gets none: don't make a milestone for it. Make one only as [Milestones](#milestones) says.
- Keep to one issue in progress in a session: finish it, move it to In Review once its PR is open, or move it back to Todo, before starting another. Other issues at In Progress may be other sessions' work: leave them alone.
- Work you find along the way gets its own issue instead of growing the current change, unless it's trivial.
- A PR's body says `Closes #N` for each issue it finishes.
- Write each issue so someone who wasn't in the conversation can start on it:
  - Title: the commit scope and what to change, in lowercase, such as `docs-site: add a switcher on each hub site`. The commit type goes in a label (`feat`, `fix`, `docs`, `test`, `chore` or `refactor`), not the title. Give it with `--label`, which makes it if the repo lacks it, and add the repo's other labels where they fit.
  - Body, under these headings in this order, the same ones the user's GitHub issue forms use. Pass it with `--body`, as [above](#track-work-on-github) says:
    1. `### Problem`: what's wrong or missing, and the evidence: where it was found (link the issue or PR), the command and its output, or the numbers.
    2. `### Goal`: what to change, in a sentence or two, as the result the user gets. Leave how to build it to the plan unless the cause is already known.
    3. `### Acceptance criteria`: a checklist (`- [ ]`). Each item is one result that will be true when the issue is done, that someone can check as pass or fail, and that says how to check it: a named test, a command and the output it prints, or a screenshot. Give numbers for speed, size or counts. Include what must stay as it is when the change could break it. Describe the result, not how it's built.
  - When a repo's issue form has other sections, such as Steps to reproduce, keep them after Problem.
  - When the work changes what the issue delivers, update its Goal and criteria in the issue.
  - Tick each criterion in the issue once you've checked it, before the PR that closes the issue merges.
  - A trivial issue can cover Problem and Goal in one sentence each, with one criterion.

Branches, commits and merges follow the user's own rules and the repo's.

## Milestones

A milestone is a target that ends, with the issues and PRs that get the repo there. `board.py file --milestone` and `board.py milestone` put an item in an open one, by its title in any case. They make none: given a title that no open milestone has, they change nothing and list the open ones, so a mistyped title can't make a milestone. Given the title of a closed one, they say it's closed and give its URL: the user reopens it on GitHub, or you give an open one. `milestone` says which milestone an item left, as in `#13 is in the milestone v1.2.0, moved from v1.1.0`, so check the item numbers before you run it.

`board.py new-milestone` makes one. When you make a milestone, make it the way projects on GitHub usually do:

- Name it for a target that ends: a release by its version with a `v`, as in `v1.2.0`, or `NAME v1.2.0` in a repo that releases several packages, an iteration, as in `Sprint 12`, or a named deliverable, as in `Beta`. When the repo has other milestones, name it the way they're named: `board.py milestones` lists them, the closed ones too, each with its due date and description.
- Don't make one for a category. An issue's type, area and priority go in its labels and the board's fields.
- Say its goal in a sentence or two with `--description`, which `new-milestone` needs. Pass it as text in single quotes, as you pass a body.
- Give it a due date with `--due`, as `YYYY-MM-DD`, only when the user has set one.
- A milestone groups the issues that get to its target. An issue that fits no milestone gets none, not a milestone of its own.

`new-milestone` refuses a title that an open or closed milestone already has, in any case. Once a milestone's issues and PRs are all closed, `show` marks it `done`, as [below](#saying-where-things-stand) says.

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

When no one asked for the update, post nothing if all four come back empty, as another session may have posted since. After a merge, run `show`, `move` to Done each item it marks `(closed)` or `(merged)`, as the board's workflows can take a moment to move them, and run `show` again. Leave an open issue it marks `(PR #41 merged)` to the rule for that mark below. Then write the update from the lists and the last `show`: the PRs merged with the issues they closed, the PRs opened and the issues filed or closed otherwise, then what's in review, in progress and next. Name each issue and PR by its number and title, as [Saying where things stand](#saying-where-things-stand) says: `closingIssuesReferences` gives no titles, so take a closed issue's title from the fourth list. When no one gave its status, pick it from `show` and the work: `on-track` unless something puts what's next at risk, such as failing CI, a blocked issue or review findings still open, which is `at-risk`, or stops it, which is `off-track`. Say why in the body. Run the four lists again just before you post, and add what's new since you first ran them, moving to Done what a new merge left marked `(closed)` or `(merged)`: the next update starts at the time this one is posted.

In a repo that isn't the user's, post none: `board.py update` refuses one there, and when the user asks for one, say they can post it on the board's page. When the user's CLAUDE.md or the repo's says not to post status updates unless asked, follow it.

## What GitHub does on its own, and what it doesn't

- A new issue or PR isn't on the board until something adds it, and the API can't turn on a board's auto-add workflow. `file` files an issue onto the board, `move` and `priority` add an item that isn't on the board yet, and `show` lists the repo's open issues that aren't on it.
- A PR whose body says `Closes #N` closes issue N when it merges, and the board shows the PR in the issue's row.
- The board's Item closed and Pull request merged workflows move an item to Done when it closes or merges. A new board has them on, and `show` lists any that are off. The API can't turn one on: the user switches it on in the board's Workflows settings.
- The board's Pull request linked to issue workflow moves an issue when a PR that closes it opens: to In Progress, unless the user set it to In Review. Set to In Progress, it can undo your move to In Review a moment later. Move the issue again, and suggest the user set the workflow to In Review, as `/github-tracking:init` asks.
- The board's Auto-add sub-issues workflow puts the sub-issues `sub` makes on the board. Only an issue can be a parent or a sub-issue, not a PR.
- A milestone stays open after its last issue or PR closes. `show` marks it, and once the user agrees, `board.py close-milestone TITLE` closes it.
- `gh pr merge --auto` merges a PR once the checks its default branch requires pass, so a merge the user asked for happens even after this session ends. Where `board.py merging` says the default branch requires no checks, it merges at once, before CI has run, so wait for CI to pass first. In a repo that isn't the user's, `board.py merging` refuses, as GitHub shows merge settings only to admins: `gh pr checks N --required` lists the checks a PR waits for, and with none listed, `--auto` merges at once. A PR that waits on a required check CI no longer runs, as after a job is renamed, merges only by an admin's bypass (`gh pr merge --admin`): tell the user, and once it's merged, `merging.py auto-merge` has the ruleset CI must pass require the checks CI runs now. A check the repo's own branch protection or ruleset requires, the user changes in its settings. `/github-tracking:init` offers to set up auto-merge.
- A status update is a short post on the board, with one of `on-track`, `at-risk`, `off-track`, `complete` or `inactive`. The newest one shows at the top of the board. Pass its body with `--body`, as for an issue.

## Saying where things stand

`board.py show` prints the board's URL, its open milestones with how many of their issues and PRs are closed, the options of its Priority field when it has any, every item that isn't done grouped by status, the repo's open issues that aren't on the board, and the latest status update with its time, or when the board was made if it has none. On a board with a Priority field, each item shows its priority, as in `#25 [P0] title`, and each status lists its items in the order of the Priority field's options (P0, P1, P2 on the field `board.py priority` makes), then those with no priority, then closed items not yet at Done, so the first item in Todo is the issue to start next. An item from a repo other than the board's is named by its repo, as in `o/other#41`: give it so to `move`, `priority` and `sub`, and add `--repo o/other` to a `gh` command for it, as in `gh issue close 41 --repo o/other`. Answer from it, with `gh pr list` and git, rather than opening issues one by one.

When you name an issue or PR to the user, in a reply or a status update, give its title with its number, as `show` does: `#263 bug-hunt: ask before a gh pr view …`, or in a sentence `merged #274 (github-tracking: put issues in milestones with board.py), which closed #270 (…)`. A number alone doesn't say what the item is, so the user would have to open it to know. That goes for an item you only mention in passing too, such as one the latest status update names: when you don't have its title, get it with `gh issue view N --json title` or `gh pr view N --json title` before you reply. `show`, and `gh pr list` and `gh issue list` with `--json number,title`, give titles too.

`show` also marks what's out of step:

- `(closed)` or `(merged)` after an item that isn't at Done, and `(open)` after an open item at Done. Fix each with `move`.
- `done` after an open milestone's count, as in `v1 (4 of 4 closed, done)`: it has issues or PRs and they're all closed. The user may plan more work in it, so ask before you close it, and once they agree, close it with `board.py close-milestone 'v1'`.
- `(PR #41 merged)` after an open issue at In Progress or In Review whose linked PR merged after it was last opened. GitHub closes an issue when its linked PR merges into the default branch, so this PR merged into another branch, was linked after it merged, or merged in a repo that doesn't close issues that way. Check where the PR merged with `gh pr view 41 --json baseRefName`, and once the work is on the default branch, close the issue with `gh issue close N`, then `move` it to Done if the Item closed workflow is off. A PR that only mentions the issue doesn't count.
- `Not on the board:` the repo's open issues that aren't on the board, such as ones filed on GitHub's site or by a bot. Put them all on it at Todo with one `move`, as in `board.py move 31 40 Todo`.
- `Workflows off:` the board's workflows that are switched off.
- `Views missing:` the board's views of open work, milestones and recently done issues that it lacks. `/github-tracking:init` adds them, and only them.
- `Views to update:` the board's views of open work, milestones and recently done issues that `/github-tracking:init` would make again, such as those made before they showed each issue's priority, or an Open work made before its Done column showed the issues closed in the last two weeks but for those closed as not planned or with a filter GitHub's filter bar flags as invalid, or remove an old copy of. A view made again gets a new URL.
- `Statuses missing: In Review`: the board's Status field has no In Review. `/github-tracking:init` adds it between In Progress and Done, and every item keeps its status.

## Errors

- If `gh` says it lacks the `project` scope, ask the user to run `! gh auth refresh -s project`.
- If `board.py` says the repo has several boards, ask the user which one and pass `--project NUMBER` from then on.

## A repo with no board

When `board.py` says no board is linked to the user's own repo, offer to set one up. If the user says yes, set it up with the init skill (`/github-tracking:init`). If they say no, save that in the project's memory, and don't offer again in that repo.

## A repo with corkboard's .project/ folder

corkboard kept a repo's work as Markdown items in `.project/`. When a repo you're tracking on GitHub still has `.project/items`, offer to move them to issues with the migrate skill (`/github-tracking:migrate`), which shows what it would change before it changes anything.
