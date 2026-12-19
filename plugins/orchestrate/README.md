# orchestrate

Start the orchestrator in **Claude Code**. It can hand an implementation task to the Codex CLI through `codex exec`. That handoff needs a signed-in Codex CLI on the same machine.

`/orchestrate:orchestrate` runs a Claude Code session as an orchestrator for a repository's GitHub issues. The session hands each issue to a subagent in its own git worktree, with a model and effort chosen for the task. A second subagent, which did not write the change, verifies each pull request. The session then merges the pull request and fast-forwards the default branch in the main checkout.

```
/plugin install orchestrate --marketplace 0x00trace/astro-plugins
```

## Use

```
/orchestrate:orchestrate            # propose open issues to start with
/orchestrate:orchestrate 12 15      # work on issues 12 and 15
/orchestrate:orchestrate 12 15 18 --max 2   # at most 2 subagents at a time
/orchestrate:orchestrate 12 15 --name v04   # call the run v04
/orchestrate:orchestrate 12 15 18 --max-prs 2 --max-hours 6   # stop after 2 merged pull requests or 6 hours
/orchestrate:orchestrate resume v04         # continue run v04 in a new session
/orchestrate:orchestrate 12 15 --bg        # run in a background session
```

Claude runs the skill only when you type the command. Typing it gives the run the go-ahead to merge the pull requests that its subagents open, after it has verified them, and to fast-forward the default branch in the main checkout. The go-ahead lasts as long as the run: a session that resumes the run has it too, but only for the pull requests that the run's state file records as its own. It does not cover pull requests of other sessions or a push to the default branch.

| Step | What Claude does |
| --- | --- |
| Start | Reads the repository's instructions, checks for a github-tracking board, fetches, and lists open issues, pull requests, worktrees and other Claude sessions. With issue numbers, it takes those issues. Without them, it proposes the issues that no session has claimed, leaving out those the board shows in progress, in review, waiting on you or blocked, and asks which to start with. |
| Choose | Picks a model and effort for each task. The repository's own rules come first. Where it has none, the skill's table chooses by how hard the task is and what a wrong result costs. A task that fails is retried one level higher. |
| Hand off | Starts each subagent in its own worktree with a short prompt that gives the facts of its task, followed by the skill's `author.md`, which holds the rules: reset to the default branch, claim the issue as the repository describes (on a board, the session also moves it), run the repository's checks and tests, open a pull request without merging it, and end with a short report. Two issues run at the same time only when they change different files. |
| Verify | Starts a new subagent for each pull request, whose prompt holds the skill's `verifier.md`. It reads the diff without the author's reasoning, runs the repository's checks and the runs the pull request reports, and reports each claim as confirmed or not. It does not edit or push. |
| Merge | Runs the skill's `scripts/merge.py`, which waits until GitHub reports the pull request as mergeable, checks in the state file that the pull request is the run's own and verified at its head (`state.py can-merge`), posts a review comment with what was checked, merges with that head, records the merge, fast-forwards the default branch in the main checkout, and removes the worktree and branches. A change on the default branch since the verification that can conflict gets a rebase and a new verification first. |
| Report | Lists each issue with its pull requests, model and effort, what the verifier checked, the commit the default branch is at, and what remains open. |
| Resume | With `resume <name>`, continues the run from its state file in a new session. |
| Background | With `--bg`, hands the run to a background session, which resumes it from its state file and ends by itself. |

### Run limits

A run can stop on its own at a limit:

| Option | What it counts |
| --- | --- |
| `--max-hours H` | Hours the run ran, from start to `stop`, leaving out the time it was stopped or no session ran it: a session that ended without `stop` counts until its last journal line. |
| `--max-tokens N` | Tokens of every session that ran the run, its subagents included. Each turn counts its whole context again, cache reads included, so a small run that merged one pull request counted about 1.4m: set it in the tens of millions, such as `50m`. Needs the [long-run](../long-run) plugin. |
| `--max-prs N` | Pull requests the run merged. |

The state file keeps the limits, so they still hold after `resume`. `state.py set <name> max-prs=2` changes one and `max-prs=none` drops it. Right before it starts each subagent, the run runs `state.py check <name> --role <role>`. It starts no new author once the merged pull requests plus those still open would make `--max-prs`. Once a limit is reached, it starts nothing new and merges nothing more, lets the running subagents finish, records the limit as the journal's last line, stops, and lists what is left.

