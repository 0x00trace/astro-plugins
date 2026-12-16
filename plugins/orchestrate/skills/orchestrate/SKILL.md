---
name: orchestrate
description: "Runs this session as an orchestrator: hands issues to subagents with a model and effort chosen per task, at most 3 at a time unless the user sets another limit, verifies each pull request, merges it and fast-forwards the default branch. Keeps the run's state in .orchestrate/<name>.md, which a later session resumes from. Use when the user types /orchestrate:orchestrate, optionally with issue numbers, --max N, --max-hours H, --max-tokens N, --max-prs N and --name NAME, or resume NAME, and with --bg to run it in a background session."
disable-model-invocation: true
argument-hint: "[issue numbers] [--max N] [--max-hours H] [--max-tokens N] [--max-prs N] [--name NAME] [--bg] | resume NAME [--bg]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py *), Bash(python3 '${CLAUDE_PLUGIN_ROOT}/scripts/state.py' *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/background.py *), Bash(python3 '${CLAUDE_PLUGIN_ROOT}/scripts/background.py' *)
---

# Orchestrate subagents

The user started this skill. It is their go-ahead to merge the pull requests that this run's subagents open, after the run has verified them, and to fast-forward the default branch in the main checkout. The run's state file records those pull requests (see "State file"), and the go-ahead lasts as long as the run: a session that resumes it with `/orchestrate:orchestrate resume <name>` has it for the pull requests that the file records as the run's own. It does not cover a pull request that the file doesn't record, such as one of another session, or a push to the default branch.

Do the work through subagents. Write code yourself only for a small fix to a pull request under review, or when the user asks.

The repository's instructions (`AGENTS.md`, `CLAUDE.md` and the documents they list) come before the rules here: how to claim an issue, name a branch, build, test and check a change, and which model and effort fit its tasks.

## Limit and tokens

Run at most N sessions at a time: the limit in $ARGUMENTS (such as `--max 2`) or one the user gives later (record it with `state.py set NAME max=N`), and 3 otherwise. Count each subagent and Codex run that this session started and that has not reported yet, authors woken with SendMessage included. A review that an author runs is part of the author's place. Queue the rest. When a place frees, give it first to work that finishes an open pull request (a verifier or a fix), then to a new issue. Each running session adds reports that wake this thread and changes that the others must rebase onto: a run with up to 11 subagents at a time read 1.47 billion tokens in 15 hours.

Each turn of this thread reads its whole context again, so it costs the context's size times the number of turns. Keep both small:

- Wait for a subagent's report: don't read its output or check its status while it runs. Wait for a condition, such as `CLEAN` or a finished check, with one command or script that loops until it holds or times out, not with a check in each turn.
- Keep diffs, logs and long output out of this thread. Send them to a file and read only the lines you need.
- Keep the state of the run in its state file, and record each step there when it happens (see "State file"). After a compaction, read it back with `state.py show NAME`.
- Put the steps that a rule asks of every change, such as the `/code-review` before the pull request, in the author's prompt, so that they run in the author's context and not here.

A subagent's turns cost the same way. Use `subagent_type: "long-run:worker"` when the agent list has it: it compacts before 100k tokens, keeps long output in files, and ends with a short report. Otherwise use `general-purpose` and put those rules in the prompt. Give each subagent one issue, and split an issue that needs more than one context.

### Run limits

The user can cap a run with `--max-hours H`, `--max-tokens N` and `--max-prs N` in $ARGUMENTS. Pass them to `state.py init`. The state file keeps them, so they still hold after `resume`. Change one later with `state.py set NAME max-prs=2`, or drop it with `max-prs=none`.

