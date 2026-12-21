---
name: orchestrate
description: "Runs this session as an orchestrator: hands issues to subagents with a model and effort chosen per task, at most 3 at a time unless the user sets another limit, verifies each pull request, merges it and fast-forwards the default branch. Keeps the run's state in .orchestrate/<name>.md, which a later session resumes from. Use when the user types /orchestrate:orchestrate, optionally with issue numbers, --max N, --max-hours H, --max-tokens N, --max-prs N and --name NAME, or resume NAME, and with --bg to run it in a background session."
disable-model-invocation: true
argument-hint: "[issue numbers] [--max N] [--max-hours H] [--max-tokens N] [--max-prs N] [--name NAME] [--bg] | resume NAME [--bg]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/state.py *), Bash(python3 '${CLAUDE_PLUGIN_ROOT}/scripts/state.py' *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/background.py *), Bash(python3 '${CLAUDE_PLUGIN_ROOT}/scripts/background.py' *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/wait.py *), Bash(python3 '${CLAUDE_PLUGIN_ROOT}/scripts/wait.py' *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/merge.py *), Bash(python3 '${CLAUDE_PLUGIN_ROOT}/scripts/merge.py' *)
---

# Orchestrate subagents

The user started this skill. It is their go-ahead to merge the pull requests that this run's subagents open, after the run has verified them, and to fast-forward the default branch in the main checkout. The run's state file records those pull requests (see "State file"), and the go-ahead lasts as long as the run: a session that resumes it with `/orchestrate:orchestrate resume <name>` has it for the pull requests that the file records as the run's own. It does not cover a pull request that the file doesn't record, such as one of another session, or a push to the default branch.

Do the work through subagents. Write code yourself only for a small fix to a pull request under review, or when the user asks.

The repository's instructions (`AGENTS.md`, `CLAUDE.md` and the documents they list) come before the rules here: how to claim an issue, name a branch, build, test and check a change, and which model and effort fit its tasks.

The files beside this one hold the steps that this thread needs only at times, so that they aren't in its context all run: `resume.md` for `resume` and `--bg`, and `board.md` for a run on a board. Read one with the Read tool when a step here names it. `author.md` and `verifier.md` go into the subagents' prompts.

## Limit and tokens

Run at most N sessions at a time: the limit in $ARGUMENTS (such as `--max 2`) or one the user gives later (record it with `state.py set NAME max=N`), and 3 otherwise. Count each subagent and Codex run that this session started and that has not reported yet, authors woken with SendMessage included. A review that an author runs is part of the author's place. Queue the rest. When a place frees, give it first to work that finishes an open pull request (a verifier or a fix), then to a new issue. Each running session adds reports that wake this thread and changes that the others must rebase onto: a run with up to 11 subagents at a time read 1.47 billion tokens in 15 hours.

Each turn of this thread reads its whole context again, so it costs the context's size times the number of turns. Keep both small:

- Take one turn per report. Claude Code wakes this thread when a subagent ends, with its report, and again when a script that this thread started ends. So handle every report that came in one script: record it, merge what passed, start what the freed places allow, and end the script with `wait.py`, which returns as soon as one of the run's running subagents ends:

  ```js
  await $`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/wait.py NAME`.timeout(3600000).nothrow()
  ```

  The script's result then comes in the same turn as that subagent's report, but only when the reply that sent the script waits for it: so while subagents run, every reply sends a script that ends with `wait.py`, also a reply to the user or to another session's message, and none waits with Poll alone. Leave an earlier `wait.py` that still runs: it ends with the same report, and stopping it wakes this thread. In a Bash call, add `--timeout 540` and give the call 600000 ms; do the same in a mode that asks for permission, where a script stops after 10 minutes. Exit 0 names the subagents that ended after it began, and their reports come with it: when one hasn't come, wait for it with Poll. When it names only reports that you have handled, send a new script that ends with `wait.py`. One that had ended before it began counts only when none of the others still works, as its report is on the way. Exit 1: none of the run's subagents runs. Exit 3: none ended in time: run it again. Exit 2: it can't watch them: wait for their reports.
- Don't read a subagent's output or check its status while it runs. Wait for any other condition, such as `CLEAN` or a finished check, with one command or script that loops until it holds or times out.
- Keep diffs, logs and long output out of this thread. Send them to a file and read only the lines you need, and have scripts print a short line per step.
- Keep the state of the run in its state file, and record each step there when it happens (see "State file"). After a compaction, read it back with `state.py show NAME`.
- Keep the rules for subagents out of this thread: a prompt gives the facts of its task and names the file of its role, which the subagent reads (see "Start a subagent").