The token limit reads long-run's `usage.py --totals`. Without long-run it can't be checked: the run says so at the start and stops only for the other limits.

## State file and resume

A run keeps its state in `.orchestrate/<name>.md` at the top of the main checkout, written by the plugin's `scripts/state.py`. Git ignores it: the `.orchestrate` folder holds a `.gitignore` that ignores everything in it, so no tracked file changes, and `git check-ignore .orchestrate/<name>.md` prints the path. The file has five sections:

- Run: whether the run is running or stopped, the repository, the default branch, the limit on subagents, the run limits, the sessions that ran it, the session that runs it and when it started.
- Issues: each issue the run took, in queue order, with its state (queued, running, review, merged, needs-user or dropped) and its pull requests.
- Agents: each subagent it started, with its role (author, fix or verifier), its issue or pull request, model, effort, state and worktree.
- Pull requests: each pull request that its authors opened, with its branch and author, whether it's open, merged or closed, the commit a verifier checked and the result, whether the merge go-ahead covers it, and its merge commit.
- Journal: one line per step, starting with the time in UTC. When the run stops, the last line says why.

The session changes the file only through the script, which checks each step against the file, adds the journal line and prints one short line for the session to read. The file is Markdown, so you can read it. Edit it by hand only to repair it: the script refuses a file it can't read.

`/orchestrate:orchestrate resume <name>` continues a run in a new session, such as after a reboot or once the session that ran it has ended. The new session checks that the old one no longer runs, records the subagents that were running as lost, since they ended with their session, and looks in their worktrees for pull requests they opened. Then it verifies and merges the run's pull requests and starts the queued issues. It merges only pull requests that the file records as opened by the run's own subagents and that one of the run's verifiers passed at their current head commit: `state.py can-merge` refuses any other, even one that closes an issue of the run, and refuses every pull request while the run is stopped.

## Run in the background

```
/orchestrate:orchestrate 12 15 --name v04 --bg   # start run v04 in a background session
/orchestrate:orchestrate resume v04 --bg         # resume run v04 in a background session
```

With `--bg`, the session you type the command in starts the run as usual: it takes the issues, creates the state file and checks that no other session runs it. Then it hands the run to a background session and ends its turn, so you can close it.

The plugin's `scripts/background.py` writes the background session's plan to `.orchestrate/background/orchestrate-<name>.md`, which git ignores too, and starts it with long-run's `launch.py` from the main checkout: a `claude --bg` session named `long-run-orchestrate-<name>`, with a 100k compaction window and `--lean`, which leaves out MCP servers and the plugins the run doesn't need. It prints the session's id and writes it to the journal. The session gets the model and launch options the session you typed the command in was started with. If `launch.py` can't read them, the skill asks you before it starts the session without them.

The background session works like `resume <name>`: it records itself as the run's session and carries on from the state file. /goal keeps it going until the run ends: once every issue it took is merged or needs you, at a limit, or at a question only you can answer. It then stops the run with `state.py stop`, so the journal's last line says why, and ends.

- `claude agents` lists it, and `claude attach <id>` shows it.
- The run's limits hold there too. It runs `state.py check` before each subagent starts, and its tokens, its subagents' included, count toward `--max-tokens`.
- It runs in the permission mode of the session that started it, so a permission prompt waits until you attach and answer it.
- It doesn't wait for answers. A question goes into the state file, with the issue at needs-user. Answer it in a later `resume <name>`.

Background runs need the long-run plugin. Without it, `background.py` says so and starts nothing, and the skill offers to run in the session you typed the command in instead: `/orchestrate:orchestrate resume <name>`. The state file is ready by then, so nothing is lost.

Claude Code starts background sessions only in a folder it trusts. If you have never run `claude` in the repository and accepted its trust prompt, the first `--bg` start fails with "Workspace not trusted", and the skill shows that and offers `resume <name>`. Run `claude` there once, accept the prompt, and start it again.

## Board

When the [github-tracking](../github-tracking) plugin is installed and the repository has a GitHub Projects board linked, the session tracks its issues there with github-tracking's `board.py`, so the board shows what the run is doing:

- It moves an issue to In Progress right before its author starts. That is the claim, in addition to any way of claiming that the repository's instructions name.
- It runs `board.py sync` once the author's pull request is open, which moves the issue to In Review. An issue whose pull request says `Part of #N` stays at In Progress until the pull request that closes it opens.
- It posts a question that needs you on the issue with `board.py ask`, which moves the issue to Waiting on you, as well as asking in the session.
- It logs decisions and where it stopped with `board.py comment`, moves an issue it stops on back to Todo unless the run goes on with it later, ticks the acceptance criteria the verifier confirmed, and runs `sync` again after each merge.

