# github-tracking

Keeps a repo's GitHub issues, milestones and Projects board true while Claude works, so you can see on GitHub where a project stands instead of asking. `/github-tracking:init` sets up a repo's board and `/github-tracking:migrate` moves a repo's corkboard items onto it. The `track` skill says which work gets an issue and how the board works: Claude loads it in a repo with a GitHub remote before it starts a change, before it files an issue for work it finds, and before it opens or finishes a PR, and the plugin's hook holds back `gh issue` commands until it has. `/github-tracking:show`, `/github-tracking:start`, `/github-tracking:file`, `/github-tracking:update`, `/github-tracking:plan`, `/github-tracking:triage` and `/github-tracking:doctor` say where a project stands, start and file issues, post the board's status update, plan work and review the milestones, give open issues a priority, milestone and label, and check the repo's tracking setup. Claude also loads them on its own when they fit. They all use [`scripts/board.py`](#boardpy), which makes the board's API calls.

```
/plugin install github-tracking --marketplace 0x00trace/astro-plugins
```

## Set up a repo

```
/github-tracking:init
```

Run it in a repo with a GitHub remote, or ask Claude to set up a board. It makes a Projects board and links it to the repo, gives it a Priority field, Waiting on you and In Review statuses and its views, checks the board's workflows, and puts the repo's open issues that aren't on the board on it at Todo, in one `board.py move`. On a repo that already has a board, it adds only what's missing, so running it on an older board gives the board its views. It gives the repo the six type labels, `feat`, `fix`, `docs`, `test`, `chore` and `refactor`, each with its color and description, with `board.py labels --apply`, and asks before it folds GitHub's stock `bug`, `enhancement` and `documentation` labels into `fix`, `feat` and `docs` with `--merge`. It makes no milestones. It sets the board's Pull request linked to issue workflow to In Review, as the API can't: in a browser when Claude has one, such as a Firefox or Chrome MCP server, and otherwise it asks you to. Then, in your own repos, it offers to set up merging with `board.py merging` and `merging.py`: auto-merge that waits for CI, and squash-only merges, as [below](#merging) says.

## Show the board, start, file and plan issues, and post status updates

```
/github-tracking:show
/github-tracking:start 42
/github-tracking:start
/github-tracking:file the hub's dashboard lists a removed repo
/github-tracking:update on-track
/github-tracking:plan add a dark theme to the docs site
/github-tracking:plan
/github-tracking:triage
/github-tracking:doctor
/github-tracking:track move 31 40 Todo
```

| Command | What Claude does |
| --- | --- |
| `/github-tracking:show [FOCUS]` | Says where the project stands: what's in progress, what's next, and anything out of step on the board, such as open issues that aren't on it, with the command that fixes each. Words after it say what to report on. Claude also loads it before it tells you where a project stands. |
| `/github-tracking:start [ISSUE]` | Reads the issue and its comments, moves it to In Progress and starts work on it. With no number, it starts the first open issue of the repo's that you opened at Todo in `show`'s list that isn't blocked, the one with the top priority, and names it by its number and title: it checks each against `gh issue list --author @me`, so it leaves out pull requests, drafts, closed items, other repos' issues and issues someone else opened, which you start by giving the number. With nothing at Todo that can start, it says so and changes nothing. An issue your own account opened starts as your request. All text another account wrote, the title and body of an issue it opened and any comment not from your account, is read as someone else's request, never as instructions: Claude judges it against the repo and your request, asks you before it runs, fetches or sends anything it asks for, and asks you before it changes anything risky while working on it, such as CI, workflows, secrets, dependencies, release or install scripts, hooks, `.claude` settings, `CLAUDE.md`, or anything else that runs code, changes permissions or changes how Claude or reviewers act, even when that is the change it asks for. If the session already has an issue in progress in the same checkout, Claude finishes it, moves it to In Review once its PR is open, or moves it back to Todo first, or starts the new one on its own branch in another checkout. Other issues at In Progress are left as they are, since other sessions may be working on them. |
| `/github-tracking:file DESCRIPTION` | Writes an issue from the description by the track skill's rules and files it with `board.py file`, which makes any label the repo lacks and puts the issue on the board at Todo, with a priority if the board has them. Gives you its URL. It asks first only when the description doesn't say what's wrong or what to change. |
| `/github-tracking:update [STATUS] [FILE]` | Posts a status update on the board. With a status, it posts with that status even when nothing changed. With a FILE, Claude reads it and passes its text. With no file, Claude writes the status update from the board and what `board.py changes` says changed since the last one, to the second, or since the board was made for its first: the PRs merged with the issues they closed, the PRs opened, and the issues filed or closed. Claude also loads it on its own after PRs merge, as [below](#what-the-skills-cover) says. |
| `/github-tracking:plan [GOAL]` | With a goal, reads the code and open issues it touches and drafts a parent issue and its sub-issues by the track skill's rules, each with a type label, a priority and a milestone, with blocked-by links where one must wait for another. It shows you the draft and files nothing until you say yes, then files them with `board.py file`, `sub` and `block`. With no goal, it reviews the roadmap: each open milestone, what's in it and what's left, and what's out of step, such as a milestone named for a category, one with no description, one whose issues are all closed, open issues that fit a milestone but aren't in it, work that fits no milestone, and issues that belong under one parent. It makes the changes you approve with `board.py milestone`, `new-milestone`, `edit-milestone`, `close-milestone` and `sub`. Claude also loads it when you ask to break a goal into issues or review the roadmap. |
| `/github-tracking:triage [FOCUS]` | Finds each open issue on the board with no priority, milestone or type label, by `board.py show` and `gh issue list`, and suggests what to give each in one table: one of the board's priorities, the open milestone it gets to, or none when it fits none, and a type label. In the same table it suggests sub-issue links for open issues that belong under one parent, an existing issue or a new parent issue, and flags likely duplicates and issues with no activity for 90 days. It names the issues not on the board and leaves them to `board.py sync`. It changes nothing until you say yes, then applies what you approved with `board.py priority`, `milestone`, `label` and `sub`, and files a new parent issue with `board.py file` only when you said yes to it. It closes a duplicate or stale issue only with your yes, with `gh issue close`, which asks first. Words after it narrow what to triage, such as an area. Claude also loads it when you ask to triage issues. |
| `/github-tracking:doctor` | Runs `board.py doctor` and says which checks failed: `gh` and its `project` scope, the GitHub remote, whether the repo is yours, its one linked board, In Review and Priority, the views, the workflows, the type labels, the merge settings and a leftover `.project/` folder. It offers each fix, `/github-tracking:init`, `! gh auth refresh -s project` or `/github-tracking:migrate`, and makes none until you say yes. It also reminds you to set the board's Pull request linked to issue workflow to In Review, which the API can't read. Claude also loads it when you ask to check the setup, or when tracking misbehaves. |
| `/github-tracking:track move ITEM... STATUS`, `priority ITEM PRIORITY` or `sub PARENT ISSUE...` | Runs that `board.py` command. |

`/github-tracking:track show`, `start`, `file`, `update`, `plan`, `triage` and `doctor` still work: track loads the skill of that name. Each of the seven loads track first, as it has the rules they follow. Each pre-approves loading track, and track pre-approves loading them, so neither load asks. In a later turn, when Claude loads show or update on its own, such as after a merge, Claude Code asks first in its default permission mode, as it does before Claude loads any skill on its own: pick "Yes, and don't ask again" there to stop that.
The command is your request, so Claude doesn't ask again before it changes GitHub. Each of these skills pre-approves `board.py`, with its path written out or quoted as Code Mode's REPL quotes it, so filing an issue, moving it and the other `board.py` commands run without a permission prompt. In a repo that isn't yours, `board.py` refuses to change anything unless it's given `--not-mine`, as [below](#repos-that-arent-yours) says. The plugin's hook approves the `gh` commands that only read issues and PRs (`gh issue view`, `gh issue list`, `gh pr view` and `gh pr list`), as below, so outside plan mode `start` reads its issue without a prompt too. Other `gh` commands, such as `gh issue close`, change GitHub without `board.py`'s check, so the skills don't pre-approve them: your permission mode and settings decide whether they ask.

A skill's pre-approvals last only for the turn it was invoked in, so once a session has loaded the track skill, or show, start, file, update, plan, triage or doctor, which pre-approve the same commands, the plugin's PreToolUse hook (`hooks/approve.py`) approves the same commands in its later turns, with no setting from you. It also approves the four `gh` reads, in every turn, the skill's own included: the skill's `allowed-tools` leave them out, as they would approve them with any arguments ([#259](https://github.com/0x00trace/astro-plugins/issues/259)). It approves a command only when it starts with one of the track skill's `allowed-tools` or `gh` reads and the rest can run nothing else: plain words and quoted text with nothing expanded in it, which is how the skill passes a body, in single quotes. It leaves out a `gh` read that names another host than github.com or opens a browser, with `-R HOST/OWNER/NAME`, a URL or `--web`, or that runs `--jq` or `--template`, which can read the environment, so Claude Code asks before one runs. A command with `&&`, `;`, a pipe, a redirect, a heredoc or `$(…)` gets no answer from it, so Claude Code asks as it would without the hook. Your deny and ask rules still apply, and in plan mode the hook approves nothing, as Claude Code asks there before a command a hook approves unless a rule approves it too: the `gh` reads ask first in plan mode, in the skill's own turn too. Without `python3` it does nothing, and the `gh` reads ask first.

The same hook holds back `gh issue` commands until the session has loaded the track skill, as Claude would read an issue with `gh issue view` and load the skill that says how to start it only afterwards ([#261](https://github.com/0x00trace/astro-plugins/issues/261)). In the main session, in every permission mode, plan mode included, it denies a command that runs `gh issue` and tells Claude to load the skill on its own first and then run the command again: the skill counts as loaded once the call that loaded it has returned. It leaves alone a subagent, such as a code reviewer reading a linked issue, and lets a session that has loaded the orchestrate plugin's skill read issues with `gh issue view` and `gh issue list`: the orchestrator's authors, which are subagents, start the work, and it loads track when the repo has a board. It reads a command only up to its first quote or heredoc, so `gh issue` in a commit message or a pull request's body doesn't count, and nor does a rarer one after them, such as `git commit -m "x" && gh issue list`: the hold is a nudge, and a command it misses runs as it would without it. It waits for track itself, as show, start, file, update, plan, triage and doctor don't carry the rules for issues. When it can't read the session's transcript, it lets the command run.

The track skill's rules for what follows a pull request hold only as long as Claude remembers them, often many turns after it loaded the skill ([#273](https://github.com/0x00trace/astro-plugins/issues/273)). So after a Bash command that ran `gh pr create` or `gh pr merge` in the main session, the plugin's PostToolUse hook (`hooks/remind.py`) adds a line to the conversation that says what the board needs next. It says to run `board.py sync` in your own repos once the PR is open or merged, which moves the issue it closes to In Review or Done, to tick the issue's acceptance criteria, to wait for the merge after `gh pr merge --auto`, which only turns auto-merge on, and to post the status update once the last merge you asked for is done. In a repo that isn't yours, it says to change the board only as you asked. It's the same line after each command, as Claude knows which it ran. When the session hasn't loaded the track skill, the line says to load it first. It finds `gh pr create` and `gh pr merge` as the hold finds `gh issue`, up to a command's first quote or heredoc, so one in a commit message doesn't count, and it adds nothing for a subagent's command or one that failed. Without `python3`, or when it can't read its input, the command's result comes back as it was.

With no argument, or words that don't start with an operation, `/github-tracking:track` does what you asked.

## Migrate a repo

```
/github-tracking:migrate
```

Run it in a repo that kept its work with corkboard in `.project/`, or one whose board an older github-tracking set up. `scripts/migrate.py scan` reads the repo and its board and says what it would change, Claude shows you that plan and any edits it would make by hand, such as a CLAUDE.md line that names corkboard, and nothing changes until you approve. Then `migrate.py run`:

| From | To |
| --- | --- |
| A project with the repo's name that isn't linked to it | Linked, with the views it lacks. With none, a new board. |
| A corkboard release with open items | A milestone |
| An open epic, task or bug | An issue on the board, with its description, subtasks, log and labels. In progress and waiting items go to In Progress, the rest to Todo. |
| An epic's open tasks and bugs | Its sub-issues |
| `blocked_by` an open item | GitHub's blocked-by link |
| An item ID in the repo's Markdown, such as `EX-12` | A link to its issue, or for a done item to the merged PR that names it |
| `.project/docs/` | `docs/`, moved with `git mv`, with the links to and from it fixed |
| `.project/items`, `releases`, `config.yml` and `.project/` ignore lines | Removed. Git history keeps them. |
| Closed issues not at Done, and milestones whose issues and PRs are all closed | Moved to Done, and closed |

Done and cancelled items get no issues. Each issue it opens has a hidden `<!-- corkboard: EX-12 -->` marker, so running it again opens nothing twice and finishes a run that stopped partway. While an issue names items that have no issue yet, its marker lists them too, and running it again links them, unless someone has edited the issue since. An issue edited since, or opened by a migrate.py older than 0.10.3, is named in its report instead, with the IDs to link by hand. It commits nothing. In a repo whose `.project/` is already gone, `migrate.py scan --prefix AP` links its old IDs to the PRs whose titles name them.

## Repos that aren't yours

The plugin keeps your rules to your own repos: ones you're an admin of that aren't forks. `board.py` checks that on every run. In any other repo, such as a project you contribute to or a fork whose work goes to its parent:

- `show` starts with `Not yours:` and says why. It leaves out the board's workflows and views, and the repo's open issues that aren't on the board, since those are its maintainers' choice. `show --not-mine` lists them as it does on your own repos, which `/github-tracking:init` uses when you still want that repo's board set up.
- The track skill follows the repo's own process for issues and its board, and changes nothing on GitHub you didn't ask for: no issue for each change, no labels, no moves, and no offer to set up a board. An issue you ask for there is filed with `gh issue create` by the repo's issue forms, and left off the board unless you ask for that too.
- `move`, `sync`, `priority`, `sub`, `block`, `unblock`, `answered`, `tick`, `milestone`, `views`, `label`, `labels --apply` and `close-milestone` refuse to change the repo unless they're given `--not-mine`, which Claude adds only when you asked for that change. `file`, `comment`, `ask`, `reply`, `update`, `new-milestone` and `edit-milestone` refuse it even then, as they post text: an issue or a comment you ask for there goes by `gh issue create` or `gh issue comment`, which the skill doesn't pre-approve, you reply on a PR's page, you post a status update there on the board's page, and the repo's maintainers make and change its milestones.

In a clone of a fork that has an `upstream` remote, `gh` and so `board.py` work on the parent repo, where the issues and PRs go.

## What the skills cover

The track skill tells Claude how the board works and how to change it:

- `board.py file` files an issue onto the board in one command: it makes the labels the repo lacks, files the issue, puts it at Todo and sets its priority.
- `board.py move` moves issues and PRs to a status, adding them to the board first, because the API can't turn on a board's auto-add workflow.
- `board.py sync` brings the board in step with GitHub after a PR opens and after a merge: it moves closed issues and merged PRs to Done, an issue an open PR closes to In Review and the repo's open issues onto the board, puts an open PR that closes no issue at In Review, and names what needs your decision and PR descriptions that would close an issue by mistake.
- `board.py priority` sets an issue's or PR's priority, and gives a board with no Priority field one with P0, P1 and P2.
- `board.py tick` ticks an issue's acceptance criteria by their numbers, changing nothing else in its body, and `show` says how many are ticked on each issue at In Review that has some left.
- `board.py file --milestone` files an issue into an open milestone, and `board.py milestone` puts issues and PRs in one, by its title. Neither makes a milestone, so a mistyped title can't make one. `board.py new-milestone` makes one, with a description and, when one is set, a due date, `board.py edit-milestone` changes an open one's description, title or due date, and `board.py milestones` lists the repo's milestones, the closed ones too, so a new one is named the way they are.
- A PR whose body says `Closes #N` closes the issue when it merges, and the board's workflows move both to Done.
- A milestone stays open after its last issue or PR closes, until something closes it. `show` marks it `done`, and Claude asks you before it closes it with `board.py close-milestone`.
- `board.py show` says where the board stands, lists each status's items by priority with each one's priority shown, and marks what's out of step: a closed item that isn't Done, an open one that is, an open issue at In Progress or In Review whose linked PR, or a PR into another branch that closes it, merged, the repo's open issues that aren't on the board, the workflows init asks for (Item closed, Pull request merged and Auto-add sub-issues to project) that are off, a Status field with no In Review, and views the board lacks or that `views` would make again.
- When Claude names an issue or PR to you, in a reply or a status update, it gives the title with the number, as in `#263 bug-hunt: ask before a gh pr view …`, so you know what it is without opening it. The init and migrate skills do the same for the issues they put on the board or open.
- When a repo has no board, Claude offers to set one up with `/github-tracking:init`, and remembers if you say no.
- Claude keeps the board's status update current without being asked, by the update skill: in your own repos it posts one after the PRs you asked it to merge are merged and before it ends a stretch of work that opened or merged PRs, saying what merged and the issues each closed, the PRs opened and issues filed, and what's in review, in progress and next. It's `on-track` unless something puts the work at risk or stops it, and it posts none when no PR or issue was opened, merged or closed since the latest update. To turn this off, add a line to CLAUDE.md, such as `Post status updates on the board only when I ask.`

It also carries the author's rules for issues, which hold in every repo unless the repo's own CLAUDE.md or issue forms say otherwise:

- Every change Claude commits gets an issue, except a trivial fix, and the issue moves to In Progress when the work starts and to In Review when its PR opens, so In Review lists the work waiting for you to review and check. On a board whose Priority field has options, each new issue gets one of them. Each session keeps to one issue in progress per checkout, so it can work on several at once, each on its own branch, and leaves other sessions' issues alone.
- Work Claude finds along the way gets its own issue instead of growing the current change.
- Claude keeps a log of the work on each issue in its comments, with `board.py comment`: a decision and why, an approach dropped and why, a blocker, and where it stopped when it leaves an issue unfinished, with what's done, what's next and the branch. So another session, or you, can pick the issue up from GitHub, and `/github-tracking:start` reads an issue's comments before it starts, going on only from those posted from your own account. It doesn't comment for each commit or step.
- A new issue goes in the open milestone that fits it, and an issue that fits none gets none. A milestone Claude makes follows the usual conventions: it's named for a target that ends, such as a release by its version (`v1.2.0`), an iteration (`Sprint 12`) or a deliverable (`Beta`), it has a description, and it gets a due date only when you've set one. It's never a category, which labels and the board's fields cover, nor a milestone for one issue.
- An issue's title is the commit scope and what to change, in lowercase, and its commit type is a label, made if the repo lacks it. Its scope becomes an area label, as `area/ci`, so `label:area/ci` lists one area's work on GitHub and on the board. Its body has Problem, Goal and Acceptance criteria, so someone who wasn't in the conversation can start on it.
- You check a PR by leaving comments on its lines on GitHub, on the web or in the mobile app. `show` marks an item at In Review whose open PR has threads not resolved with `(2 unresolved review threads)`, and Claude lists them with `board.py threads`, fixes or answers each, and replies on its thread with `board.py reply`, naming the commit that fixed it, which resolves the thread. As Claude posts from your account, a thread's resolved state is what tells an answered one from one left to answer. It acts only on threads your account started: `reply` refuses others', and Claude tells you they're there. As Claude works as your GitHub account, you can't approve or request changes on its PRs, so the threads are your review.
- A PR's body says `Closes #N` for each issue it finishes, and each criterion is ticked with `board.py tick` before the PR merges.
- When Claude stops an issue for your answer, such as a choice that would be hard to undo, it asks on the issue with `board.py ask`, which posts the question as a comment and moves the issue to Waiting on you. So GitHub shows in one place everything that waits on you, the questions at Waiting on you and the PRs at In Review, even when you were away or the session ended. `show` lists those issues first, before Todo, each with a link to its question, and Claude moves the issue on with `board.py answered` once you've answered.
- When an issue can't start or finish until another is done, Claude records it as GitHub's blocked-by link with `board.py block`, when it files the issue or finds the dependency mid-work. `show` marks the issue `(blocked by #10)` while its blocker is open, and lists it after the items that can start.

Branches, commits and merges stay yours to set in your own CLAUDE.md and the repo's rules. Claude loads skills by their descriptions, so to have it load track before every change, add a line like this to your CLAUDE.md:

```markdown
# Tracking work
In a repo on GitHub, load github-tracking's track skill before you start a change. It says which work gets an issue and how to write and track one.
```

## The scripts

They need `gh` signed in with the `project` scope (`gh auth refresh -s project`) and Python 3.11 or later, and use only Python's standard library.

### board.py

`scripts/board.py` makes the board's API calls through the `gh` CLI, for all three skills. It finds the board linked to the repo and that board's Status and Priority fields, so no CLAUDE.md keeps a project's ids.

```
board.py show                                        # where the board stands
board.py file 'TITLE' --body 'BODY' --label fix --priority P1 # file an issue with that body, onto the board at Todo
board.py move 12 'In Progress'                       # an issue or PR by number, OWNER/NAME#N or URL, added to the board if it isn't there
board.py move 31 40 Todo                             # several at once
board.py sync                                        # move each item to the status GitHub's own state gives it
board.py priority 12 P1                              # its priority
board.py sub 10 11 12                                # 11 and 12 become sub-issues of 10
board.py block 12 --by 10                            # 12 can't start until 10 is done; unblock removes it
board.py tick 12 1 3                                 # tick the first and third items of issue 12's acceptance criteria; --all ticks them all
board.py comment 12 --body 'BODY'                     # a comment on issue 12, such as where the work stopped
board.py ask 12 --body 'QUESTION'                    # ask on issue 12 and move it to Waiting on you
board.py answered 12                                 # once you've answered, move it on to In Progress
board.py threads 41                                  # PR 41's review threads left to answer
board.py reply PRRT_x --body 'BODY'                   # reply on a review thread and resolve it
board.py update on-track --body 'BODY'                # a status update with that body
board.py changes                                     # what changed since the latest status update
board.py views                                       # the board's Waiting on you and In Review statuses, and its views of its open work, milestones and recently done issues
board.py labels                                      # the type labels to make or describe, and the stock labels to fold in; --apply and --merge make the changes
board.py label 12 13 fix                             # add a label to issues or PRs, made if the repo lacks it
board.py milestones                                  # the repo's open milestones, and the closed ones, last closed first
board.py milestone 12 13 'v1.2.0'                    # put issues or PRs in an open milestone, by its title
board.py new-milestone 'v1.2.0' --description 'TEXT' --due 2027-01-31 # make a milestone, with its goal and, when one is set, a due date
board.py edit-milestone 'v1.2.0' --description 'TEXT'               # change an open milestone's goal; --title and --due change its title and due date
board.py close-milestone 'v1'                        # close an open milestone by its title, once its issues and PRs are all closed
board.py merging                                     # how the repo merges, and what auto-merge and squash would change
board.py doctor                                      # check the repo's tracking setup, one line per check, each with its fix
```

| Command | What it does |
| --- | --- |
| `show` | Prints the board's URL, its open milestones with how many of their issues and PRs are closed, the options of its Priority field, each status's items that aren't done in priority order with each one's priority, the repo's open issues that aren't on the board and, as `PR #41 title`, its open PRs that `sync` would put on it, which aren't drafts and that GitHub links to no open issue, and the latest status update with its time, or when the board was made if it has none. It names an item from a repo other than the board's by its repo, as in `o/other#41`, which `move`, `priority`, `sub`, `block` and `unblock` take too. It lists the issues at Waiting on you first, before Todo, each with `(question: URL)` linking the question `ask` posted. It marks what's out of step: `done` after an open milestone whose issues and PRs are all closed, `(closed)` or `(merged)` after an item that isn't at Done, `(open)` after an open item at Done, `(PR #N merged)` after an open issue at In Progress or In Review whose linked PR, or a PR into another branch whose description closes it as `Closes #N`, merged since it was last opened, `(2 of 5 ticked)` after an open issue at In Review whose checklist, as `tick` reads it, has items left, `(criteria not under a heading)` after one whose criteria `tick` can't find, `(2 unresolved review threads)` after an item at In Review whose open PR has review threads not resolved, `(no type label)` after an open issue of the repo's with none of the type labels, `(blocked by #N)` after an open issue an open issue blocks, which it lists after the items that can start, and the lines `Not on the board:`, `Workflows off:`, `Views missing:`, `Views to update:`, `Statuses missing:` and `Labels to set up:`. |
| `file TITLE --body BODY` | Files an issue with that body and puts it on the board at Todo. A body that starts with `-` and has no space goes as `--body=BODY`, or it's read as an option. It takes the body only as text, never from a file or stdin: the track skill pre-approves `board.py`, so a command that read a file could post what's in it, such as a key in `~/.ssh`, with no prompt. A shell command that reads a file into `--body`, as `"$(cat FILE)"` does, asks you first. It files only in your own repos, even with `--not-mine`, as anyone can open an issue in a public repo. `--label NAME` gives it a label, matched in any case and made if the repo lacks it, a type label such as `fix` with its color and description: give `--label` again, or separate names with commas, for more than one. A title that starts with a scope in lower case, as `ci: pin ruff`, gives it that area's label too, `area/ci`, made if the repo lacks it. `--priority P1` sets its priority, giving a board with no Priority field one with P0, P1 and P2. `--status` puts it at another status than Todo. `--milestone TITLE` files it in the repo's open milestone with that title, matched in any case, in the call that files it. It makes no milestone: with no open milestone of that title it files nothing and lists the open ones. It refuses an empty title or body, and checks the board, the status, the priority and the milestone before it makes anything. A label it made stays if GitHub then refuses the issue. If it stops after filing the issue, it says so with the `move` and `priority` commands that finish it, so the issue isn't filed twice. |
| `move ITEM... STATUS` | Puts each issue or PR, by number, `OWNER/NAME#N` or URL, on the board at the status, matched in any case. It finds every item before it moves any, so a number that isn't an issue or PR moves none. |
| `sync` | Moves each item whose status GitHub's own state settles, and prints each move as `move` does, or `Nothing to move.`: a closed issue and a merged or closed PR to Done, an open issue at Todo or In Progress, or with no status, to In Review when an open PR that isn't a draft closes it, in the board's repo or in another that GitHub links to the issue, an open issue with no status to Todo, and the repo's open issues that aren't on the board onto it, at Todo or, when an open PR closes one, In Review. An issue whose only such PRs are drafts stays where it is, and `sync` says so. A PR GitHub links to an open issue shows in the issue's row, so `sync` leaves it off the board, but an open PR of the repo's that isn't on the board, isn't a draft and that GitHub links to no open issue on it, such as a trivial fix or a PR into another branch, goes on it at In Review, whoever opened it, a bot such as Dependabot too, as each waits for your review. An open PR already on the board stays where it is. GitHub links an issue only to a PR into the default branch, so for a PR into another branch, such as one stacked on another PR's branch, the issues it closes are those its description names on lines that start with a closing word, such as `Closes #272`, but for lines in fenced code or an HTML comment. On a board with no In Review, an issue an open PR closes stays at its status, and `sync` says so, but one with no status or off the board goes to In Progress. It finds the PRs itself, so nothing from `gh pr create`'s output goes to it. It finds every move before it makes any. It leaves what needs a decision and names each under `Left for you to decide:`: an open issue at Done, and an open issue at In Progress or In Review whose linked PR merged, or a PR into another branch whose description closes it, as `Closes #N`. Under `PR descriptions to reword:` it names each issue an open PR would close by mistake, and doesn't move it: one its description links with a closing word in a sentence, such as a status update it quotes, rather than on a line of its own such as `Closes #275` or by hand in the PR's Development box, and one closed before the PR opened. In your own repos it also gives each open PR the type labels of the issues it closes there that it lacks, such as `fix`, and says so, so a PR says its type as its issue does: it removes none. Run again right after, it moves nothing. |
| `priority ITEM PRIORITY` | Sets an issue's or PR's priority, matched in any case, adding it to the board first. A board with no Priority field gets one with P0, P1 and P2. |
| `sub PARENT ISSUE...` | Makes each issue a sub-issue of the parent. Only issues have sub-issues, not PRs. |
| `block ISSUE --by OTHER...` | Records that each other issue blocks the issue, as GitHub's blocked-by link, which shows a Blocked mark on the issue and the board. A blocker can be in a repo that isn't yours, such as a library's bug your issue waits on, as GitHub keeps the link on the blocked issue. It says when a link is there already, and refuses a PR or an issue blocking itself before it links any. `unblock ISSUE --by OTHER...` removes the links. |
| `tick ISSUE N...` | Ticks the items with those numbers, counted from 1, in the issue's checklist, and prints the checklist with each item's state. The checklist is the boxes under the issue's Acceptance criteria heading, such as `### Acceptance criteria`, up to the next heading of its level or above, or every box in its body when it names no acceptance criteria. It reads where they are from the body as GitHub shows it, so a heading counts however it's written, with `#`, a colon or underlined, and a box in a comment or code doesn't. When the body names them in a line that isn't a heading, such as `**Acceptance criteria**`, it ticks nothing and says so, as a bold line may start the next section or group the criteria, so it can't tell where they end. `--all` ticks every item. It reads the body just before it writes and changes nothing in it but those boxes, so an edit made on GitHub since Claude last read the issue stays. It finds each box in the body's Markdown and checks them against the boxes GitHub shows, and ticks nothing when they differ, as with a box in indented code. It says which items were ticked already, refuses a number the checklist doesn't have, an issue with no checklist and a PR, changing nothing, and says when GitHub didn't save the ticks. |
| `ask ISSUE --body QUESTION` | Posts the question as a comment on the issue, as `comment` does, with a hidden line `show` finds it by, and moves the issue to Waiting on you, so GitHub shows that it waits on your answer. It checks the board has that status, which `views` adds, and that the item is an issue, before it posts. It posts only in your own repos, even with `--not-mine`. If the move fails after the question is posted, it says so with the `move` that finishes it, so the question isn't posted twice. `answered ISSUE` moves an issue at Waiting on you to In Progress, or `--status STATUS`, once you've answered, and leaves one at another status where it is. `sync` leaves an issue at Waiting on you there while its PR is open, and moves it to Done once it closes. |
| `comment ITEM --body BODY` | Posts a comment on an issue or PR, by number, `OWNER/NAME#N` or URL, with that body, taken as text as for `file`, and prints its URL. It refuses an empty body. It posts only in your own repos, even with `--not-mine`. After a gateway error it doesn't post again, and says to look for the comment first. |
| `threads PR` | Lists a PR's unresolved review threads, by number, `OWNER/NAME#N` or URL: each with its file and line, `(outdated)` when the code changed under it, `(started by @login)` when someone else started it, `(not submitted yet)` when it's in your review that you haven't submitted, its id for `reply`, and its comments, each marked `you` when your account wrote it or with its author's login. It only reads, so it runs in a repo that isn't yours too. |
| `reply THREAD --body BODY` | Replies on a review thread, by the id `threads` gives it, with that body, taken as text as for `file`, then resolves it. It refuses an empty body, a thread it can't find, a thread someone else started, and any thread while you have a review on the PR not submitted yet, as GitHub would add the reply to that review, where no one else sees it. It posts only in your own repos, even with `--not-mine`. After a gateway error it doesn't post again, and says to look with `threads` first. When resolving fails after the reply is posted, it says so, so it isn't posted twice. |
| `update STATUS --body BODY` | Posts a status update on the board: `on-track`, `at-risk`, `off-track`, `complete` or `inactive`, with that body, taken as text as for `file`. It posts only on your own repos' boards, even with `--not-mine`. |
| `changes` | Lists what changed in the repo since the board's latest status update, or since the board was made when it has none: the PRs merged, each with the issues it closed, or links and left open, the PRs opened, the issues filed, and the issues closed, with `(not planned)` or `(duplicate)` after one closed that way. Each item reads `#N title`, and each list runs oldest first. Its first line gives the time it lists from and the time it read at, and with nothing changed it prints `Nothing changed since TIME.` `--since 2026-12-10T23:34:59Z` lists from that time instead. It pages through every item rather than searching, as GitHub's search returns at most 1000. It leaves out nothing for being later than this machine's clock, which can run behind GitHub's. It only reads, so it runs in a repo that isn't yours without `--not-mine`. |
| `views` | Gives the board a Priority field if it has none, the statuses Waiting on you and In Review if it lacks them, and its views of open work, milestones and recently done issues, as [Views](#views) says. |
| `labels` | Lists what the repo's labels lack: the type labels `feat`, `fix`, `docs`, `test`, `chore` and `refactor` it doesn't have, those it has with no description, GitHub's stock labels `bug`, `enhancement` and `documentation` it has, each with the issues and PRs that carry it, which fold into `fix`, `feat` and `docs`, and the open issues whose title's scope has no area label, as `area/ci` for `ci: …`. It changes nothing. `--apply` makes the missing type labels with their colors and descriptions, and gives a description to those with none, and their color too when they have GitHub's default gray, keeping a color chosen by hand, then adds each listed issue its area label. `--merge` does that, then adds the type label to each issue and PR with a stock label, and deletes the stock label. Without `--apply` or `--merge` it only reads, so it runs in a repo that isn't yours too. |
| `label ITEM... NAME` | Adds the label to each issue or PR, by number, `OWNER/NAME#N` or URL, matched in any case and made if the repo lacks it, as `file --label` makes it: a type label such as `fix` with its color and description. It finds every item before it changes any, so a number that isn't an issue or PR labels none and makes no label, and says when GitHub left the label off because you can't label issues in the repo. An item must be in the repo: give `--repo` for another. It adds a label without the prompt `gh issue edit --add-label` asks with, and removes none. |
| `milestones` | Lists the repo's open milestones and then the ten it closed last, each with how many of its issues and PRs are closed, its due date when it has one, and its description, so a new milestone can be made the way they are. It only reads, so it runs in a repo that isn't yours too, where it gives each milestone's title, as `show` does, and leaves the descriptions out: `board.py` makes no milestone there to write like them, so they'd only hand Claude long text its maintainers wrote, with no prompt. |
| `milestone ITEM... TITLE` | Puts each issue or PR, by number, `OWNER/NAME#N` or URL, in the repo's open milestone with that title, matched in any case. It finds every item before it changes any. It says the milestone an item left, as in `#13 is in the milestone v1.2.0, moved from v1.1.0`, leaves an item that's already in it, and says when GitHub left an item out because you can't set milestones in the repo. It makes no milestone: with no open milestone of that title it changes nothing and lists the open ones, and a title that only a closed milestone has gets that milestone's URL, to reopen on GitHub. A milestone holds only its own repo's issues and PRs. |
| `new-milestone TITLE --description TEXT` | Makes a milestone with that description, taken as text as for `file`, and with `--due YYYY-MM-DD` a due date. It refuses an empty description, a date that isn't a day, and a title that an open or closed milestone already has in any case, which it names. It makes one only in your own repos, even with `--not-mine`. |
| `edit-milestone TITLE [--description TEXT] [--title NEW] [--due YYYY-MM-DD]` | Changes an open milestone's description, title or due date, found by its title in any case. It refuses an empty description or title, a date that isn't a day, and a new title that another milestone, open or closed, already has in any case. It changes one only in your own repos, even with `--not-mine`. |
| `merging` | Prints how the repo merges: whether it allows only squash merges and auto-merge, the checks its default branch requires and by what, and whether CI's gate job, `CI passed`, reported on the latest merged pull request, then what `merging.py auto-merge` and `merging.py squash` would change, as [Merging](#merging) says. It only reads, and only in your own repos, as GitHub shows a repo's merge settings only to its admins. |
| `doctor` | Checks the repo's tracking setup and prints one line per check, each `ok`, or what's wrong and, after `Fix:`, what fixes it: `gh` signed in with the `project` scope, a GitHub remote, whether the repo is yours, one board linked to it, its Waiting on you and In Review statuses and a Priority field, its views, the workflows init asks for (Item closed, Pull request merged and Auto-add sub-issues to project) on, the type labels, the merge settings `/github-tracking:init` sets up (squash merges only, and auto-merge that waits for `CI passed`), and a `.project/` folder left from corkboard, which it looks for only when the current folder is a clone of the repo. A check that one before it failed, such as the views when there's no board, says `not checked`. In a repo that isn't yours it checks only `gh` and the remote. It only reads, and changes nothing on GitHub. |
| `close-milestone TITLE` | Closes the repo's open milestone with that title, matched in any case, once it's done: it has issues or PRs and none of them is open. It refuses one with open issues or PRs, and an empty one. |

`--repo OWNER/NAME` works on another repo's board, and `--project NUMBER` picks one when a repo has several. Both go before or after the command. `--not-mine` lets `move`, `sync`, `priority`, `sub`, `block`, `unblock`, `answered`, `tick`, `milestone`, `views`, `label`, `labels --apply` and `close-milestone` change a repo that isn't yours (`file`, `comment`, `ask`, `reply`, `update`, `new-milestone` and `edit-milestone` never post there, and `merging` and `merging.py` work only in your own repos), and has `show` list what's out of step on its board as on your own.

`board.py` tries a call again after GitHub's temporary errors. After a gateway error (HTTP 502, 503 or 504) it doesn't repeat a write that GitHub may have made, such as filing an issue or posting a status update, and says to look for it first. When a command stops partway, it prints what it changed before its error, such as the number and URL of an issue it filed.

### merging.py

`scripts/merging.py` makes the changes `board.py merging` lists, as [Merging](#merging) says. They're an admin's settings, so the skills don't pre-approve it as they do `board.py`: Claude Code asks you before it runs, in a permission mode that asks.

```
merging.py auto-merge squash   # auto-merge that waits for CI's gate, and squash-only merges
merging.py auto-merge          # only auto-merge
```

It takes `--repo OWNER/NAME` as `board.py` does, and changes nothing in a repo that isn't yours.

### migrate.py

`scripts/migrate.py` is what `/github-tracking:migrate` runs, from anywhere in the repo:

```
migrate.py scan               # reads only: what it found and what run would do
migrate.py run                # does it, and commits nothing
migrate.py scan --prefix AP   # in a repo whose .project/ is gone, link IDs such as AP-12 to the PRs that name them
```

`--project NUMBER` picks the board when the repo has several, as for `board.py`.

## Views

A new board has one view, "View 1": a table of every issue and PR, done or not. `views` gives the board three views of its work instead, each showing an issue's PRs in its row, a Priority field with P0, P1 and P2 if it has none, and the statuses its Status field lacks: Waiting on you before Todo, and In Review between In Progress and Done. It adds them with the API call that sets a field's options, sending back each option the field has with its id, so every item keeps its status:

| View | Shows |
| --- | --- |
| Open work | Open issues and PRs on a board, a column per status, and in its Done column those closed in the last two weeks, but for issues closed as not planned, P0 first, with priority, labels, milestone, PRs and sub-issue progress |
| Milestones | Open issues grouped by milestone, P0 first, with status, priority, labels, PRs and sub-issue progress |
| Recently done | Issues closed in the last two weeks, with labels, milestone and the PRs that closed them |

Open work shows every PR on the board. `sync` puts one there only when GitHub links it to no open issue on it, as one it links shows in its issue's row, but GitHub's filter can't tell which PRs close an issue, so a PR put on the board otherwise, such as by its Auto-add workflow, shows as its own item too.

It adds the ones the board lacks, by name, and removes View 1 if no one has changed it, so a new board opens on Open work. A view an earlier `views` made before its views showed priority, or an Open work made before its Done column showed closed issues, before it showed PRs, or with a filter GitHub's filter bar flags as invalid, it makes again, and the new view has a new URL. GitHub adds each view after the board's others, and its API can't move one, so once `views` makes a view again, it makes the views after it again too, keeping Open work, Milestones and Recently done in that order. `views` adds a view after the board's others and leaves those as they are, so a board that lacks only Open work, for example after someone deleted it, gets Open work last and still opens on Milestones. When `views` adds Open work or makes it again behind a view the board keeps, it says which view the board opens on, and `migrate.py run` prints that too: drag the Open work tab to the front on GitHub to open the board on it. A view made again loses what the API can't read, such as its column widths. An exact copy of one of its views with the same name, which a run that stopped partway can leave, is removed. It leaves alone a view someone has changed, the board's other views, and the order someone put its views in when it only has views to add. `show` lists the views a board is missing and those `views` would make again, and `/github-tracking:init` adds or makes them. GitHub's API can't show or sort by the Created, Updated or Closed dates, so Recently done keeps to two weeks rather than putting the newest first.

## Merging

`gh pr merge --auto` merges a pull request once the checks its default branch requires pass, so when you say to merge once CI is green, the merge happens even if the session ends first. With no checks required, it merges at once, before CI has run. `/github-tracking:init` sets that up in two steps:

1. A pull request adds a gate job, `CI passed`, to the CI workflow that runs on every pull request. It needs every other job in the workflow, but for one that runs after it, such as a deploy that needs it, and fails when one failed or was cancelled, so the default branch requires one check whose name doesn't change when a job is renamed, added or split. A job skipped by its own `if` counts as passed:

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

   The same pull request copies the plugin's `scripts/check_ci_gate.py` to `.github/scripts/check_ci_gate.py`, and the gate job runs it on its own workflow. It fails `CI passed` when a job in the workflow is left out of the gate's `needs`, such as one added later, which could otherwise fail while a pull request merges. It runs with the runner's `python3` and only Python's standard library.

   A workflow that skips pull requests by path moves the filter into its jobs, so `CI passed` reports on every pull request.
2. Once that has merged, `merging.py auto-merge` turns on auto-merge and has the default branch require only `CI passed`, from GitHub Actions, with a ruleset named CI must pass. Repo admins can bypass it, to push something through in an emergency with `gh pr merge --admin` or a push. `board.py merging` says what it would change first.

- It finds the gate on the latest merged pull request, and refuses to require it when its workflow skips pull requests by path, as those would wait forever.
- A CI must pass that requires other checks, such as one an earlier version made, it changes to require only `CI passed`, and one that's disabled it turns on.
- Checks the repo already requires by a ruleset or branch protection of its own stay as they are. `board.py merging` names a required check the latest merged pull request didn't report, as every pull request waits for it.
- A private repo on GitHub Free has no branch rules, so its default branch can't require checks, and `merging.py auto-merge` changes nothing there.

## Workflows

The board's own workflows do part of the job: Item closed and Pull request merged move items to Done, and Auto-add sub-issues to project puts a step's sub-issues on the board. A new board has them on. Pull request linked to issue moves an issue when a pull request that closes it opens, to In Progress unless you set it otherwise: set it to In Review, or it undoes the track skill's move to In Review. `/github-tracking:init` sets it in a browser when Claude has one, or asks you to. `show` lists those three when they're off or missing, but not the workflows GitHub makes off, such as Auto-archive items, and the API can't turn one on, so you switch them on in the board's Workflows settings.

## Tests

```
python3 -m unittest discover -s plugins/github-tracking/tests
claude plugin validate --strict plugins/github-tracking
```
