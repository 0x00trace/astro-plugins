# Resume and run in the background

The orchestrate skill's steps for `/orchestrate:orchestrate resume NAME` and for `--bg`. `${CLAUDE_PLUGIN_ROOT}` and `${CLAUDE_SESSION_ID}` stand for what SKILL.md shows in their place: the plugin's folder and this session's id.

## Resume

`/orchestrate:orchestrate resume NAME` continues a run from its state file in a new session, such as after the session that ran it ended. Without a name, run `state.py list` and ask which run to resume. A `--max N` with it sets the limit: `state.py set NAME max=N`. So do the run limits: `--max-prs N` is `state.py set NAME max-prs=N`. With `--bg`, do steps 1 and 2, then follow "Run in the background": the background session does the rest.

1. Read the repository's instructions, find out whether the run tracks its issues on a board, as steps 1 and 2 of "Start" in SKILL.md say, then follow `board.md` on a board, and run `git fetch origin`, `gh pr list --state open` and `git worktree list`.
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