The session finds `board.py` by loading github-tracking's track skill, whose commands name the script by its path in the installed plugin. It loads the skill only when `gh repo view --json projectsV2` finds a board linked to the repository, or can't tell: without a board the run doesn't use the skill's rules, which would otherwise sit in every later turn of the main thread. github-tracking's hook lets the session read issues with `gh issue view` and `gh issue list` before then. Only the session changes the board: authors don't. Without github-tracking, without a board, or in a repository that isn't yours (`board.py show` starts with `Not yours:`), the session claims issues as the repository describes, as it did before board tracking, and doesn't set up a board.

## Tokens

The session runs at most 3 subagents and Codex runs at a time, or the number after `--max`. Authors, verifiers and authors sent a fix all count. The rest wait in a queue, and a free place goes first to work that finishes an open pull request, then to a new issue.

A 15-hour run of an earlier version on 2026-12-02 read 1.47 billion tokens with up to 11 subagents at a time. Most of it came from contexts that grew past 200k tokens and were read again each turn: the main thread took 656 turns, many of them checking on subagents and Codex runs. So the skill also keeps each turn small:

- The main thread takes one turn per subagent report. It handles each report in one script, which ends with `scripts/wait.py`: that returns as soon as one of the run's running subagents ends, so the script's result comes in the same turn as that subagent's report, instead of a turn of its own. That holds only when the reply that sent the script waits for it, so while subagents run, every reply of the main thread sends such a script, also one that answers the user or another session. `wait.py` reads the running subagents from the state file, and sees that one ended from the transcript and `.meta.json` file that Claude Code keeps for it. Claude Code holds a subagent's report for under a second when a script of the session still runs, so `wait.py` ends 0.15 seconds after the subagent's transcript says it ended, and leaves out a subagent that had ended before it began while another still works: that one's report is on the way, and a result for it would wake the session on its own.
- The main thread waits for a pull request to become mergeable in one loop, keeps diffs and logs in files, and keeps the run's state in its state file, which it reads back in a few lines with `state.py show` after a compaction.
- The skill's rules for authors and verifiers are in `author.md` and `verifier.md`, which the main thread's script reads into each subagent's prompt without returning them, so a subagent starts work in its first turn, and the steps for `resume`, `--bg` and a board are in `resume.md` and `board.md`, which the main thread reads only when it needs them. So `SKILL.md`, which stays in the main thread's context all run, is about 22k characters, down from 29k.
- Each author reviews its commits with Claude Code's `/code-review`, at a level chosen by the user's rules or the change's risk, before it opens the pull request, so the review runs in the author's context. Without that skill, it uses the review that the user's or the repository's rules name.
- Subagents run as `long-run:worker` when the [long-run](../long-run) plugin is installed. It compacts before 100k tokens and keeps long output in files. Otherwise they run as `general-purpose` with the same rules in their prompt.
- Verifiers run at Opus, high for code and Sonnet, medium for documentation and for a small change with tests that the user's rules count as low risk, and at the author's level only for a task that the skill's table puts at Fable. `verifier.md` has them run their checks in one or two scripts.

### Measured

Measured with long-run's `usage.py` on sandbox copies of one repository with the same three issues, run with `/orchestrate:orchestrate 1 2 3 --max 2` in the foreground, Opus 5.5 at medium effort, Code Mode on and long-run off, and no steering. Each sandbox was a fresh private repository made by the same setup script.

| Run | Main-thread turns | Main-thread tokens | Per merged pull request | Subagent tokens per issue |
| --- | --- | --- | --- | --- |
| 0.3.0, before this change | 21 | 1,282,287 | 427,429 | 667k |
| This change, last run | 8 | 455,714 | 151,905 (64% less) | 567k |
| This change, in the background with long-run | 39 | 2,010,711 | 670,237 | 900k |

All three pull requests merged in each run, each after a pass from a verifier that didn't write it.

Five earlier runs of the change found what each fix in it is for: 419k, 289k, 574k, 239k and 298k per merged pull request. The extra turns came from a reply to another session's message that didn't wait, an author waiting 30 minutes for a review that had already returned, a pull request pushed without a rebase, merge steps that read `gh` output with its notices mixed in, a wrong session id given to `state.py init`, a script result that came a second after its report, and pull request descriptions with a test count from before a rebase, each of which failed a verification.