A subagent's turns cost the same way. Use `subagent_type: "long-run:worker"` when the agent list has it: it compacts before 100k tokens, keeps long output in files, and ends with a short report. Otherwise use `general-purpose`: `author.md` and `verifier.md` give it those rules. Give each subagent one issue, and split an issue that needs more than one context.

### Run limits

The user can cap a run with `--max-hours H`, `--max-tokens N` and `--max-prs N` in $ARGUMENTS. Pass them to `state.py init`. The state file keeps them, so they still hold after `resume`. Change one later with `state.py set NAME max-prs=2`, or drop it with `max-prs=none`.

What each counts: `--max-hours` the hours the run ran, from `init` to `stop` in its journal, leaving out the time that no session ran it (a session that ended without `stop` counts until its last journal line); `--max-tokens` the tokens of every session that ran the run, its subagents included, from long-run's `usage.py --totals`, where every turn counts its whole context again, so set it in the tens of millions, such as `50m` or `200m` (it also takes `k` and `b`); and `--max-prs` the run's merged pull requests. When `usage.py` can't read one of the sessions, `check` counts the others and names the one it left out.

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

With `resume` in $ARGUMENTS, read `resume.md` and follow its "Resume" instead.

1. In one script, read the repository's instructions and the documents they list, run `git fetch origin`, `gh pr list --state open`, `git worktree list`, `gh issue list --state open` and `gh repo view --json projectsV2 -q '.projectsV2.Nodes | length'`, read the issues that $ARGUMENTS names, and check with ListAgents for other sessions in the repository. If the skill list has `github-tracking:track`, and `gh repo view` counts a linked board or fails, load track at the end of that script with the Skill tool. With no board, leave it unloaded: the run doesn't use its rules, and its text would stay in every later turn. github-tracking's hook lets a session read issues before track has loaded; if it holds back a `gh issue` command that changes one, load track and run the command again in the next script.
2. With track loaded, find out whether the run tracks its issues on the board: in the next script, run `python3 <board.py> show` in the main checkout, with the path that the track skill gives. The run tracks on the board when `show` prints the board: it ends without an error and its first line isn't `Not yours:`. Then read `board.md` and follow it all run. Without github-tracking, with no board linked, or when `show` says that no board is linked to the repository or that it isn't the user's, the run claims issues as the repository describes and leaves any board alone. Don't set up a board during a run. When no board is linked to the user's own repository and github-tracking is installed, say in the first report that `/github-tracking:init` sets one up, unless the user has said no to a board there. When `show` fails for another reason, such as a missing `project` scope or several boards, do as the track skill's "Errors" section says.
3. If $ARGUMENTS names issues, take those. Otherwise propose the open issues that no session claims (no `in progress` label, no open pull request and no unreleased claim comment), and ask the user which to start with. On a board, also leave out the issues that `board.py show` lists under In Progress, In Review or Waiting on you, or marks `(blocked by`. Ask before taking over an issue that another session has claimed, such as one at In Progress, In Review or Waiting on you on the board. Say which limit you use, and whether the run tracks on a board.
4. Run two issues at the same time only when they change different files, or tell each subagent which shared files to avoid.
5. Create the run's state file with `state.py init`, with the limits of $ARGUMENTS (see "Run limits"), named by `--name` in $ARGUMENTS or else by you, short, such as after the milestone. Tell the user the name: `/orchestrate:orchestrate resume <name>` continues the run in a later session.
6. With `--bg` in $ARGUMENTS, follow "Run in the background" in `resume.md` instead of starting the issues here. Otherwise start the first authors in the same script as `init`, and end it with `wait.py`.

## Resume

`/orchestrate:orchestrate resume NAME` continues a run from its state file in a new session, such as after the session that ran it ended, and `--bg` runs it in a background session. Read `resume.md` and follow it.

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

