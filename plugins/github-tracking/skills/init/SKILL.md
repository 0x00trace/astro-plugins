---
name: init
description: Set up GitHub tracking for a repo with a GitHub remote - a Projects board linked to the repo, with Waiting on you and In Review statuses, a Priority field, views of its open work, milestones and recently done issues, and the repo's open issues on it. On a repo that already has a board, adds only what's missing or out of date, such as the views. Use when the user asks to set up, start or initialize a GitHub project, board, views or issue tracking for a repo, or says yes to setting one up.
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py *), Bash(python3 '${CLAUDE_PLUGIN_ROOT}/scripts/board.py' *), Bash(gh repo view --json nameWithOwner --jq .nameWithOwner)
---

# Set up tracking on GitHub

The track skill says how a repo's issues, milestones and Projects board work. This skill gives the repo the board that needs: linked to the repo, with a Status of Waiting on you, Todo, In Progress, In Review or Done, a Priority field, its views, and the repo's open issues on it. Each step checks what's there and adds only what's missing or out of date, so a second run changes nothing.

It gives the repo the type labels the track skill files issues with, each with its color and description, and offers to fold GitHub's stock labels that mean the same into them. It makes no milestones: the repo's own rules say which milestones the work needs.

`board.py` makes the board's API calls. It finds the board linked to the repo you're in. Pass `--project NUMBER` when a repo has more than one.

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py show                    # where the board stands, or that the repo has none
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py views                   # give the board a Priority field, Waiting on you and In Review statuses, and its views
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py labels                  # the type labels to make or describe, and the stock labels to fold in
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py labels --apply          # make and describe them
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py labels --merge          # that, and fold in the stock labels: ask first
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py move 31 40 Todo         # issues or PRs, by number, OWNER/NAME#N or URL
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py merging                 # how the repo merges, and what auto-merge and squash would change
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/merging.py auto-merge squash      # make those changes; not pre-approved, so the user sees it first
```

If gh says it lacks the `project` scope, ask the user to run `! gh auth refresh -s project`.

## 1. Look at the repo

Run these in one turn:

```
gh repo view --json nameWithOwner --jq .nameWithOwner
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py show
```

If the repo has no GitHub remote, say tracking needs one and stop. If `show` starts with `Not yours:`, the repo is a fork or someone else's: say so, and that its board is its maintainers' to set up, and stop unless the user still wants it. If they do, add `--not-mine` to each `board.py` command, `show` too, so it lists what the board lacks as it does on the user's own repos. The first command prints `OWNER/NAME` for the commands below. If `show` says the repo has several boards, ask the user which one and pass `--project NUMBER` to every `board.py` command from then on.

## 2. Make the board

Skip this if `show` printed a board. If it says your own account can write to no board, tell the user what it says and stop. If it says no board is linked to the repo, make one and link it. A new board has a Status field with Todo, In Progress and Done, and `views` adds Waiting on you and In Review:

```
gh project create --owner OWNER --title "NAME" --format json --jq .number
gh project link NUMBER --owner OWNER --repo OWNER/NAME
```

## 3. Give it its views

Run `board.py views`, unless the user has said they don't want them. It gives a board with no Priority field one with P0, P1 and P2, and its Status field the statuses it lacks: Waiting on you before Todo, and In Review between In Progress and Done, keeping every item's status. It adds Open work (a column per status, of the open issues and the PRs that close no issue and, in Done, those closed in the last two weeks but for issues closed as not planned), Milestones (open issues grouped by milestone) and Recently done (closed in the last two weeks), each with an issue's PRs in its row, and Open work and Milestones list P0 first. It adds only the ones the board lacks, and makes again those an earlier `views` made before they showed priority, before Open work's Done column showed closed issues or Open work showed PRs, or with an Open work filter GitHub's filter bar flags as invalid, and the ones after them to keep the views in order, which gives them new URLs. It removes the "View 1" a new board starts with if no one has changed it, and leaves other views alone. An Open work it adds or makes again goes after the views the board keeps, as GitHub's API can't move a view: when `views` says which view the board opens on, pass that on to the user with how to move the Open work tab.

## 4. Set up its labels

Run `board.py labels`. It lists the type labels the repo lacks (`feat`, `fix`, `docs`, `test`, `chore` and `refactor`), those it has with no description, and GitHub's stock labels `bug`, `enhancement` and `documentation` that fold into `fix`, `feat` and `docs`, with the issues and PRs that carry each. It also lists the open issues whose title starts with a scope, as `ci: …`, that lack that scope's area label, `area/ci`. If it lists labels to make or describe, or area labels to add, run `board.py labels --apply`: it removes no label from an issue, and keeps a color the user chose.

If it lists stock labels to fold in, ask the user first, as it deletes labels: say which issues and PRs move onto which type label, and that the stock labels go. Mention any issue form in `.github/ISSUE_TEMPLATE/` that names one, which would then file issues with no label. On their yes, run `board.py labels --merge`. Without it, leave them.

## 5. Check its workflows

Run `show` again. A new board has its workflows on. If it lists Item closed, Pull request merged or Auto-add sub-issues to project as off, ask the user to turn them on in the board's Workflows settings, as the API can't turn on a workflow.

Also set the board's Pull request linked to issue workflow to move the issue to In Review. By default it moves an issue to In Progress when a pull request that closes it opens, which undoes the track skill's move to In Review a moment later. The API reads only whether a workflow is on, not what it does, and can't change it, so do it even when `show` lists none as off:

- When this session has a browser tool, such as a Firefox or Chrome MCP server, set it there. Open the board's URL, which `show` prints, followed by `/workflows`, and pick Pull request linked to issue on the left. If its Set value step says a status other than `Status: In Review`, click Edit, pick In Review from that step's menu, and click Save workflow. Reload the page and check that it says `Status: In Review`. GitHub draws this page with React, so a page snapshot can miss the editor: find its buttons by their text with a script. If the page asks to sign in, ask the user to sign in in that browser window. Never ask for or type their password.
- Without a browser tool, or when that doesn't work, ask the user to set it: in the board's Workflows settings, Pull request linked to issue, Edit, In Review, Save workflow.

## 6. Put the open issues on it

`show` lists the repo's open issues that aren't on the board under `Not on the board:`. Put them all on it as Todo with one `move`, such as `board.py move 31 40 41 Todo`. It lists there too, as `PR #42 title`, the open PRs that wait for review: leave them out of that `move`, and put them at In Review, such as `board.py move 42 'In Review'`. Leave the issues already on the board where they are.