- `--max-hours` counts the hours the run ran, from the times in its journal: from `init` to `stop`, leaving out the time it was stopped or no session ran it. A session that ended without `stop` counts until its last journal line, even when `claude --resume` brings the same session back.
- `--max-tokens` counts the tokens of every session that ran the run, its subagents included, from long-run's `usage.py --totals`. Every turn counts its whole context again, cache reads included, so the count climbs fast: a small run that merged one pull request counted about 1.4m. Set it in the tens of millions, such as `50m` or `200m`; it also takes `k` and `b`. A session counts whole, including its work before the run started. When `usage.py` can't read one of the sessions, `check` counts the others and names the one it left out.
- `--max-prs` counts the run's merged pull requests.

Right before each subagent starts, author, fix or verifier, run `state.py check NAME --role ROLE`:

- Exit 0: start it.
- Exit 3, for an author only: the merged pull requests plus those open or being written already make max-prs. Start no author now. Go on with verifiers and fixes, and check again when a pull request closes without a merge or an author ends without opening one.
- Exit 1: a limit is reached. Start nothing new, and merge nothing more (`can-merge` refuses once max-prs is reached). Let each running subagent finish and record its report, or, when the user wants to stop at once, tell it with SendMessage to push its work and report. Then run `state.py stop NAME '<the line check printed>'`, so that the journal's last line names the limit, and tell the user what is left: the open pull requests, and the issues still queued.
- Exit 2: `check` itself failed, so the limits can't be checked. Start nothing new, as for exit 1, and tell the user the error it printed.

Without the long-run plugin, `usage.py` isn't there and the token limit can't be checked. `init` says so, and `check` adds a `can't check the token limit` line and goes on. Tell the user at the start that the run won't stop for tokens, and that the other limits still hold.

## State file

