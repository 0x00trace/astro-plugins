---
name: doctor
description: Use in a repo with a GitHub remote when the user asks to check or fix its tracking setup, or when tracking misbehaves, such as board.py failing, items not moving or the board missing. Runs github-tracking's board.py doctor, which checks gh and its project scope, the GitHub remote, whether the repo is the user's, its one linked board, the In Review status and Priority field, the views, the workflows, the type labels, the merge settings and a leftover .project folder, and offers the fix for each check that fails.
argument-hint: "[what's wrong]"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py *), Bash(python3 '${CLAUDE_PLUGIN_ROOT}/scripts/board.py' *), Skill(github-tracking:track)
---

# Check a repo's tracking setup

This skill was invoked with: `$ARGUMENTS`

Unless this session has loaded the track skill (`github-tracking:track`), load it first, on its own: it has the rules for issues and the board that the fixes below follow, and the plugin's hook holds back `gh issue` commands that change an issue until it's loaded.

Run `board.py doctor`. It only reads: it changes nothing on GitHub or in the repo. Pass `--project NUMBER` when the repo has several boards.

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py doctor
```

It prints one line per check, in this order: `gh`, `GitHub remote`, `Yours`, `Board`, `Statuses and Priority`, `Views`, `Workflows`, `Type labels`, `Merge settings` and `.project folder`. Each says `ok`, or what's wrong and, after `Fix:`, what fixes it. A check that a failed one comes before, such as the board's views when there's no board, says `not checked`. Words in the argument say what the user saw go wrong: say which check explains it.

Tell the user, in a short list, each check that failed and its fix, and say plainly when every check is `ok`. Then offer each fix, and make it only once the user says yes:

- `! gh auth refresh -s project` or `! gh auth login`: ask the user to run it, as it signs in in their browser.
- `/github-tracking:init`: no board, statuses or a Priority field missing, views missing or out of date, or type labels to set up. Init adds only what's missing, and asks before it folds in labels.
- `/github-tracking:migrate`: a `.project` folder left from corkboard.
- Merge settings: when the fix is a change only the user can make on GitHub, such as turning auto-merge off or removing a check from the repo's own rules, tell them that change. For the rest, run `board.py merging`, which says what to change and how, and offer `/github-tracking:init`, which offers those changes. When the line says `not checked`, as `gh` is signed in as the user's agent, say that only the user's own login can check them.
- Workflows off: ask the user to turn them on in the board's Workflows settings, at the URL the line gives, as the API can't turn one on.
- Several boards: ask the user which one, and pass `--project NUMBER` from then on.
- Any other check, such as gh not on the PATH or no GitHub remote: offer its `Fix:` exactly as `doctor` prints it.

Whatever the checks say, remind the user to set the board's Pull request linked to issue workflow to In Review, in the board's Workflows settings, at the URL the `Workflows` line gives: Pull request linked to issue, Edit, In Review, Save workflow. The API can't read what it sets, so `doctor` can't check it. Set to In Progress, its default, it undoes the track skill's move to In Review when a pull request opens.

## A repo that isn't the user's

When the `Yours` line says no, the repo is a fork or someone else's, and its board, labels and merge settings are its maintainers' to set, so `doctor` checks no further. Say so, and offer no fix there.
