#!/usr/bin/env python3
"""Make the GitHub Projects calls that keep a repo's board true, through the gh CLI.

It finds the board linked to the repo and the board's Status and Priority fields itself, so no
repo needs to keep a project's ids in its CLAUDE.md. Commands: show where the board stands, file an
issue onto the board, move issues and PRs to a status (adding them to the board first), make
issues sub-issues of another, set an issue's or PR's priority, post a status update, give the
board its In Review status and its views, and close a milestone whose issues and PRs are closed. Stdlib only, so any python3 runs it.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import tempfile
import time
from collections import defaultdict

UPDATE_STATUSES = ("on-track", "at-risk", "off-track", "complete", "inactive")
# The Priority field `priority` and `views` give a board that has none: each option's name, color and
# description.
PRIORITIES = (
    ("P0", "RED", "Next up"),
    ("P1", "YELLOW", "After the P0 issues"),
    ("P2", "GRAY", "Low value for now"),
)
URL = re.compile(r"https://github\.com/([^/]+)/([^/]+)/(?:issues|pull)/(\d+)")
# An issue or PR as show names one from a repo other than the board's.
NAMED = re.compile(r"([^/\s#]+)/([^/\s#]+)#(\d+)")
# The REST version that can create a project's views.
API_VERSION = "2026-03-10"
# The status `views` gives a board between In Progress and Done, for an issue whose PR is open and
# waiting for review: its name, color and description.
IN_REVIEW = ("In Review", "BLUE", "Its pull request is open and waiting for review")
# The views `views` gives a board. Each shows issues only, as an issue's PR shows in its Linked
# pull requests. Open work and Milestones show each issue's priority and list P0 first. The API
# can neither show nor sort by Created, Updated or Closed, so the done views keep to the last two
# weeks instead of sorting by when each issue closed. Open work shows the open issues and those
# closed since then, but for those closed as not planned, so its Done column holds the issues done
# lately: a filter's qualifiers all
# have to match, and an open issue has no close date to be on or before the day two weeks ago, nor
# a close reason. A closed issue the board hasn't moved to Done shows in its own column, which show
# marks (closed).
# was: the filters an earlier views gave the view, each with what the view lacked then.
VIEWS = (
    {
        "name": "Open work",
        "layout": "board",
        "filter": 'is:issue -closed:<=@today-14d -reason:"not planned"',
        "was": {
            "is:issue is:open": "the issues closed in the last two weeks, but for those closed as"
            " not planned, in its Done column"
        },
        "vertical_group_by": "Status",
        "fields": (
            "Title",
            "Priority",
            "Labels",
            "Milestone",
            "Linked pull requests",
            "Sub-issues progress",
        ),
        "sort_by": "Priority",
    },
    {
        "name": "Milestones",
        "layout": "table",
        "filter": "is:issue is:open",
        "group_by": "Milestone",
        "fields": (
            "Title",
            "Status",
            "Priority",
            "Labels",
            "Linked pull requests",
            "Sub-issues progress",
        ),
        "sort_by": "Priority",
    },
    {
        "name": "Recently done",
        "layout": "table",
        "filter": "is:issue is:closed closed:>@today-14d",
        "fields": ("Title", "Labels", "Milestone", "Linked pull requests"),
    },
)


class Fail(Exception):
    """A problem the caller can fix; main prints it without a traceback."""


class NoBoard(Fail):
    """No open board is linked to the repo."""


class Rerun(Fail):
    """A stop partway through a change, which running the command again finishes. The caller says
    what to run."""


class Unsure(Rerun):
    """GitHub failed a call that it may have made the change for first."""


# Errors after which GitHub made no change, so the same call can be made again.
TRANSIENT = re.compile(
    r"temporary conflict|try again|secondary rate limit", re.IGNORECASE
)
# A gateway error (502 Bad Gateway, 503 Service Unavailable or 504 Gateway Timeout), which can
# come after GitHub made the change: as gh api says it, and as gh project says it.
GATEWAY = re.compile(r"HTTP 50[234]|status code: 50[234]")
WAITS = (1, 3, 9)


def gh(*args: str, input: str | None = None, once: bool = False) -> str:
    """Run gh, and make the call again after an error that says to wait. once: the call would
    make its change again if made twice, such as posting a status update, so after a gateway
    error it isn't, and gh raises Unsure. Reads and the other changes are made again."""
    for wait in (*WAITS, None):
        try:
            done = subprocess.run(
                ["gh", *args], input=input, capture_output=True, text=True, check=False
            )
        except FileNotFoundError:
            raise Fail("the gh CLI isn't on the PATH")
        if done.returncode == 0:
            return done.stdout
        problem = done.stderr.strip() or f"gh {args[0]} failed"
        if once and GATEWAY.search(problem):
            raise Unsure(
                f"{problem}. GitHub may have made the change before it failed, "
                "so it wasn't asked again"
            )
        if wait is None or not (TRANSIENT.search(problem) or GATEWAY.search(problem)):
            raise Fail(problem)
        time.sleep(wait)
    raise AssertionError("unreachable")