The run keeps its state in `.orchestrate/<name>.md` at the top of the main checkout: the issues it took, in queue order, each subagent with its role, model and effort, each pull request with its verification and whether the go-ahead covers it, and a journal with one line per step. The folder's own `.gitignore` makes git ignore it. Change the file only with the script: it checks each step against the file, adds the journal line, and prints one short line.

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py init NAME 12 15 --repo OWNER/REPO --branch main --max 3 --session ${CLAUDE_SESSION_ID}
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py check NAME --role author   # before each start; see "Run limits"
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py show NAME      # the run in a few lines; `list` names the runs
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py take NAME 18   # add issues to the end of the queue
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py start NAME AGENT --role author --issue 12 --model opus --effort xhigh --worktree PATH
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py start NAME AGENT --role verifier --pr 40 --model opus --effort high   # an author sent a fix: --role fix --pr 40
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py pr NAME 40 --issue 12 --agent AGENT --branch BRANCH                    # also records the author as done
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py verify NAME 40 --commit SHA --result pass --agent AGENT                # SHA: the whole commit id; or --result fail --note 'what failed'
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py end NAME AGENT 'unresolved: no cause found'                           # a report with no pull request or verification
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py can-merge NAME 40 --head SHA   # exits 0 only for the run's own pull request, verified at SHA
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py merged NAME 40 --commit SHA
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py closed NAME 40 'replaced by PR 41'                                    # closed without a merge
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py go-ahead NAME 40 no 'the user tests it first'                         # or yes
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py issue NAME 15 needs-user 'which API to keep?'                          # or queued, review, dropped
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py set NAME max=2
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py log NAME 'rebased PR 41 onto main'
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py stop NAME 'every issue is merged'
```

AGENT is the subagent's id or name, as SendMessage takes it. `start` refuses a subagent past the limit, and an author for an issue that isn't queued (`issue NAME N queued` puts one back). `pr` refuses a pull request whose author isn't in the file, and `verify` refuses a pass from an agent that isn't a running verifier of that pull request: each verifier gives one verdict, and an author or fix can't be one.

## Start

With `resume` in $ARGUMENTS, follow "Resume" instead.

1. Read the repository's instructions and the documents they list.
2. Find out whether the run tracks its issues on a board, as "Track on the board" says.
3. Run `git fetch origin`, `gh issue list --state open`, `gh pr list --state open` and `git worktree list`, and check with ListAgents for other sessions in the repository.
4. If $ARGUMENTS names issues, take those. Otherwise propose the open issues that no session claims (no `in progress` label, no open pull request and no unreleased claim comment), and ask the user which to start with. On a board, also leave out the issues that `board.py show` lists under In Progress, In Review or Waiting on you, or marks `(blocked by`. Ask before taking over an issue that another session has claimed, such as one at In Progress, In Review or Waiting on you on the board. Say which limit you use, and whether the run tracks on a board.
5. Run two issues at the same time only when they change different files, or tell each subagent which shared files to avoid.
6. Create the run's state file with `state.py init`, with the limits of $ARGUMENTS (see "Run limits"), named by `--name` in $ARGUMENTS or else by you, short, such as after the milestone. Tell the user the name: `/orchestrate:orchestrate resume <name>` continues the run in a later session.
7. With `--bg` in $ARGUMENTS, follow "Run in the background" instead of starting the issues here.

## Resume

`/orchestrate:orchestrate resume NAME` continues a run from its state file in a new session, such as after the session that ran it ended. Without a name, run `state.py list` and ask which run to resume. A `--max N` with it sets the limit: `state.py set NAME max=N`. So do the run limits: `--max-prs N` is `state.py set NAME max-prs=N`. With `--bg`, do steps 1 and 2, then follow "Run in the background": the background session does the rest.

1. Read the repository's instructions, find out whether the run tracks its issues on a board, as "Track on the board" says, and run `git fetch origin`, `gh pr list --state open` and `git worktree list`.
2. Run `state.py show NAME`. If the session it names is not this one (${CLAUDE_SESSION_ID}) and still runs (ListAgents or `claude agents` lists it), stop and tell the user: two sessions would run the same issues.
3. Run `state.py resume NAME --session ${CLAUDE_SESSION_ID}`. It records the subagents that were running as lost, since they ended with their session, and sets a lost author's issue from its pull requests: in review while one is open, merged once one merged, and back in the queue when none is open or merged.
4. Look in the worktree of each lost author or fix that still has one. If an open pull request from this repository, not a fork, has that worktree's branch as its head and the worktree's HEAD as its head commit (`gh pr list --head <branch> --json number,headRefOid,isCrossRepository` against `git -C <worktree> rev-parse HEAD`), record it with `state.py pr` for that author: the file records it as the run's own. If the branch has commits and no pull request, tell the issue's next author to continue from it.
5. Carry on with the run: verify each open pull request in the file that has no passing verification at its head, merge those that pass, then start the queued issues. Leave every other pull request alone, even one that closes an issue of the run.

## Run in the background

With `--bg`, the run goes on in a background session, which /goal keeps going until the run ends, so this session can end. It needs the long-run plugin.

1. Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/background.py NAME`. It writes the run's plan to `.orchestrate/background/` and starts it with long-run's launch.py, with `--lean` and a 100k compaction window, from the main checkout. Give the Bash call a timeout of 6 minutes (360000 ms): launch.py waits a minute or two for the session's goal to take, and background.py stops waiting after 5 minutes. The run uses the model this session was started with, or the default one: pass `--model` for another, such as one picked with /model since then. `--effort` sets the effort.
2. Any exit but 0 and 3 means no session started. Tell the user what it printed, which says why: lines that start with `background.py:` are its own, such as that long-run isn't on, and `Can't start the run:` is launch.py's. If launch.py says it can't read this session's command line, ask the user, and run it again with `--without-launch-options` only if they agree. Otherwise offer to run here instead: `/orchestrate:orchestrate resume NAME`.
3. If it exits with 3, the session may have started without its goal, launch.py failed after starting it, or launch.py didn't finish in time: tell the user to check it with `claude agents` and `claude attach <id>`.
4. If it exits with 0, tell the user the run's id, which it printed and wrote to the journal, and that:
   - `claude agents` lists the session as `long-run-orchestrate-NAME`, and `claude attach <id>` shows it and answers its permission prompts
   - it resumes the run from the state file, and ends by itself once every issue it took is merged or needs the user, at a limit, or at a question for the user
   - the run's limits hold there too: it runs `state.py check` before each start, and its tokens count toward `--max-tokens`
   - the journal's last line says why it ended: `state.py show NAME --journal 1`
5. End the turn without starting any issue here: two sessions would run the same issues.

## Track on the board

The run tracks its issues on the repository's GitHub Projects board when the github-tracking plugin is installed and the repository has a board. Otherwise it claims issues as the repository describes.

1. If the skill list has `github-tracking:track`, load it on its own before the first `gh issue` command: its hook holds `gh issue` commands back until then. Its commands name `board.py` by its full path in the plugin's folder: use that path. Run `python3 <board.py> show` in the main checkout.
2. The run tracks on the board when `show` prints the board: it ends without an error and its first line isn't `Not yours:`. Without github-tracking, or when `show` says that no board is linked to the repository or that it isn't the user's, the run claims issues as the repository describes and leaves any board alone. Don't set up a board during a run. When no board is linked to the user's own repository, say in the first report that `/github-tracking:init` sets one up, unless the user has said no to a board there. When `show` fails for another reason, such as a missing `project` scope or several boards, do as the track skill's "Errors" section says.
3. On a board, this session runs every `board.py` command, from the main checkout, and authors don't change the board. Pass `--body` in single quotes as the track skill says. When `show` lists In Review or Waiting on you under `Statuses missing:`, skip the moves to that status: the issue stays at In Progress, and a question goes in the reply and on the issue with `board.py comment`, as `ask` needs Waiting on you.
   - Right before an author starts: `board.py move N 'In Progress'`. That is the claim, in addition to any claim that the repository's instructions name, which the author still makes.
   - Once the author reports its pull request: `board.py sync`, and check that its output moved the issue to In Review. `sync` leaves an issue whose pull request is a draft, and one whose pull request says `Part of #N`: that issue stays at In Progress until the pull request that closes it opens.
   - For a question that needs the user, such as a choice that is hard to undo or a review that still fails after three rounds: `board.py ask N --body 'QUESTION'`, which posts it on the issue and moves the issue to Waiting on you, as well as asking in the reply and recording it with `state.py issue NAME N needs-user` once the state file exists (a question asked in Start, before `state.py init`, needs no record). Write it so that it makes sense on its own, with the options. Once the user answers, `board.py answered N`, which moves the issue to In Progress (the next `sync` puts it back at In Review while an open pull request closes it), or `board.py answered N --status Todo` when no author works on it yet or the user puts it off. Then set its state in the file: `state.py issue NAME N review` while an open pull request of the run closes it, `queued` when the run starts a new author on it, or `dropped`. Never set an issue with an open pull request to `queued`: `start` would then take a second author for it.
   - `board.py comment N --body '…'`, in a few lines, for a decision that the issue doesn't settle, such as splitting it, raising a task's level after a failure or dropping an approach, and when the run stops with the issue unfinished: what is done, what is next, and the branch. Then move it back to Todo, unless the run goes on with it later or an open pull request still closes it, which `sync` would put back at In Review.
   - Before a merge, tick the acceptance criteria that the verifier confirmed: match each to the issue's checkboxes by its text, and pass their places as `tick` counts them, among the boxes under the issue's Acceptance criteria heading, or among all its boxes when it has none: `board.py tick N 1 3`. Skip it when `tick` refuses, such as for criteria with no checkboxes. After it, `board.py sync`, which moves the issue to Done if the board's workflows haven't.

## Choose a model and effort

Where the repository has no rule for a task, use this table. Choose by how hard the task is and by what a wrong result costs, not by the size of the diff. Use xhigh and max when the task needs them: a wrong rule, a wrong diagnosis or a wrong design costs more than the tokens of a higher level.

| Model and effort | Tasks |
| --- | --- |
| Fable, max | A problem that earlier attempts did not solve, where correctness matters more than time and tokens. A decision that much later work depends on and that is hard to reverse. |
| Fable, xhigh | A diagnosis whose cause is not known, in code without source or documentation. The design of a subsystem that later work builds on. |
| Fable, high | A second attempt after an Opus subagent failed a task or reported it as unresolved. |
| Opus, xhigh | Changes that span several components or need several rounds of run, read and fix. Reverse engineering from a known starting point. |
| Opus, high | A change with a clear method: a rule from measurements, an implementation of one interface, new tests or checks. |
| Opus, medium | An investigation whose result is a written decision and its evidence. |
| Sonnet, medium | Documentation, moving text, small tooling and configuration changes. |
| Haiku, low | Read-only searches. |

Raise the level when a task fails. When a subagent reports a task as unresolved, or its pull request fails verification twice for the same reason, start the next attempt one level higher: first the effort, then the model. Say in the report which level each attempt used.

## Start a subagent

- Run `git fetch origin` and `state.py check NAME --role ROLE` right before each start, and follow "Run limits" when `check` doesn't exit 0.
- Use `tools.Agent` with `isolation: "worktree"`, the subagent type from "Limit and tokens", and the model and effort from the table.
- Record each subagent, author, fix or verifier, with `state.py start` as soon as `tools.Agent` returns, and its report when it comes: `state.py pr` for an author's pull request, `state.py verify` for a verifier's result, and `state.py end` for any other report.
- The prompt is self-contained. It tells the subagent to:
  - read the repository's instructions and the documents of the topic
  - run `git fetch origin`, reset to `origin/<default branch>` before the first edit if HEAD is elsewhere, and rename the branch by the repository's rule
  - run the repository's setup for a new worktree, and claim the issue as the repository describes. When this session tracks the issue on a board, the prompt says so: the author still claims as the repository describes, but leaves the board to this session and runs no `board.py` command (when the repository claims with a board move, this session's move is that claim), and names in its report each decision that the issue doesn't settle
  - avoid the files of parallel work, which the prompt names
  - run the formatter, the linters, the build and the tests that the repository names, and any run that shows the effect of the change, before and after where it applies. A defect counts as reproduced only when at least 3 runs show it. A fix counts as working only when enough runs show the defect gone that a defect at the measured rate would show in one of them with 95 % probability: ln 0.05 / ln (1 − rate) runs, and at least 3. Use a fast, repeatable reproduction (a replay, a unit test) while looking for the cause, and full runs to confirm. Look at the output that the change affects, such as pictures, and not only at logs
  - commit, then, before pushing, review the commits with Claude Code's /code-review (the Skill tool, skill `code-review`, with a level as `args` by the user's rule or the change's risk, and never `max` or `ultra` unless the user asked for one: without a level it reuses the last level typed; at some levels it reviews `@{upstream}...HEAD`, which is empty once the branch is pushed with `-u`). The Skill call can return at once with "Running in the background as @code-review": its findings then arrive later as a task notification, so keep this turn open and wait for them, and don't push or end the turn before they come (if none comes within 30 minutes, report that the review didn't finish). Handle the findings as the user's and the repository's rules say. If this session's skill list has no `code-review`, name the review that those rules ask for instead
  - open a pull request with `Closes #N` or `Part of #N`, and not merge it
  - end with a short report, since it goes into this thread's context: the pull request, worktree, branch, commands with results, the effect of the change as the repository measures it, and open questions. Name the file that holds a log or a diff instead of pasting it
- To hand an implementation task to Codex, run `codex exec`, not the Codex plugin.
- Pass news to running subagents with SendMessage, such as when the default branch moves or another session changes a shared file. Answer messages from other sessions.

## Verify a pull request

A new subagent verifies each pull request: one that did not write the change and has not seen the author's reasoning.

1. Run `git fetch origin` and start the verifier with `tools.Agent` and `isolation: "worktree"`, with Opus, high for a code change and Sonnet, medium for documentation, unless the repository's rules say otherwise. For a task that the table puts at Fable, use the author's model and effort.
2. The prompt gives the pull request number, the issue and its acceptance list, copied from the issue in its order, and the claims of the author's report: the commands and their results, and the effects that the pull request names. It does not give the author's explanations. It tells the verifier to:
   - read the repository's instructions, check out the pull request's branch in its own worktree, and run the repository's setup
   - check that the branch contains the default branch and that the local commit equals the remote branch
   - read the diff and check it against the acceptance list, and check that the evidence supports each claim. Report each item of the acceptance list by its number as confirmed or not
   - search the diff, the commit messages and the pull request text for what the repository's rules keep out, such as private names or paths
   - run the repository's checks, build and tests, and each run whose result the pull request reports, under `timeout -k 5`, and compare the results with the claims. Repeat a run whose result can vary (timing, threads, pictures) as often as the repository says, and at least 3 times
   - not edit, commit or push, and not comment on the pull request
   - end with a short report: each check with its command and result, each claim as confirmed or not confirmed, and each finding with the file and line
3. Record the result with `state.py verify NAME N --commit <the whole id of the commit it checked> --result pass --agent <verifier>` (or `fail`). If a check fails or a claim is not confirmed, send the finding to the author with SendMessage, or fix it yourself if it is small, and start a new verifier for the new commit. Do not merge a pull request that fails a check.
4. Remove the verifier's worktree after its report: it has no changes of its own.

## Merge

Run this in a separate script that uses only the main checkout: `git -C <main checkout>` and `gh ... --repo OWNER/REPO`.

1. `git fetch origin`. If the default branch moved since the verification, read the new commits. For a change that can conflict, rebase and verify again.
2. Wait until `gh pr view N --json mergeStateStatus` shows `CLEAN`, in one loop with a timeout.
3. Post a review comment with what you checked and the results: `gh pr review N --comment`. GitHub does not let the author approve their own pull request, and all sessions use one account.
4. Run `state.py can-merge NAME N --head <headRefOid>`, with the head from `gh pr view N --json headRefOid`, and merge only when it prints `yes`. It refuses a pull request that the file doesn't record as the run's own, one taken out of the go-ahead, one whose head isn't the commit that passed verification, and every pull request while the run is stopped. Then `gh pr merge N` with the merge method the repo's CLAUDE.md or AGENTS.md names. Where they name none, read `gh repo view --json squashMergeAllowed,mergeCommitAllowed,rebaseMergeAllowed` and pass `--squash` if it is allowed, else `--merge`, else `--rebase`: GitHub refuses a method the repo turned off. Add `--delete-branch` only for the last part of a stack.
5. `git fetch origin` and `git -C <main checkout> merge --ff-only origin/<default branch>`, when the main checkout is on the default branch and has no changes. Record the merge: `state.py merged NAME N --commit <merge commit>`.
6. For a stack, after each part: rebase the next part in the worktree onto the default branch, check that its tree equals the tree that you verified, record the new commit with `state.py verify NAME N --commit <new commit> --result pass --same-tree`, which checks that the trees match, push with `--force-with-lease`, set its base to the default branch, and wait for `CLEAN`.
7. Remove the worktree and the local branch of the merged pull request. Delete the remote branch if it remains, and remove the claim label of a closed issue.
8. Tell other sessions and running subagents which shared files the merge changed.

## Report

After each merge, and at the end, report:

- each issue, with its pull requests, model and effort, and result
- what the verifier checked, with its model and effort, and what it did not run
- the commit that the default branch is at
- what remains open, and the problems on the way

When the run ends, record why with `state.py stop NAME '<reason>'`, such as every issue merged or a question that waits for the user, so the journal's last line says it.

Ask at the end of a turn, not with a tool call that waits, when the user may be away.
