---
name: file
description: "File a GitHub issue from a description, with a scoped title, type label, acceptance criteria, priority and milestone. Use for requests to open an issue or draft one for review."
---

# File a GitHub issue

Read [track](../track/SKILL.md) first for the script path, issue format, ownership and safety rules. Use the user's description. Ask for missing details only if the problem or intended change is unclear. For a draft, stop after writing it.

1. Run `board.py show`. Check for existing work, priorities and open milestones. Use `gh issue list --state open --search 'terms' --json number,title` if needed. Avoid duplicate filings.
2. Follow the issue form and track's Problem, Goal and Acceptance criteria format. Include evidence, measurable checks and important behavior to preserve. Use a type label and any relevant repo labels.
3. For a filing request in the user's own tracked repo, run `board.py file 'scope: describe the change' --body 'BODY' --label fix --priority P1 --milestone 'v1.2.0'` with the real values. Omit the priority on a board without one and the milestone if none fits. This creates missing labels and puts the issue at Todo. If the board is missing, offer setup before filing.
4. In a fork or someone else's repo, follow that repo's process with `gh issue create` only when asked to file there. Leave its board alone unless specifically requested.
5. Report the issue number, title and URL. If a step failed after creation, use that issue to finish the remaining work.
