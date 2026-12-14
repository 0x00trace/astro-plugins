---
name: file
description: Use when the user asks to file, open or write up an issue in a repo with a GitHub remote. Loads the track skill, writes the issue by its rules - a scoped title, a type label, and a body with Problem, Goal and Acceptance criteria - and files it onto the repo's GitHub Projects board at Todo with board.py file.
argument-hint: "DESCRIPTION"
allowed-tools: Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py *), Bash(python3 '${CLAUDE_PLUGIN_ROOT}/scripts/board.py' *), Skill(github-tracking:track)
---

# File an issue

This skill was invoked with: `$ARGUMENTS`

When the user ran this skill, its argument is their request, so don't ask before you file it. When you loaded it yourself, file only what the user or the track skill's rules asked for. Ask first only when the description doesn't say what's wrong or what to change.

1. Unless this session has loaded the track skill (`github-tracking:track`), load it first, on its own: its section "Which work gets an issue, and how to write one" says how to write the issue, and the plugin's hook holds back `gh issue` commands until it's loaded.
2. Run `board.py show`: its first line says whether the repo is the user's, and it lists the board's priorities and open milestones.
3. Write an issue from the description by the track skill's rules, and file it with `board.py file`, which makes the labels the repo lacks and puts it on the board at Todo, with `--priority` and `--milestone` by those rules. Pass the body as text in single quotes, as the track skill says:

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py file 'TITLE' --body 'BODY' --label fix --priority P1
```

4. Give its number, title and URL.

In a repo that isn't the user's, `board.py file` refuses to file: file the issue by the repo's issue forms with `gh issue create`, and leave putting it on the board to its maintainers unless the user asks for that too, as the track skill says.