def graphql(query: str, *, once: bool = False, **variables: str | int) -> dict:
    args = ["api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        # -F would read a string like "123" or "true" as a number or a boolean.
        args += ["-F" if isinstance(value, int) else "-f", f"{key}={value}"]
    return json.loads(gh(*args, once=once))["data"]


def change(make, made) -> None:
    """Make a change that GitHub refuses once it's made, such as linking a sub-issue. GitHub can
    make it and still fail, as with a gateway error, after which the call made again is refused.
    So after a failure, made() says whether the change is there before it counts as failed."""
    try:
        make()
    except Fail as failed:
        try:
            if made():
                return
        except Fail:
            pass
        raise failed from None


def this_repo() -> str:
    return gh(
        "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"
    ).strip()


STANDING = """query($owner:String!,$name:String!){repository(owner:$owner,name:$name){
  viewerPermission isFork parent{nameWithOwner} owner{login}}}"""


def not_mine(repo: str) -> str | None:
    """Why repo isn't the user's, or None when it is: they're its admin and it isn't a fork.

    A fork's work goes to its parent, and a repo someone else runs keeps its own process, so
    neither is the user's to track by their rules."""
    owner, name = repo.split("/")
    found = graphql(STANDING, owner=owner, name=name)["repository"]
    if found["isFork"]:
        parent = (found["parent"] or {}).get("nameWithOwner") or "another repo"
        return f"{repo} is a fork of {parent}"
    if found["viewerPermission"] != "ADMIN":
        permission = (found["viewerPermission"] or "none").lower()
        return f"{repo} belongs to {found['owner']['login']}, and your permission on it is {permission}"
    return None


# A board's fields: up to 50 custom ones on top of its system fields. Asking for one by name, as
# field(name:"Status"), fails the whole query on a board that has no field by that name.
FIELDS = """fields(first:100){nodes{
  __typename ... on ProjectV2FieldCommon{name} ... on ProjectV2SingleSelectField{id options{id name}}}}"""


def board(repo: str, number: int | None) -> dict:
    """The open board linked to repo, with its Status field: the one with that number, or its only one."""
    owner, name = repo.split("/")
    boards, after = [], None
    while True:
        # Every page: a repo keeps the boards linked to it, closed ones too.
        found = graphql(
            """query($owner:String!,$name:String!,$after:String){repository(owner:$owner,name:$name){
            projectsV2(first:100,after:$after){pageInfo{hasNextPage endCursor} nodes{
            id number title url closed """
            + FIELDS
            + "}}}}",
            owner=owner,
            name=name,
            **({"after": after} if after else {}),
        )["repository"]["projectsV2"]
        boards += [b for b in found["nodes"] if not b["closed"]]
        if not found["pageInfo"]["hasNextPage"]:
            break
        after = found["pageInfo"]["endCursor"]
    if number is not None:
        boards = [b for b in boards if b["number"] == number]
        if not boards:
            raise Fail(f"no open board numbered {number} is linked to {repo}")
    if not boards:
        raise NoBoard(
            f"no board is linked to {repo}: set one up with /github-tracking:init, "
            f"or link it with gh project link NUMBER --owner {owner} --repo {repo}"
        )
    if len(boards) > 1:
        listed = ", ".join(f"{b['number']} ({b['title']})" for b in boards)
        raise Fail(
            f"{repo} has several boards: {listed}. Say which with --project NUMBER"
        )
    b = boards[0]
    # By its exact name, as GitHub matches show's fieldValueByName(name:"Status").
    b["field"] = next(
        (
            f
            for f in b.pop("fields")["nodes"]
            if f.get("name") == "Status"
            and f["__typename"] == "ProjectV2SingleSelectField"
        ),
        None,
    )
    if not b["field"]:
        raise Fail(f"the board {b['title']} has no Status field")
    return b


def named(repo: str, where: str, number: int) -> str:
    """An issue or PR as show names it: #N in repo, the board's, and OWNER/NAME#N in another."""
    return f"#{number}" if where.casefold() == repo.casefold() else f"{where}#{number}"


def parse(repo: str, ref: str) -> tuple[str, str, int]:
    """The owner, name and number of an issue or PR given by its number, which is repo's, as
    OWNER/NAME#N, or by its URL."""
    ref = ref.strip()
    match = URL.fullmatch(ref) or NAMED.fullmatch(ref)
    if match:
        return match[1], match[2], int(match[3])
    if ref.lstrip("#").isdigit():
        owner, name = repo.split("/")
        return owner, name, int(ref.lstrip("#"))
    raise Fail(
        f"{ref} is neither an issue or PR number nor its URL: give 12, #12, OWNER/NAME#12 "
        "or https://github.com/OWNER/NAME/issues/12"
    )


def repo_of(repo: str, ref: str) -> str:
    """The repo an issue or PR given by number, OWNER/NAME#N or URL is in. A bad ref is
    repo's, and content says why it's bad."""
    try:
        owner, name, _ = parse(repo, ref)
    except Fail:
        return repo
    return f"{owner}/{name}"


def content(repo: str, ref: str) -> tuple[str, str, str]:
    """The node id and kind of an issue or PR given by its number, OWNER/NAME#N or URL, and its
    name as show gives it."""
    owner, name, number = parse(repo, ref)
    found = graphql(
        """query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){
        issueOrPullRequest(number:$number){__typename ... on Issue{id} ... on PullRequest{id}}}}""",
        owner=owner,
        name=name,
        number=number,
    )["repository"]["issueOrPullRequest"]
    if not found:
        raise Fail(f"{owner}/{name} has no issue or PR #{number}")
    return found["id"], found["__typename"], named(repo, f"{owner}/{name}", number)


def at_done(status: str | None) -> bool:
    """Whether an item's status is the board's Done, in any case, as move matches a status."""
    return (status or "").casefold() == "done"


def pick(options: list[dict], name: str) -> dict | None:
    """The option of a single-select field with that name, in any case."""
    return next((o for o in options if o["name"].casefold() == name.casefold()), None)


def place(
    board_id: str,
    node: str,
    field: str,
    option: str,
    said: list[str],
    on: str,
    done: str,
) -> None:
    """Put an issue or PR on the board if it isn't there, and set one of its single-select fields.
    said gets on once the item is on the board, and then done in its place once the field is set."""
    # Adding an item the board already holds returns the item it has.
    item = graphql(
        "mutation($p:ID!,$c:ID!){addProjectV2ItemById(input:{projectId:$p,contentId:$c}){item{id}}}",
        p=board_id,
        c=node,
    )["addProjectV2ItemById"]["item"]["id"]
    said.append(on)
    graphql(
        """mutation($p:ID!,$i:ID!,$f:ID!,$o:String!){updateProjectV2ItemFieldValue(input:{projectId:$p,itemId:$i,
        fieldId:$f,value:{singleSelectOptionId:$o}}){projectV2Item{id}}}""",
        p=board_id,
        i=item,
        f=field,
        o=option,
    )
    said[-1] = done


def status_option(b: dict, status: str) -> dict:
    """The board's Status option with that name, in any case."""
    options = b["field"]["options"]
    option = pick(options, status)
    if not option:
        raise Fail(
            f"the board {b['title']} has no status {status!r}; it has "
            + ", ".join(o["name"] for o in options)
        )
    return option


def set_status(b: dict, node: str, ref: str, option: dict, said: list[str]) -> None:
    """ref: the item's name, as content gives it."""
    place(
        b["id"],
        node,
        b["field"]["id"],
        option["id"],
        said,
        f"{ref} is on {b['title']}, but its status may not be {option['name']}",
        f"{ref} is {option['name']} on {b['title']}",
    )


def move(
    repo: str,
    project: int | None,
    refs: list[str],
    status: str,
    said: list[str] | None = None,
) -> list[str]:
    """Put items on the board at a status. Each is found before any moves, so a bad one moves
    none. said, when given, gets each change as it's made, as in views."""
    said = [] if said is None else said
    b = board(repo, project)
    option = status_option(b, status)
    # By node id, so an item given twice, by number and by URL, moves once.
    found = {node: ref for node, _, ref in (content(repo, r) for r in refs)}
    for node, ref in found.items():
        set_status(b, node, ref, option, said)
    return said


FIELDS_QUERY = "query($id:ID!){node(id:$id){... on ProjectV2{" + FIELDS + "}}}"


def priority_field(fields: list[dict]) -> dict | None:
    """The board's Priority field, by its name in any case, or None when it has none."""
    return next((f for f in fields if f.get("name", "").casefold() == "priority"), None)


def board_priority(b: dict) -> dict | None:
    """The board's Priority field, or None when it has none. Fails on one that isn't a single select."""
    fields = graphql(FIELDS_QUERY, id=b["id"])["node"]["fields"]["nodes"]
    field = priority_field(fields)
    if field and field["__typename"] != "ProjectV2SingleSelectField":
        raise Fail(
            f"the board {b['title']}'s {field['name']} field isn't a single select, "
            "so board.py can't set it"
        )
    return field


def no_options(b: dict, field: dict) -> Fail:
    return Fail(
        f"the board {b['title']}'s {field['name']} field has no options; "
        "add them on the board first"
    )


def add_priority_field(b: dict, said: list[str]) -> dict:
    """Give a board that has no Priority field one with PRIORITIES, and say so in said."""
    options = ",".join(
        f"{{name:{json.dumps(name)},color:{color},description:{json.dumps(about)}}}"
        for name, color, about in PRIORITIES
    )
    try:
        field = graphql(
            f"""mutation($p:ID!){{createProjectV2Field(input:{{projectId:$p,dataType:SINGLE_SELECT,
            name:"Priority",singleSelectOptions:[{options}]}}){{projectV2Field{{
            ... on ProjectV2SingleSelectField{{id name options{{id name}}}}}}}}}}""",
            p=b["id"],
        )["createProjectV2Field"]["projectV2Field"]
        added = f"Added a Priority field to {b['title']}"
    except Fail as failed:
        # Another run, such as a second session filing an issue, may have made it meanwhile,
        # or a retried call made it before the retry failed. If not, say why the create failed.
        try:
            field = board_priority(b)
        except Fail:
            raise failed from None
        if not field:
            raise
        if not field["options"]:
            raise no_options(b, field) from None
        added = f"{b['title']} has a Priority field now"
    # One whole line, so a stop right after it still says what the field has.
    said.append(f"{added}, with " + ", ".join(o["name"] for o in field["options"]))
    return field


def priority_for(b: dict, level: str) -> dict | None:
    """The board's Priority field, when level is one of its options, or None when the board has no
    Priority field and level is one of PRIORITIES, which set_priority gives it. Fails on any
    other level, before anything changes."""
    field = board_priority(b)
    if field and not field["options"]:
        raise no_options(b, field)
    names = (
        [o["name"] for o in field["options"]] if field else [p[0] for p in PRIORITIES]
    )
    if not any(n.casefold() == level.casefold() for n in names):
        if field:
            raise Fail(
                f"the board {b['title']} has no priority {level!r}; it has "
                + ", ".join(names)
            )
        raise Fail(
            f"the board {b['title']} has no Priority field, and the one board.py gives a "
            f"board has {', '.join(names)}, not {level!r}"
        )
    return field


def set_priority(
    b: dict,
    node: str,
    ref: str,
    field: dict | None,
    level: str,
    said: list[str],
) -> None:
    """Set an item's priority, giving the board a Priority field with PRIORITIES if it has none
    (field None, from priority_for). ref: the item's name, as content gives it."""
    if not field:
        field = add_priority_field(b, said)
    option = pick(field["options"], level)
    if not option:
        raise Fail(
            f"the board {b['title']} has no priority {level!r}; it has "
            + ", ".join(o["name"] for o in field["options"])
        )
    place(
        b["id"],
        node,
        field["id"],
        option["id"],
        said,
        f"{ref} is on {b['title']}, but its priority may not be {option['name']}",
        f"{ref} is {option['name']} on {b['title']}",
    )


def priority(
    repo: str, project: int | None, ref: str, level: str, said: list[str] | None = None
) -> list[str]:
    """Set an item's priority, giving the board a Priority field with PRIORITIES if it has none.
    said, when given, gets each change as it's made, as in views."""
    b = board(repo, project)
    field = priority_for(b, level)
    # Find the item before making the field, so a bad one leaves the board as it was.
    node, _, name = content(repo, ref)
    said = [] if said is None else said
    set_priority(b, node, name, field, level, said)
    return said


def labels_of(repo: str) -> dict[str, str]:
    """The repo's labels, by their names in lower case. GitHub matches a label's name in any case."""
    names = gh(
        "api", f"repos/{repo}/labels?per_page=100", "--paginate", "--jq", ".[].name"
    )
    return {n.casefold(): n for n in names.splitlines() if n}


def make_label(repo: str, name: str, said: list[str]) -> None:
    """Make a label the repo lacks, as gh label create would, with GitHub's own default color."""
    try:
        gh("api", f"repos/{repo}/labels", "-X", "POST", "-f", f"name={name}")
        said.append(f"Made the label {name} in {repo}")
    except Fail as failed:
        # Another run may have made it meanwhile, or a retried call made it before the retry
        # failed. If not, say why the make failed.
        try:
            there = name.casefold() in labels_of(repo)
        except Fail:
            raise failed from None
        if not there:
            raise
        said.append(f"{repo} has the label {name} now")


def file_issue(
    repo: str,
    project: int | None,
    title: str,
    body: str,
    labels: list[str],
    level: str | None,
    status: str,
    said: list[str] | None = None,
    not_mine: bool = False,
) -> list[str]:
    """File an issue with its labels, making any the repo lacks, and put it on the board at a
    status and priority. not_mine: it was given --not-mine, which the commands a stop after
    filing says to finish with need too. The board, status and priority are checked before anything is made, so
    a bad one files nothing. said, when given, gets each change as it's made, as in views."""
    said = [] if said is None else said
    if not title.strip():
        raise Fail("an issue needs a title")
    # As for a status update: an empty body is a file or a pipe that didn't hold it.
    if not body.strip():
        raise Fail("the issue's body is empty")
    b = board(repo, project)
    # The repo and board this run found, for the commands a stop says to run next, which may run
    # in another repo's checkout, or after another board is linked.
    again = f" --repo {shlex.quote(repo)} --project {b['number']}" + (
        " --not-mine" if not_mine else ""
    )
    option = status_option(b, status)
    field = priority_for(b, level) if level else None
    have = labels_of(repo) if labels else {}
    names = []
    for label in labels:
        if label.casefold() in {n.casefold() for n in names}:
            continue
        if label.casefold() not in have:
            make_label(repo, label, said)
        names.append(have.get(label.casefold(), label))
    try:
        made = json.loads(
            gh(
                "api",
                f"repos/{repo}/issues",
                "-X",
                "POST",
                "--input",
                "-",
                input=json.dumps(
                    {"title": title.strip(), "body": body, "labels": names}
                ),
                once=True,
            )
        )
    except Unsure as unsure:
        raise Fail(
            f"the issue may have been filed: {unsure}. Look for it with gh issue list "
            f"--repo {shlex.quote(repo)} before you file it again"
        ) from None
    number = made["number"]
    said.append(f"Filed #{number}: {made['html_url']}")
    # GitHub leaves off the labels of someone who can't label the repo's issues, and says nothing.
    kept = {(label or {}).get("name", "").casefold() for label in made["labels"]}
    dropped = [n for n in names if n.casefold() not in kept]
    if dropped:
        said.append(
            f"GitHub left off #{number}'s labels {', '.join(dropped)}, "
            f"as you can't label issues in {repo}"
        )
    try:
        set_status(b, made["node_id"], f"#{number}", option, said)
        if level:
            set_priority(b, made["node_id"], f"#{number}", field, level, said)
    except Fail as failed:
        finish = f"board.py move {number} {shlex.quote(option['name'])}{again}"
        if level:
            names = (
                [o["name"] for o in field["options"]]
                if field
                else [p[0] for p in PRIORITIES]
            )
            name = next(n for n in names if n.casefold() == level.casefold())
            finish += f" and board.py priority {number} {shlex.quote(name)}{again}"
        raise Fail(
            f"{str(failed).rstrip('.')}. #{number} is filed, so don't file it again: "
            f"finish it with {finish}"
        ) from None
    return said


def sub(
    repo: str, parent: str, children: list[str], said: list[str] | None = None
) -> list[str]:
    """Make children sub-issues of parent. said, when given, gets each link as it's made, as in views."""
    parent_id, kind, parent_name = content(repo, parent)
    if kind != "Issue":
        raise Fail(f"{parent_name} is a pull request; only an issue has sub-issues")
    # Check every child before linking any, so a bad one leaves nothing linked.
    found = [content(repo, child) for child in children]
    for _, kind, name in found:
        if kind != "Issue":
            raise Fail(f"{name} is a pull request; only an issue can be a sub-issue")
    said = [] if said is None else said
    for child_id, _, name in found:
        change(
            lambda c=child_id: graphql(
                "mutation($p:ID!,$c:ID!){addSubIssue(input:{issueId:$p,subIssueId:$c}){issue{id}}}",
                p=parent_id,
                c=c,
            ),
            lambda c=child_id: parent_of(c) == parent_id,
        )
        said.append(f"{name} is a sub-issue of {parent_name}")
    return said


def parent_of(issue: str) -> str | None:
    """The node id of an issue's parent, or None when it has none."""
    found = graphql("query($c:ID!){node(id:$c){... on Issue{parent{id}}}}", c=issue)
    return ((found["node"] or {}).get("parent") or {}).get("id")


def update(repo: str, project: int | None, status: str, body: str) -> str:
    if status not in UPDATE_STATUSES:
        raise Fail(
            f"a status update is one of {', '.join(UPDATE_STATUSES)}, not {status!r}"
        )
    if not body.strip():
        raise Fail("the status update's body is empty")
    b = board(repo, project)
    try:
        posted = graphql(
            """mutation($p:ID!,$s:ProjectV2StatusUpdateStatus!,$b:String!){createProjectV2StatusUpdate(input:{
            projectId:$p,status:$s,body:$b}){statusUpdate{createdAt}}}""",
            once=True,
            p=b["id"],
            s=status.upper().replace("-", "_"),
            b=body.strip(),
        )
    except Unsure as unsure:
        raise Fail(
            f"the status update may have been posted: {unsure}. "
            f"Look at {b['url']} before you post it again"
        ) from None
    return f"Posted a status update ({status}) on {b['title']} at {posted['createProjectV2StatusUpdate']['statusUpdate']['createdAt']}"


# What a view shows, as views and show compare it with VIEWS.
VIEW = """id name layout filter fields(first:50){nodes{... on ProjectV2FieldCommon{name}}}
  groupByFields(first:5){totalCount nodes{... on ProjectV2FieldCommon{name}}}
  verticalGroupByFields(first:5){totalCount nodes{... on ProjectV2FieldCommon{name}}}
  sortByFields(first:5){totalCount nodes{direction field{... on ProjectV2FieldCommon{name}}}}"""

VIEWS_QUERY = (
    """query($id:ID!){node(id:$id){... on ProjectV2{
  owner{__typename ... on User{login} ... on Organization{login}}
  fields(first:100){nodes{... on ProjectV2FieldCommon{name databaseId}}}
  views(first:50){nodes{"""
    + VIEW
    + "}}}}}"
)


def untouched(view: dict) -> bool:
    """Whether a view is still the one GitHub starts a board with: a table of every item, as it came."""
    return (
        view["name"] == "View 1"
        and view["layout"] == "TABLE_LAYOUT"
        and not view["filter"]
        and not any(
            view[k]["totalCount"]
            for k in ("groupByFields", "verticalGroupByFields", "sortByFields")
        )
    )


def canon(name: str) -> str:
    """A field's name as VIEWS gives it: the Priority field by its name in any case, as
    priority_field finds it."""
    return "Priority" if name.casefold() == "priority" else name


def made_by_views(view: dict, spec: dict, have: set[str]) -> str | None:
    """Whether a view is spec as views makes it now ("now"), as an earlier views made it, before
    its views showed priority or with a filter spec was ("before"), or neither (None), such as one
    someone has changed since, given the names of the board's fields."""

    def names(key: str) -> list[str]:
        return [canon(n["name"]) for n in view[key]["nodes"] if n and n.get("name")]

    old_filter = (view["filter"] or "") in spec.get("was", {})
    if (
        view["name"] != spec["name"]
        or view["layout"] != f"{spec['layout'].upper()}_LAYOUT"
        or ((view["filter"] or "") != spec["filter"] and not old_filter)
        or names("groupByFields") != [f for f in [spec.get("group_by")] if f in have]
        or names("verticalGroupByFields")
        != [f for f in [spec.get("vertical_group_by")] if f in have]
    ):
        return None
    shown = set(names("fields"))
    wanted = {f for f in spec["fields"] if f in have}
    sort = [
        (canon(n["field"]["name"]), n["direction"])
        for n in view["sortByFields"]["nodes"]
        if n and (n.get("field") or {}).get("name")
    ]
    if shown == wanted and sort == [
        (f, "ASC") for f in [spec.get("sort_by")] if f in have
    ]:
        return "before" if old_filter else "now"
    if not sort and shown == wanted - {"Priority"}:
        return "before"
    return None


def lacks(view: dict, spec: dict) -> list[str]:
    """What a view an earlier views made lacks that spec has now, as views says it."""
    out = []
    # As made_by_views reads its sort.
    if not any(
        n and (n.get("field") or {}).get("name") for n in view["sortByFields"]["nodes"]
    ):
        out.append("each issue's priority, P0 first")
    if (view["filter"] or "") in spec.get("was", {}):
        out.append(spec["was"][view["filter"]])
    return out


def plan_views(
    nodes: list[dict], have: set[str]
) -> list[tuple[dict, str | None, str | None, list[str]]]:
    """What views does with each of VIEWS, given the board's views and the names of its fields:
    (spec, the view it keeps, why it makes the view, the views it drops). why is "" to add a view
    the board lacks, and says why for one it makes again. A view someone changed, or one of
    theirs by that name, leaves its spec out.

    GitHub adds a view after the board's others and can't move one. So once one is made again,
    those after it are made again too, keeping VIEWS in order, and a view out of that order is made
    again. An exact copy of one, which a run that stopped can leave, is dropped. When nothing but
    adding views needs doing, the board's own order is left alone."""
    plans = []
    for spec in VIEWS:
        named = [(at, v) for at, v in enumerate(nodes) if v["name"] == spec["name"]]
        mine = [
            (at, v["id"], kind, v)
            for at, v in named
            if (kind := made_by_views(v, spec, have)) in ("now", "before")
        ]
        if not named or mine:
            plans.append((spec, mine))
    if all(len(mine) == 1 and mine[0][2] == "now" for _, mine in plans if mine):
        return [
            (spec, mine[0][1], None, []) if mine else (spec, None, "", [])
            for spec, mine in plans
        ]
    out, last, prev, moved = [], -1, None, False
    for spec, mine in plans:
        now = [(at, id) for at, id, kind, _ in mine if kind == "now" and at > last]
        if now and not moved:
            last, keep = now[0]
            why = None
        elif not mine:
            keep, why = None, ""
        else:
            keep = None
            if not any(kind == "now" for _, _, kind, _ in mine):
                why = " again, with " + " and ".join(lacks(mine[0][3], spec))
            else:
                why = f" again, to keep it after {prev}"
            moved = True
        out.append((spec, keep, why, [id for _, id, _, _ in mine if id != keep]))
        prev = spec["name"]
    return out


def views_to_update(page: dict) -> list[str]:
    """The VIEWS views would make again, or drop an old copy of, on a board as ITEMS reads it.
    views gives a board with no Priority field one first, so the board is read as if it had one."""
    fields = {canon(f["name"]) for f in page["fields"]["nodes"] if f.get("name")}
    return [
        spec["name"]
        for spec, _, why, drops in plan_views(
            page["views"]["nodes"], fields | {"Priority"}
        )
        if why or (why is None and drops)
    ]


STATUS_OPTIONS = """query($f:ID!){node(id:$f){... on ProjectV2SingleSelectField{
  options{id name color description}}}}"""


def add_in_review(b: dict, said: list[str]) -> None:
    """Give the board's Status field IN_REVIEW, after In Progress, or before Done on a board with no
    In Progress, or last, and say so in said. updateProjectV2Field replaces a field's options, so
    each option the field has goes back with its id, which keeps it and the items at it as they
    are. The options go as variables, as their names and descriptions are the board's."""
    options = graphql(STATUS_OPTIONS, f=b["field"]["id"])["node"]["options"]
    if pick(options, IN_REVIEW[0]):
        return
    names = [o["name"].casefold() for o in options]
    if "in progress" in names:
        at = names.index("in progress") + 1
    else:
        at = next((i for i, n in enumerate(names) if at_done(n)), len(options))
    name, color, description = IN_REVIEW
    new = [
        {k: o[k] or "" for k in ("id", "name", "color", "description")} for o in options
    ]
    new.insert(at, {"name": name, "color": color, "description": description})
    try:
        # Not made again after a gateway error: if GitHub made it first, a second call would
        # give In Review a new id.
        gh(
            "api",
            "graphql",
            "--input",
            "-",
            input=json.dumps(
                {
                    "query": """mutation($f:ID!,$o:[ProjectV2SingleSelectFieldOptionInput!]!){
                    updateProjectV2Field(input:{fieldId:$f,singleSelectOptions:$o}){projectV2Field{
                    ... on ProjectV2SingleSelectField{id}}}}""",
                    "variables": {"f": b["field"]["id"], "o": new},
                }
            ),
            once=True,
        )
    except Unsure:
        # GitHub may have made it before the error. If the field can't be read to see, the
        # error stands, so main says to run views again.
        try:
            there = (graphql(STATUS_OPTIONS, f=b["field"]["id"])["node"] or {}).get(
                "options"
            ) or []
        except Fail:
            there = []
        if not pick(there, name):
            raise
    after = options[at - 1 : at] if at else []
    before = options[at : at + 1]
    where = " and ".join(o["name"] for o in after + before)
    if where:
        where = (
            ", between " if after and before else ", after " if after else ", before "
        ) + where
    said.append(f"Added the status {name} to {b['title']}{where}")


def board_views(b: dict) -> list[dict]:
    return graphql(VIEWS_QUERY, id=b["id"])["node"]["views"]["nodes"]


def drop(b: dict, view: str) -> None:
    """Delete a view, which GitHub may have done before an error."""
    change(
        lambda: graphql(
            "mutation($v:ID!){deleteProjectV2View(input:{viewId:$v}){projectV2View{id}}}",
            v=view,
        ),
        lambda: all(left["id"] != view for left in board_views(b)),
    )


def views(repo: str, project: int | None, said: list[str] | None = None) -> list[str]:
    """Give the board a Priority field if it has none, then make its VIEWS as plan_views says: the
    new views first, then the old ones go, so the board always has one. Then drop an untouched
    View 1 so a new board opens on Open work. An Open work it adds or makes again goes after the
    views the board keeps, as GitHub's API can't move a view. Then it says which view the board
    opens on, unless that one is named Open work too. It says so as soon as it makes Open work, so
    a run that stops on a later view still says it.

    said, when given, gets each change as it's made, so a caller can say what was done even when a
    later view fails."""
    b = board(repo, project)
    said = [] if said is None else said
    if not priority_field(graphql(FIELDS_QUERY, id=b["id"])["node"]["fields"]["nodes"]):
        add_priority_field(b, said)
    add_in_review(b, said)
    found = graphql(VIEWS_QUERY, id=b["id"])["node"]
    ids = {
        canon(f["name"]): f["databaseId"]
        for f in found["fields"]["nodes"]
        if f and f.get("name")
    }
    owner = found["owner"]
    path = f"{'users' if owner['__typename'] == 'User' else 'orgs'}/{owner['login']}/projectsV2/{b['number']}/views"
    plan = plan_views(found["views"]["nodes"], set(ids))
    old = {id for *_, drops in plan for id in drops}
    kept = "; the board keeps its old views until a run gets through" if old else ""
    left = [
        v["name"]
        for v in found["views"]["nodes"]
        if v["id"] not in old and not untouched(v)
    ]
    first = VIEWS[0]["name"]

    def placed(view: dict) -> None:
        """Say which view the board opens on, once Open work is made after the views it keeps."""
        if view is VIEWS[0] and left and left[0] != first:
            said.append(
                f"{b['title']} opens on {left[0]}, its first view. GitHub's API can't move a"
                f" view, so drag the {first} tab to the front on GitHub to open the board on {first}"
            )

    for view, _, why, _ in plan:
        if why is None:
            continue
        body = {
            "name": view["name"],
            "layout": view["layout"],
            "filter": view["filter"],
            "visible_fields": [ids[f] for f in view["fields"] if f in ids],
        }
        for key in ("group_by", "vertical_group_by"):
            if view.get(key) in ids:
                body[key] = [ids[view[key]]]
        if view.get("sort_by") in ids:
            body["sort_by"] = [[ids[view["sort_by"]], "asc"]]
        try:
            made = json.loads(
                gh(
                    "api",
                    "-X",
                    "POST",
                    "-H",
                    f"X-GitHub-Api-Version: {API_VERSION}",
                    path,
                    "--input",
                    "-",
                    input=json.dumps(body),
                    once=True,
                )
            )
            said.append(f"Added {view['name']}{why}: {made['html_url']}")
        except Unsure as unsure:
            # Made before the error, the view is on the board now. If it isn't, GitHub may
            # still be making it, so it isn't asked for again.
            try:
                there = any(
                    v["id"] not in old and made_by_views(v, view, set(ids)) == "now"
                    for v in board_views(b)
                )
            except Fail:
                there = False
            if not there:
                # A rerun keeps an Open work GitHub made after all, so this run says it.
                placed(view)
                # Still Unsure, so migrate.py, which adds views too, says to run it again.
                raise Unsure(
                    f"the view {view['name']} may have been added: {unsure}{kept}"
                ) from None
            said.append(f"Added {view['name']}{why}")
        except Fail as failed:
            if not old:
                raise
            raise Rerun(f"{failed}{kept}") from None
        placed(view)
    for view, _, _, drops in plan:
        for id in drops:
            drop(b, id)
            said.append(f"Removed the old {view['name']}")
    for view in found["views"]["nodes"]:
        if untouched(view):
            drop(b, view["id"])
            said.append(
                "Removed View 1, the table of every item a new board starts with"
            )
    return said or [f"{b['title']} already has " + ", ".join(v["name"] for v in VIEWS)]


ITEMS = (
    """query($id:ID!,$after:String){node(id:$id){... on ProjectV2{
  createdAt
  workflows(first:20){nodes{name enabled}}
  views(first:50){nodes{"""
    + VIEW
    + """}}
  fields(first:100){nodes{__typename ... on ProjectV2FieldCommon{name} ... on ProjectV2SingleSelectField{options{name}}}}
  statusUpdates(first:1,orderBy:{field:CREATED_AT,direction:DESC}){nodes{createdAt status body}}
  items(first:100,after:$after){pageInfo{hasNextPage endCursor} nodes{
    status:fieldValueByName(name:"Status"){... on ProjectV2ItemFieldSingleSelectValue{name}}
    fieldValues(first:100){nodes{... on ProjectV2ItemFieldSingleSelectValue{name field{... on ProjectV2FieldCommon{name}}}}}
    content{__typename ... on Issue{number title state repository{nameWithOwner}
      closedByPullRequestsReferences(first:100,includeClosedPrs:true){nodes{number mergedAt repository{nameWithOwner}}}
      timelineItems(last:1,itemTypes:[REOPENED_EVENT]){nodes{... on ReopenedEvent{createdAt}}}}
    ... on PullRequest{number title state repository{nameWithOwner}} ... on DraftIssue{title}}}}}}}"""
)


def merged_prs(repo: str, issue: dict) -> list[str]:
    """The PRs linked to close an issue that merged since it was last reopened, as #N, or
    OWNER/NAME#N for one in another repo. GitHub closes the issue when such a PR merges into the
    default branch, unless the repo turned that off, so an open issue has them when one merged into
    another branch, was linked after it merged, or merged in such a repo. A PR that only mentions
    the issue isn't linked: it may be other work, such as the PR that filed the issue as a
    follow-up."""
    reopened = max(
        (
            e["createdAt"]
            for e in filter(None, (issue["timelineItems"] or {}).get("nodes", []))
        ),
        default="",
    )
    prs = []
    for pr in filter(
        None, (issue["closedByPullRequestsReferences"] or {}).get("nodes", [])
    ):
        # GitHub gives each time as UTC in one format, so the strings sort as the times do.
        if pr["mergedAt"] and pr["mergedAt"] > reopened:
            prs.append(named(repo, pr["repository"]["nameWithOwner"], pr["number"]))
    return prs


# The repo's open issues, oldest first, with the boards each is on. An issue archived on a board
# is still among its projectItems.
OPEN_ISSUES = """query($owner:String!,$name:String!,$after:String){repository(owner:$owner,name:$name){
  issues(states:OPEN,first:100,after:$after,orderBy:{field:CREATED_AT,direction:ASC}){
  pageInfo{hasNextPage endCursor} nodes{number title projectItems(first:100){nodes{project{id}}}}}}}"""


def off_board(repo: str, board_id: str) -> list[str]:
    """The repo's open issues that aren't on the board, as `#N title`, oldest first. The API can't
    turn on a board's auto-add workflow, so an issue filed on GitHub's site, by a bot or with gh
    issue create stays off the board until something puts it there."""
    owner, name = repo.split("/")
    missing, after = [], None
    while True:
        issues = graphql(
            OPEN_ISSUES, owner=owner, name=name, **({"after": after} if after else {})
        )["repository"]["issues"]
        for issue in filter(None, issues["nodes"]):
            boards = {
                ((i or {}).get("project") or {}).get("id")
                for i in issue["projectItems"]["nodes"]
            }
            if board_id not in boards:
                missing.append(f"#{issue['number']} {issue['title']}")
        if not issues["pageInfo"]["hasNextPage"]:
            return missing
        after = issues["pageInfo"]["endCursor"]


def notice(theirs: str) -> str:
    return (
        f"Not yours: {theirs}. Follow its own process for issues and its board, "
        "and change nothing on GitHub that the user didn't ask for."
    )


def show(repo: str, project: int | None, theirs: str | None = None) -> str:
    """Where the board stands. theirs, from not_mine, says why the repo isn't the user's."""
    try:
        b = board(repo, project)
    except NoBoard:
        if not theirs:
            raise
        return f"No board is linked to {repo}."
    items, after, page = [], None, None
    while True:
        page = graphql(ITEMS, id=b["id"], **({"after": after} if after else {}))["node"]
        items += page["items"]["nodes"]
        if not page["items"]["pageInfo"]["hasNextPage"]:
            break
        after = page["items"]["pageInfo"]["endCursor"]
    milestones = open_milestones(repo)

    lines = [f"{b['title']} (board {b['number']}, linked to {repo}): {b['url']}"]
    # How the board is set up is its owner's choice, so it's out of step only on the user's own.
    off = [w["name"] for w in page["workflows"]["nodes"] if not w["enabled"]]
    if off and not theirs:
        lines.append("Workflows off: " + ", ".join(off))
    have = {v["name"] for v in page["views"]["nodes"]}
    missing = [v["name"] for v in VIEWS if v["name"] not in have]
    if missing and not theirs:
        lines.append("Views missing: " + ", ".join(missing))
    # Views views would make again, such as those made before they showed priority.
    stale = views_to_update(page)
    if stale and not theirs:
        lines.append("Views to update: " + ", ".join(stale))
    # The status views gives a board, for an issue whose PR waits for review.
    if not pick(b["field"]["options"], IN_REVIEW[0]) and not theirs:
        lines.append(f"Statuses missing: {IN_REVIEW[0]}")
    lines.append(
        "Open milestones: "
        + (
            ", ".join(
                f"{m['title']} ({m['closed_issues']} of {m['open_issues'] + m['closed_issues']} closed"
                # Its issues and PRs are all closed and it's open: the board out of step.
                + (", done)" if milestone_done(m) else ")")
                for m in milestones
            )
            or "none"
        )
    )
    field = priority_field(page["fields"]["nodes"])
    levels = []
    if (
        field
        and field["__typename"] == "ProjectV2SingleSelectField"
        and field["options"]
    ):
        levels = [o["name"] for o in field["options"]]
        lines.append("Priorities: " + ", ".join(levels))

    by_status = defaultdict(list)
    for item in items:
        status = (item["status"] or {}).get("name") or "No status"
        c = item["content"] or {}
        closed = c.get("state") in ("CLOSED", "MERGED")
        # A draft can't be closed, so at Done it's done.
        if at_done(status) and (closed or c.get("__typename") == "DraftIssue"):
            continue
        # Its priority, by the field's own name, which priority_field matches in any case.
        level = (
            next(
                (
                    v["name"]
                    for v in item["fieldValues"]["nodes"]
                    if v and (v.get("field") or {}).get("name") == field["name"]
                ),
                None,
            )
            if levels
            else None
        )
        # By its repo when it's in another than the board's, as move and gh take it.
        where = (c.get("repository") or {}).get("nameWithOwner") or repo
        ref = named(repo, where, c["number"]) if "number" in c else "(draft)"
        label = " ".join(
            x for x in (ref, level and f"[{level}]", c.get("title", "?")) if x
        )
        # A closed item that isn't Done, or an open one that is, is the board out of step.
        if closed:
            label += f" ({c['state'].lower()})"
        elif at_done(status):
            label += " (open)"
        # So is an issue still in progress or in review after its work merged.
        elif status.casefold() in ("in progress", IN_REVIEW[0].casefold()) and (
            c.get("__typename") == "Issue"
        ):
            merged = merged_prs(repo, c)
            if merged:
                label += f" ({'PR' if len(merged) == 1 else 'PRs'} {', '.join(merged)} merged)"
        # On a board with priorities: in the order of the field's options (P0 first on the field
        # priority makes), then items with none, then closed items waiting to move to Done, so the first item in Todo
        # is the one to start next. A board without them keeps its own order, as sorted keeps
        # the board's order among items of the same rank.
        rank = levels.index(level) if level in levels else len(levels)
        if closed and levels:
            rank = len(levels) + 1
        by_status[status].append((rank, label))
    order = [o["name"] for o in b["field"]["options"]] + ["No status"]
    for status in sorted(
        by_status, key=lambda s: order.index(s) if s in order else len(order)
    ):
        lines.append(f"{status}:")
        lines += [
            f"  {label}" for _, label in sorted(by_status[status], key=lambda x: x[0])
        ]
    # Which issues go on a board is its owner's choice, so they're missing only from the user's own.
    missing = [] if theirs else off_board(repo, b["id"])
    if missing:
        lines.append("Not on the board:")
        lines += [f"  {issue}" for issue in missing]

    latest = page["statusUpdates"]["nodes"]
    if latest:
        u = latest[0]
        # To the second, as the next update covers the PRs merged after it, and GitHub's search
        # takes the time as show gives it.
        lines.append(
            f"Latest status update ({u['createdAt']}, {u['status'].lower().replace('_', '-')}):"
        )
        lines += [f"  {line}" for line in u["body"].splitlines()]
    else:
        # The first update covers the PRs merged since the board was made.
        lines.append(f"No status update yet (board made {page['createdAt']})")
    return "\n".join(lines)


def milestone_done(m: dict) -> bool:
    """Whether a milestone, as GitHub's REST API gives it, has issues or PRs and none of them
    open. GitHub leaves it open after its last one closes."""
    return m["open_issues"] == 0 and m["closed_issues"] > 0


def open_milestones(repo: str) -> list[dict]:
    """The repo's open milestones, every page of them."""
    found, page = [], 1
    while True:
        batch = json.loads(
            gh("api", f"repos/{repo}/milestones?state=open&per_page=100&page={page}")
        )
        found += batch
        if len(batch) < 100:
            return found
        page += 1


def close_milestone(repo: str, title: str) -> str:
    """Close the repo's open milestone with that title, the exact one or else the one in another
    case, once it's done: it has issues or PRs, as GitHub counts them, and none open."""
    milestones = open_milestones(repo)
    title = title.strip()
    found = [m for m in milestones if m["title"] == title] or [
        m for m in milestones if m["title"].casefold() == title.casefold()
    ]
    if not found:
        raise Fail(
            f"{repo} has no open milestone titled {title!r}; it has "
            + (", ".join(m["title"] for m in milestones) or "none")
        )
    if len(found) > 1:
        raise Fail(
            f"several open milestones are titled {title!r} in some case: "
            + ", ".join(m["title"] for m in found)
            + ". Give the one to close exactly"
        )
    m = found[0]
    if m["open_issues"]:
        raise Fail(
            f"the milestone {m['title']} has open issues or PRs ({m['open_issues']} of "
            f"{m['open_issues'] + m['closed_issues']}), so it stays open: close them or move "
            "them to another milestone first"
        )
    # One made for work not filed yet, which a title in the wrong case could name.
    if not m["closed_issues"]:
        raise Fail(
            f"the milestone {m['title']} has no issues or PRs yet, so it isn't done and "
            "stays open"
        )
    # Setting the state again sets it to the same, so the call is made again after an error.
    gh(
        "api",
        "-X",
        "PATCH",
        f"repos/{repo}/milestones/{m['number']}",
        "-f",
        "state=closed",
    )
    return (
        f"Closed the milestone {m['title']}, with {m['closed_issues']} closed and none open: "
        f"{m['html_url']}"
    )


def body_folders() -> list[str]:
    """The folders a body file has to be in: the system's temp folder and /tmp, where Claude
    writes one. On macOS the first is under /var/folders, while Claude Code's scratchpad is in
    /tmp. Not the working folder, which tempfile gives when no temp folder can be written to."""
    here = os.path.realpath(os.getcwd())
    system = os.path.realpath(tempfile.gettempdir())
    found = [] if system == here else [system]
    tmp = os.path.realpath("/tmp")
    if os.path.isdir(tmp) and tmp not in found:
        found.append(tmp)
    return found


def opened_path(fd: int) -> str | None:
    """Where the file open as fd is, or None when this system can't say."""
    try:
        import fcntl

        if hasattr(fcntl, "F_GETPATH"):  # macOS
            got = fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024))
            return os.fsdecode(got.split(b"\0", 1)[0])
    except (ImportError, OSError):
        return None
    try:
        return os.readlink(f"/proc/self/fd/{fd}")  # Linux
    except OSError:
        return None


