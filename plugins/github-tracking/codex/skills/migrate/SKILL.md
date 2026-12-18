---
name: migrate
description: "Preview and, after approval, migrate a repo's corkboard .project files or an older GitHub tracking board to issues, milestones, sub-issues, links and updated views."
---

# Migrate corkboard and older boards

Read [track](../track/SKILL.md) for the target and ownership rules. Use the bundled [migrate.py](../../../scripts/migrate.py) with Python 3 from the target checkout. Verify the repo and account with `gh repo view --json nameWithOwner,isFork,viewerPermission`. Don't assume the helper enforces board.py's ownership checks. Confirm any requested changes in a fork or another maintainer's repo. Check `git status` and the relevant files first. Protect unrelated work, review what would be published and check that paths stay inside the checkout. The helper skips symlinked text files and stops on linked corkboard inputs. Review those paths separately without replacing links or following them outside the repo.

1. Run `migrate.py scan`. It is read-only. For multiple boards ask which and pass `--project NUMBER`. If `.project/` is already gone but Markdown still names IDs, use `git log -1 --format=%h -- .project/config.yml` and `git show HASH^:.project/config.yml` to recover the prefix, then scan with `--prefix PREFIX`.
2. If there is nothing to migrate or review, say so and stop. Otherwise show the plan, including proposed manual edits for each relevant item under `For you to look at`. Include affected GitHub data, files to move or remove and outstanding decisions. Stop here and wait for the user's approval of that plan.
3. After approval and with the same target and options, run `migrate.py run`. If the scope changed, show a fresh scan before making changes. If interrupted, check what succeeded and rescan before resuming. Hidden corkboard markers let the script reuse issues. Keep edited issue text intact and flag unresolved links.
4. Apply only approved manual edits. Verify `git status`, the diff, the resulting board and any remaining scan notes. Report the board URL, issues by number and title, file moves and any manual steps. The script doesn't commit. Follow the user's branch and commit rules.

The plan may link or create a board, restore its views and statuses, move closed work to Done, and close finished milestones. Open items become issues, active releases become milestones, epics gain sub-issues and dependencies become blocked-by links. It can replace Markdown IDs with links, move `.project/docs/` to `docs/` when available, remove old items, releases and config, and clean up ignore files. Done and cancelled items stay in Git history.
