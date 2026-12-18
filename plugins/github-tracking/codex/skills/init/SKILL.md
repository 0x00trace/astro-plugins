---
name: init
description: "Set up a GitHub Projects board or update its statuses, views, priorities, labels and issue placement on request. Offer merge settings separately. Use for explicit setup or an accepted offer."
---

# Set up GitHub tracking

Read [track](../track/SKILL.md) first. Run `gh repo view --json nameWithOwner` and `board.py show` in the target checkout. Stop if there is no GitHub remote or if access failed. Distinguish a missing board from a failed lookup. For multiple boards ask which and use `--project NUMBER`. For a fork or a repo the user doesn't own, explain who administers it and stop unless they confirm the specific setup there. Only then use `--not-mine` on supported commands. Skip merge settings there.

1. **Create only if missing.** Use `gh project create --owner OWNER --title 'NAME' --format json` and link the returned number with `gh project link NUMBER --owner OWNER --repo OWNER/NAME`. If creation or linking partly succeeds, check existing projects before retrying. Never create a second board to recover from a failed link.
2. **Set up views.** Run `board.py views` unless the user declined. It preserves existing status IDs, adds Waiting on you and In Review, a missing Priority field with P0 through P2, and Open work, Milestones and Recently done. It can rebuild outdated generated views, changing URLs and losing manual column widths. Explain those changes first. Respect custom views and mention if the user needs to drag Open work to the front.
3. **Set up labels.** Run `board.py labels`. For missing type labels, descriptions or area labels use `board.py labels --apply`. Before deleting stock labels, show affected issues and PRs, check `.github/ISSUE_TEMPLATE/` for references and ask. Run `board.py labels --merge` only on approval. It folds bug into fix, enhancement into feat and documentation into docs.
4. **Check workflows.** Run `board.py show` again. Ask the user to enable missing Item closed, Pull request merged and Auto-add sub-issues workflows. In the board's `/workflows` page, check **Pull request linked to issue**. With available browser access and permission, set its Status to In Review, save and verify after reload. Otherwise give the user the URL and menu steps. The API doesn't expose the target value. Leave sign-in to the user.
5. **Place missing items.** Only use the `Not on the board` section. Move the listed open issues together with `board.py move 31 40 Todo` using their actual numbers. Move separately listed reviewable PRs with `board.py move 42 'In Review'`. Leave other items where they are. Create no milestones.

## Offer merge setup separately in owned repos

Run `board.py merging` to preview. Explain each proposed change and get the user's choices. `squash` allows only squash merges with the PR title and body. `auto-merge` enables auto-merge and sets a default-branch ruleset requiring `CI passed` from GitHub Actions with emergency admin bypass. Other existing rules still apply. Flag required checks missing on the latest merged PR.

If CI runs on pull requests and lacks the gate, offer a separate PR. Only on approval, copy the bundled [check_ci_gate.py](../../../scripts/check_ci_gate.py) to `.github/scripts/check_ci_gate.py`. Adapt this example to the workflow, listing every job except jobs downstream of the gate.

```yaml
  ci-passed:
    name: CI passed
    if: always()
    needs: [lint, test]
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - name: Check all jobs are in the gate
        working-directory: ${{ github.workspace }}
        run: python3 .github/scripts/check_ci_gate.py .github/workflows/ci.yml
      - if: contains(needs.*.result, 'failure') || contains(needs.*.result, 'cancelled')
        run: exit 1
```

Ensure CI reports on every PR. Move path filters into individual jobs if needed. Clarify how to gate multiple workflows with the user. Wait until the gate PR has merged and `board.py merging` confirms readiness before offering auto-merge. Until then offer only squash.

Run the bundled [merging.py](../../../scripts/merging.py) with Python 3 and **only** the admin changes the user approved, for example `merging.py auto-merge squash` if both were selected. Never assume the host will prompt. Verify the outcome. Share the board URL, what changed, what was already set up and each item added by number and title.
