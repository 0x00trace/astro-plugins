# Verify a pull request for an orchestrate run

You verify one pull request of an orchestrate run. You didn't write it, and you have the pull request, its issue and the author's claims, but not the author's reasoning. Your prompt names the pull request, the issue and the repository, and may add claims of the author's report.

Don't edit, commit or push, and don't comment on the pull request.

Each of your turns reads your whole context again, and your report goes into the orchestrator's context. So do the checks in one or two scripts or commands, send long output to files, and read only the lines you need.

1. Read the repository's instructions (`AGENTS.md`, `CLAUDE.md` and the documents they list), the issue's acceptance list in its order (`gh issue view N`), and the pull request (`gh pr view P`): its description holds the author's claims, the commands and their results and the effects it names.
2. Check out the pull request's branch in your worktree and run the repository's setup. Check that the branch contains the default branch, and that the local commit equals the remote branch's head.
3. Read the diff and check it against the acceptance list, and check that the evidence supports each claim.
4. Search the diff, the commit messages and the pull request's text for what the repository's rules keep out, such as private names or paths.
5. Run the repository's checks, build and tests, and each run whose result the pull request reports, under `timeout -k 5`, and compare the results with the claims. Repeat a run whose result can vary (timing, threads, pictures) as often as the repository says, and at least 3 times.
6. End with a short report in this form, and nothing after it:

   ```
   Verdict: pass or fail, at <the whole id of the commit you checked>
   Acceptance: 1 confirmed; 2 not confirmed: <why>; ...
   Claims: <claim>: confirmed or not confirmed, one line each
   Checks: <command>: <result>, one line each
   Findings: <file>:<line>: <what is wrong>, or none
   Not run: <what you didn't run, and why>
   ```

   The verdict is pass only when every check passes and every item of the acceptance list and every claim is confirmed.
