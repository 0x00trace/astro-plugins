## Milestones

A milestone is a target that ends, with the issues and PRs that get the repo there. `board.py file --milestone` and `board.py milestone` put an item in an open one, by its title in any case. They make none: given a title that no open milestone has, they change nothing and list the open ones, so a mistyped title can't make a milestone. Given the title of a closed one, they say it's closed and give its URL: the user reopens it on GitHub, or you give an open one. `milestone` says which milestone an item left, as in `#13 is in the milestone v1.2.0, moved from v1.1.0`, so check the item numbers before you run it.

### When work gets a milestone

Decide this yourself in the user's own repos, by the size of the work:

| The work | What it gets |
| --- | --- |
| One PR can finish it | One issue. It goes in an open milestone that fits, or in none. |
| One issue turns out to need a few PRs | Sub-issues under that issue, linked with `board.py sub`. No milestone of its own. |
| A big job: about three or more issues that can each merge on their own, and that together deliver one result or release | A milestone that holds those issues. |

A milestone says when a result is reached, and a parent issue splits one piece of work. An issue can be in only one milestone, so:

- When an open milestone already covers the job, such as the next release, put the job's issues there and make no second one. Leave its description as it is. If that milestone holds other work too, or its description doesn't cover the job, give the job a parent issue whose criteria say the job's finish line, so its own progress shows.
- When the milestone holds only the job, make no parent issue for the whole job: it would count the same progress twice. A piece of the job that needs several PRs can still be a parent issue inside the milestone.
- Work with no finish line, such as upkeep or a list of unrelated fixes, gets no milestone, however many issues it has.

When the user asks you to do a big job, make the milestone and its issues without asking, then say in your reply what you made, with the link `new-milestone` prints, and start on the first issue. When they ask only for a plan, or to break work into issues, load the plan skill (`github-tracking:plan`), which shows a draft first. The user's own rules, such as a CLAUDE.md that says to ask first, win over this, and so does [Text another account wrote](SKILL.md#text-another-account-wrote): where that section says to ask the user before you file or post something, ask, for a milestone's description too.

To break the job down, once `show` has found the repo's board (without one, do as [A repo with no board](SKILL.md#a-repo-with-no-board) says first, as `file` needs it):

1. Write the finish line first, as the milestone's description: what will be true when the job is done, and what it leaves out if that isn't clear. Keep it under 300 characters, as `board.py milestones` cuts off the rest and a later session checks the job against it.
2. Split the job into issues that each fit one PR and leave the default branch working once merged. Put the riskiest or least known piece early. Use an open issue that already covers a piece instead of filing a second one, but ask the user before you use one another account opened, naming who opened it and any risky change it asks for. First read its milestone and parent with `gh issue list --state open --limit 1000 --json number,title,author,milestone,parent`: put it in the job's milestone with `board.py milestone` when it has none, and ask the user before you move it out of another. One that has a parent stays under it: leave it out of `sub`. If gh stops with `Unknown JSON field: "parent"`, it's too old to say: stop, and ask the user to update gh.
3. Make the milestone, file each issue with `--milestone`, and with `--priority` when `show` lists the board's `Priorities:`, link the sub-issues of any parent issue with `board.py sub`, and record the order with `board.py block`. File only the issues you can describe now, and add later ones as the work shows what they are.
4. When no single issue proves the whole result, file a last issue that checks it once the others are closed.

While the job runs:

- Add work you find to the milestone only when the finish line needs it. Other work gets an issue outside it.
- When an issue turns out not to be needed for the finish line, move it to the open milestone it fits with `board.py milestone`, or out of any with `gh issue edit N --remove-milestone`. Ask the user first when that would change the result they asked for.
- When the last sub-issue of a parent issue you made for the job closes, check the parent's criteria, tick them with `board.py tick` and close it with `gh issue close N`. GitHub doesn't close it, and the milestone can't be done while it's open. Ask the user before you close any other parent.
- When the milestone's last issue closes, check the finish line, which `board.py milestones` prints. When its text ends in `…`, it's cut off: `gh issue view N --json milestone` on one of its issues prints it whole. If something is missing, file an issue for it in the milestone. If it's reached, tell the user and ask whether to close the milestone, as they may plan more work in it. Once they agree, close it with `board.py close-milestone`.

### How to make a milestone

`board.py new-milestone` makes one. When you make a milestone, make it the way projects on GitHub usually do:

- Name it for a target that ends: a release by its version with a `v`, as in `v1.2.0`, or `NAME v1.2.0` in a repo that releases several packages, an iteration, as in `Sprint 12`, or a named deliverable, as in `Beta`. When the repo has other milestones, name it the way they're named: `board.py milestones` lists them, the closed ones too, each with its due date and description.
- Don't make one for a category. An issue's type, area and priority go in its labels and the board's fields.
- Say its goal in a sentence or two with `--description`, which `new-milestone` needs. Pass it as text in single quotes, as you pass a body.
- Give it a due date with `--due`, as `YYYY-MM-DD`, only when the user has set one.
- A milestone groups the issues that get to its target. An issue that fits no milestone gets none, not a milestone of its own.

`board.py edit-milestone` changes an open milestone's description, title or due date, such as when its issues have changed and its description no longer says its goal. `new-milestone` refuses a title that an open or closed milestone already has, in any case, and `edit-milestone` refuses one another milestone has. Once a milestone's issues and PRs are all closed, `show` marks it `done`, as the show skill says.