- Right before each start, run `git fetch origin` and `state.py check NAME --role ROLE`, and follow "Run limits" when `check` doesn't exit 0. On a board, `board.md` says what to move first.
- Use `tools.Agent` with `isolation: "worktree"`, the subagent type from "Limit and tokens", and the model and effort from the table. Record each subagent, author, fix or verifier, with `state.py start` in the same script, as soon as `tools.Agent` returns, with the `agentId` it returns as AGENT: `wait.py` watches the subagents that the file records as running.
- An author's prompt gives the facts of its task in a few lines, then the rules in `author.md`, such as:

  ```
  prompt: `You are the author of issue #12 in OWNER/REPO, default branch main.
  Parallel work: issue #15 changes src/parse.py, so don't change that file.
  Board: none.

  ${await file('${CLAUDE_PLUGIN_ROOT}/skills/orchestrate/author.md').text()}`
  ```

  The script reads the file into the prompt, so the author starts work in its first turn and the text doesn't enter this thread: don't return or log the prompt. With the Agent tool called directly, write `Read ${CLAUDE_PLUGIN_ROOT}/skills/orchestrate/author.md and follow it.` instead.

  When this session tracks the issue on a board, the last line is `Board: this session tracks the issue on a board.` Add what else the author needs that the issue doesn't say, such as the branch of an earlier attempt.
- Record each report when it comes: `state.py pr` for an author's pull request, `state.py verify` for a verifier's result, and `state.py end` for any other report.
- To hand an implementation task to Codex, run `codex exec`, not the Codex plugin.
- Pass news to running subagents with SendMessage, such as when the default branch moves or another session changes a shared file. Answer messages from other sessions.

## Verify a pull request

A new subagent verifies each pull request: one that did not write the change and has not seen the author's reasoning.

1. Start the verifier as "Start a subagent" says, with Opus, high for a code change, and Sonnet, medium for documentation and for a small change with tests that the user's rules count as low risk, unless the repository's rules say otherwise. For a task that the table puts at Fable, use the author's model and effort. Its prompt names the pull request, the issue and the repository, then gives the rules in `${CLAUDE_PLUGIN_ROOT}/skills/orchestrate/verifier.md`, read into the prompt as for an author. Add the claims of the author's report that the pull request's description doesn't hold, such as an effect it measured, but not the author's explanations.
2. Record the result with `state.py verify NAME N --commit <the whole id of the commit it checked> --result pass --agent <verifier>` (or `fail`). If a check fails or a claim is not confirmed, send the finding to the author with SendMessage, or fix it yourself if it is small, and start a new verifier for the new commit. Do not merge a pull request that fails a check.
3. Remove the verifier's worktree after its report: it has no changes of its own.

## Merge

1. Run `git fetch origin`. If the default branch moved since the verification, read the new commits. For a change that can conflict, rebase and verify again.
2. Merge with `merge.py`, in the script that records the verifier's pass. Pass `--method` when the repository's CLAUDE.md or AGENTS.md names a merge method; otherwise it takes the first of squash, merge and rebase that the repository allows. The note is the review comment it posts, since GitHub does not let the author approve their own pull request and all sessions use one account:

   ```
   python3 ${CLAUDE_PLUGIN_ROOT}/scripts/merge.py NAME N --note '<what the verifier checked, and the results>'
   ```

   In a Bash call, give it 600000 ms: it waits up to 9 minutes. It works in the main checkout. It waits until GitHub reports the pull request as mergeable, and merges only when `state.py can-merge` says `yes` for the head that GitHub reports, with that head checked by GitHub. `can-merge` refuses a pull request that the file doesn't record as the run's own, one taken out of the go-ahead, one whose head isn't the commit that passed verification, and every pull request while the run is stopped. Then it records the merge with `state.py merged`, fast-forwards the main checkout when it is on the default branch and has no changes, and removes the pull request's worktree and its local and remote branches. Exit 0: merged. Exit 1: not merged, and its last line says why, such as a conflict or a head that wasn't verified. Exit 2: an error.
3. Remove the claim label of a closed issue, when the repository claims with one, and tell other sessions and running subagents which shared files the merge changed.
4. For a stack, `merge.py` keeps the remote branch of a part that another open pull request is based on. After each part: rebase the next part in the worktree onto the default branch, check that its tree equals the tree that you verified, record the new commit with `state.py verify NAME N --commit <new commit> --result pass --same-tree`, which checks that the trees match, push with `--force-with-lease`, set its base to the default branch, and wait for `CLEAN`.

## Report

After each merge, say in a line which pull request merged and the commit that the default branch is at. At the end, report:

- each issue, with its pull requests, model and effort, and result
- what the verifier checked, with its model and effort, and what it did not run
- the commit that the default branch is at
- what remains open, and the problems on the way

When the run ends, record why with `state.py stop NAME '<reason>'`, such as every issue merged or a question that waits for the user, so the journal's last line says it.

Ask at the end of a turn, not with a tool call that waits, when the user may be away.
