---
name: doctor
description: "Diagnose GitHub issue tracking, an absent or stuck board, gh access, labels, views, workflows, merge settings or a leftover .project folder. Check first and offer fixes."
---

# Check GitHub tracking

Read [track](../track/SKILL.md) for ownership and helper paths. Run `board.py doctor` in the target repo. It only reads. If the repo has several boards, ask which one and pass `--project NUMBER`. If given a symptom, explain which check accounts for it.

Report failed checks and their fixes, distinguish skipped checks, or say all checks passed. When `Yours` says no, stop at the access and repo checks and offer no setup changes. For the user's own repo, offer each applicable fix. Make none until the user agrees.

- Ask the user to complete `gh auth login` or `gh auth refresh -s project` in their terminal when needed. Never request credentials.
- Use [init](../init/SKILL.md) for a missing board, statuses, Priority, labels or views. Explain what a view rebuild or label merge would change.
- If workflows are off, use the board's Workflows settings. Even if the checks pass, remind the user to verify that **Pull request linked to issue** sets **In Review**. The API cannot read this value. Include the workflows URL when available.
- For merge settings, use `board.py merging` to preview the changes. Offer init's setup process for supported changes. Identify settings the user must address themselves.
- For a leftover `.project/`, offer [migrate](../migrate/SKILL.md). A migration requires its own plan and approval.
