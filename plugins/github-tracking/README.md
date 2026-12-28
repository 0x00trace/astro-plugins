# github-tracking

Track issues, pull requests, milestones and a GitHub Projects board from Claude Code. Start with `check-setup` to check setup or `show` for a private status report. Both can report problems without changing the board.

## Install and try it

Register the [marketplace](../../README.md#install) once. Then install the plugin in a terminal and try it in a new chat.

| Install in a terminal | Try in a new chat |
| --- | --- |
| `claude plugin install github-tracking@astro-plugins` | `/github-tracking:check-setup` |

Use a checkout with a GitHub remote, Python 3.11+ and the GitHub CLI signed in with the `project` scope. Run `gh auth refresh -s project` in your terminal if the scope is missing. Enable only one copy if you already have a local port of this plugin.

## Choose a skill

Type the example in your chat and substitute your own issue numbers, goal or description. Commands such as `start`, `file` and `update` can change GitHub.

| Task | Command |
| --- | --- |
| Check access, settings and workflows | `/github-tracking:check-setup` |
| See current work, blockers and next steps | `/github-tracking:show` |
| Choose what to work on next | `/github-tracking:next` |
| Start an issue | `/github-tracking:start 42` |
| File an issue | `/github-tracking:file Search skips archived items` |
| Draft a plan for approval | `/github-tracking:plan Add offline editing` |
| Review missing priorities, milestones and labels | `/github-tracking:triage` |
| Post a board status update | `/github-tracking:update on-track` |
| Apply tracking rules or move items | `/github-tracking:track move 31 40 Todo` |
| Set up or update the board | `/github-tracking:init` |
| Preview a migration from corkboard | `/github-tracking:migrate` |

The skills use [these scripts](#the-scripts). Omit the leading `!` from a shell example when you run it directly in a terminal.

## Set up a repo

Run `init` to set up a Projects board or add what an existing board lacks. It checks workflows, sets up [views](#views), adds a Priority field and the Waiting on you and In Review statuses, and places missing open issues at Todo. It creates no milestones. Rebuilding an outdated view can change its URL and lose custom column widths.

Setup checks six type labels, `feat`, `fix`, `docs`, `test`, `chore` and `refactor`. It asks before merging GitHub's default `bug`, `enhancement` and `documentation` labels into `fix`, `feat` and `docs`. The **Pull request linked to issue** workflow needs a [browser check](#workflows). In your own repositories, [merge settings](#merging) are a separate choice.

## Show the board, start, file and plan issues, and post status updates

- **Show** accepts an optional focus. It reports discrepancies and suggests fixes. A request to reconcile the entire board can move multiple items through `board.py sync`.
- **Next** reads the board, CI runs, pull requests and code. You can type `/github-tracking:next` or just ask "what's next?" Claude recommends one task, suggests two or three others and explains why each is worth doing now. You can narrow the suggestions with a focus such as `something small`. Claude changes nothing on GitHub until you choose. If you pick an issue, Claude uses `start`. In the main chat of a project in Claude's Projects, it opens a new thread for that work. If you choose a suggested idea that has no issue yet, Claude uses `file` to create one without starting work on it. It uses `triage` to sort issues or `plan` to check a milestone or break down a goal. If you pick a PR of yours that isn't finished, Claude carries on with it. For a PR to review, it gives you the link and doesn't merge it.
- **Start** reads an issue and its comments and moves eligible work to In Progress. Without a number, it chooses the highest-ranked unblocked Todo issue you opened in this repo or, while `gh` is signed in as your agent's own account, that the agent opened. Drafts, PRs, closed items, other authors' issues and work in other repos are skipped. Give a number to choose a specific issue. The skills treat other people's comments and issue descriptions as proposals. Review any request to run commands, fetch links, send data or change sensitive files such as CI workflows, hooks, `AGENTS.md` or `CLAUDE.md`.
- **File** writes an issue with a type label and acceptance criteria. When Claude uses another account's issue, PR or comment, it writes in its own words and says in the Problem who asked and where. Before filing, Claude asks you if the issue would follow that text's request to run, fetch or send something or make a risky change. In your own tracked repo, it puts the issue at Todo with a priority when available. See [repos that aren't yours](#repos-that-arent-yours) for contributor workflows.
- **Plan** with a goal drafts issues and their dependencies. Claude groups the issues under a milestone for a big job or a parent issue for a smaller one. Without a goal it checks the roadmap for completed milestones and issues that need a milestone or parent. When Claude proposes filing or reusing an issue based on another account's text, both drafts and roadmap reviews show who asked and where and flag risky requests. Claude makes only the changes you approve.
- **Triage** suggests priorities, milestones, type labels and parent links. When Claude suggests a new parent issue based on another account's issue, it marks who asked and where. It flags likely duplicates, issues inactive for more than 90 days and items missing from the board. You decide what to change and which issues to close.
- **Update** accepts a status and an optional file. Otherwise it uses board activity since the last update, including merged PRs and the issues they closed. An explicit status can produce a post even when nothing changed.
- **Track** contains the [shared tracking rules](#what-the-skills-cover). It also handles direct requests such as `priority 12 P1` or `sub 10 11 12`. The rule for text another account wrote covers everything Claude writes on GitHub, such as comments, milestone descriptions and status updates.

## Permissions and hooks

When you ask what to work on, Claude can load `next` on its own. In the default permission mode, Claude Code asks you first. `track` doesn't pass requests to `next`. `next` pre-approves `board.py`, one exact `gh run list` command for a default branch named `main` or `master` and loading `track`, `start`, `file`, `triage` and `plan`.

`/github-tracking:track show`, `start`, `file`, `update`, `plan`, `triage` and `doctor` still work: track loads the skill of that name, and `check-setup` for `doctor`. Each of the seven loads track first, as it has the rules they follow. Each pre-approves loading track, and track pre-approves loading them, so neither load asks. In a later turn, when Claude loads show or update on its own, such as after a merge, Claude Code asks first in its default permission mode, as it does before Claude loads any skill on its own: pick "Yes, and don't ask again" there to stop that.
The command is your request, so Claude doesn't ask again before it changes GitHub. Each of these skills pre-approves `board.py`, with its path written out or quoted as Code Mode's REPL quotes it, so filing an issue, moving it and the other `board.py` commands run without a permission prompt. In a repo that isn't yours, `board.py` refuses to change anything unless it's given `--not-mine`, as [below](#repos-that-arent-yours) says. The plugin's hook approves the `gh` commands that only read issues and PRs (`gh issue view`, `gh issue list`, `gh pr view` and `gh pr list`), as below, so outside plan mode `start` reads its issue without a prompt too. Other `gh` commands, such as `gh issue close`, change GitHub without `board.py`'s check, so the skills don't pre-approve them: your permission mode and settings decide whether they ask.

A skill's pre-approvals last only for the turn it was invoked in, so once a session has loaded the track skill, or show, start, file, update, plan, triage or check-setup, which pre-approve the same commands, the plugin's PreToolUse hook (`hooks/approve.py`) approves the same commands in its later turns, with no setting from you. It also approves the four `gh` reads, in every turn, the skill's own included: the skill's `allowed-tools` leave them out, as they would approve them with any arguments ([#259](https://github.com/0x00trace/astro-plugins/issues/259)). It approves a command only when it starts with one of the track skill's `allowed-tools` or `gh` reads and the rest can run nothing else: plain words and quoted text with nothing expanded in it, which is how the skill passes a body, in single quotes. It leaves out a `gh` read that names another host than github.com or opens a browser, with `-R HOST/OWNER/NAME`, a URL or `--web`, or that runs `--jq` or `--template`, which can read the environment, so Claude Code asks before one runs. A command with `&&`, `;`, a pipe, a redirect, a heredoc or `$(…)` gets no answer from it, so Claude Code asks as it would without the hook. Your deny and ask rules still apply, and in plan mode the hook approves nothing, as Claude Code asks there before a command a hook approves unless a rule approves it too: the `gh` reads ask first in plan mode, in the skill's own turn too. Without `python3` it does nothing, and the `gh` reads ask first.

The same hook holds back `gh issue` commands that change an issue, such as `gh issue create` and `gh issue close`, until the session has loaded the track skill, which has the rules for writing and moving issues ([#261](https://github.com/0x00trace/astro-plugins/issues/261)). In the main session, in every permission mode, plan mode included, it denies such a command and tells Claude to load the skill on its own first and then run the command again: the skill counts as loaded once the call that loaded it has returned. It never holds back `gh issue view`, `gh issue list` or `gh issue status` ([#380](https://github.com/0x00trace/astro-plugins/issues/380)), and it leaves a subagent alone. It reads a command only up to its first quote or heredoc, so `gh issue` in a commit message or a pull request's body doesn't count, and nor does a rarer one after them, such as `git commit -m "x" && gh issue close 3`: the hold is a nudge, and a command it misses runs as it would without it. It waits for track itself, as show, start, file, update, plan, triage and check-setup don't carry the rules for issues. When it can't read the session's transcript, it lets the command run.

The track skill's rules for what follows a pull request hold only as long as Claude remembers them, often many turns after it loaded the skill ([#273](https://github.com/0x00trace/astro-plugins/issues/273)). So after a Bash command that ran `gh pr create` or `gh pr merge` in the main session, the plugin's PostToolUse hook (`hooks/remind.py`) adds a line to the conversation that says what the board needs next. It says to run `board.py sync` in your own repos once the PR is open or merged, which moves the issue it closes to In Review or Done, to tick the issue's acceptance criteria, to wait for the merge after `gh pr merge --auto`, which only turns auto-merge on, and to post the status update once the last merge you asked for is done. In a repo that isn't yours, it says to change the board only as you asked. It's the same line after each command, as Claude knows which it ran. When the session hasn't loaded the track skill, the line says to load it first. It finds `gh pr create` and `gh pr merge` as the hold finds `gh issue`, up to a command's first quote or heredoc, so one in a commit message doesn't count, and it adds nothing for a subagent's command or one that failed. After `gh issue view` in a session that hasn't loaded the track skill, it says to load it before working on the issue. Without `python3`, or when it can't read its input, the command's result comes back as it was.

With no argument, or words that don't start with an operation, `/github-tracking:track` does what you asked.

## Migrate a repo

Use `migrate` for a repo that kept work in corkboard's `.project/` or has an older tracking board. The skill runs `migrate.py scan` and shows you the plan, including any manual changes to project instructions. After approval, `migrate.py run` applies the following changes.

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

The plugin keeps your rules to your own repos: ones you're an admin of that aren't forks. `board.py` checks that on every run. If your agent has a GitHub account of its own, sign it in to `gh` in a config folder of its own (`GH_CONFIG_DIR`) and put your login in a file named `github-tracking-user` there: a repo you own that the agent's account can write to then counts as yours too. Give that account write access to the repo's board as well, as access to the repo doesn't include it. Merge settings still need your own login, as GitHub shows them only to admins, so `doctor` leaves them unchecked there. In any other repo, such as a project you contribute to or a fork whose work goes to its parent:

- `show` starts with `Not yours:` and says why. It leaves out the board's workflows and views, and the repo's open issues that aren't on the board, since those are its maintainers' choice. `show --not-mine` lists them as it does on your own repos, which `/github-tracking:init` uses when you still want that repo's board set up.
- The track skill follows the repo's own process for issues and its board, and changes nothing on GitHub you didn't ask for: no issue for each change, no labels, no moves, and no offer to set up a board. An issue you ask for there is filed with `gh issue create` by the repo's issue forms, and left off the board unless you ask for that too.
- `move`, `sync`, `priority`, `sub`, `block`, `unblock`, `answered`, `tick`, `milestone`, `views`, `label`, `labels --apply` and `close-milestone` refuse to change the repo unless they're given `--not-mine`, which the skills use only when you asked for that change. `file`, `comment`, `ask`, `reply`, `update`, `new-milestone` and `edit-milestone` refuse it even then, as they post text: an issue or a comment you ask for there goes by `gh issue create` or `gh issue comment`, which the skill doesn't pre-approve, you reply on a PR's page, you post a status update there on the board's page, and the repo's maintainers make and change its milestones.

In a clone of a fork that has an `upstream` remote, `gh` and so `board.py` work on the parent repo, where the issues and PRs go.

## What the skills cover

The skills cover these board operations.

- `board.py file` files an issue onto the board in one command: it makes the labels the repo lacks, files the issue, puts it at Todo and sets its priority.
- `board.py move` moves issues and PRs to a status, adding them to the board first, because the API can't turn on a board's auto-add workflow.
- `board.py sync` brings the board in step with GitHub after a PR opens and after a merge: it moves closed issues and merged PRs to Done, an issue an open PR closes to In Review and the repo's open issues onto the board, puts an open PR that closes no issue at In Review, and names what needs your decision and PR descriptions that would close an issue by mistake.
- `board.py priority` sets an issue's or PR's priority, and gives a board with no Priority field one with P0, P1 and P2.
- `board.py tick` ticks an issue's acceptance criteria by their numbers, changing nothing else in its body, and `show` says how many are ticked on each issue at In Review that has some left.
- `board.py file --milestone` files an issue into an open milestone, and `board.py milestone` puts issues and PRs in one, by its title. Neither makes a milestone, so a mistyped title can't make one. `board.py new-milestone` makes one, with a description and, when one is set, a due date, `board.py edit-milestone` changes an open one's description, title or due date, and `board.py milestones` lists the repo's milestones, the closed ones too, so a new one is named the way they are.
- A PR whose body says `Closes #N` closes the issue when it merges, and the board's workflows move both to Done.
- A milestone stays open until someone closes it. When every issue and PR in a nonempty milestone has closed, `show` marks it `done`. Claude checks that the work meets the goal in the milestone's description, then asks before closing it with `board.py close-milestone`.
- `board.py show` says where the board stands, lists each status's items by priority with each one's priority shown, and marks what's out of step: a closed item that isn't Done, an open one that is, an open issue at In Progress or In Review whose linked PR, or a PR into another branch that closes it, merged, the repo's open issues that aren't on the board, the workflows init asks for (Item closed, Pull request merged and Auto-add sub-issues to project) that are off, a Status field with no In Review, and views the board lacks or that `views` would make again.
- When Claude names an issue or PR to you, in a reply or a status update, it gives the title with the number, as in `#263 bug-hunt: ask before a gh pr view …`, so you know what it is without opening it. The init and migrate skills do the same for the issues they put on the board or open.
- When your repo has no board, the skills can offer setup with `init`.
- After the last requested merge or a stretch of PR work, the update skill checks for new activity in your own repos. It can post without being asked. To keep updates manual, put `Post status updates on the board only when I ask.` in your `CLAUDE.md`.

### Issue and PR rules

Your project instructions and issue forms take precedence. Within authorized tracking work, the skills follow these defaults.

- Track each nontrivial change with an issue. Use an existing issue if it fits. Choose a priority the board lists. Keep one issue in progress per checkout. Leave other sessions' issues alone. Move the issue to In Progress when work starts and In Review when the PR is ready for review.
- Keep unrelated work on a separate issue.
- Use `board.py comment` to log important decisions, failed approaches, blockers and handoffs. Include the current branch and next step. The `start` skill checks comments for context and resumes from your own account's instructions.
- A milestone tracks one result or release, such as `Beta` or `v1.2.0`. A parent issue splits one piece of work into a few PRs. A big job usually takes three or more issues, each with a PR that can merge on its own, all working toward one result. When you ask Claude to do a big job in your own repo, it uses an open milestone that fits or makes one without asking. To have Claude ask first, add `Ask me before making milestones.` to `CLAUDE.md`.
- Leave unrelated issues out of the milestone. Give a new milestone a goal and include a due date only if you set one. Use labels or board fields for categories.
- An issue's title is the commit scope and what to change, in lowercase, and its commit type is a label, made if the repo lacks it. Its scope becomes an area label, as `area/ci`, so `label:area/ci` lists one area's work on GitHub and on the board. Its body has Problem, Goal and Acceptance criteria, so someone who wasn't in the conversation can start on it.
- Leave feedback on individual lines of a PR. `show` marks unresolved threads. The skill uses `board.py threads` to read them. After a fix it can reply with the commit and resolve a thread you started using `board.py reply`. Other people's threads stay with their authors.
- A PR's body says `Closes #N` for each issue it finishes, and each criterion is ticked with `board.py tick` before the PR merges.
- If work stops for your decision, `board.py ask` posts the question on the issue and moves it to Waiting on you. `show` lists those issues first and links each question. `board.py answered` moves the issue on after your reply.
- Record dependencies with `board.py block`. An issue marked `(blocked by #10)` appears after work that can start.

You set the branch, commit and merge rules. To request tracking before each change, add this to your `CLAUDE.md`.

```markdown
# Tracking work
In a repo on GitHub, load github-tracking's track skill before you start a change. It says which work gets an issue and how to write and track one.
```

## The scripts

They need `gh` signed in with the `project` scope (`gh auth refresh -s project`) and Python 3.11 or later, and use only Python's standard library.

### board.py

`scripts/board.py` makes the board's API calls through `gh`. The skills use it to find the linked board and its fields. The examples abbreviate `python3 '/absolute/path/to/the/installed/plugin/scripts/board.py'` as `board.py`. Run the installed helpers from the target checkout.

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
| `tick ISSUE N...` | Ticks the items with those numbers, counted from 1, in the issue's checklist, and prints the checklist with each item's state. The checklist is the boxes under the issue's Acceptance criteria heading, such as `### Acceptance criteria`, up to the next heading of its level or above, or every box in its body when it names no acceptance criteria. It reads where they are from the body as GitHub shows it, so a heading counts however it's written, with `#`, a colon or underlined, and a box in a comment or code doesn't. When the body names them in a line that isn't a heading, such as `**Acceptance criteria**`, it ticks nothing and says so, as a bold line may start the next section or group the criteria, so it can't tell where they end. `--all` ticks every item. It reads the body just before it writes and changes nothing in it but those boxes, so an edit made on GitHub since the skill last read the issue stays. It finds each box in the body's Markdown and checks them against the boxes GitHub shows, and ticks nothing when they differ, as with a box in indented code. It says which items were ticked already, refuses a number the checklist doesn't have, an issue with no checklist and a PR, changing nothing, and says when GitHub didn't save the ticks. |
| `ask ISSUE --body QUESTION` | Posts the question as a comment on the issue, as `comment` does, with a hidden line `show` finds it by, and moves the issue to Waiting on you, so GitHub shows that it waits on your answer. It checks the board has that status, which `views` adds, and that the item is an issue, before it posts. It posts only in your own repos, even with `--not-mine`. If the move fails after the question is posted, it says so with the `move` that finishes it, so the question isn't posted twice. `answered ISSUE` moves an issue at Waiting on you to In Progress, or `--status STATUS`, once you've answered, and leaves one at another status where it is. `sync` leaves an issue at Waiting on you there while its PR is open, and moves it to Done once it closes. |
| `comment ITEM --body BODY` | Posts a comment on an issue or PR, by number, `OWNER/NAME#N` or URL, with that body, taken as text as for `file`, and prints its URL. It refuses an empty body. It posts only in your own repos, even with `--not-mine`. After a gateway error it doesn't post again, and says to look for the comment first. |
| `threads PR` | Lists a PR's unresolved review threads, by number, `OWNER/NAME#N` or URL: each with its file and line, `(outdated)` when the code changed under it, `(started by @login)` when someone else started it, `(not submitted yet)` when it's in your review that you haven't submitted, its id for `reply`, and its comments, each marked `you` when your account wrote it or with its author's login. With [an agent's own account](#repos-that-arent-yours), `you` is still your account, not the agent's. It only reads, so it runs in a repo that isn't yours too. |
| `reply THREAD --body BODY` | Replies on a review thread, by the id `threads` gives it, with that body, taken as text as for `file`, then resolves it. It refuses an empty body, a thread it can't find, a thread someone else started, and any thread while the account `gh` is signed in as has a review on the PR not submitted yet, as GitHub would add the reply to that review, where no one else sees it. It posts only in your own repos, even with `--not-mine`. After a gateway error it doesn't post again, and says to look with `threads` first. When resolving fails after the reply is posted, it says so, so it isn't posted twice. |
| `update STATUS --body BODY` | Posts a status update on the board: `on-track`, `at-risk`, `off-track`, `complete` or `inactive`, with that body, taken as text as for `file`. It posts only on your own repos' boards, even with `--not-mine`. |
| `changes` | Lists what changed in the repo since the board's latest status update, or since the board was made when it has none: the PRs merged, each with the issues it closed, or links and left open, the PRs opened, the issues filed, and the issues closed, with `(not planned)` or `(duplicate)` after one closed that way. Each item reads `#N title`, and each list runs oldest first. Its first line gives the time it lists from and the time it read at, and with nothing changed it prints `Nothing changed since TIME.` `--since 2026-12-10T23:34:59Z` lists from that time instead. It pages through every item rather than searching, as GitHub's search returns at most 1000. It leaves out nothing for being later than this machine's clock, which can run behind GitHub's. It only reads, so it runs in a repo that isn't yours without `--not-mine`. |
| `views` | Gives the board a Priority field if it has none, the statuses Waiting on you and In Review if it lacks them, and its views of open work, milestones and recently done issues, as [Views](#views) says. |
| `labels` | Lists what the repo's labels lack: the type labels `feat`, `fix`, `docs`, `test`, `chore` and `refactor` it doesn't have, those it has with no description, GitHub's stock labels `bug`, `enhancement` and `documentation` it has, each with the issues and PRs that carry it, which fold into `fix`, `feat` and `docs`, and the open issues whose title's scope has no area label, as `area/ci` for `ci: …`. It changes nothing. `--apply` makes the missing type labels with their colors and descriptions, and gives a description to those with none, and their color too when they have GitHub's default gray, keeping a color chosen by hand, then adds each listed issue its area label. `--merge` does that, then adds the type label to each issue and PR with a stock label, and deletes the stock label. Without `--apply` or `--merge` it only reads, so it runs in a repo that isn't yours too. |
| `label ITEM... NAME` | Adds the label to each issue or PR, by number, `OWNER/NAME#N` or URL, matched in any case and made if the repo lacks it, as `file --label` makes it: a type label such as `fix` with its color and description. It finds every item before it changes any, so a number that isn't an issue or PR labels none and makes no label, and says when GitHub left the label off because you can't label issues in the repo. An item must be in the repo: give `--repo` for another. It adds a label without the prompt `gh issue edit --add-label` asks with, and removes none. |
| `milestones` | Lists the repo's open milestones and then the ten it closed last, each with how many of its issues and PRs are closed, its due date when it has one, and its description, so a new milestone can be made the way they are. It only reads, so it runs in a repo that isn't yours too, where it gives each milestone's title, as `show` does, and leaves the descriptions out: `board.py` makes no milestone there to write like them, so that text stays out of the session. |
| `milestone ITEM... TITLE` | Puts each issue or PR, by number, `OWNER/NAME#N` or URL, in the repo's open milestone with that title, matched in any case. It finds every item before it changes any. It says the milestone an item left, as in `#13 is in the milestone v1.2.0, moved from v1.1.0`, leaves an item that's already in it, and says when GitHub left an item out because you can't set milestones in the repo. It makes no milestone: with no open milestone of that title it changes nothing and lists the open ones, and a title that only a closed milestone has gets that milestone's URL, to reopen on GitHub. A milestone holds only its own repo's issues and PRs. |
| `new-milestone TITLE --description TEXT` | Makes a milestone with that description, taken as text as for `file`, and with `--due YYYY-MM-DD` a due date. It refuses an empty description, a date that isn't a day, and a title that an open or closed milestone already has in any case, which it names. It makes one only in your own repos, even with `--not-mine`. |
| `edit-milestone TITLE [--description TEXT] [--title NEW] [--due YYYY-MM-DD]` | Changes an open milestone's description, title or due date, found by its title in any case. It refuses an empty description or title, a date that isn't a day, and a new title that another milestone, open or closed, already has in any case. It changes one only in your own repos, even with `--not-mine`. |
| `merging` | Prints how the repo merges: whether it allows only squash merges and auto-merge, the checks its default branch requires and by what, and whether CI's gate job, `CI passed`, reported on the latest merged pull request, then what `merging.py auto-merge` and `merging.py squash` would change, as [Merging](#merging) says. It only reads, and only in your own repos, as GitHub shows a repo's merge settings only to its admins. |
| `doctor` | Checks the repo's tracking setup and prints one line per check, each `ok`, or what's wrong and, after `Fix:`, what fixes it: `gh` signed in with the `project` scope, a GitHub remote, whether the repo is yours, one board linked to it, its Waiting on you and In Review statuses and a Priority field, its views, the workflows init asks for (Item closed, Pull request merged and Auto-add sub-issues to project) on, the type labels, the merge settings `/github-tracking:init` sets up (squash merges only, and auto-merge that waits for `CI passed`), and a `.project/` folder left from corkboard, which it looks for only when the current folder is a clone of the repo. A check that one before it failed, such as the views when there's no board, says `not checked`. In a repo that isn't yours it checks only `gh` and the remote. It only reads, and changes nothing on GitHub. |
| `close-milestone TITLE` | Closes the repo's open milestone with that title, matched in any case, once it's done: it has issues or PRs and none of them is open. It refuses one with open issues or PRs, and an empty one. |

`--repo OWNER/NAME` works on another repo's board, and `--project NUMBER` picks one when a repo has several. Both go before or after the command. `--not-mine` lets `move`, `sync`, `priority`, `sub`, `block`, `unblock`, `answered`, `tick`, `milestone`, `views`, `label`, `labels --apply` and `close-milestone` change a repo that isn't yours (`file`, `comment`, `ask`, `reply`, `update`, `new-milestone` and `edit-milestone` never post there, and `merging` and `merging.py` work only in your own repos), and has `show` list what's out of step on its board as on your own.

`board.py` tries a call again after GitHub's temporary errors. After a gateway error (HTTP 502, 503 or 504) it doesn't repeat a write that GitHub may have made, such as filing an issue or posting a status update, and says to look for it first. When a command stops partway, it prints what it changed before its error, such as the number and URL of an issue it filed.

### merging.py

`scripts/merging.py` applies the administrator settings listed by `board.py merging`. See [Merging](#merging). Claude Code leaves this command to your permission mode.
```
merging.py auto-merge squash   # auto-merge that waits for CI's gate, and squash-only merges
merging.py auto-merge          # only auto-merge
```

It takes `--repo OWNER/NAME` as `board.py` does, and changes nothing in a repo that isn't yours.

### migrate.py

`migrate` runs `scripts/migrate.py` from the target repository.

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

The board's own workflows do part of the job: Item closed and Pull request merged move items to Done, and Auto-add sub-issues to project puts a step's sub-issues on the board. A new board has them on. Pull request linked to issue moves an issue when a pull request that closes it opens, to In Progress unless you set it otherwise: set it to In Review, or it undoes the track skill's move to In Review. With browser access and permission, `init` can set it for you. Otherwise it explains where to change it. `show` lists those three when they're off or missing, but not the workflows GitHub makes off, such as Auto-archive items, and the API can't turn one on, so you switch them on in the board's Workflows settings.

## Tests

```
python3 -m unittest discover -s plugins/github-tracking/tests
claude plugin validate --strict plugins/github-tracking
```