The background run used an earlier commit of this change, before the last two fixes. Its session is a lean long-run session, which has no Code Mode, so each tool call is a turn of its own: three turns to start each subagent. One of its pull requests also failed two verifications, for being behind the default branch and for a stale test count.

Subagents still read more than 400k tokens per issue. Per issue in the last run, the author read about 220k, its `/code-review medium` about 210k a round, and the verifier about 137k. Every subagent turn reads 25k to 35k tokens of system prompt, instructions, memory and tool list before any work.

## Repository rules

The repository's instructions (`AGENTS.md`, `CLAUDE.md` and the documents they list) come before the skill's own rules: how to claim an issue, name a branch, build, test, and choose a model for a kind of task.

## Requirements

- `git` and `gh`, logged in to an account that can push to the repository and merge its pull requests.
- Python 3.11 or later, for the state script.
- The Codex CLI, only for tasks handed to Codex.
- The long-run plugin, only for `--max-tokens` and background runs.
- The github-tracking plugin, only for tracking issues on a board. `gh` then needs the `project` scope.

## Tests

```
python3 -m unittest discover -s plugins/orchestrate/tests
claude plugin validate --strict plugins/orchestrate
```

The unit tests run `scripts/state.py` in temporary git repositories: the file it writes and that git ignores it, the checks on each step, the pull requests `can-merge` refuses, `resume`, commands run at the same time, and that it keeps sections and columns it doesn't know.

`tests/test_wait.py` runs `scripts/wait.py` on transcripts written as Claude Code writes them: it returns when a running subagent's `.meta.json` says it finished or its transcript ends with its final answer, keeps waiting while the subagent works or after SendMessage wakes it again, ignores subagents that the state file doesn't list as running, and times out. A live check in a Claude Code session on 2026-12-15 started a subagent and ended the script with `wait.py`: its result came 0.2 seconds after the subagent's notification, in the same delivery.

`tests/test_merge.py` runs `scripts/merge.py` in a temporary main checkout with an origin repository and a stand-in for `gh` that prints a notice on its error output: the merge with the head checked, the method from the repository's settings or `--method`, waiting for a mergeable state, stopping at a conflict, a timeout or a `can-merge` no without posting or merging, the fast-forward and when it's skipped, the clean-up, and the branches it keeps.

`tests/test_background.py` runs `scripts/background.py` with a stand-in for long-run's `launch.py`: the options it passes, the run id in the journal, the main checkout as the folder it runs in, that it says so and starts nothing without long-run, and that the plan's goal is one `launch.py` accepts.

Resume was checked on 2026-12-15 in a live `claude -p` session on a private sandbox repository, with the plugin loaded from this folder. The state file of run `demo` recorded pull request 3 as opened by the run's author and verified at its head, and issue 2 as waiting for the user. It didn't record pull request 4, which closes issue 2. `/orchestrate:orchestrate resume demo` checked that the earlier session no longer ran, ran `state.py resume` with its own session id, merged pull request 3 once `can-merge` said yes, recorded the merge, and stopped the run with the reason as the journal's last line. It left pull request 4 open, because the file doesn't record it as the run's. It took 8 turns.

Background runs were checked on 2026-12-15 on a private sandbox repository with two small issues, with the plugin loaded from this folder. The first `--bg` start failed, because Claude Code didn't trust the folder yet: the skill showed the error and offered `resume <name>`. After the folder was trusted, `/orchestrate:orchestrate resume bg --bg` printed the id of the background session, and `claude agents` listed it as `long-run-orchestrate-bg`. About three minutes later the background session had merged both pull requests, closed both issues and ended by itself, with the journal's last line `stop: every issue merged: #1 via PR #4 (8ed642e), #2 via PR #3 (8c5d583)`.

The skill was checked in a live session: `/orchestrate:orchestrate` appears in the command menu with its description, and running it loads the skill from the plugin and starts its first step.

