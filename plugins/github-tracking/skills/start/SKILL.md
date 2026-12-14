---
name: start
description: Use when the user asks to start, pick up or work on an issue in a repo with a GitHub remote, such as "start #42". Loads the track skill, moves the issue to In Progress on the repo's GitHub Projects board, and starts work on it by the user's own rules for branches and plans.
argument-hint: "ISSUE"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py *), Bash(python3 '${CLAUDE_PLUGIN_ROOT}/scripts/board.py' *), Skill(github-tracking:track)
---

# Start an issue

This skill was invoked with: `$ARGUMENTS`

When the user ran this skill, its argument is their request, so don't ask before you move the issue. When you loaded it yourself, start only an issue the user or the track skill's rules asked for.

1. Unless this session has loaded the track skill (`github-tracking:track`), load it first, on its own: it has the rules for issues and the board that this follows, and the plugin's hook holds back `gh issue` commands until it's loaded.
2. Run `board.py show`, as the track skill says: its first line says whether the repo is the user's.
3. If this session already has an issue in progress, finish it, move it to In Review once its PR is open, or move it back to Todo first. Leave other issues at In Progress as they are, and don't ask about them: other sessions may be working on them.
4. Read the issue with `gh issue view N --json number,title,body,state`, and move it to In Progress, saying which issue you started by its number and title:

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py move 12 'In Progress'
```

5. Start work on it by the user's own rules for branches and plans, and the repo's.

With no ISSUE, ask the user which issue to start. In a repo that isn't the user's, move the issue only when the user asked for that too, with `--not-mine`, as the track skill says.