def checkout() -> str:
    """The top of the git checkout board.py runs in, or the working folder outside one."""
    here = os.path.realpath(os.getcwd())
    top = here
    while not os.path.lexists(os.path.join(top, ".git")):
        if os.path.dirname(top) == top:
            return here
        top = os.path.dirname(top)
    return top


def inside(folder: str, real: str) -> bool:
    return os.path.commonpath([folder, real]) == folder


def check_folder(path: str, real: str) -> None:
    """Refuse a body file, at real with links and .. resolved, that isn't a .md file in
    body_folders(), or is in the checkout board.py runs in. The skills pre-approve the commands
    that post one, so they can't post a file from anywhere else, such as a key in ~/.ssh, the
    Kerberos credentials in /tmp/krb5cc_UID, or a .env in a repo cloned into /tmp."""
    folders = body_folders()
    if not any(inside(f, real) for f in folders):
        raise Fail(
            f"{path} isn't in the temp folder, {' or '.join(folders) or 'which has none'}, "
            "where a body file has to be. Write the body to a .md file there"
        )
    if not real.endswith(".md"):
        raise Fail(
            f"{path} isn't a Markdown file, ending in .md, which a body file has to be. "
            "Write the body to a .md file in the temp folder"
        )
    if inside(checkout(), real):
        raise Fail(
            f"{path} is in the checkout board.py runs in, {checkout()}. Write the body to a .md "
            "file in the temp folder outside it"
        )