The limit was checked on 2026-12-03 in a live session on a sandbox repository with a local stand-in for `gh`: `/orchestrate:orchestrate 1 2 3 --max 2`. It started the authors of issues 1 and 2, then the verifiers of both pull requests before the author of issue 3, never ran more than 2 subagents at a time, and merged all three. Its subagents ran as `long-run:worker`, and its main thread took 19 turns and peaked at 73k tokens of context. A second run, `/orchestrate:orchestrate 1 3 --max 1`, ran one subagent at a time, and each author reviewed its commits with the `codex-review` skill before opening its pull request (with a stand-in for the Codex CLI). Both runs predate 0.3.0, which has authors review with `/code-review` instead. That step was checked on 2026-12-05 outside a full run: a `general-purpose` subagent with `isolation: "worktree"` committed a change and called `/code-review low`, which ran in the background in that worktree, reviewed the commit, and sent its findings back as a task notification about 7 seconds later.

Board tracking was checked on 2026-12-15 in a live session with this plugin loaded from a worktree, on a private sandbox repository with a github-tracking board and two issues: one to add a script, and one whose body asked the owner to choose a license. A loop ran `board.py show` every 20 seconds during `/orchestrate:orchestrate 1 2 --max 2`. The session loaded the track skill, found `board.py` by its path there, and saw the board. It asked on issue 2 with `board.py ask`, which posted the question and put the issue at Waiting on you, and moved issue 1 to In Progress before its author started. `show` printed issue 1 at In Progress while its author worked and at In Review once `sync` ran after its pull request opened, then Done after the merge. Once the question was answered in the session, it ran `board.py answered 2` and `board.py comment 2` with the decision, and issue 2 went through In Progress and In Review to Done the same way. On the same repository before its board was linked, `board.py show` failed with `no board is linked`, which is the case where the skill claims issues as it did before board tracking. That run used a version of the skill without the state file and resume.

The whole redesign (#347) was checked on 2026-12-16 with a run that was stopped partway and resumed in a new session. The sandbox was a private repository made by the same setup script as the runs under "Measured", with its three issues, and with a github-tracking board linked and the issues at Todo on it. Both sessions were interactive, with the installed plugin (which loads from this repository's main checkout), long-run and github-tracking on, Code Mode on, and the default permission mode.

- Session 1 (`8bd2c8b0`) ran `/orchestrate:orchestrate 1 2 3 --max 2` and named the run `textkit`. It moved issues 1 and 2 to In Progress and started their authors, then verified and merged pull request 4, which closed issue 2, and started the author of issue 3. Its window was closed then, about 4 minutes in. The state file at that point had issue 2 merged, issues 1 and 3 running, and the status `running`.
- Session 2 (`d5340a5d`), a new session in the same clone, ran `/orchestrate:orchestrate resume textkit`. It recorded the two running authors as lost, kept issue 1's commit on its branch, removed the lost worktrees, and started new authors for issues 1 and 3. It verified and merged pull requests 5 and 6, which closed issues 1 and 3. The journal's last line is `stop: every issue is merged`.
- Every issue the run took merged, each after a pass from a verifier that didn't write it, and no other pull request merged. The board showed issues 1 and 3 at In Progress at the stop, and all three at Done at the end, and session 2 posted a status update on it.

| Session | Main-thread turns | Main-thread tokens | Peak context | Subagents | Subagent tokens | Merged pull requests |
| --- | --- | --- | --- | --- | --- | --- |
| 1, stopped | 6 | 339k | 65k | 6, 31 turns | 1.1M | 1 |
| 2, resumed | 17 | 1.1M | 77k | 7, 49 turns | 1.9M | 2 |

That's about 480k main-thread tokens per merged pull request, against 152k for the run under "Measured" that wasn't stopped. The two setups differ: that run had long-run off and no board. The resume did steps of its own: it checked that the old session had ended, looked at the lost authors' worktrees, and started two authors again.

The default permission mode asked about 145 times, about 52 in session 1 and 93 in session 2, counted from the sessions' screens, and each was answered yes. github-tracking's hook denied nothing. In session 1 the skill's `allowed-tools` line covered every call of `state.py`, `wait.py` and `merge.py`. Session 2 called them as `python3 '<plugin>/scripts'/state.py`, with only the folder in quotes, which the line doesn't match, so 23 of those calls asked. Almost every other command of the main thread asked, such as `git fetch`, `gh pr list`, `gh issue list` and `gh issue view`, `gh repo view`, `claude agents`, `git worktree remove`, `git branch -D`, each `board.py` call (`show`, `move`, `sync`, `tick`), loading github-tracking's track and update skills, and reading the skill's own `author.md`, `verifier.md`, `board.md` and `resume.md`. Subagents asked for each shell command, each file they made or edited, and for loading the track skill.