## 7. Offer to set up merging

Skip this in a repo that isn't the user's. Skip it too when `show` says `Signed in as your own account`, and tell the user that only their own login can check or set how the repo merges. Run `board.py merging`. It says how the repo merges, whether CI's gate job, `CI passed`, reported on the latest merged pull request, and, under `To change:`, what each change would do:

- `auto-merge` turns on auto-merge, and has the default branch require only `CI passed`, with a ruleset named CI must pass that repo admins can bypass in an emergency. `gh pr merge --auto` then merges a pull request once CI passes, even after the session that asked has ended. Without required checks it merges at once, before CI has run. Checks the repo already requires by a ruleset or branch protection of its own stay as they are.
- `squash` allows only squash merges, with the pull request's title and description as the commit message.

When the repo has CI that runs on pull requests and `merging` finds no `CI passed`, offer to add the gate job by a pull request, by the user's rules for branches and pull requests. It's one job in the workflow that runs on every pull request, that needs every other job in it, but for a job that runs after it, such as a deploy that needs it, and fails when one failed or was cancelled, so renaming or adding a job never changes the check the default branch requires. The pull request also copies `${CLAUDE_PLUGIN_ROOT}/scripts/check_ci_gate.py` to `.github/scripts/check_ci_gate.py`, and the gate job runs it on its own workflow, so a job left out of `needs`, such as one added later, fails `CI passed`, from the repo's root whatever the workflow's working directory, rather than letting a pull request merge while it fails. It runs with the runner's `python3` and only Python's standard library. Pass it the workflow's path, `.github/workflows/ci.yml` below:

```yaml
  ci-passed:
    name: CI passed
    if: always()
    needs: [lint, test]   # every other job in the workflow
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - name: Check that this job needs every other job
        working-directory: ${{ github.workspace }}
        run: python3 .github/scripts/check_ci_gate.py .github/workflows/ci.yml
      - if: contains(needs.*.result, 'failure') || contains(needs.*.result, 'cancelled')
        run: exit 1
```

A job skipped by its own `if` counts as passed. When that workflow skips pull requests by path (`paths` or `paths-ignore` under `pull_request`), move the filter into its jobs, such as a first job that lists the files changed and an `if` on the others, so `CI passed` reports on every pull request. When CI runs in several workflows on pull requests, ask the user how to gate them. Once the gate's pull request has merged, `board.py merging` offers `auto-merge`: until then, offer only `squash`, and say to run `/github-tracking:init` again after the merge.

If it says `Nothing to change.`, go on to the report. Otherwise ask the user with a question dialog that lets them pick several, one option for each change it lists, saying in a sentence what each does. Run `merging.py` with the ones they picked, such as `merging.py auto-merge squash`, and nothing if they picked none. These are an admin's settings, so `merging.py` isn't pre-approved as `board.py` is: Claude Code asks the user before it runs, in a permission mode that asks. When it lists checks required but not on the latest merged pull request, say that every pull request waits for them: `merging.py auto-merge` has CI must pass require only `CI passed` instead, and the user changes those the repo's own rules require in its settings.

## 8. Report

Say what you added and what was already there, with the board's URL from `show`. Name each issue you put on the board by its number and title, as `show` listed it under `Not on the board:`, so the user knows what it is without opening it.