def check_owner(path: str, fd: int) -> None:
    """Refuse a body file open as fd that another user owns, such as one left in /tmp."""
    if hasattr(os, "getuid") and os.fstat(fd).st_uid != os.getuid():
        raise Fail(
            f"{path} isn't yours, so board.py won't post it. Write the body to a file of your "
            "own in the temp folder"
        )


def read_body(path: str) -> str:
    """A Markdown file's text, or stdin's for -, checked by check_folder and check_owner. A
    shell's < hands board.py a file as stdin, so that's checked the same way, while a pipe is
    read as it is, and so is a heredoc: a file the shell deleted once it opened it, which no
    command can name."""
    if path == "-":
        try:
            fd = sys.stdin.fileno()
            st = os.fstat(fd)
        except (OSError, ValueError):  # io.UnsupportedOperation is both
            return sys.stdin.read()
        if stat.S_ISREG(st.st_mode) and st.st_nlink:
            # /proc's path is already resolved, and isn't resolved again: a file named
            # "x.md (deleted)" beside a link x.md would read as that link.
            where = opened_path(fd)
            if where is None:
                raise Fail(
                    "board.py can't tell where the file given as stdin is on this system. "
                    "Pass it as FILE instead of -"
                )
            check_folder(where, where)
        if stat.S_ISREG(st.st_mode):
            check_owner("The file given as stdin", fd)
        return sys.stdin.read()
    real = os.path.realpath(path)
    check_folder(path, real)
    # O_NOFOLLOW: a link swapped in for the file after realpath isn't followed. The file opened
    # is checked again where it really is, as real can name another file: a folder on the way
    # swapped for a link meanwhile, or a link loop, which Python 3.11's realpath stops at, so
    # FOLDER/loop/../out/x reads as FOLDER/out/x, which opening follows through out.
    fd = os.open(real, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with open(fd) as file:
        check_folder(path, opened_path(fd) or os.path.realpath(real, strict=True))
        check_owner(path, fd)
        return file.read()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    # --repo and --project go before or after the command. After it, SUPPRESS keeps the
    # command from setting one given before it back to None.
    options = argparse.ArgumentParser(add_help=False)
    for p, default in ((parser, None), (options, argparse.SUPPRESS)):
        p.add_argument(
            "--repo",
            default=default,
            help="OWNER/NAME; the current folder's repo by default",
        )
        p.add_argument(
            "--project",
            type=int,
            default=default,
            help="the board's number, when the repo has several",
        )
    # The commands that change GitHub refuse a repo that isn't the user's without --not-mine.
    writes = argparse.ArgumentParser(add_help=False)
    writes.add_argument(
        "--not-mine",
        action="store_true",
        help="change a repo that isn't yours, such as a fork or one you contribute to; "
        "only when the user asked for the change",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    sh = commands.add_parser(
        "show",
        parents=[options],
        help="the board's open milestones, priorities, items not done by priority, open issues "
        "not on it and latest status update",
    )
    sh.add_argument(
        "--not-mine",
        action="store_true",
        help="in a repo that isn't yours, also list what's out of step on its board, as for "
        "your own; only when the user asked to set up or fix its board",
    )
    f = commands.add_parser(
        "file",
        parents=[options, writes],
        help="file an issue, making its labels if the repo lacks them, and put it on the board "
        "at Todo",
    )
    f.add_argument("title", help="the issue's title")
    f.add_argument("file", help="a Markdown file with its body, or - for stdin")
    f.add_argument(
        "--label",
        action="append",
        default=[],
        help="a label, made if the repo lacks it; give it again, or separate them with "
        "commas, for more than one",
    )
    f.add_argument(
        "--priority",
        help="one of the board's priorities, such as P1; a board with no Priority field gets "
        "one with " + ", ".join(p[0] for p in PRIORITIES),
    )
    f.add_argument(
        "--status", default="Todo", help="its status on the board; Todo by default"
    )
    m = commands.add_parser(
        "move",
        parents=[options, writes],
        help="put issues or PRs on the board, at a status",
    )
    m.add_argument(
        "items",
        nargs="+",
        metavar="item",
        help="each one's number, OWNER/NAME#N or URL",
    )
    m.add_argument(
        "status",
        help="one of the board's statuses, such as Todo, 'In Progress' or Done",
    )
    s = commands.add_parser(
        "sub",
        parents=[options, writes],
        help="make issues sub-issues of a parent issue",
    )
    s.add_argument("parent", help="the parent's number, OWNER/NAME#N or URL")
    s.add_argument(
        "children", nargs="+", help="each sub-issue's number, OWNER/NAME#N or URL"
    )
    pr = commands.add_parser(
        "priority",
        parents=[options, writes],
        help="put an issue or PR on the board, at a priority; a board with no Priority "
        "field gets one with " + ", ".join(p[0] for p in PRIORITIES),
    )
    pr.add_argument("item", help="its number, OWNER/NAME#N or URL")
    pr.add_argument("priority", help="one of the board's priorities, such as P1")
    u = commands.add_parser(
        "update", parents=[options, writes], help="post a status update on the board"
    )
    u.add_argument("status", choices=UPDATE_STATUSES)
    u.add_argument("file", help="a Markdown file with its body, or - for stdin")
    cm = commands.add_parser(
        "close-milestone",
        parents=[options, writes],
        help="close an open milestone by its title, once its issues and PRs are all closed",
    )
    cm.add_argument("title", help="its title, matched in any case")
    commands.add_parser(
        "views",
        parents=[options, writes],
        help="give the board a Priority field, an In Review status, and views of its open work, "
        "milestones and recently done issues",
    )
    args = parser.parse_args(argv)

    try:
        if args.repo and not re.fullmatch(r"[^/\s]+/[^/\s]+", args.repo):
            raise Fail(f"--repo is OWNER/NAME, not {args.repo}")
        repo = args.repo or this_repo()
        # sub changes the issues it links, which a URL can put in another repo than this one.
        changed = [repo]
        if args.command == "sub":
            changed = sorted(
                {repo_of(repo, ref) for ref in (args.parent, *args.children)}
            )
        theirs = next(filter(None, map(not_mine, changed)), None)
        # file and update post a body's text, and --not-mine is a flag Claude adds itself, so
        # they post only in the user's own repos and on their boards. Anyone can open an issue in
        # a public repo, and a board's owner can give the user a say on it.
        if theirs and args.command == "file":
            raise Fail(
                f"{theirs}, so board.py doesn't file issues there, even with --not-mine. "
                "File one by the repo's own process with gh issue create, which the skills "
                "don't pre-approve, so the user sees it first"
            )
        if theirs and args.command == "update":
            raise Fail(
                f"{theirs}, so board.py doesn't post status updates there, even with "
                "--not-mine. The user can post one on the board's page"
            )
        if theirs and args.command != "show" and not args.not_mine:
            raise Fail(
                f"{theirs}, so its issues and board follow its own process. Change them only "
                "when the user asks, and then add --not-mine"
            )
        # What move, priority, sub and views have done so far, such as an item they put on the
        # board or found there, said even when one stops partway.
        said = []
        try:
            if args.command == "show":
                if theirs:
                    # Said first, so it's there even when the board can't be found.
                    print(notice(theirs), flush=True)
                # Asked to set up or fix its board, so what's out of step is shown as on the
                # user's own.
                out = show(repo, args.project, None if args.not_mine else theirs)
            elif args.command == "file":
                labels = [
                    n.strip()
                    for given in args.label
                    for n in given.split(",")
                    if n.strip()
                ]
                out = "\n".join(
                    file_issue(
                        repo,
                        args.project,
                        args.title,
                        read_body(args.file),
                        labels,
                        args.priority,
                        args.status,
                        said,
                        args.not_mine,
                    )
                )
            elif args.command == "move":
                out = "\n".join(move(repo, args.project, args.items, args.status, said))
            elif args.command == "priority":
                out = "\n".join(
                    priority(repo, args.project, args.item, args.priority, said)
                )
            elif args.command == "sub":
                out = "\n".join(sub(repo, args.parent, args.children, said))
            elif args.command == "close-milestone":
                out = close_milestone(repo, args.title)
            elif args.command == "views":
                try:
                    out = "\n".join(views(repo, args.project, said))
                except Rerun as unsure:
                    raise Fail(
                        f"{str(unsure).rstrip('.')}. Run board.py views again, which makes only "
                        "the views the board still needs"
                    ) from None
            else:
                out = update(repo, args.project, args.status, read_body(args.file))
        except BaseException:
            # Any stop, Ctrl-C too: the changes made before it are on GitHub now.
            if said:
                print("\n".join(said), flush=True)
            raise
        print(out)
    except (Fail, OSError) as problem:
        print(f"board.py: {problem}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
