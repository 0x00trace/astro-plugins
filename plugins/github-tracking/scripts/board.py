#!/usr/bin/env python3
"""Make the GitHub Projects calls that keep a repo's board true, through the gh CLI.

It finds the board linked to the repo and the board's Status and Priority fields itself, so no
repo needs to keep a project's ids in its CLAUDE.md. Commands: show where the board stands, file an
issue onto the board, move issues and PRs to a status (adding them to the board first), move
each item to the status GitHub's own state gives it (sync), list what changed since the latest
status update, make
issues sub-issues of another, set an issue's or PR's priority, tick an issue's acceptance criteria,
post a status update, give the board its In Review status and its views, set up the repo's type
labels, list the repo's
milestones, put issues and PRs in one, make one, close one whose issues and PRs are closed,
show and set up how the repo merges, and check the repo's tracking setup (doctor).
Stdlib only, so any python3 runs it.
"""

from __future__ import annotations

import argparse
import base64
import datetime
import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.parse
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path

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
# The status `views` gives a board before Todo, for an issue Claude stopped on to ask the user
# something, such as a choice that would be hard to undo: its name, color and description. `ask`
# posts the question on the issue and moves it there, and `answered` moves it on.
WAITING = (
    "Waiting on you",
    "ORANGE",
    "Work is waiting for your answer to a question",
)
# The statuses views gives a board, in the order show says they're missing.
STATUSES = (WAITING, IN_REVIEW)
# The hidden line ask ends its question with, so show can link the latest one.
ASKED = "<!-- github-tracking: waiting on you -->"
# The views `views` gives a board. Milestones and Recently done show issues only, as an issue's PR
# shows in its Linked pull requests. Open work shows the board's PRs too, which sync puts on it
# only when GitHub links them to no open issue on it, so each PR waiting for review shows at In
# Review once: in its issue's row, or as its own item. GitHub's filter can't tell which PRs close an issue, so a PR put
# on the board otherwise, such as by its Auto-add workflow, shows too. Open work and Milestones
# show each issue's priority and list P0 first. The API
# can neither show nor sort by Created, Updated or Closed, so the done views keep to the last two
# weeks instead of sorting by when each issue closed. Open work shows the open issues and those
# closed since then, but for those closed as not planned, so its Done column holds the issues done
# lately: a filter's qualifiers all
# have to match, and an open issue has no close date to be on or before the day two weeks ago, nor
# a close reason. A closed issue the board hasn't moved to Done shows in its own column, which show
# marks (closed). GitHub's filter bar takes a close reason as it offers it, as not-planned: it
# flags reason:"not planned", as GitHub's docs write it, as an invalid value.
# was: the filters an earlier views gave the view, each with what the view lacked then.
VIEWS = (
    {
        "name": "Open work",
        "layout": "board",
        "filter": "-closed:<=@today-14d -reason:not-planned",
        "was": {
            "is:issue is:open": "the issues closed in the last two weeks, but for those closed as"
            " not planned, in its Done column",
            'is:issue -closed:<=@today-14d -reason:"not planned"': "a filter GitHub's filter bar"
            " accepts",
            "is:issue -closed:<=@today-14d -reason:not-planned": "the pull requests that close no"
            " issue, at In Review while they wait for review",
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
                ["gh", *args],
                input=input,
                capture_output=True,
                encoding="utf-8",
                check=False,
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


def agent_of() -> str:
    """The user's login when gh is signed in as their agent's own account, or "" when gh's login
    is the user's. The file github-tracking-user in gh's config folder gives it. It's kept with
    the login it's about, not in the environment, so it isn't on while gh is signed in as the
    user."""
    env = os.environ.get
    if env("GH_TOKEN") or env("GITHUB_TOKEN"):
        return ""  # gh uses the token's login, not its config folder's
    if folder := env("GH_CONFIG_DIR"):
        folder = Path(folder)
    elif base := env("XDG_CONFIG_HOME"):
        folder = Path(base, "gh")
    elif sys.platform == "win32" and (base := env("AppData")):
        folder = Path(base, "GitHub CLI")
    else:
        folder = Path.home() / ".config" / "gh"
    file = folder / "github-tracking-user"
    try:
        # -sig: Windows PowerShell's Set-Content -Encoding utf8 starts a file with a mark.
        user = file.read_text(encoding="utf-8-sig").strip().lstrip("@").lower()
    except UnicodeDecodeError:
        user = "?"  # as > in Windows PowerShell saves it, in UTF-16
    except OSError:
        return ""
    if user and not re.fullmatch(r"[a-z0-9_-]+", user):
        raise Fail(f"{file} should hold only the user's GitHub login, saved as UTF-8")
    return user


def agent_in(repo: str) -> bool:
    """Whether gh is signed in as the agent of the user who owns repo."""
    return bool(agent_of()) and repo.split("/")[0].lower() == agent_of()


def not_mine(repo: str, admin: bool = False) -> str | None:
    """Why repo isn't the user's, or None when it is: they're its admin and it isn't a fork.

    A fork's work goes to its parent, and a repo someone else runs keeps its own process, so
    neither is the user's to track by their rules. An agent's own account is no admin of the
    user's repos: there, a repo the user owns and the agent can write to is the user's. admin:
    the command reads or sets what GitHub shows only to admins, so that isn't enough."""
    owner, name = repo.split("/")
    found = graphql(STANDING, owner=owner, name=name)["repository"]
    if found["isFork"]:
        parent = (found["parent"] or {}).get("nameWithOwner") or "another repo"
        return f"{repo} is a fork of {parent}"
    if found["viewerPermission"] != "ADMIN":
        permission = (found["viewerPermission"] or "none").lower()
        if agent_in(f"{found['owner']['login']}/{name}"):
            if permission in ("write", "maintain") and not admin:
                return None
            if admin:
                return (
                    f"{repo} shows this only to its admin, and gh is signed in as "
                    f"{agent_of()}'s agent, whose permission on it is {permission}"
                )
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
            id number title url closed viewerCanUpdate """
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
    if agent_in(repo):
        # Access to the repo gives none to its board: GitHub leaves out a private one, and a public
        # one can only be read, so an issue would be filed and then not get its status.
        boards = [b for b in boards if b["viewerCanUpdate"]]
    if not boards and agent_in(repo):
        raise NoBoard(
            f"{agent_of()}'s agent, which gh is signed in as, can write to no open board "
            + (f"numbered {number} " if number is not None else "")
            + f"linked to {repo}. If "
            "there is one, ask the user to give the agent's account write access to it, on the "
            "board's page under Settings, Manage access. If there's none, it's theirs to make "
            "with their own login"
        )
    if not boards and number is not None:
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


# The labels that give an issue's commit type, each with the color and description it's made with.
# The colors are those of GitHub's stock labels each takes the place of, so a repo looks the same
# after its stock labels are folded in.
TYPE_LABELS = {
    "feat": ("a2eeef", "New capability for the user"),
    "fix": ("d73a4a", "Something that was wrong, made right"),
    "docs": ("0075ca", "Documentation only"),
    "test": ("7057ff", "Tests only"),
    "chore": ("cfd3d7", "Upkeep, such as releases, tooling and cleanup"),
    "refactor": ("c5def5", "Code changed without changing what it does"),
}
# GitHub's stock labels that mean what a type label means, and the type label each folds into.
STOCK_LABELS = {"bug": "fix", "enhancement": "feat", "documentation": "docs"}
# The color GitHub gives a label made with none, as make_label did before it gave type labels theirs.
DEFAULT_COLOR = "ededed"
# An area label names the scope an issue's title starts with, as area/ci for "ci: …", so the issue
# list and the board can filter by it. The scope is in lower case, as the track skill writes it.
AREA_PREFIX = "area/"
AREA_COLOR = "bfd4f2"
SCOPE = re.compile(r"([a-z0-9][a-z0-9._/-]*):\s")


def area_of(title: str) -> str | None:
    """The area label for an issue's title, from the scope it starts with, or None for none: for
    a title with no scope, one whose scope is a type, as a conventional commit's title starts, or
    one too long for a label's name, which GitHub caps at 50 characters."""
    found = SCOPE.match(title.strip())
    if not found or found[1] in TYPE_LABELS:
        return None
    area = AREA_PREFIX + found[1]
    return area if len(area) <= 50 else None


def repo_labels(repo: str) -> list[dict]:
    """The repo's labels, each with its name, color and description."""
    out = gh(
        "api",
        f"repos/{repo}/labels?per_page=100",
        "--paginate",
        "--jq",
        ".[] | {name, color, description}",
    )
    return [json.loads(line) for line in out.splitlines() if line.strip()]


def labels_of(repo: str) -> dict[str, str]:
    """The repo's labels, by their names in lower case. GitHub matches a label's name in any case."""
    return {label["name"].casefold(): label["name"] for label in repo_labels(repo)}


def make_label(repo: str, name: str, said: list[str]) -> None:
    """Make a label the repo lacks: a type label with its color and description, any other with
    GitHub's own default color, as gh label create would."""
    look = TYPE_LABELS.get(name.casefold())
    if name.casefold().startswith(AREA_PREFIX):
        look = (AREA_COLOR, f"Area: {name[len(AREA_PREFIX) :]}")
    try:
        gh(
            "api",
            f"repos/{repo}/labels",
            "-X",
            "POST",
            "-f",
            f"name={name}",
            *(
                ("-f", f"color={look[0]}", "-f", f"description={look[1]}")
                if look
                else ()
            ),
        )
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


def types_of(node: dict) -> list[str]:
    """The type labels of an issue or PR, as a query that asks for its labels gives them."""
    return [
        label["name"]
        for label in filter(None, (node.get("labels") or {}).get("nodes") or [])
        if label["name"].casefold() in TYPE_LABELS
    ]


def plan_labels(repo: str) -> dict:
    """What labels would change: the type labels the repo lacks, those it has with no description,
    and the stock labels it has that fold into a type label, as (stock name, type label)."""
    have = {label["name"].casefold(): label for label in repo_labels(repo)}
    return {
        "make": [name for name in TYPE_LABELS if name not in have],
        "describe": [
            have[name]["name"]
            for name in TYPE_LABELS
            if name in have and not (have[name].get("description") or "").strip()
        ],
        "fold": [
            (have[stock]["name"], into)
            for stock, into in STOCK_LABELS.items()
            if stock in have
        ],
    }


def labels_said(plan: dict) -> str:
    """A plan_labels plan in one line, for show."""
    parts = []
    if plan["make"]:
        parts.append("make " + ", ".join(plan["make"]))
    if plan["describe"]:
        parts.append("describe " + ", ".join(plan["describe"]))
    if plan["fold"]:
        parts.append(
            "fold in " + ", ".join(f"{stock} as {into}" for stock, into in plan["fold"])
        )
    return "; ".join(parts)


def labeled(repo: str, name: str) -> list[int]:
    """The numbers of the repo's issues and PRs, open and closed, with the label."""
    out = gh(
        "api",
        f"repos/{repo}/issues?labels={urllib.parse.quote(name)}&state=all&per_page=100",
        "--paginate",
        "--jq",
        ".[].number",
    )
    return [int(n) for n in out.split()]


def areas_missing(repo: str) -> list[tuple[int, str]]:
    """The repo's open issues whose title starts with a scope and that lack its area label, each as
    (its number, the label)."""
    out = gh(
        "api",
        f"repos/{repo}/issues?state=open&per_page=100",
        "--paginate",
        "--jq",
        ".[] | select(.pull_request | not) | {number, title, labels: [.labels[].name]}",
    )
    missing = []
    for line in out.splitlines():
        if not line.strip():
            continue
        issue = json.loads(line)
        area = area_of(issue["title"])
        if area and area.casefold() not in {n.casefold() for n in issue["labels"]}:
            missing.append((issue["number"], area))
    return sorted(missing)


def numbered(numbers: list[int]) -> str:
    """Issue and PR numbers as #1, #3 and #4."""
    return listed([f"#{n}" for n in numbers])


def set_up_labels(repo: str, apply: bool, merge: bool, said: list[str]) -> str:
    """Set up the repo's type labels. With neither apply nor merge, say what would change and
    change nothing. apply makes the type labels the repo lacks and describes those with no
    description. merge does that too, then moves each issue and PR off a stock label onto its type
    label and deletes the stock label."""
    plan = plan_labels(repo)
    folds = [(stock, into, labeled(repo, stock)) for stock, into in plan["fold"]]
    areas = defaultdict(list)
    for number, area in areas_missing(repo):
        areas[area].append(number)
    if not (apply or merge):
        lines = []
        if plan["make"]:
            lines.append("To make: " + ", ".join(plan["make"]))
        if plan["describe"]:
            lines.append("To describe: " + ", ".join(plan["describe"]))
        if folds:
            lines.append(
                "To fold in: "
                + ", ".join(
                    f"{stock} as {into} ("
                    + (numbered(numbers) if numbers else "on no issue or PR")
                    + ")"
                    for stock, into, numbers in folds
                )
            )
        if areas:
            lines.append(
                "Area labels to add: "
                + ", ".join(f"{area} to {numbered(n)}" for area, n in areas.items())
            )
        if not lines:
            return f"{repo}'s type labels are set up."
        does = (
            ["makes and describes the type labels"]
            if plan["make"] or plan["describe"]
            else []
        ) + (["adds the area labels"] if areas else [])
        if does:
            lines.append(f"board.py labels --apply {' and '.join(does)}.")
        if folds:
            lines.append(
                "board.py labels --merge also moves those issues and PRs onto the type "
                "label and deletes the stock label."
            )
        return "\n".join(lines)
    for name in plan["make"]:
        make_label(repo, name, said)
    for name in plan["describe"]:
        color, description = TYPE_LABELS[name.casefold()]
        current = next(label for label in repo_labels(repo) if label["name"] == name)
        change = {"description": description}
        # A color the user chose stays; GitHub's default, as make_label gave before, doesn't.
        if (current.get("color") or "").casefold() == DEFAULT_COLOR:
            change["color"] = color
        rest(f"repos/{repo}/labels/{urllib.parse.quote(name)}", change, "PATCH")
        said.append(f"Described the label {name} in {repo}")
    if areas:
        have = labels_of(repo)
        for area, numbers in areas.items():
            if area.casefold() not in have:
                make_label(repo, area, said)
            name = have.get(area.casefold(), area)
            for number in numbers:
                rest(f"repos/{repo}/issues/{number}/labels", {"labels": [name]}, "POST")
            said.append(f"Labeled {numbered(numbers)} {name}")
    if merge:
        for stock, into, numbers in folds:
            for number in numbers:
                rest(f"repos/{repo}/issues/{number}/labels", {"labels": [into]}, "POST")
            if numbers:
                said.append(f"Labeled {numbered(numbers)} {into}, as they were {stock}")
            gh(
                "api",
                "-X",
                "DELETE",
                f"repos/{repo}/labels/{urllib.parse.quote(stock)}",
            )
            said.append(f"Deleted the label {stock} from {repo}")
    if not said:
        return f"{repo}'s type labels are set up."
    return "\n".join(said)


def add_label(
    repo: str, refs: list[str], name: str, said: list[str] | None = None
) -> list[str]:
    """Add a label to issues and PRs, making it if the repo lacks it, as file does. Each is found
    before any changes, so a bad one changes none. said, when given, gets each change as it's
    made, as in views."""
    said = [] if said is None else said
    name = name.strip()
    if not name:
        raise Fail("give the label's name")
    # By node id, so an item given twice, by number and by URL, is labeled once.
    found = {}
    for ref in refs:
        owner, where_name, number = parse(repo, ref)
        where = f"{owner}/{where_name}"
        if where.casefold() != repo.casefold():
            raise Fail(
                f"{named(repo, where, number)} is in {where}, and board.py labels only "
                f"{repo}'s issues and PRs here: give --repo {where} to label it there"
            )
        node, _, shown = content(repo, ref)
        found[node] = (number, shown)
    have = labels_of(repo)
    if name.casefold() not in have:
        make_label(repo, name, said)
    # GitHub matches a label's name in any case, so the repo's own spelling is used.
    name = have.get(name.casefold(), name)
    for number, shown in found.values():
        now = rest(f"repos/{repo}/issues/{number}/labels", {"labels": [name]}, "POST")
        if name.casefold() not in {
            (label or {}).get("name", "").casefold() for label in now or []
        }:
            raise Fail(
                f"GitHub left the label {name} off {shown}, as you can't label issues in {repo}"
            )
        said.append(f"{shown} has the label {name}")
    return said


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
    milestone: str | None = None,
) -> list[str]:
    """File an issue with its labels, making any the repo lacks, and put it on the board at a
    status and priority. not_mine: it was given --not-mine, which the commands a stop after
    filing says to finish with need too. milestone: the title of the open milestone to file it
    in, which the call that files it sets, so a stop after it leaves no milestone to set. The
    board, status, priority and milestone are checked before anything is made, so a bad one files
    nothing. said, when given, gets each change as it's made, as in views."""
    said = [] if said is None else said
    if not title.strip():
        raise Fail("an issue needs a title")
    # As for a status update: an empty --body, such as a heredoc with nothing in it.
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
    into = milestone_for(repo, milestone) if milestone is not None else None
    area = area_of(title)
    if area:
        labels = [*labels, area]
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
                    | ({"milestone": into["number"]} if into else {})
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
    if into:
        # As with its labels, GitHub leaves it off without a word.
        if (made.get("milestone") or {}).get("number") == into["number"]:
            said.append(f"#{number} is in the milestone {into['title']}")
        else:
            said.append(
                f"GitHub left off #{number}'s milestone {into['title']}, "
                f"as you can't set milestones in {repo}"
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


BLOCKED_BY = """query($i:ID!,$after:String){node(id:$i){... on Issue{
  blockedBy(first:100,after:$after){pageInfo{hasNextPage endCursor}
  nodes{id number state repository{nameWithOwner}}}}}}"""


def blocked_by(issue_id: str, page: dict | None = None) -> list[dict]:
    """The issues that block an issue, GitHub's blocked-by links, reading every page. page: the
    first, when ITEMS has read it."""
    found, after = [], None
    while True:
        if page is None:
            page = graphql(
                BLOCKED_BY, i=issue_id, **({"after": after} if after else {})
            )["node"]["blockedBy"]
        # GitHub gives null for a blocker the user can't see, as in a private repo.
        found += filter(None, page["nodes"])
        if not page["pageInfo"]["hasNextPage"]:
            return found
        after, page = page["pageInfo"]["endCursor"], None


def block(
    repo: str, issue: str, others: list[str], said: list[str], unblock: bool = False
) -> list[str]:
    """Record that each of others blocks issue, as GitHub's blocked-by links, or with unblock,
    remove those links. said gets each change as it's made."""
    issue_id, kind, name = content(repo, issue)
    if kind != "Issue":
        raise Fail(f"{name} is a pull request; only an issue can be blocked")
    # Check every one before linking any, so a bad one leaves nothing changed.
    found = [content(repo, other) for other in others]
    for other_id, kind, other in found:
        if kind != "Issue":
            raise Fail(f"{other} is a pull request; only an issue can block another")
        if other_id == issue_id:
            raise Fail(f"{name} can't block itself")
    have = {b["id"] for b in blocked_by(issue_id)}
    for other_id, _, other in found:
        if unblock and other_id not in have:
            said.append(f"{name} wasn't blocked by {other}")
        elif unblock:
            change(
                lambda o=other_id: graphql(
                    "mutation($i:ID!,$b:ID!){removeBlockedBy(input:{issueId:$i,"
                    "blockingIssueId:$b}){issue{id}}}",
                    i=issue_id,
                    b=o,
                ),
                lambda o=other_id: o not in {b["id"] for b in blocked_by(issue_id)},
            )
            have.discard(other_id)
            said.append(f"{name} is no longer blocked by {other}")
        elif other_id in have:
            said.append(f"{name} was blocked by {other} already")
        else:
            change(
                lambda o=other_id: graphql(
                    "mutation($i:ID!,$b:ID!){addBlockedBy(input:{issueId:$i,"
                    "blockingIssueId:$b}){issue{id}}}",
                    i=issue_id,
                    b=o,
                ),
                lambda o=other_id: o in {b["id"] for b in blocked_by(issue_id)},
            )
            have.add(other_id)
            said.append(f"{name} is blocked by {other}")
    return said


def parent_of(issue: str) -> str | None:
    """The node id of an issue's parent, or None when it has none."""
    found = graphql("query($c:ID!){node(id:$c){... on Issue{parent{id}}}}", c=issue)
    return ((found["node"] or {}).get("parent") or {}).get("id")


# A task-list item as GitHub renders one: a list marker, in any blockquote, then a box, [ ] or [x],
# and a space or the line's end. The box is the group box.
TASK = re.compile(
    r"(?:[ \t]*>)*[ \t]*(?:[-*+]|\d{1,9}[.)])[ \t]+(?P<box>\[[ xX]\])(?=[ \t]|\r?$)"
)
# A line that opens or closes fenced code, in any blockquote, and the rest of the line. A
# backtick fence's info string has no backtick, so a line such as ```x``` text is inline code.
FENCE = re.compile(r"(?:[ \t]*>)*[ \t]*(`{3,}|~{3,})(.*)")
# A line that starts an HTML comment, which hides the lines up to the one that ends it.
COMMENT = re.compile(r"[ \t]{0,3}<!--")
CRITERIA = "acceptance criteria"


def plain(text: str) -> str:
    """A heading's or paragraph's words, without emphasis, a closing colon or case."""
    return re.sub(r"[*_`]+", "", " ".join(text.split())).rstrip(":").strip().casefold()


def shown_lines(body: str):
    """Each line of Markdown that isn't in fenced code or an HTML comment, as (its index, the
    line), with the body split at each newline. GitHub shows those as text."""
    fence, comment = None, False
    for at, line in enumerate(body.split("\n")):
        if comment:
            comment = "-->" not in line
            continue
        opened = FENCE.match(line)
        if opened and opened[1][0] == "`" and "`" in opened[2]:
            opened = None
        if fence:
            if (
                opened
                and opened[1][0] == fence[0]
                and len(opened[1]) >= len(fence)
                and not opened[2].strip()
            ):
                fence = None
            continue
        if opened:
            fence = opened[1]
            continue
        if COMMENT.match(line):
            comment = "-->" not in line[line.index("<!--") + 4 :]
            continue
        yield at, line


def source_boxes(body: str) -> list[tuple[int, int, bool, str]]:
    """Every task-list box in an issue's Markdown, as (its line's index, the box's index in that
    line, whether it's ticked, its item's text), with the body split at each newline. A box in
    fenced code or an HTML comment is text, as GitHub shows it. tick checks these against the
    boxes GitHub shows before it writes, as Markdown read otherwise than GitHub reads it, such as
    indented code, would put a number on another box."""
    found = []
    for at, line in shown_lines(body):
        task = TASK.match(line)
        if task:
            text = line[task.end() :].strip()
            found.append((at, task.start("box"), task["box"] != "[ ]", text))
    return found


class Shown(HTMLParser):
    """Reads an issue's body as GitHub shows it, its body_html: each box, whether it's ticked and
    whether it's under the first Acceptance criteria heading, up to the next heading of its level
    or above, and whether a paragraph starts with Acceptance criteria, as a bold line does."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.boxes: list[tuple[bool, bool]] = []
        self.section: int | None = None
        self.ended = self.named = False
        # The heading or paragraph being read, and its text so far.
        self.block: str | None = None
        self.text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.block is None and re.fullmatch(r"h[1-6]|p", tag):
            self.block, self.text = tag, []
        elif tag == "input":
            found = dict(attrs)
            if "task-list-item-checkbox" in (found.get("class") or "").split():
                under = self.section is not None and not self.ended
                self.boxes.append(("checked" in found, under))

    def handle_endtag(self, tag: str) -> None:
        if tag != self.block:
            return
        text, self.block = plain("".join(self.text)), None
        if tag == "p":
            # GitHub keeps a line and the next in one paragraph, so it's the start that counts.
            self.named = self.named or re.match(rf"{CRITERIA}\b", text) is not None
        elif self.section is None and text == CRITERIA:
            self.section = int(tag[1])
        elif self.section is not None and int(tag[1]) <= self.section:
            self.ended = True

    def handle_data(self, data: str) -> None:
        if self.block:
            self.text.append(data)


def rendered(html: str) -> tuple[list[tuple[bool, bool]], str]:
    """The boxes GitHub shows in an issue's body_html, each as (ticked, in the checklist), and
    where the checklist is: under an Acceptance criteria heading ("criteria"), every box in the
    body when it names no acceptance criteria ("body"), or none when it names them only in a line
    that isn't a heading, such as **Acceptance criteria** ("unclear"): a bold line can start the
    next section or group the criteria, so where they end can't be told."""
    page = Shown()
    page.feed(html)
    page.close()
    if page.section is not None:
        return page.boxes, "criteria"
    if page.named:
        return [(ticked, False) for ticked, _ in page.boxes], "unclear"
    return [(ticked, True) for ticked, _ in page.boxes], "body"


def boxes_said(count: int, ticked: int) -> str:
    return f"{count} box{'es' if count != 1 else ''}, {ticked} ticked"


def listed(numbers: list[int]) -> str:
    """Numbers as a sentence lists them: 1, 1 and 3, or 1, 3 and 4."""
    words = [str(n) for n in numbers]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def tick(repo: str, ref: str, numbers: list[int] | None) -> str:
    """Tick items of an issue's checklist by their numbers from 1, or every item when numbers is
    None, and print the checklist. Where the checklist is comes from the body as GitHub shows it,
    and where each box is in the Markdown from source_boxes, checked against it. It reads the body
    just before it writes and changes nothing in it but the boxes of the items named, so an edit
    made on GitHub since Claude last read the issue stays. A number the checklist lacks changes
    nothing."""
    owner, name, number = parse(repo, ref)
    shown = named(repo, f"{owner}/{name}", number)
    path = f"repos/{owner}/{name}/issues/{number}"
    # With the body as GitHub shows it too.
    issue = unless_missing(
        lambda: json.loads(
            gh("api", "-H", "Accept: application/vnd.github.full+json", path)
        )
    )
    if not issue:
        raise Fail(f"{owner}/{name} has no issue #{number}")
    if issue.get("pull_request"):
        raise Fail(f"{shown} is a pull request; tick takes an issue")
    body = issue.get("body") or ""
    found = source_boxes(body)
    shows, kind = rendered(issue.get("body_html") or "")
    mine, theirs = [f[2] for f in found], [ticked for ticked, _ in shows]
    if mine != theirs:
        raise Fail(
            f"board.py reads {boxes_said(len(mine), sum(mine))} in {shown}'s body, where "
            f"GitHub shows {boxes_said(len(theirs), sum(theirs))}, so it can't tell which box is "
            "which. Nothing changed: tick them on GitHub"
        )
    if kind == "unclear":
        raise Fail(
            f"{shown} names its acceptance criteria in a line that isn't a heading, so "
            "board.py can't tell where they start and end. Nothing changed: make it a "
            "### Acceptance criteria heading, or tick them on GitHub"
        )
    criteria = kind == "criteria"
    # Each item's place among the body's boxes.
    at = [i for i, (_, listed_) in enumerate(shows) if listed_]
    items = [found[i] for i in at]
    what = f"{shown}'s " + ("acceptance criteria" if criteria else "checklist")
    if not items:
        raise Fail(
            f"{shown} has no checklist: "
            + (
                "no task-list item (- [ ]) under its Acceptance criteria heading"
                if criteria
                else "no task-list item (- [ ]) in its body"
            )
            + ". Nothing changed"
        )
    wanted = range(1, len(items) + 1) if numbers is None else sorted(set(numbers))
    missing = [n for n in wanted if not 1 <= n <= len(items)]
    if missing:
        raise Fail(
            f"{what} {'has' if not criteria else 'have'} {len(items)} "
            f"item{'s' if len(items) > 1 else ''}, so there's no item {listed(missing)}. "
            "Nothing changed"
        )
    lines = body.split("\n")
    new = [n for n in wanted if not items[n - 1][2]]
    already = [n for n in wanted if items[n - 1][2]]
    for n in new:
        line, box, _, _ = items[n - 1]
        lines[line] = lines[line][: box + 1] + "x" + lines[line][box + 2 :]
    if new:
        saved = rest(path, {"body": "\n".join(lines)}, "PATCH")
        # GitHub can answer with the body as it was, as it does a milestone someone can't set.
        after = source_boxes((saved or {}).get("body") or "")
        if len(after) != len(found) or any(not after[at[n - 1]][2] for n in new):
            raise Fail(
                f"GitHub didn't save the ticks: it gave {shown}'s body back without them, as "
                "it does for someone who can't edit the issue. Look at "
                f"{issue.get('html_url') or shown} on GitHub"
            )
    out = []
    if new:
        out.append(f"Ticked item{'s' if len(new) > 1 else ''} {listed(new)} of {what}")
    if already:
        out.append(
            f"Item{'s' if len(already) > 1 else ''} {listed(already)} "
            f"{'were' if len(already) > 1 else 'was'} ticked already"
        )
    done = sum(1 for n, i in enumerate(items, 1) if i[2] or n in new)
    out.append(f"{what}, {done} of {len(items)} ticked:")
    out += [
        f"  {n}. [{'x' if i[2] or n in new else ' '}] {i[3]}"
        for n, i in enumerate(items, 1)
    ]
    return "\n".join(out)


def comment(repo: str, ref: str, body: str) -> str:
    """Post a comment on an issue or PR given by its number, OWNER/NAME#N or URL: a decision, an
    approach dropped, a blocker, or where the work stopped, so the next session or the user can
    pick it up from GitHub."""
    if not body.strip():
        raise Fail("the comment's body is empty")
    owner, name, number = parse(repo, ref)
    where = f"{owner}/{name}"
    # Its kind, for the command that looks for the comment after a gateway error: gh issue view
    # fails on a PR's number.
    _, kind, shown = content(repo, ref)
    view = "pr" if kind == "PullRequest" else "issue"
    try:
        made = json.loads(
            gh(
                "api",
                f"repos/{where}/issues/{number}/comments",
                "-X",
                "POST",
                "--input",
                "-",
                input=json.dumps({"body": body}),
                once=True,
            )
        )
    except Unsure as unsure:
        raise Fail(
            f"the comment may have been posted: {unsure}. Look for it with gh {view} view "
            f"{number} --repo {shlex.quote(where)} --comments before you post it again"
        ) from None
    return f"Commented on {shown}: {made['html_url']}"


def waiting_option(b: dict) -> dict:
    """The board's Waiting on you status, which views adds."""
    option = pick(b["field"]["options"], WAITING[0])
    if not option:
        raise Fail(
            f"the board {b['title']} has no status {WAITING[0]}: board.py views adds it, "
            "keeping every item's status"
        )
    return option


def ask(
    repo: str, project: int | None, ref: str, body: str, said: list[str]
) -> list[str]:
    """Post a question for the user on an issue and move the issue to Waiting on you, so GitHub
    shows that it waits on them, as In Review shows a PR that does. show links the question.
    Everything is checked before the comment goes, and said gets each change as it's made."""
    if not body.strip():
        raise Fail("the question's body is empty")
    b = board(repo, project)
    option = waiting_option(b)
    node, kind, name = content(repo, ref)
    if kind != "Issue":
        raise Fail(
            f"{name} is a pull request; ask on the issue it closes, or in a review thread's "
            "reply, as only an issue waits on the user at Waiting on you"
        )
    said.append(comment(repo, ref, f"{body.rstrip()}\n\n{ASKED}"))
    try:
        set_status(b, node, name, option, said)
    except Fail as failed:
        raise Fail(
            f"{failed}. The question is posted: move the issue with board.py move "
            f"{shlex.quote(ref)} '{WAITING[0]}', and don't ask again"
        ) from None
    return said


ITEM_STATUS = """query($i:ID!){node(id:$i){... on Issue{projectItems(first:100){nodes{
  project{id} status:fieldValueByName(name:"Status"){... on ProjectV2ItemFieldSingleSelectValue{name}}}}}}}"""


def answered(
    repo: str, project: int | None, ref: str, status: str, said: list[str]
) -> list[str]:
    """Clear an issue's Waiting on you once the user has answered: move it to status, In Progress
    by default. An issue that isn't at Waiting on you stays where it is."""
    b = board(repo, project)
    option = status_option(b, status)
    if option["name"].casefold() == WAITING[0].casefold():
        raise Fail(f"answered moves an issue off {WAITING[0]}: give another status")
    node, kind, name = content(repo, ref)
    if kind != "Issue":
        raise Fail(f"{name} is a pull request; only an issue waits on you")
    found = graphql(ITEM_STATUS, i=node)["node"]["projectItems"]["nodes"]
    now = next(
        (
            ((i.get("status") or {}).get("name") or "")
            for i in filter(None, found)
            if (i.get("project") or {}).get("id") == b["id"]
        ),
        None,
    )
    if (now or "").casefold() != WAITING[0].casefold():
        where = f"at {now}" if now else "with no status" if now == "" else "off it"
        said.append(
            f"{name} isn't waiting on you on {b['title']}: it's {where}, so it stays"
        )
        return said
    set_status(b, node, name, option, said)
    return said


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


# What changed in a repo, as changes lists it: for each list, the connection, its arguments, the
# field it's ordered by, newest first, the time that puts an item on the list, and the fields to
# read. A PR's or issue's updatedAt is at or after the time it merged or closed, so ordering by it
# finds every one merged or closed since a time, and paging stops at the first older than that.
# Connections page through every item, where GitHub's search returns at most 1000.
CHANGES = (
    (
        "PRs merged",
        "pullRequests",
        "states:MERGED,orderBy:{field:UPDATED_AT,direction:DESC}",
        "updatedAt",
        "mergedAt",
        (
            "number title mergedAt updatedAt "
            "closingIssuesReferences(first:50){nodes{number title state repository{nameWithOwner}}}"
        ),
    ),
    (
        "PRs opened",
        "pullRequests",
        "orderBy:{field:CREATED_AT,direction:DESC}",
        "createdAt",
        "createdAt",
        "number title createdAt",
    ),
    (
        "Issues filed",
        "issues",
        "orderBy:{field:CREATED_AT,direction:DESC}",
        "createdAt",
        "createdAt",
        "number title createdAt",
    ),
    (
        "Issues closed",
        "issues",
        "states:CLOSED,orderBy:{field:UPDATED_AT,direction:DESC}",
        "updatedAt",
        "closedAt",
        "number title closedAt updatedAt stateReason",
    ),
)
# How changes marks an issue closed other than as completed.
CLOSED_AS = {"NOT_PLANNED": "not planned", "DUPLICATE": "duplicate"}
INSTANT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
LATEST = """query($id:ID!){node(id:$id){... on ProjectV2{
  createdAt statusUpdates(first:1,orderBy:{field:CREATED_AT,direction:DESC}){nodes{createdAt}}}}}"""


def now() -> str:
    """The time now, as GitHub gives times."""
    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def changed(repo: str, change: tuple, since: str) -> list[dict]:
    """The items on one of the CHANGES lists after since, oldest first. None is left out for
    being later than this machine's clock, which can run behind GitHub's: the next status update
    starts at the time GitHub gives this one, so an item left out would be in neither."""
    _, connection, arguments, order, at, fields = change
    owner, name = repo.split("/")
    query = (
        "query($owner:String!,$name:String!,$after:String){repository(owner:$owner,name:$name){"
        f"{connection}({arguments},first:100,after:$after){{pageInfo{{hasNextPage endCursor}} "
        f"nodes{{{fields}}}}}}}}}"
    )
    found, after = [], None
    while True:
        page = graphql(
            query, owner=owner, name=name, **({"after": after} if after else {})
        )["repository"][connection]
        nodes = list(filter(None, page["nodes"]))
        # GitHub gives each time as UTC in one format, so the strings sort as the times do.
        found += [n for n in nodes if since < (n[at] or "")]
        if not page["pageInfo"]["hasNextPage"] or any(n[order] <= since for n in nodes):
            return sorted(found, key=lambda n: n[at])
        after = page["pageInfo"]["endCursor"]


def changes(repo: str, project: int | None, since: str | None = None) -> str:
    """What changed in the repo since a time: the PRs merged with the issues each closed, the PRs
    opened, and the issues filed and closed. By default since the board's latest status update,
    or since the board was made when it has none. It only reads."""
    until = now()
    if since is None:
        latest = graphql(LATEST, id=board(repo, project)["id"])["node"]
        updates = latest["statusUpdates"]["nodes"]
        since, why = (
            (updates[0]["createdAt"], "the latest status update")
            if updates
            else (latest["createdAt"], "when the board was made")
        )
        since_said = f"{since} ({why})"
    elif INSTANT.fullmatch(since):
        since_said = since
    else:
        raise Fail(f"--since is a time such as 2026-12-10T23:34:59Z, not {since}")
    lists = [(change[0], changed(repo, change, since)) for change in CHANGES]
    if not any(found for _, found in lists):
        return f"Nothing changed since {since_said}."
    lines = [f"Changes since {since_said}, read at {until}:"]
    for heading, found in lists:
        if not found:
            continue
        lines.append(f"{heading}:")
        for n in found:
            mark = CLOSED_AS.get(n.get("stateReason") or "")
            lines.append(
                f"  #{n['number']} {n['title']}" + (f" ({mark})" if mark else "")
            )
            for issue in filter(
                None, (n.get("closingIssuesReferences") or {}).get("nodes", [])
            ):
                where = issue["repository"]["nameWithOwner"]
                ref = f"{named(repo, where, issue['number'])} {issue['title']}"
                # A PR merged into another branch than the default, or in a repo that doesn't
                # close issues that way, leaves the issue it links open.
                lines.append(
                    f"    links {ref}, still open"
                    if issue.get("state") == "OPEN"
                    else f"    closed {ref}"
                )
    return "\n".join(lines)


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


# The board's workflows init asks to have on. GitHub makes others, such as Auto-archive items, off.
# By the names GitHub gives them, as a board's workflows{nodes{name}} reads them.
WORKFLOWS = ("Item closed", "Pull request merged", "Auto-add sub-issues to project")


def workflows_off(page: dict) -> list[str]:
    """The WORKFLOWS a board, as ITEMS reads it, has off or doesn't list at all."""
    on = {w["name"] for w in page["workflows"]["nodes"] if w["enabled"]}
    return [name for name in WORKFLOWS if name not in on]


STATUS_OPTIONS = """query($f:ID!){node(id:$f){... on ProjectV2SingleSelectField{
  options{id name color description}}}}"""


def missing_statuses(b: dict) -> list[str]:
    """The names of the STATUSES the board's Status field lacks."""
    return [name for name, *_ in STATUSES if not pick(b["field"]["options"], name)]


def status_at(names: list[str], status: tuple) -> int:
    """Where a status of STATUSES goes among a Status field's options, by their names in lowercase:
    WAITING before Todo, or first; IN_REVIEW after In Progress, or before Done on a board with no
    In Progress, or last."""
    if status is WAITING:
        return names.index("todo") if "todo" in names else 0
    if "in progress" in names:
        return names.index("in progress") + 1
    return next((i for i, n in enumerate(names) if at_done(n)), len(names))


def add_statuses(b: dict, said: list[str]) -> None:
    """Give the board's Status field the STATUSES it lacks, each where status_at puts it, and say
    so in said. updateProjectV2Field replaces a field's options, so each option the field has goes
    back with its id, which keeps it and the items at it as they are. The options go as variables,
    as their names and descriptions are the board's."""
    options = graphql(STATUS_OPTIONS, f=b["field"]["id"])["node"]["options"]
    new = [
        {k: o[k] or "" for k in ("id", "name", "color", "description")} for o in options
    ]
    added = []
    for status in STATUSES:
        name, color, description = status
        if pick(new, name):
            continue
        at = status_at([o["name"].casefold() for o in new], status)
        new.insert(at, {"name": name, "color": color, "description": description})
        added.append(name)
    if not added:
        return
    try:
        # Not made again after a gateway error: if GitHub made it first, a second call would
        # give the new statuses new ids.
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
        # GitHub may have made them before the error. If the field can't be read to see, the
        # error stands, so main says to run views again.
        try:
            there = (graphql(STATUS_OPTIONS, f=b["field"]["id"])["node"] or {}).get(
                "options"
            ) or []
        except Fail:
            there = []
        if not all(pick(there, name) for name in added):
            raise
    for name in added:
        at = next(i for i, o in enumerate(new) if o["name"] == name)
        after = [o for o in new[at - 1 : at] if at and o["name"] not in added]
        before = [o for o in new[at + 1 : at + 2] if o["name"] not in added]
        where = " and ".join(o["name"] for o in after + before)
        if where:
            where = (
                ", between "
                if after and before
                else ", after "
                if after
                else ", before "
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
    add_statuses(b, said)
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
    content{__typename ... on Issue{number title state repository{nameWithOwner} id
      closedByPullRequestsReferences(first:100,includeClosedPrs:true){nodes{number mergedAt repository{nameWithOwner}}}
      timelineItems(last:1,itemTypes:[REOPENED_EVENT]){nodes{... on ReopenedEvent{createdAt}}}
      blockedBy(first:20){pageInfo{hasNextPage endCursor} nodes{number state repository{nameWithOwner}}}
      labels(first:20){nodes{name}}}
    ... on PullRequest{number title state repository{nameWithOwner} id} ... on DraftIssue{title}}}}}}}"""
)


QUESTIONS = "... on Issue{id comments(last:100){nodes{url body}}}"


def questions(ids: list[str]) -> dict[str, str]:
    """The URL of the latest question ask posted on each of these issues, by node id, among the
    issue's last 100 comments. An issue moved to Waiting on you by hand has none."""
    found = {}
    for issue in filter(None, nodes(ids, QUESTIONS) if ids else []):
        marked = [
            c["url"]
            for c in filter(None, issue["comments"]["nodes"])
            if ASKED in (c.get("body") or "")
        ]
        if marked:
            found[issue["id"]] = marked[-1]
    return found


def shown_bodies(ids: list[str]) -> dict[str, str]:
    """Issues' bodies as GitHub shows them, their bodyHTML, by node id. show asks for those of the
    open issues at In Review alone, as asking ITEMS for every item's slowed it by about 10%."""
    bodies = {}
    for start in range(0, len(ids), 50):
        batch = ids[start : start + 50]
        query = " ".join(
            f"i{n}:node(id:{json.dumps(id)}){{... on Issue{{bodyHTML}}}}"
            for n, id in enumerate(batch)
        )
        found = graphql("query{" + query + "}")
        for n, id in enumerate(batch):
            bodies[id] = (found.get(f"i{n}") or {}).get("bodyHTML") or ""
    return bodies


# The review threads of a PR, or of the open PRs that close an issue, and whether each is
# resolved, 100 at a time. An issue that more than 20 open PRs close is far from how a board's
# issues go, so show reads 20.
THREADS_OPEN = (
    "... on PullRequest{id state reviewThreads(first:100){pageInfo{hasNextPage endCursor} "
    "nodes{isResolved}}} "
    "... on Issue{closedByPullRequestsReferences(first:20){nodes{id state "
    "reviewThreads(first:100){pageInfo{hasNextPage endCursor} nodes{isResolved}}}}}"
)
MORE_THREADS = """query($id:ID!,$after:String!){node(id:$id){... on PullRequest{
  reviewThreads(first:100,after:$after){pageInfo{hasNextPage endCursor} nodes{isResolved}}}}}"""


def unresolved(pr: dict) -> int:
    """How many of an open PR's review threads, as THREADS_OPEN gives them, aren't resolved,
    reading the pages after the first. GitHub gives the oldest first, so the newest come after."""
    page = pr.get("reviewThreads") or {}
    count = 0
    while True:
        count += sum(not t["isResolved"] for t in page.get("nodes", []))
        if not (page.get("pageInfo") or {}).get("hasNextPage"):
            return count
        page = graphql(MORE_THREADS, id=pr["id"], after=page["pageInfo"]["endCursor"])[
            "node"
        ]["reviewThreads"]


def threads_left(ids: list[str]) -> dict[str, int]:
    """How many review threads aren't resolved on each open PR, or on the open PRs that close each
    issue, by node id. As Claude replies from the user's account, only a thread's resolved state
    tells one answered from one left to answer. show asks for those of the items at In Review
    alone, as for their bodies, and no thread's comments, which would cost GitHub's rate limit a
    hundred times as much."""
    left = {}
    for start in range(0, len(ids), 50):
        batch = ids[start : start + 50]
        query = " ".join(
            f"i{n}:node(id:{json.dumps(id)}){{{THREADS_OPEN}}}"
            for n, id in enumerate(batch)
        )
        found = graphql("query{" + query + "}")
        for n, id in enumerate(batch):
            node = found.get(f"i{n}") or {}
            prs = (node.get("closedByPullRequestsReferences") or {}).get("nodes")
            prs = [node] if prs is None else prs
            left[id] = sum(
                unresolved(pr) for pr in filter(None, prs) if pr.get("state") == "OPEN"
            )
    return left


def threads_said(count: int) -> str:
    return f"{count} unresolved review thread{'s' if count != 1 else ''}"


def one_line(text: str) -> str:
    """text with each character that isn't printable written out, such as a line break, U+2028 or
    a terminal's control code, so a file name with one in it can't print a line that looks like
    one of threads' own."""
    return "".join(
        c if c.isprintable() else c.encode("unicode_escape").decode("ascii")
        for c in text
    )


def author(comment: dict) -> str:
    return "@" + ((comment.get("author") or {}).get("login") or "ghost")


def by_user(comment: dict) -> bool:
    """Whether the user wrote a comment: gh's login did, or, when that's their agent's, theirs."""
    if agent_of():
        return author(comment).lower() == f"@{agent_of()}"
    return bool(comment.get("viewerDidAuthor"))


THREADS = """query($owner:String!,$name:String!,$number:Int!,$after:String){
  repository(owner:$owner,name:$name){pullRequest(number:$number){
  reviewThreads(first:100,after:$after){pageInfo{hasNextPage endCursor} nodes{
    id isResolved isOutdated path line
    comments(first:100){totalCount nodes{author{login} body viewerDidAuthor state}}}}}}}"""


def threads(repo: str, ref: str) -> str:
    """A PR's review threads not resolved yet, each with its file and line, its id for reply, and
    its comments, each by you, when the user wrote it, or by its author's login. A thread in the
    viewer's review not submitted yet, which only they see, is marked."""
    owner, name, number = parse(repo, ref)
    shown = named(repo, f"{owner}/{name}", number)
    found, after = [], None
    while True:
        pr = graphql(
            THREADS,
            owner=owner,
            name=name,
            number=number,
            **({"after": after} if after else {}),
        )["repository"]["pullRequest"]
        if not pr:
            raise Fail(f"{owner}/{name} has no PR #{number}")
        found += pr["reviewThreads"]["nodes"]
        if not pr["reviewThreads"]["pageInfo"]["hasNextPage"]:
            break
        after = pr["reviewThreads"]["pageInfo"]["endCursor"]
    left = [t for t in found if not t["isResolved"]]
    if not left:
        return f"{shown} has no unresolved review threads."
    lines = [f"{shown} has {threads_said(len(left))}:"]
    for n, t in enumerate(left, 1):
        said = t["comments"]["nodes"]
        where = one_line(t["path"]) + (f":{t['line']}" if t["line"] else "")
        marks = " (outdated)" if t["isOutdated"] else ""
        if said and not (by_user(said[0]) or said[0]["viewerDidAuthor"]):
            marks += f" (started by {author(said[0])})"
        if said and said[0].get("state") == "PENDING":
            marks += " (not submitted yet)"
        lines.append(f"{n}. {where}, thread {t['id']}{marks}")
        for c in said:
            text = [one_line(line) for line in (c["body"] or "").splitlines()] or [""]
            lines.append(f"   {'you' if by_user(c) else author(c)}: {text[0]}")
            lines += [f"     {line}" for line in text[1:]]
        more = t["comments"]["totalCount"] - len(said)
        if more > 0:
            lines.append(
                f"   …and {more} more comment{'s' if more != 1 else ''}, on the PR's page"
            )
    return "\n".join(lines)


THREAD = """query($t:ID!){node(id:$t){... on PullRequestReviewThread{
  isResolved path line first:comments(first:1){nodes{viewerDidAuthor author{login}}}
  pullRequest{number repository{nameWithOwner} reviews(first:1,states:PENDING){totalCount}}}}}"""


def thread_of(id: str) -> dict:
    """A review thread by its id, as threads gives it: where it is, whether it's resolved, who
    started it, and whether the viewer has a review not submitted yet on its PR."""
    try:
        found = graphql(THREAD, t=id)["node"]
    except Fail as failed:
        # GitHub's answer for an id it has no node for. Any other error, such as gh's login
        # running out, says what went wrong itself.
        if "Could not resolve to a node" not in str(failed):
            raise
        found = None
    if not found or "pullRequest" not in found:
        raise Fail(f"no review thread {id}: give one that board.py threads lists")
    return found


def reply(repo: str, id: str, found: dict, body: str, said: list[str]) -> str:
    """Reply on a PR's review thread, found by thread_of, and resolve it. A thread someone else
    started is refused: it's theirs to answer and resolve."""
    if not body.strip():
        raise Fail("the reply's body is empty")
    first = next(iter((found.get("first") or {}).get("nodes") or []), None) or {}
    if not (by_user(first) or first.get("viewerDidAuthor")):
        raise Fail(
            f"{id} was started by {author(first)}, not your account, so board.py doesn't reply "
            "there: it's theirs to answer and resolve"
        )
    where = found["pullRequest"]["repository"]["nameWithOwner"]
    number = found["pullRequest"]["number"]
    if found["pullRequest"]["reviews"]["totalCount"]:
        # A review not submitted yet shows only to its author, so it's by the login gh uses.
        whose, who = (
            (
                "the agent's own account",
                "Submit or discard it if you started it, or ask",
            )
            if agent_of()
            else ("the user's account", "Ask")
        )
        raise Fail(
            f"{whose} has a review on {named(repo, where, number)} not submitted yet: "
            "GitHub would add the reply to it, where no one else sees it, and the thread would "
            f"still be resolved. {who} the user to submit or discard it on the PR's page, then reply"
        )
    try:
        made = graphql(
            """mutation($t:ID!,$b:String!){addPullRequestReviewThreadReply(input:{
            pullRequestReviewThreadId:$t,body:$b}){comment{url}}}""",
            once=True,
            t=id,
            b=body,
        )
    except Unsure as unsure:
        raise Fail(
            f"the reply may have been posted: {unsure}. Look for it with board.py threads "
            f"{number} --repo {shlex.quote(where)} before you post it again"
        ) from None
    spot = one_line(found["path"]) + (f":{found['line']}" if found["line"] else "")
    said.append(
        f"Replied on {named(repo, where, number)}'s thread at {spot}: "
        + made["addPullRequestReviewThreadReply"]["comment"]["url"]
    )
    if found["isResolved"]:
        said.append("The thread was resolved already")
        return "\n".join(said)
    try:
        graphql(
            "mutation($t:ID!){resolveReviewThread(input:{threadId:$t}){thread{isResolved}}}",
            t=id,
        )
    except Fail as failed:
        raise Fail(
            f"the reply is posted, so don't reply again, but resolving the thread failed: "
            f"{failed}. Resolve it on the PR's page"
        ) from None
    said.append("Resolved the thread")
    return "\n".join(said)


def merged_prs(repo: str, issue: dict) -> list[str]:
    """The PRs linked to close an issue that merged since it was last reopened, as #N, or
    OWNER/NAME#N for one in another repo. GitHub closes the issue when such a PR merges into the
    default branch, unless the repo turned that off, so an open issue has them when one merged into
    another branch, was linked after it merged, or merged in such a repo. A PR that only mentions
    the issue isn't linked: it may be other work, such as the PR that filed the issue as a
    follow-up."""
    reopened = reopened_at(issue)
    prs = []
    for pr in filter(
        None, (issue["closedByPullRequestsReferences"] or {}).get("nodes", [])
    ):
        # GitHub gives each time as UTC in one format, so the strings sort as the times do.
        if pr["mergedAt"] and pr["mergedAt"] > reopened:
            prs.append(named(repo, pr["repository"]["nameWithOwner"], pr["number"]))
    return prs


# The PRs that cross-reference an issue, 100 at a time, with where each merged. Their bodies, which
# can be long, are asked for apart, for the PRs merged into another branch alone.
REF_PR = (
    "source{... on PullRequest{id number mergedAt baseRefName "
    "baseRepository{defaultBranchRef{name}} repository{nameWithOwner}}}"
)
CROSS_REFS = (
    "... on Issue{timelineItems(first:100,itemTypes:[CROSS_REFERENCED_EVENT]){"
    "pageInfo{hasNextPage endCursor} nodes{... on CrossReferencedEvent{"
    + REF_PR
    + "}}}}"
)
MORE_CROSS_REFS = (
    "query($i:ID!,$after:String!){node(id:$i){... on Issue{"
    "timelineItems(first:100,after:$after,itemTypes:[CROSS_REFERENCED_EVENT]){"
    "pageInfo{hasNextPage endCursor} nodes{... on CrossReferencedEvent{"
    + REF_PR
    + "}}}}}}"
)


def reopened_at(issue: dict) -> str:
    """When an issue was last reopened, as ITEMS gives it, or "" when it never was."""
    return max(
        (
            e["createdAt"]
            for e in filter(None, (issue["timelineItems"] or {}).get("nodes", []))
        ),
        default="",
    )


def branch_merges(repo: str, issues: list[dict]) -> dict[str, list[str]]:
    """The PRs into another branch than the default whose descriptions close each issue, on a line
    of its own that starts with a closing word, that merged since it was last reopened, by node
    id, as merged_prs names them. GitHub links an issue to no such PR, such as one stacked on
    another PR's branch, so it shows only among the issue's cross-references. A PR into the
    default branch is GitHub's to link, and the user may have unlinked it on purpose. show and
    sync ask for the open issues at In Progress and In Review alone."""
    merged = {}
    for start in range(0, len(issues), 50):
        batch = issues[start : start + 50]
        query = " ".join(
            f"i{n}:node(id:{json.dumps(issue['id'])}){{{CROSS_REFS}}}"
            for n, issue in enumerate(batch)
        )
        got = graphql("query{" + query + "}")
        for n, issue in enumerate(batch):
            page = (got.get(f"i{n}") or {}).get("timelineItems") or {}
            events = []
            while True:
                events += filter(None, page.get("nodes") or [])
                if not (page.get("pageInfo") or {}).get("hasNextPage"):
                    break
                page = graphql(
                    MORE_CROSS_REFS, i=issue["id"], after=page["pageInfo"]["endCursor"]
                )["node"]["timelineItems"]
            since = reopened_at(issue)
            merged[issue["id"]] = [
                pr
                for pr in (e.get("source") or {} for e in events)
                # GitHub gives each time as UTC in one format, so the strings sort as the
                # times do.
                if pr.get("mergedAt")
                and pr["mergedAt"] > since
                and pr["baseRefName"]
                != ((pr.get("baseRepository") or {}).get("defaultBranchRef") or {}).get(
                    "name"
                )
            ]
    # Then the bodies of those PRs alone, 50 at a time.
    ids = list(dict.fromkeys(pr["id"] for prs in merged.values() for pr in prs))
    bodies = {}
    for start in range(0, len(ids), 50):
        batch = ids[start : start + 50]
        got = graphql(
            "query{"
            + " ".join(
                f"p{n}:node(id:{json.dumps(id)}){{... on PullRequest{{body}}}}"
                for n, id in enumerate(batch)
            )
            + "}"
        )
        bodies |= {
            id: (got.get(f"p{n}") or {}).get("body") or "" for n, id in enumerate(batch)
        }
    found = {}
    for issue in issues:
        where = (issue.get("repository") or {}).get("nameWithOwner") or repo
        found[issue["id"]] = [
            named(repo, pr["repository"]["nameWithOwner"], pr["number"])
            for pr in merged.get(issue["id"], [])
            if closing_line(
                bodies[pr["id"]],
                pr["repository"]["nameWithOwner"],
                where,
                issue["number"],
            )
        ]
    return found


def active_issues(items: list[dict]) -> list[dict]:
    """The open issues among a board's items at In Progress or In Review."""
    found = []
    for item in items:
        c = (item or {}).get("content") or {}
        status = ((item or {}).get("status") or {}).get("name") or ""
        if (
            c.get("__typename") == "Issue"
            and c.get("state") == "OPEN"
            and c.get("id")
            and status.casefold() in ("in progress", IN_REVIEW[0].casefold())
        ):
            found.append(c)
    return found


# The repo's open issues, oldest first, with the boards each is on. An issue archived on a board
# is still among its projectItems.
OPEN_ISSUES = """query($owner:String!,$name:String!,$after:String){repository(owner:$owner,name:$name){
  issues(states:OPEN,first:100,after:$after,orderBy:{field:CREATED_AT,direction:ASC}){
  pageInfo{hasNextPage endCursor} nodes{id number title projectItems(first:100){nodes{project{id}}}
    closedByPullRequestsReferences(first:100){nodes{id state repository{nameWithOwner}}}}}}}"""


def issues_off_board(repo: str, board_id: str) -> list[dict]:
    """The repo's open issues that aren't on the board, oldest first. The API can't turn on a
    board's auto-add workflow, so an issue filed on GitHub's site, by a bot or with gh issue create
    stays off the board until something puts it there."""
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
                missing.append(issue)
        if not issues["pageInfo"]["hasNextPage"]:
            return missing
        after = issues["pageInfo"]["endCursor"]


def waits_off_board(
    pr: dict, board_id: str, open_issues: set[str], shown: set[str]
) -> bool:
    """Whether one of the repo's open PRs waits for review with no place on the board, which sync
    puts on it at In Review: it isn't a draft, isn't on the board, and GitHub links it to none of
    open_issues, the open issues on the board and the repo's off it, so it shows in no issue's
    row. GitHub links only a PR into the default branch, so one into another branch waits on its
    own. shown: the node ids of the PRs among the board's items."""
    linked = any(i["id"] in open_issues for i in filter(None, pr["closes"]["nodes"]))
    # The board is among an archived item's PR's boards, but not among its items.
    placed = pr["id"] in shown or any(
        ((i or {}).get("project") or {}).get("id") == board_id
        for i in (pr["projectItems"] or {}).get("nodes", [])
    )
    return not (linked or pr["isDraft"] or placed)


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
        if not theirs or agent_in(repo):
            raise  # to an agent, it says there may be a board it can't write to
        return f"No board is linked to {repo}."
    items, after, page = [], None, None
    while True:
        page = graphql(ITEMS, id=b["id"], **({"after": after} if after else {}))["node"]
        items += page["items"]["nodes"]
        if not page["items"]["pageInfo"]["hasNextPage"]:
            break
        after = page["items"]["pageInfo"]["endCursor"]
    milestones = open_milestones(repo)
    # The bodies of the open issues at In Review, as GitHub shows them, to count their criteria.
    in_review = []
    for item in items:
        c = item["content"] or {}
        status = (item["status"] or {}).get("name") or ""
        if (
            c.get("__typename") == "Issue"
            and c.get("state") == "OPEN"
            and c.get("id")
            and status.casefold() == IN_REVIEW[0].casefold()
        ):
            in_review.append(c["id"])
    reviewing = shown_bodies(in_review)
    # The open issues at In Progress and In Review, whose PRs into another branch may have merged.
    branched = branch_merges(repo, active_issues(items))
    # The open PRs at In Review, and the issues there, whose review threads are left to answer.
    in_review_prs = [
        (item["content"] or {}).get("id")
        for item in items
        if (item["content"] or {}).get("__typename") == "PullRequest"
        and (item["content"] or {}).get("state") == "OPEN"
        and (item["content"] or {}).get("id")
        and ((item["status"] or {}).get("name") or "").casefold()
        == IN_REVIEW[0].casefold()
    ]
    answering = threads_left(in_review + in_review_prs)
    # The questions asked on the open issues that wait on the user's answer.
    asked = questions(
        [
            (item["content"] or {})["id"]
            for item in items
            if (item["content"] or {}).get("__typename") == "Issue"
            and (item["content"] or {}).get("state") == "OPEN"
            and (item["content"] or {}).get("id")
            and ((item["status"] or {}).get("name") or "").casefold()
            == WAITING[0].casefold()
        ]
    )

    lines = [f"{b['title']} (board {b['number']}, linked to {repo}): {b['url']}"]
    # How the board is set up is its owner's choice, so it's out of step only on the user's own.
    off = workflows_off(page)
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
    # The statuses views gives a board: for an issue that waits on the user's answer, and for one
    # whose PR waits for review.
    lacking = missing_statuses(b)
    if lacking and not theirs:
        lines.append("Statuses missing: " + ", ".join(lacking))
    # The labels are the repo's to choose too, so only the user's own are out of step.
    if not theirs:
        # A nudge, so a failed read of the labels leaves the line out rather than the board.
        try:
            setup = labels_said(plan_labels(repo))
        except Fail:
            setup = ""
        if setup:
            lines.append("Labels to set up: " + setup)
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
            # An issue in review with criteria left to tick, which the user checks before it merges.
            if status.casefold() == IN_REVIEW[0].casefold():
                shows, kind = rendered(reviewing.get(c.get("id"), ""))
                boxes = [ticked for ticked, listed_ in shows if listed_]
                if kind == "unclear":
                    label += " (criteria not under a heading)"
                elif sum(boxes) < len(boxes):
                    label += f" ({sum(boxes)} of {len(boxes)} ticked)"
            merged = list(
                dict.fromkeys(merged_prs(repo, c) + branched.get(c.get("id"), []))
            )
            if merged:
                label += f" ({'PR' if len(merged) == 1 else 'PRs'} {', '.join(merged)} merged)"
        # An open issue an open issue blocks, by GitHub's blocked-by links, can't start yet.
        blockers = (
            [
                named(repo, b["repository"]["nameWithOwner"], b["number"])
                for b in blocked_by(c["id"], c["blockedBy"])
                if b["state"] == "OPEN"
            ]
            if not closed and c.get("__typename") == "Issue" and c.get("blockedBy")
            else []
        )
        if blockers:
            label += f" (blocked by {', '.join(blockers)})"
        # An open issue of the user's own repo says its commit type in a label, as file gives it.
        if (
            not theirs
            and not closed
            and c.get("__typename") == "Issue"
            and where.casefold() == repo.casefold()
            and "labels" in c
            and not types_of(c)
        ):
            label += " (no type label)"
        # The question an issue that waits on the user asks them, as ask posted it.
        if not closed and asked.get(c.get("id")):
            label += f" (question: {asked[c['id']]})"
        # The review threads left to answer on an item in review, which the user left on its PR.
        if not closed and answering.get(c.get("id")):
            label += f" ({threads_said(answering[c['id']])})"
        # On a board with priorities: in the order of the field's options (P0 first on the field
        # priority makes), then items with none, then closed items waiting to move to Done. Blocked
        # issues come after those that can start, so the first item in Todo is the one to start
        # next. A board without priorities keeps its own order otherwise, as sorted keeps the
        # board's order among items of the same rank.
        rank = (
            2 if closed and levels else 1 if blockers else 0,
            levels.index(level) if level in levels else len(levels),
        )
        by_status[status].append((rank, label))
    # What waits on the user's answer comes first, wherever the board puts its status.
    order = [o["name"] for o in b["field"]["options"]] + ["No status"]
    for status in sorted(
        by_status,
        key=lambda s: (
            s.casefold() != WAITING[0].casefold(),
            order.index(s) if s in order else len(order),
        ),
    ):
        lines.append(f"{status}:")
        lines += [
            f"  {label}" for _, label in sorted(by_status[status], key=lambda x: x[0])
        ]
    # Which issues and PRs go on a board is its owner's choice, so they're missing only from the
    # user's own: its open issues off the board, and its open PRs that wait for review there, as
    # sync would put them on it.
    missing = []
    if not theirs:
        loose = issues_off_board(repo, b["id"])
        contents = [item["content"] or {} for item in items]
        open_issues = {i["id"] for i in loose} | {
            c["id"]
            for c in contents
            if c.get("__typename") == "Issue"
            and c.get("state") == "OPEN"
            and c.get("id")
        }
        shown = {c.get("id") for c in contents if c.get("__typename") == "PullRequest"}
        missing = [f"#{i['number']} {i['title']}" for i in loose] + [
            f"PR #{pr['number']} {pr['title']}"
            for pr in open_prs(repo)
            if waits_off_board(pr, b["id"], open_issues, shown)
        ]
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


# The board's items, with what sync needs to settle each one's status.
SYNC_ITEMS = """query($id:ID!,$after:String){node(id:$id){... on ProjectV2{
  items(first:100,after:$after){pageInfo{hasNextPage endCursor} nodes{
    status:fieldValueByName(name:"Status"){... on ProjectV2ItemFieldSingleSelectValue{name}}
    content{__typename ... on Issue{number title state repository{nameWithOwner} id
      closedByPullRequestsReferences(first:100,includeClosedPrs:true){nodes{id number mergedAt state repository{nameWithOwner}}}
      timelineItems(last:1,itemTypes:[REOPENED_EVENT]){nodes{... on ReopenedEvent{createdAt}}}
      labels(first:20){nodes{name}}}
    ... on PullRequest{number title state repository{nameWithOwner} id}}}}}}}"""

# The repo's open PRs with the issues GitHub says each closes, and those of them linked by hand,
# in the PR's Development box rather than by its description, and the branch each merges into.
OPEN_PRS = """query($owner:String!,$name:String!,$after:String){repository(owner:$owner,name:$name){
  defaultBranchRef{name}
  pullRequests(states:OPEN,first:50,after:$after){pageInfo{hasNextPage endCursor} nodes{
    id number title isDraft createdAt body baseRefName projectItems(first:100){nodes{project{id}}}
    labels(first:20){nodes{name}}
    closes:closingIssuesReferences(first:50){pageInfo{hasNextPage endCursor}
      nodes{id number title state closedAt repository{nameWithOwner} labels(first:20){nodes{name}}}}
    byHand:closingIssuesReferences(first:50,userLinkedOnly:true){pageInfo{hasNextPage endCursor}
      nodes{id}}}}}}"""
# The issues an open PR closes past those OPEN_PRS gives, all or those linked by hand, 100 at a
# time.
MORE_CLOSES = """query($id:ID!,$after:String!){node(id:$id){... on PullRequest{
  closingIssuesReferences(first:100,after:$after%s){pageInfo{hasNextPage endCursor} nodes{%s}}}}}"""
CLOSES_FIELDS = {
    "closes": (
        "",
        "id number title state closedAt repository{nameWithOwner} labels(first:20){nodes{name}}",
    ),
    "byHand": (",userLinkedOnly:true", "id"),
}

# GitHub's closing words. One before an issue's reference anywhere in a PR's description links the
# issue, so the PR closes it when it merges into the default branch.
CLOSING = r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)"
# What can come before a line's first word: indentation, a quote, a heading's #s, a list marker, a
# task list's box, a table's | or bold.
LEAD = re.compile(
    r"(?:\s|>|#{1,6}(?=\s)|[-*+](?=\s)|\d+[.)](?=\s)|\[[ xX]\]|\||\*\*|__)*"
)


def open_prs(repo: str) -> list[dict]:
    """The repo's open PRs, each with into_default: whether it merges into the default branch."""
    owner, name = repo.split("/")
    prs, after = [], None
    while True:
        found = graphql(
            OPEN_PRS, owner=owner, name=name, **({"after": after} if after else {})
        )["repository"]
        default = (found["defaultBranchRef"] or {}).get("name")
        page = found["pullRequests"]
        prs += [
            pr | {"into_default": pr["baseRefName"] == default}
            for pr in filter(None, page["nodes"])
        ]
        if not page["pageInfo"]["hasNextPage"]:
            # A PR lists the first 50 issues it closes, so read the rest.
            for pr in prs:
                for key, (args, fields) in CLOSES_FIELDS.items():
                    got = pr[key]
                    while (got.get("pageInfo") or {}).get("hasNextPage"):
                        got = graphql(
                            MORE_CLOSES % (args, fields),
                            id=pr["id"],
                            after=got["pageInfo"]["endCursor"],
                        )["node"]["closingIssuesReferences"]
                        pr[key]["nodes"] += got["nodes"]
            return prs
        after = page["pageInfo"]["endCursor"]


# An issue after a closing word: by its URL, as OWNER/NAME#N, or as #N in the PR's own repo. Its
# number has at most 9 digits, as Python refuses to read more than 4300 as a number.
CLOSES = re.compile(
    rf"\b{CLOSING}:?\s+(?:https://github\.com/([\w.-]+)/([\w.-]+)/issues/(\d{{1,9}})"
    r"|([\w.-]+)/([\w.-]+)#(\d{1,9})|#(\d{1,9}))(?!\w)",
    re.IGNORECASE,
)


def closing_refs(body: str, repo: str) -> list[tuple[str, int]]:
    """The issues a PR's description in repo names after a closing word on lines of their own that
    start with one, as in `Closes #275` or `- Fixes o/other#3`, each as (OWNER/NAME, number). A
    line in fenced code or an HTML comment names none, as GitHub shows it as no text."""
    refs = []
    for _, line in shown_lines(body):
        line = line.rstrip("\r")
        text = line[LEAD.match(line).end() :]
        if not re.match(rf"{CLOSING}\b", text, re.IGNORECASE):
            continue
        for m in CLOSES.finditer(text):
            if m[3]:
                refs.append((f"{m[1]}/{m[2]}", int(m[3])))
            elif m[6]:
                refs.append((f"{m[4]}/{m[5]}", int(m[6])))
            else:
                refs.append((repo, int(m[7])))
    return refs


def closing_line(body: str, repo: str, where: str, number: int) -> bool:
    """Whether a PR's description in repo names issue number of where on a line of its own that
    starts with a closing word, as in `Closes #275` or `- Fixes o/other#3`."""
    return any(
        w.casefold() == where.casefold() and n == number
        for w, n in closing_refs(body, repo)
    )


# What sync reads of an open PR in another repo that GitHub links to an issue on the board, and
# of such an issue, the PRs linked to it in its Development box.
OTHER_PR = (
    "... on PullRequest{id number isDraft createdAt body repository{nameWithOwner}}"
)
HAND_LINKS = "... on Issue{closedByPullRequestsReferences(first:100,userLinkedOnly:true){nodes{id}}}"


def nodes(ids: list[str], fragment: str) -> list[dict | None]:
    """The nodes with these ids, 50 at a time, each as fragment reads it."""
    found = []
    for start in range(0, len(ids), 50):
        batch = ids[start : start + 50]
        got = graphql(
            "query{"
            + " ".join(
                f"n{n}:node(id:{json.dumps(id)}){{{fragment}}}"
                for n, id in enumerate(batch)
            )
            + "}"
        )
        found += [got.get(f"n{n}") for n in range(len(batch))]
    return found


def prs_elsewhere(repo: str, issues: list[dict]) -> list[dict]:
    """The open PRs in other repos that GitHub links to these open issues, each as open_prs gives
    a PR, for mislinked: closes holds the issues among these it closes, and byHand those linked
    in its Development box. Both come from the issues' side, which lists the PRs linked to each,
    as a PR lists only the first 50 issues it closes. GitHub links only a PR into its repo's
    default branch, so these are all the issues such a PR closes."""
    closes = defaultdict(list)
    for issue in issues:
        for pr in filter(
            None, (issue.get("closedByPullRequestsReferences") or {}).get("nodes", [])
        ):
            if (
                pr.get("state") == "OPEN"
                and pr["repository"]["nameWithOwner"].casefold() != repo.casefold()
            ):
                closes[pr["id"]].append(issue)
    linked = list({i["id"]: i for each in closes.values() for i in each}.values())
    by_hand = defaultdict(set)
    for issue, got in zip(linked, nodes([i["id"] for i in linked], HAND_LINKS)):
        for pr in filter(
            None,
            ((got or {}).get("closedByPullRequestsReferences") or {}).get("nodes", []),
        ):
            by_hand[pr["id"]].add(issue["id"])
    return [
        pr
        | {
            "closes": {
                "nodes": [
                    {
                        "id": i["id"],
                        "number": i["number"],
                        "title": i["title"],
                        "state": "OPEN",
                        "closedAt": None,
                        "repository": {
                            "nameWithOwner": (i.get("repository") or {}).get(
                                "nameWithOwner"
                            )
                            or repo
                        },
                    }
                    for i in closes[pr["id"]]
                ]
            },
            "byHand": {"nodes": [{"id": i} for i in by_hand[pr["id"]]]},
        }
        for pr in filter(None, nodes(list(closes), OTHER_PR))
    ]


def mislinked(repo: str, pr: dict) -> dict[str, str]:
    """The issues an open PR closes by mistake, by node id, each with why: one its description
    links in a sentence rather than on a line of its own, such as a status update it quotes, or one
    closed before the PR opened. The board's Pull request linked to issue workflow moves such an
    issue, and the merge closes it. The PR may be in another repo than the board's, which names
    issues from its own."""
    by_hand = {i["id"] for i in filter(None, pr["byHand"]["nodes"])}
    home = (pr.get("repository") or {}).get("nameWithOwner") or repo
    wrong = {}
    for issue in filter(None, pr["closes"]["nodes"]):
        where = issue["repository"]["nameWithOwner"]
        # Named as the PR's description would name it.
        ref = named(home, where, issue["number"])
        pr_ref = named(repo, home, pr["number"])
        # GitHub gives each time as UTC in one format, so the strings sort as the times do.
        if issue["state"] == "CLOSED" and (issue["closedAt"] or "") < pr["createdAt"]:
            wrong[issue["id"]] = (
                f"PR {pr_ref} would close {ref} {issue['title']}, which was closed "
                f"before the PR opened. Reword the PR's description so no closing word comes "
                f"before {ref}"
            )
        elif issue["id"] not in by_hand and not closing_line(
            pr["body"] or "", home, where, issue["number"]
        ):
            wrong[issue["id"]] = (
                f"PR {pr_ref} would close {ref} {issue['title']}, which its description "
                f"links in a sentence. If the PR finishes it, put Closes {ref} on a line of its "
                f"own; if not, reword the description so no closing word comes before {ref}"
            )
    return wrong


def sync(
    repo: str, project: int | None, said: list[str] | None = None, label: bool = True
) -> list[str]:
    """Move each item whose status GitHub's own state settles: a closed issue or a merged or
    closed PR to Done, an open issue that an open PR closes to In Review, the repo's open issues
    off the board onto it, and the repo's open PRs that wait for review and close no open issue
    on it onto it at In Review. Every move is found before any is made. Then name what needs a
    decision, and the PRs whose descriptions link an issue by mistake.

    A PR GitHub links to an open issue on the board shows in the issue's row, so sync leaves it
    off the board. An open PR on the board is where the user put it. GitHub links an issue to a PR
    only when the PR merges into the default branch, so for a PR into another branch, such as one
    stacked on another PR's branch, the issues it closes are those its description names on lines
    that start with a closing word.

    label: give each of the repo's open PRs the type labels of the issues it closes that it
    lacks, so a PR says its type as its issue does. Only in the user's own repos, whose labels
    are theirs to set."""
    said = [] if said is None else said
    b = board(repo, project)
    options = b["field"]["options"]
    review = pick(options, IN_REVIEW[0])

    items, after = [], None
    while True:
        page = graphql(SYNC_ITEMS, id=b["id"], **({"after": after} if after else {}))[
            "node"
        ]["items"]
        items += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    off = issues_off_board(repo, b["id"])
    # The open issues on the board, and the repo's off it, which sync puts on it, by repo and
    # number.
    known = {(repo.casefold(), i["number"]): i["id"] for i in off}
    for item in items:
        c = (item or {}).get("content") or {}
        if c.get("__typename") == "Issue" and c.get("state") == "OPEN":
            where = (c.get("repository") or {}).get("nameWithOwner") or repo
            known[(where.casefold(), c["number"])] = c["id"]
    on_board = set(known.values())
    # The type labels of each issue of the repo's on the board, by node id, for the PRs that close
    # it. An issue in another repo is left out, as the PR's repo may not have its labels.
    types = {
        c["id"]: types_of(c)
        for c in (((i or {}).get("content") or {}) for i in items)
        if c.get("__typename") == "Issue"
        and c.get("id")
        and ((c.get("repository") or {}).get("nameWithOwner") or repo).casefold()
        == repo.casefold()
    }
    shown = {
        ((i or {}).get("content") or {}).get("id")
        for i in items
        if ((i or {}).get("content") or {}).get("__typename") == "PullRequest"
    }

    # The open issues each open PR closes, by node id, with the PRs' numbers: those that aren't
    # drafts in closing, and drafts in drafted. waits: the open PRs off the board that aren't
    # drafts and that GitHub links to no open issue on it, so they show in no issue's row.
    closing, drafted, reword, waits = defaultdict(list), defaultdict(list), [], []
    # The open PRs to give type labels, each with the labels it lacks.
    to_label = []
    for pr in open_prs(repo):
        wrong = mislinked(repo, pr)
        reword += wrong.values()
        for issue in filter(None, pr["closes"]["nodes"]):
            if (
                "labels" in issue
                and issue["repository"]["nameWithOwner"].casefold() == repo.casefold()
            ):
                types.setdefault(issue["id"], types_of(issue))
        # An issue it links by mistake counts, as GitHub shows the PR in its row.
        linked = [
            i["id"] for i in filter(None, pr["closes"]["nodes"]) if i["id"] in on_board
        ]
        named_ = [
            known[(w.casefold(), n)]
            for w, n in (
                [] if pr["into_default"] else closing_refs(pr["body"] or "", repo)
            )
            if (w.casefold(), n) in known
        ]
        ids = list(dict.fromkeys([i for i in linked if i not in wrong] + named_))
        for id in ids:
            (drafted if pr["isDraft"] else closing)[id].append(f"#{pr['number']}")
        # The type labels of the issues it closes in its own repo, which has those labels.
        has = {n.casefold() for n in types_of(pr)}
        lacks = list(
            dict.fromkeys(
                name
                for id in ids
                for name in types.get(id, [])
                if name.casefold() not in has
            )
        )
        if label and lacks:
            to_label.append((pr["number"], lacks))
        if waits_off_board(pr, b["id"], on_board, shown):
            waits.append(pr)

    # The open PRs in other repos that close an open issue on the board or off it, which open_prs,
    # reading the board's repo alone, doesn't see.
    open_issues = [
        c
        for c in (((i or {}).get("content") or {}) for i in items)
        if c.get("__typename") == "Issue" and c.get("state") == "OPEN"
    ] + off
    for pr in prs_elsewhere(repo, open_issues):
        wrong = mislinked(repo, pr)
        reword += wrong.values()
        for issue in pr["closes"]["nodes"]:
            if issue["id"] not in wrong:
                (drafted if pr["isDraft"] else closing)[issue["id"]].append(
                    named(repo, pr["repository"]["nameWithOwner"], pr["number"])
                )

    def waiting(label: str, status: str | None, prs: list[str]) -> dict | None:
        """Where an open issue that open PRs close goes: In Review. On a board without it, an
        issue with no status goes to In Progress, and one with a status stays, said in decide."""
        if review:
            return review
        if not status:
            return status_option(b, "In Progress")
        decide.append(
            f"{label}: {'PR' if len(prs) == 1 else 'PRs'} {', '.join(prs)} "
            f"{'closes' if len(prs) == 1 else 'close'} it, but the board has no "
            f"{IN_REVIEW[0]} status, so it stays at {status}. board.py views adds {IN_REVIEW[0]}"
        )
        return None

    moves, decide = [], []
    # The open issues at In Progress and In Review, whose PRs into another branch may have merged.
    branched = branch_merges(repo, active_issues(items))
    for item in items:
        c = (item or {}).get("content") or {}
        if c.get("__typename") not in ("Issue", "PullRequest"):
            continue
        status = (item["status"] or {}).get("name")
        where = (c.get("repository") or {}).get("nameWithOwner") or repo
        ref = named(repo, where, c["number"])
        label = f"{ref} {c['title']}"
        if c["state"] in ("CLOSED", "MERGED"):
            if not at_done(status):
                moves.append((c["id"], ref, status_option(b, "Done")))
            continue
        # An open PR's status is the user's call.
        if c["__typename"] != "Issue":
            continue
        if at_done(status):
            decide.append(
                f"{label}: open, but at Done. Move it to Todo if work is left, or close it"
            )
            continue
        active = (status or "").casefold() in ("in progress", IN_REVIEW[0].casefold())
        merged = (
            list(dict.fromkeys(merged_prs(repo, c) + branched.get(c["id"], [])))
            if active
            else []
        )
        if merged:
            # gh takes the PR's repo with --repo: the board's for #5, as sync may run in
            # another folder, and o/other for o/other#5.
            pr_repo, _, pr_number = merged[0].rpartition("#")
            decide.append(
                f"{label}: open at {status}, but {'PR' if len(merged) == 1 else 'PRs'} "
                f"{', '.join(merged)} merged. Check where with gh pr view {pr_number} "
                f"--repo {pr_repo or repo} --json baseRefName, and close it once the work is "
                "on the default branch"
            )
            continue
        prs = closing.get(c["id"])
        if prs and (status or "").casefold() in ("", "todo", "in progress"):
            option = waiting(label, status, prs)
            if option:
                moves.append((c["id"], ref, option))
        elif not status:
            moves.append((c["id"], ref, status_option(b, "Todo")))
        elif drafted.get(c["id"]) and status.casefold() in ("todo", "in progress"):
            drafts = drafted[c["id"]]
            decide.append(
                f"{label}: {'PR' if len(drafts) == 1 else 'PRs'} {', '.join(drafts)} "
                + (
                    "closes it, but it's a draft"
                    if len(drafts) == 1
                    else "close it, but they're drafts"
                )
                + f", so it stays at {status}. Run sync again once the PR is ready for review"
            )
    for issue in off:
        ref = f"#{issue['number']}"
        prs = closing.get(issue["id"])
        option = (
            waiting(f"{ref} {issue['title']}", None, prs)
            if prs
            else status_option(b, "Todo")
        )
        moves.append((issue["id"], ref, option))
    for pr in waits:
        moves.append((pr["id"], f"#{pr['number']}", waiting("", None, [])))

    for node, ref, option in moves:
        set_status(b, node, ref, option, said)
    for number, names in to_label:
        # A PR that merged or closed since sync read it can't be labeled, which stops no move.
        try:
            rest(f"repos/{repo}/issues/{number}/labels", {"labels": names}, "POST")
        except Fail as failed:
            said.append(f"Couldn't label PR #{number} {', '.join(names)}: {failed}")
            continue
        said.append(
            f"Labeled PR #{number} {', '.join(names)}, as the issue it closes is"
        )
    lines = list(said) or ["Nothing to move."]
    if decide:
        lines += ["Left for you to decide:", *(f"  {line}" for line in decide)]
    if reword:
        lines += ["PR descriptions to reword:", *(f"  {line}" for line in reword)]
    return lines


def milestone_done(m: dict) -> bool:
    """Whether a milestone, as GitHub's REST API gives it, has issues or PRs and none of them
    open. GitHub leaves it open after its last one closes."""
    return m["open_issues"] == 0 and m["closed_issues"] > 0


def milestones_of(repo: str, state: str) -> list[dict]:
    """The repo's milestones in a state, open, closed or all, every page of them."""
    found, page = [], 1
    while True:
        batch = json.loads(
            gh(
                "api",
                f"repos/{repo}/milestones?state={state}&per_page=100&page={page}",
            )
        )
        found += batch
        if len(batch) < 100:
            return found
        page += 1


def open_milestones(repo: str) -> list[dict]:
    return milestones_of(repo, "open")


def titled(milestones: list[dict], title: str, which: str) -> dict | None:
    """The open milestone with that title, the exact one or else the one in another case, or
    None. which ends what it says when several have it in another case, such as "to close"."""
    found = [m for m in milestones if m["title"] == title] or [
        m for m in milestones if m["title"].casefold() == title.casefold()
    ]
    if len(found) > 1:
        raise Fail(
            f"several open milestones are titled {title!r} in some case: "
            + ", ".join(m["title"] for m in found)
            + f". Give the one {which} exactly"
        )
    return found[0] if found else None


def no_milestone(repo: str, milestones: list[dict], title: str) -> str:
    return f"{repo} has no open milestone titled {title!r}; it has " + (
        ", ".join(m["title"] for m in milestones) or "none"
    )


def close_milestone(repo: str, title: str) -> str:
    """Close the repo's open milestone with that title, the exact one or else the one in another
    case, once it's done: it has issues or PRs, as GitHub counts them, and none open."""
    milestones = open_milestones(repo)
    title = title.strip()
    m = titled(milestones, title, "to close")
    if not m:
        raise Fail(no_milestone(repo, milestones, title))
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


# The closed milestones that milestones lists: enough to show how the repo names them.
CLOSED_LISTED = 10
# How much of a milestone's description milestones shows.
DESCRIPTION_SHOWN = 300


def milestones(repo: str, theirs: str | None = None) -> str:
    """The repo's milestones, the open ones and then the closed ones, last closed first, each
    with its due date and description, so a new one can be made the way they are. theirs, from
    not_mine: the repo isn't the user's, so its descriptions are left out. new-milestone makes
    none there to write like them, so they'd only hand Claude long text its maintainers wrote,
    with no prompt. Titles stay, as show gives them: milestone takes one by its title."""
    found = milestones_of(repo, "all")
    lines = []
    for state in ("open", "closed"):
        listed = [m for m in found if m["state"] == state]
        if state == "closed":
            listed.sort(key=lambda m: m.get("closed_at") or "", reverse=True)
        lines.append(f"{state.capitalize()} milestones:" + ("" if listed else " none"))
        for m in listed[: CLOSED_LISTED if state == "closed" else None]:
            about = f"{m['closed_issues']} of {m['open_issues'] + m['closed_issues']} closed"
            if m.get("due_on"):
                about += f", due {m['due_on'][:10]}"
            if state == "closed" and m.get("closed_at"):
                about += f", closed {m['closed_at'][:10]}"
            # On one line, and cut where a long one would crowd out the rest.
            goal = "" if theirs else " ".join((m.get("description") or "").split())
            if len(goal) > DESCRIPTION_SHOWN:
                goal = goal[:DESCRIPTION_SHOWN].rstrip() + "…"
            lines.append(f"  {m['title']} ({about})" + (f": {goal}" if goal else ""))
        if state == "closed" and len(listed) > CLOSED_LISTED:
            lines.append(f"  and {len(listed) - CLOSED_LISTED} closed before those")
    return "\n".join(lines)


def milestone_for(repo: str, title: str) -> dict:
    """The open milestone an item goes in, by its title. file and milestone make none, so a
    mistyped title can't make one: new-milestone does, with a description."""
    milestones = open_milestones(repo)
    title = title.strip()
    m = titled(milestones, title, "you mean")
    if m:
        return m
    have = ", ".join(m["title"] for m in milestones) or "none"
    # new-milestone refuses a closed milestone's title, so it isn't the way out of this one.
    closed = same_title(milestones_of(repo, "closed"), title)
    if closed:
        raise Fail(
            f"the milestone {closed['title']} is closed: {closed['html_url']}. Reopen it on "
            f"GitHub first, or give an open one: {repo} has {have}"
        )
    raise Fail(
        no_milestone(repo, milestones, title)
        + (". Give one of those, or make" if milestones else ". Make")
        + " it first with board.py new-milestone"
    )


# An issue or PR, with the milestone it's in.
MILESTONE_OF = """query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){
  issueOrPullRequest(number:$number){__typename ... on Issue{id milestone{title}}
  ... on PullRequest{id milestone{title}}}}}"""


def in_milestone(
    repo: str, refs: list[str], title: str, said: list[str] | None = None
) -> list[str]:
    """Put issues and PRs in the repo's open milestone with that title, saying which milestone
    each one left. Each is found before any changes, so a bad one changes none. said, when
    given, gets each change as it's made, as in views."""
    said = [] if said is None else said
    m = milestone_for(repo, title)
    # By node id, so an item given twice, by number and by URL, is set once.
    found = {}
    for ref in refs:
        owner, name, number = parse(repo, ref)
        where = f"{owner}/{name}"
        if where.casefold() != repo.casefold():
            raise Fail(
                f"{named(repo, where, number)} is in {where}, and the milestone {m['title']} "
                f"is {repo}'s: a milestone holds only its own repo's issues and PRs"
            )
        item = graphql(MILESTONE_OF, owner=owner, name=name, number=number)[
            "repository"
        ]["issueOrPullRequest"]
        if not item:
            raise Fail(f"{where} has no issue or PR #{number}")
        was = (item.get("milestone") or {}).get("title")
        found[item["id"]] = (number, named(repo, where, number), was)
    for number, shown, was in found.values():
        # A repo's milestones each have their own title.
        if was == m["title"]:
            said.append(f"{shown} was in the milestone {m['title']} already")
            continue
        # Setting it again sets it to the same, so the call is made again after an error.
        changed = json.loads(
            gh(
                "api",
                "-X",
                "PATCH",
                f"repos/{repo}/issues/{number}",
                "-F",
                f"milestone={m['number']}",
            )
        )
        # GitHub answers 200 and leaves the milestone as it was for someone who can't set it.
        if (changed.get("milestone") or {}).get("number") != m["number"]:
            raise Fail(
                f"GitHub left {shown} out of the milestone {m['title']}, "
                f"as you can't set milestones in {repo}"
            )
        said.append(
            f"{shown} is in the milestone {m['title']}"
            + (f", moved from {was}" if was else "")
        )
    return said


DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def same_title(milestones: list[dict], title: str) -> dict | None:
    """The milestone with that title, the exact one first, or else one in another case."""
    return next((m for m in milestones if m["title"] == title), None) or next(
        (m for m in milestones if m["title"].casefold() == title.casefold()), None
    )


def check_day(due: str) -> None:
    try:
        if not DAY.fullmatch(due):
            raise ValueError(due)
        datetime.date.fromisoformat(due)
    except ValueError:
        raise Fail(
            f"a due date is a day as YYYY-MM-DD, such as 2027-01-31, not {due!r}"
        ) from None


def due_on(due: str) -> str:
    # GitHub keeps the day and drops the time: given 2027-01-31T12:00:00Z, it gives back
    # 2027-01-31T00:00:00Z. Noon UTC, so the day holds whichever zone it reads the time in.
    return f"{due}T12:00:00Z"


def new_milestone(repo: str, title: str, description: str, due: str | None) -> str:
    """Make a milestone with a description, and a due date when one is given. It refuses a
    title that an open or closed milestone has in any case: GitHub tells two titles apart by
    their case alone, and file and milestone match one in any case."""
    title = title.strip()
    if not title:
        raise Fail("a milestone needs a title")
    if not description.strip():
        raise Fail(
            "the milestone's description is empty: say its goal in a sentence or two"
        )
    if due is not None:
        check_day(due)
    taken = same_title(milestones_of(repo, "all"), title)
    if taken:
        raise Fail(
            f"{repo} already has the milestone {taken['title']}, which is "
            f"{taken['state']}: {taken['html_url']}"
        )
    asked = {"title": title, "description": description.strip()}
    if due:
        asked["due_on"] = due_on(due)
    try:
        made = json.loads(
            gh(
                "api",
                f"repos/{repo}/milestones",
                "-X",
                "POST",
                "--input",
                "-",
                input=json.dumps(asked),
            )
        )
    except Fail as failed:
        # Another run may have made it meanwhile, or a retried call made it before the retry
        # failed. If not, say why the make failed.
        try:
            made = same_title(milestones_of(repo, "all"), title)
        except Fail:
            raise failed from None
        if not made:
            raise
        return f"{repo} has the milestone {made['title']} now: {made['html_url']}"
    return (
        f"Made the milestone {made['title']}"
        + (f", due {due}" if due else "")
        + f": {made['html_url']}"
    )


def edit_milestone(
    repo: str,
    title: str,
    new_title: str | None,
    description: str | None,
    due: str | None,
) -> str:
    """Change an open milestone's title, description or due date, found by its title in any
    case. A new title another milestone has, open or closed, in any case, is refused, as
    new-milestone refuses one: file and milestone match a title in any case."""
    if new_title is None and description is None and due is None:
        raise Fail("give what to change: --title, --description or --due")
    asked = {}
    if new_title is not None:
        asked["title"] = new_title.strip()
        if not asked["title"]:
            raise Fail("a milestone needs a title")
    if description is not None:
        asked["description"] = description.strip()
        if not asked["description"]:
            raise Fail(
                "the milestone's description is empty: say its goal in a sentence or two"
            )
    if due is not None:
        check_day(due)
        asked["due_on"] = due_on(due)
    milestones = open_milestones(repo)
    title = title.strip()
    m = titled(milestones, title, "to edit")
    if not m:
        raise Fail(no_milestone(repo, milestones, title))
    if "title" in asked:
        others = [o for o in milestones_of(repo, "all") if o["number"] != m["number"]]
        taken = same_title(others, asked["title"])
        if taken:
            raise Fail(
                f"{repo} already has the milestone {taken['title']}, which is "
                f"{taken['state']}: {taken['html_url']}"
            )
    # Setting the same fields again sets them to the same, so the call is made again after an
    # error. The fields go as JSON on stdin, as gh's -F would read a file for a value with @.
    gh(
        "api",
        "-X",
        "PATCH",
        f"repos/{repo}/milestones/{m['number']}",
        "--input",
        "-",
        input=json.dumps(asked),
    )
    changed = [
        name
        for name, key in (
            ("title", "title"),
            ("description", "description"),
            ("due date", "due_on"),
        )
        if key in asked
    ]
    return (
        f"Changed the {' and '.join(changed)} of the milestone "
        f"{asked.get('title', m['title'])}: {m['html_url']}"
    )


# Merging: the repo settings init offers, so that gh pr merge --auto waits for CI to pass.
RULESET = "CI must pass"
# The app that posts GitHub Actions' checks, and the repository role of admins, who can bypass
# the ruleset to push something through in an emergency.
ACTIONS_APP = 15368
ADMIN_ROLE = 5
# CI's gate job: it needs every other job, so the default branch requires this one check, whose
# name doesn't change when a job is renamed.
GATE = "CI passed"
SQUASH_ONLY = {
    "allow_squash_merge": True,
    "allow_merge_commit": False,
    "allow_rebase_merge": False,
    "squash_merge_commit_title": "PR_TITLE",
    "squash_merge_commit_message": "PR_BODY",
}
MERGING_CHANGES = ("auto-merge", "squash")


def rest(path: str, body: dict | None = None, method: str = "GET", once: bool = False):
    """A REST call: a read, or with a body a change sent as JSON."""
    if body is None:
        return json.loads(gh("api", path) or "null")
    sent = gh(
        "api", "-X", method, path, "--input", "-", input=json.dumps(body), once=once
    )
    return json.loads(sent or "null")


def rest_pages(path: str) -> list:
    """Every page of a REST list whose answer is a list, as a branch's rules are. It asks for each
    page itself, until one comes back empty, as gh api --paginate --slurp needs gh 2.48 or later."""
    pages = []
    for number in range(1, 101):
        page = rest(f"{path}{'&' if '?' in path else '?'}page={number}")
        if not page:
            break
        pages.append(page)
    return pages


def unless_missing(call):
    """call's answer, or None when GitHub says what it asked for isn't there (HTTP 404)."""
    try:
        return call()
    except Fail as problem:
        if "HTTP 404" in str(problem):
            return None
        raise


def path_filtered(workflow: str) -> bool:
    """Whether a workflow's pull_request trigger has a paths or paths-ignore filter, so that it
    skips some pull requests and a check it makes can't be required. Read by indentation, as
    Python's standard library has no YAML parser."""
    in_on, pr_indent = False, None
    for raw in workflow.splitlines():
        line = re.sub(r"\s#.*", "", raw).rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        key = line.strip()
        if indent == 0:
            in_on = re.match(r"""["']?(on|true)["']?\s*:""", key) is not None
            pr_indent = None
            # A flow mapping on one line, as in on: {pull_request: {paths: [src/**]}}.
            if in_on and re.search(
                r"pull_request(_target)?['\"]?\s*:\s*\{[^}]*paths", key
            ):
                return True
            continue
        if not in_on:
            continue
        if pr_indent is not None and indent <= pr_indent:
            pr_indent = None
        if pr_indent is None:
            trigger = re.match(r"""["']?pull_request(_target)?["']?\s*:(.*)""", key)
            if trigger and "paths" in trigger[2]:
                # As in pull_request: {paths: [src/**]}.
                return True
            if trigger:
                pr_indent = indent
        elif re.match(r"""["']?paths(-ignore)?["']?\s*:""", key):
            return True
    return False


def checks_named(repo: str, sha: str, name: str) -> list[dict]:
    """The check runs named name on a commit. GitHub finds them by name, and there are a few, one
    for each time a workflow ran the job, so one page holds them: merging never lists every check
    run, whose pages GitHub can leave short or empty before the end."""
    return rest(
        f"repos/{repo}/commits/{sha}/check-runs?check_name="
        f"{urllib.parse.quote(name, safe='')}&filter=all&per_page=100"
    )["check_runs"]


def gate_workflow(repo: str, sha: str) -> str | None:
    """The path of the workflow whose job named GATE ran on a pull request whose head was sha."""
    for run in checks_named(repo, sha, GATE):
        suite = (run.get("check_suite") or {}).get("id")
        if (run.get("app") or {}).get("id") != ACTIONS_APP or suite is None:
            continue
        for workflow in rest(f"repos/{repo}/actions/runs?check_suite_id={suite}")[
            "workflow_runs"
        ]:
            if workflow["event"] in ("pull_request", "pull_request_target"):
                return workflow["path"]
    return None


def reported_on(repo: str, sha: str, names: list[str]) -> set[str]:
    """Which of names reported on a commit, as a check run or as a commit status."""
    found = {n for n in names if checks_named(repo, sha, n)}
    if set(names) - found:
        found |= set(names) & {
            s["context"]
            for page in rest_pages(f"repos/{repo}/commits/{sha}/statuses?per_page=100")
            for s in page
        }
    return found


def required_rule(checks: list[str]) -> dict:
    return {
        "type": "required_status_checks",
        "parameters": {
            "strict_required_status_checks_policy": False,
            "do_not_enforce_on_create": False,
            "required_status_checks": [
                {"context": name, "integration_id": ACTIONS_APP} for name in checks
            ],
        },
    }


def required_of(ruleset: dict) -> list[str]:
    return [
        c["context"]
        for r in ruleset.get("rules", [])
        if r["type"] == "required_status_checks"
        for c in r["parameters"]["required_status_checks"]
    ]


def no_rules(call):
    """call's answer, or None when the repo's plan has no branch rules: a private repo on GitHub
    Free, where GitHub answers HTTP 403 and asks for an upgrade."""
    try:
        return call()
    except Fail as problem:
        said = str(problem)
        # Another 403, such as a token without the Administration permission, is an error.
        if "HTTP 403" in said and re.search(
            r"Upgrade to GitHub Pro|make this repository public", said
        ):
            return None
        raise


def plan_merging(repo: str) -> dict:
    """What merging needs to know: the repo's settings, the checks its default branch requires
    and by what, and whether CI's gate job reported on the latest merged pull request."""
    settings = rest(f"repos/{repo}")
    branch = settings["default_branch"]
    where = urllib.parse.quote(branch, safe="")
    pulls = rest(
        f"repos/{repo}/pulls?state=closed&base={where}&sort=updated&direction=desc&per_page=100"
    )
    merged = sorted(
        (p for p in pulls if p.get("merged_at")),
        key=lambda p: p["merged_at"],
        reverse=True,
    )[:1]
    plan = {
        "repo": repo,
        "branch": branch,
        "settings": settings,
        "latest": merged[0]["number"] if merged else None,
        # The gate's workflow, and why its check can't be required, if it can't.
        "gate": None,
        "gate_why_not": None,
        "rules": True,
        "ours": None,
        "required": {},
        "stale": [],
    }
    sha = merged[0]["head"]["sha"] if merged else None
    path = gate_workflow(repo, sha) if sha else None
    if path:
        plan["gate"] = path
        found = unless_missing(
            lambda: rest(
                f"repos/{repo}/contents/{urllib.parse.quote(path)}?ref={where}"
            )
        )
        if found is None:
            plan["gate_why_not"] = f"{path} is no longer on {branch}"
        elif path_filtered(
            base64.b64decode(found["content"]).decode("utf-8", "replace")
        ):
            plan["gate_why_not"] = (
                f"{path} skips pull requests that change only some paths, so {GATE} "
                "wouldn't report on them and they'd wait forever"
            )
    # Only the repo's own rulesets: an organization's can have the same name.
    rulesets = no_rules(
        lambda: rest(f"repos/{repo}/rulesets?per_page=100&includes_parents=false")
    )
    rules = no_rules(lambda: rest_pages(f"repos/{repo}/rules/branches/{where}"))
    if rulesets is None or rules is None:
        plan["rules"] = False
        return plan
    ours = next(
        (
            r
            for r in rulesets
            if r["name"] == RULESET
            and r.get("source_type", "Repository") == "Repository"
        ),
        None,
    )
    if ours:
        ours = rest(f"repos/{repo}/rulesets/{ours['id']}")
    # The checks the default branch requires, by our ruleset or by the repo's own rules.
    required = {}
    for rule in (r for page in rules for r in page):
        if rule["type"] == "required_status_checks":
            source = (
                "ours" if ours and rule.get("ruleset_id") == ours["id"] else "theirs"
            )
            for check in rule["parameters"]["required_status_checks"]:
                required[check["context"]] = source
    protection = no_rules(
        lambda: unless_missing(
            lambda: rest(
                f"repos/{repo}/branches/{where}/protection/required_status_checks"
            )
        )
    )
    for context in (protection or {}).get("contexts", []):
        required.setdefault(context, "theirs")
    plan["ours"], plan["required"] = ours, required
    # Checks required that the latest merged pull request didn't report, as after a job is
    # renamed: every pull request waits for them.
    if sha and required:
        plan["stale"] = sorted(set(required) - reported_on(repo, sha, sorted(required)))
    return plan


def squash_only(settings: dict) -> bool:
    return all(settings.get(k) == v for k, v in SQUASH_ONLY.items())


def active(ruleset: dict) -> bool:
    return ruleset.get("enforcement", "active") == "active"


def theirs_required(p: dict) -> list[str]:
    return sorted(n for n, s in p["required"].items() if s == "theirs")


def gate_ready(p: dict) -> bool:
    return p["rules"] and p["gate"] is not None and p["gate_why_not"] is None


def auto_merge_changes(p: dict) -> list[str]:
    """What auto-merge would change, as lines."""
    if not gate_ready(p):
        return []
    out = []
    if not p["settings"].get("allow_auto_merge"):
        out.append("turn on auto-merge")
    if not p["ours"]:
        out.append(
            f"require {GATE} on {p['branch']} with a ruleset named {RULESET} that repo "
            "admins can bypass"
        )
        return out
    if not active(p["ours"]):
        out.append(f"turn the ruleset {RULESET} on")
    had = sorted(required_of(p["ours"]))
    if had != [GATE]:
        out.append(
            f"have the ruleset {RULESET} require {GATE} instead of "
            + (", ".join(had) or "nothing")
        )
    return out


def describe_merging(p: dict) -> str:
    branch = p["branch"]
    lines = [f"Merging in {p['repo']}, whose default branch is {branch}:"]
    lines.append(
        "  Squash merges only, with the pull request's title and description as the commit "
        f"message: {'yes' if squash_only(p['settings']) else 'no'}"
    )
    lines.append(
        f"  Auto-merge: {'on' if p['settings'].get('allow_auto_merge') else 'off'}"
    )
    if not p["rules"]:
        lines.append(
            f"  Branch rules need GitHub Pro, Team or Enterprise, or a public repo, so {branch} "
            "can't require checks here, and gh pr merge --auto merges at once"
        )
    else:
        ours_now = sorted(n for n, s in p["required"].items() if s == "ours")
        if p["ours"] and not active(p["ours"]):
            lines.append(
                f"  The ruleset {RULESET} is {p['ours'].get('enforcement')}, so it requires "
                "nothing"
            )
        if ours_now:
            lines.append(
                f"  {branch} requires {', '.join(ours_now)}, by the ruleset {RULESET}"
            )
        if theirs_required(p):
            lines.append(
                f"  {branch} requires {', '.join(theirs_required(p))}, by the repo's own branch "
                "protection or ruleset, which board.py leaves as they are"
            )
        if not p["required"]:
            lines.append(
                f"  {branch} requires no checks, so gh pr merge --auto merges at once"
            )
    if p["latest"] is None:
        lines.append(
            f"  No merged pull requests into {branch} yet, so no {GATE} check to require"
        )
    elif p["gate"] is None:
        lines.append(
            f"  No {GATE} check on #{p['latest']}, the latest merged pull request: add CI's "
            f"gate job, {GATE}, by a pull request first"
        )
    elif p["gate_why_not"]:
        lines.append(f"  {GATE} can't be required, as {p['gate_why_not']}")
    else:
        lines.append(f"  Gate: {GATE}, from {p['gate']}, on #{p['latest']}")
    if p["stale"]:
        lines.append(
            f"  Required but not on #{p['latest']}, the latest merged pull request: "
            + ", ".join(p["stale"])
            + ". Every pull request waits for them, as after a job is renamed"
        )
    changes = []
    auto = auto_merge_changes(p)
    if auto:
        changes.append("  merging.py auto-merge: " + ", and ".join(auto))
    if not squash_only(p["settings"]):
        changes.append(
            "  merging.py squash: allow only squash merges, with the pull request's title "
            "and description as the commit message"
        )
    lines += ["To change:", *changes] if changes else ["Nothing to change."]
    return "\n".join(lines)


def merging(repo: str, changes: list[str], said: list[str]) -> str:
    """With no changes, the repo's merge settings and what auto-merge and squash would change.
    With them, make those changes. merging.py makes them, as board.py's commands are
    pre-approved and these are an admin's settings, so the user sees each command first."""
    p = plan_merging(repo)
    if not changes:
        return describe_merging(p)
    if "squash" in changes:
        if squash_only(p["settings"]):
            said.append(f"{repo} already allows only squash merges")
        else:
            rest(f"repos/{repo}", SQUASH_ONLY, "PATCH")
            said.append(
                f"{repo} allows only squash merges now, with the pull request's title and "
                "description as the commit message"
            )
    if "auto-merge" in changes:
        if not p["rules"]:
            said.append(
                f"Branch rules need GitHub Pro, Team or Enterprise, or a public repo, so "
                f"{p['branch']} can't require checks and auto-merge wouldn't wait for CI. "
                "Nothing changed for auto-merge"
            )
        elif not gate_ready(p):
            said.append(
                f"{GATE} didn't report on the latest merged pull request, or can't be "
                f"required, so auto-merge wouldn't wait for CI. Add CI's gate job, {GATE}, by "
                "a pull request, and run merging.py auto-merge again once it's merged. "
                "Nothing changed for auto-merge"
            )
        else:
            # The ruleset first: with auto-merge on and no checks required, gh pr merge --auto
            # merges at once, so a ruleset that fails leaves auto-merge as it was.
            apply_ruleset(p, said)
            if p["settings"].get("allow_auto_merge"):
                said.append(f"Auto-merge was already on in {repo}")
            else:
                rest(f"repos/{repo}", {"allow_auto_merge": True}, "PATCH")
                said.append(f"Turned on auto-merge in {repo}")
    out = "\n".join(said)
    said.clear()
    return out


def apply_ruleset(p: dict, said: list[str]) -> None:
    """Make or change the ruleset CI must pass, so the default branch requires CI's gate."""
    repo, branch = p["repo"], p["branch"]
    if p["ours"]:
        if sorted(required_of(p["ours"])) == [GATE] and active(p["ours"]):
            said.append(f"{branch} already requires {GATE}, by {RULESET}")
            return
        rules = [r for r in p["ours"]["rules"] if r["type"] != "required_status_checks"]
        rest(
            f"repos/{repo}/rulesets/{p['ours']['id']}",
            {"rules": [*rules, required_rule([GATE])], "enforcement": "active"},
            "PUT",
        )
        said.append(f"{branch} requires {GATE} now, by {RULESET}")
        return
    body = {
        "name": RULESET,
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        "bypass_actors": [
            {
                "actor_id": ADMIN_ROLE,
                "actor_type": "RepositoryRole",
                "bypass_mode": "always",
            }
        ],
        "rules": [required_rule([GATE])],
    }
    try:
        rest(f"repos/{repo}/rulesets", body, "POST", once=True)
    except Unsure as unsure:
        raise Fail(
            f"{str(unsure).rstrip('.')}. Run merging.py auto-merge again, which finds the "
            f"ruleset {RULESET} by its name if GitHub made it"
        ) from None
    said.append(
        f"{branch} requires {GATE} now, by the ruleset {RULESET}, which repo admins can bypass"
    )


# The checks doctor makes, in the order it prints them.
CHECKS = (
    "gh",
    "GitHub remote",
    "Yours",
    "Board",
    "Statuses and Priority",
    "Views",
    "Workflows",
    "Type labels",
    "Merge settings",
    ".project folder",
)
INIT = "/github-tracking:init"
# What fixes merge settings: merging says what to change, each its own way, and init offers it.
MERGE_FIX = (
    f"run board.py merging, which says what to change, and {INIT} offers the changes"
)


def scopes() -> list[str] | None:
    """The scopes of gh's token, as GitHub names them in a reply's X-OAuth-Scopes header, or None
    for a token that has none, such as a fine-grained one, whose access GitHub doesn't list."""
    for line in gh("api", "-i", "user").splitlines():
        if not line.strip():
            break
        name, _, value = line.partition(":")
        if name.strip().casefold() == "x-oauth-scopes":
            return [s.strip() for s in value.split(",") if s.strip()]
    return None


def repo_root() -> Path | None:
    """The top folder of the git repo the current folder is in, or None outside one."""
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
    except FileNotFoundError:
        return None
    return Path(done.stdout.strip()) if done.returncode == 0 else None


def merge_problems(p: dict) -> list[tuple[str, str]]:
    """What's out of step in how the repo merges, as plan_merging reads it, against how
    /github-tracking:init sets it up: squash merges only, and auto-merge that waits for CI's gate.
    Each comes with its fix: MERGE_FIX, or a change only the user can make on GitHub, where
    board.py merging changes nothing."""
    out = []
    branch = p["branch"]
    if not squash_only(p["settings"]):
        out.append(("it allows more than squash merges", MERGE_FIX))
    if p["settings"].get("allow_auto_merge") and not p["rules"]:
        out.append(
            (
                (
                    f"auto-merge is on but {branch} can't require checks, as branch rules need "
                    "GitHub Pro, Team or Enterprise, or a public repo, so gh pr merge --auto "
                    "merges at once"
                ),
                "turn auto-merge off in the repo's settings on GitHub, as board.py merging can't",
            )
        )
    elif p["settings"].get("allow_auto_merge") and not p["required"]:
        out.append(
            (
                (
                    f"auto-merge is on but {branch} requires no checks, so gh pr merge --auto "
                    "merges at once"
                ),
                MERGE_FIX,
            )
        )
    out += [(change, MERGE_FIX) for change in auto_merge_changes(p)]
    if p["rules"] and not gate_ready(p) and not p["required"]:
        out.append(
            (
                f"{GATE} can't be required, as {p['gate_why_not']}"
                if p["gate_why_not"]
                else f"CI has no {GATE} gate job for {branch} to require",
                MERGE_FIX,
            )
        )
    for check in p["stale"]:
        out.append(
            (
                (
                    f"{branch} requires {check}, which #{p['latest']}, the latest merged pull "
                    "request, didn't report"
                ),
                MERGE_FIX
                if p["required"].get(check) == "ours"
                else f"remove {check} from the repo's own branch protection or ruleset on "
                "GitHub, as board.py merging leaves them as they are",
            )
        )
    return out


def flat(problem: Exception) -> str:
    """An error on one line, as doctor gives each check one."""
    return " ".join(str(problem).split()).rstrip(".")


def doctor(repo: str | None, project: int | None, root: Path | None = None) -> str:
    """One line per check of the repo's tracking setup: ok, or what's wrong and what fixes it. It
    only reads. repo: --repo, or None for the current folder's. root: the folder to look for a
    .project folder in, the current folder's repo by default."""
    lines = []
    given = repo

    def say(name: str, said: str, fix: str | None = None) -> None:
        lines.append(f"{name}: {said}" + (f". Fix: {fix}" if fix else ""))

    def rest_unchecked(why: str) -> str:
        for name in CHECKS[len(lines) :]:
            say(name, f"not checked, as {why}")
        return "\n".join(lines)

    try:
        have = scopes()
    except Fail as problem:
        if "isn't on the PATH" in str(problem):
            say(
                "gh",
                "the gh CLI isn't on the PATH",
                "install it from https://cli.github.com",
            )
        else:
            say("gh", f"it can't reach GitHub: {flat(problem)}", "! gh auth login")
        return rest_unchecked("gh can't reach GitHub")
    if have is not None and "project" not in have:
        say("gh", "its token lacks the project scope", "! gh auth refresh -s project")
    else:
        say("gh", "ok, signed in with the project scope" if have else "ok, signed in")
    if repo:
        say("GitHub remote", f"not checked, as --repo gives {repo}")
    else:
        try:
            repo = this_repo()
        except Fail as problem:
            say(
                "GitHub remote",
                f"none found: {flat(problem)}",
                "run it in a clone of a GitHub repo, or add a remote with git remote add origin URL",
            )
            return rest_unchecked("there's no GitHub repo")
        say("GitHub remote", f"ok, {repo}")
    try:
        theirs = not_mine(repo)
    except Fail as problem:
        say("Yours", f"couldn't check: {flat(problem)}")
        return rest_unchecked(f"{repo} couldn't be read")
    if theirs:
        say(
            "Yours", f"no, {theirs}. Its board and settings are its maintainers' to set"
        )
        return rest_unchecked(f"{repo} isn't yours")
    say("Yours", "ok")
    try:
        b = board(repo, project)
    except NoBoard as problem:
        b, unboarded = None, "there's no board"
        if agent_in(repo):
            say("Board", flat(problem))
        else:
            say("Board", f"no board is linked to {repo}", INIT)
    except Fail as problem:
        several = "has several boards" in str(problem)
        say(
            "Board",
            flat(problem),
            "pass --project NUMBER, or close or unlink the boards not in use"
            if several
            else None,
        )
        b, unboarded = None, "there's no one board"
    else:
        say("Board", f"ok, {b['title']} (board {b['number']}): {b['url']}")
    # The board's checks. Those after them need no board, so a corkboard repo still gets migrate.
    page = None
    if b is None:
        for name in ("Statuses and Priority", "Views", "Workflows"):
            say(name, f"not checked, as {unboarded}")
    else:
        try:
            page = graphql(ITEMS, id=b["id"])["node"]
        except Fail as problem:
            for name in ("Statuses and Priority", "Views", "Workflows"):
                say(name, f"couldn't check: {flat(problem)}")
    if page:
        lacking = missing_statuses(b)
        field = priority_field(page["fields"]["nodes"])
        if not (
            field
            and field["__typename"] == "ProjectV2SingleSelectField"
            and field["options"]
        ):
            lacking.append("a Priority field with options")
        say(
            "Statuses and Priority",
            "lacks " + ", ".join(lacking) if lacking else "ok",
            INIT if lacking else None,
        )
        have_views = {v["name"] for v in page["views"]["nodes"]}
        views_said = [
            f"lacks {name}"
            for name in (v["name"] for v in VIEWS)
            if name not in have_views
        ] + [f"{name} out of date" for name in views_to_update(page)]
        say(
            "Views",
            ", ".join(views_said) if views_said else "ok",
            INIT if views_said else None,
        )
        off = workflows_off(page)
        say(
            "Workflows",
            "off: " + ", ".join(off)
            if off
            else f"ok, {listed(list(WORKFLOWS))} are on. The API can't read what Pull request linked to issue sets: "
            f"check that it sets In Review at {b['url']}/workflows",
            f"turn them on at {b['url']}/workflows" if off else None,
        )
    try:
        setup = labels_said(plan_labels(repo))
        say("Type labels", setup if setup else "ok", INIT if setup else None)
    except Fail as problem:
        say("Type labels", f"couldn't check: {flat(problem)}")
    try:
        hidden = not_mine(repo, admin=True)
        wrong = [] if hidden else merge_problems(plan_merging(repo))
        say(
            "Merge settings",
            f"not checked, as {hidden}"
            if hidden
            else "; ".join(problem for problem, _ in wrong) or "ok",
            "; ".join(dict.fromkeys(fix for _, fix in wrong)) if wrong else None,
        )
    except Fail as problem:
        say("Merge settings", f"couldn't check: {flat(problem)}")
    root = root or repo_root()
    here = repo
    if given:
        # --repo can name another repo than the current folder's, whose .project this isn't.
        try:
            here = this_repo()
        except Fail:
            here = None
    if (here or "").casefold() != repo.casefold():
        say(
            ".project folder",
            f"not checked, as the current folder isn't a clone of {repo}",
        )
    elif root is None:
        say(".project folder", "not checked, as the current folder isn't in a git repo")
    elif (root / ".project").exists():
        say(
            ".project folder",
            f"{root / '.project'} is left from corkboard",
            "/github-tracking:migrate",
        )
    else:
        say(".project folder", "ok, none")
    return "\n".join(lines)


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
    f.add_argument(
        "--body",
        required=True,
        help="its body, as Markdown text. One that starts with - and has no space goes as "
        "--body=TEXT, or it's read as an option. board.py reads no file for it: the skills "
        "pre-approve board.py, so a file read here could be posted without a prompt",
    )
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
    f.add_argument(
        "--milestone",
        help="the open milestone to file it in, by its title, matched in any case. None is "
        "made: new-milestone makes one",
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
    commands.add_parser(
        "sync",
        parents=[options, writes],
        help="move each item to the status GitHub's own state gives it: closed issues and "
        "merged or closed PRs to Done, an open issue an open PR closes to In Review, and the "
        "repo's open issues off the board onto it; then name what needs a decision and the PRs "
        "whose descriptions link an issue by mistake",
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
    for name, what in (
        (
            "block",
            "record that an issue is blocked by others, as GitHub's blocked-by links",
        ),
        ("unblock", "remove the links that say an issue is blocked by others"),
    ):
        bl = commands.add_parser(name, parents=[options, writes], help=what)
        bl.add_argument("issue", help="the blocked issue's number, OWNER/NAME#N or URL")
        bl.add_argument(
            "--by",
            nargs="+",
            required=True,
            dest="blockers",
            metavar="ISSUE",
            help="each issue that blocks it, by number, OWNER/NAME#N or URL",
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
    u.add_argument(
        "--body",
        required=True,
        help="its body, as Markdown text, as for file",
    )
    ch = commands.add_parser(
        "changes",
        parents=[options],
        help="what changed since the board's latest status update: the PRs merged with the "
        "issues each closed, the PRs opened, and the issues filed and closed",
    )
    ch.add_argument(
        "--since",
        help="list from this time, such as 2026-12-10T23:34:59Z, in place of the latest status "
        "update's",
    )
    co = commands.add_parser(
        "comment",
        parents=[options, writes],
        help="post a comment on an issue or PR: a decision, an approach dropped, a blocker or "
        "where the work stopped",
    )
    co.add_argument("item", help="its number, OWNER/NAME#N or URL")
    co.add_argument(
        "--body",
        required=True,
        help="its body, as Markdown text, as for file",
    )
    ak = commands.add_parser(
        "ask",
        parents=[options, writes],
        help="post a question for the user on an issue and move it to Waiting on you, which "
        "show lists first with a link to the question",
    )
    ak.add_argument("issue", help="its number, OWNER/NAME#N or URL")
    ak.add_argument(
        "--body",
        required=True,
        help="the question, as Markdown text, as for file",
    )
    an = commands.add_parser(
        "answered",
        parents=[options, writes],
        help="move an issue at Waiting on you on, once the user has answered: to In Progress, "
        "or --status",
    )
    an.add_argument("issue", help="its number, OWNER/NAME#N or URL")
    an.add_argument(
        "--status",
        default="In Progress",
        help="the status it goes to; In Progress by default",
    )
    th = commands.add_parser(
        "threads",
        parents=[options],
        help="a PR's review threads left to answer, each with its file and line, its id for "
        "reply, and its comments",
    )
    th.add_argument("pr", help="its number, OWNER/NAME#N or URL")
    rp = commands.add_parser(
        "reply",
        parents=[options, writes],
        help="reply on a PR's review thread, by its id as threads lists it, and resolve it",
    )
    rp.add_argument("thread", help="its id, as threads lists it")
    rp.add_argument(
        "--body",
        required=True,
        help="its body, as Markdown text, as for file",
    )
    t = commands.add_parser(
        "tick",
        parents=[options, writes],
        help="tick items of an issue's acceptance criteria, the boxes under its Acceptance criteria "
        "heading, or every box in its body when it names no acceptance criteria",
    )
    t.add_argument("issue", help="its number, OWNER/NAME#N or URL")
    t.add_argument(
        "items",
        nargs="*",
        type=int,
        metavar="N",
        help="each item's number in the checklist, from 1",
    )
    t.add_argument("--all", action="store_true", help="tick every item")
    commands.add_parser(
        "milestones",
        parents=[options],
        help="the repo's open milestones and the closed ones, last closed first, to name a new "
        "one the way they're named",
    )
    ms = commands.add_parser(
        "milestone",
        parents=[options, writes],
        help="put issues or PRs in one of the repo's open milestones",
    )
    ms.add_argument(
        "items",
        nargs="+",
        metavar="item",
        help="each one's number, OWNER/NAME#N or URL",
    )
    ms.add_argument(
        "title",
        help="the open milestone's title, matched in any case. None is made: new-milestone "
        "makes one",
    )
    nm = commands.add_parser(
        "new-milestone",
        parents=[options, writes],
        help="make a milestone, with a description and, when one is set, a due date",
    )
    nm.add_argument(
        "title",
        help="its title: the target it names, such as a release's version (v1.2.0), an "
        "iteration (Sprint 12) or a deliverable (Beta)",
    )
    nm.add_argument(
        "--description",
        required=True,
        help="its goal, in a sentence or two, as text. board.py reads no file for it, as for "
        "an issue's body",
    )
    nm.add_argument("--due", help="its due date as YYYY-MM-DD, when one is set")
    em = commands.add_parser(
        "edit-milestone",
        parents=[options, writes],
        help="change an open milestone's title, description or due date",
    )
    em.add_argument("title", help="its title now, matched in any case")
    em.add_argument(
        "--title",
        dest="new_title",
        help="its new title, which no other milestone may have in any case",
    )
    em.add_argument(
        "--description",
        help="its new goal, in a sentence or two, as text. board.py reads no file for it",
    )
    em.add_argument("--due", help="its new due date as YYYY-MM-DD")
    cm = commands.add_parser(
        "close-milestone",
        parents=[options, writes],
        help="close an open milestone by its title, once its issues and PRs are all closed",
    )
    cm.add_argument("title", help="its title, matched in any case")
    commands.add_parser(
        "merging",
        parents=[options],
        help="how the repo merges, and what merging.py auto-merge and squash would change",
    )
    commands.add_parser(
        "doctor",
        parents=[options],
        help="check the repo's tracking setup, one line per check: gh and its project scope, "
        "the GitHub remote, whether the repo is yours, its one board, In Review and Priority, "
        "views, workflows, type labels, merge settings and a .project folder, each with what "
        "fixes it",
    )
    commands.add_parser(
        "views",
        parents=[options, writes],
        help="give the board a Priority field, Waiting on you and In Review statuses, and views "
        "of its open work, milestones and recently done issues",
    )
    lb = commands.add_parser(
        "labels",
        parents=[options, writes],
        help="say which type labels the repo lacks or has with no description, and which of "
        "GitHub's stock labels fold into one",
    )
    lb.add_argument(
        "--apply",
        action="store_true",
        help="make the type labels the repo lacks, and describe those with no description",
    )
    lb.add_argument(
        "--merge",
        action="store_true",
        help="--apply, then move each issue and PR off bug, enhancement and documentation onto "
        "fix, feat and docs, and delete those labels",
    )
    la = commands.add_parser(
        "label",
        parents=[options, writes],
        help="add a label to issues and PRs, making it if the repo lacks it, as file does",
    )
    la.add_argument(
        "items",
        nargs="+",
        metavar="item",
        help="each one's number, OWNER/NAME#N or URL",
    )
    la.add_argument(
        "name",
        help="the label's name, matched in any case; a type label such as fix is made with "
        "its color and description",
    )
    args = parser.parse_args(argv)
    for name in ("body", "description"):
        text = getattr(args, name, "")
        # None: edit-milestone given no --description.
        if text is not None and (not isinstance(text, str) or text == "--"):
            # Python 3.11.4's argparse reads --body=-- as [] and later releases as "--".
            parser.error(f"--{name}: a {name} of only -- isn't taken")
    if args.command == "tick" and bool(args.items) == args.all:
        parser.error(
            "tick takes the numbers of the items to tick, or --all, not both"
            if args.all
            else "tick needs the numbers of the items to tick, or --all"
        )

    try:
        if args.repo and not re.fullmatch(r"[^/\s]+/[^/\s]+", args.repo):
            raise Fail(f"--repo is OWNER/NAME, not {args.repo}")
        # doctor checks the remote itself, and only reads.
        if args.command == "doctor":
            print(doctor(args.repo, args.project))
            return 0
        repo = args.repo or this_repo()
        # sub changes the issues it links, which a URL can put in another repo than this one.
        changed = [repo]
        if args.command == "sub":
            changed = sorted(
                {repo_of(repo, ref) for ref in (args.parent, *args.children)}
            )
        # block and unblock change the blocked issue, which GitHub keeps the link on, so a blocker
        # can be in another repo, such as a library's bug the issue waits on.
        if args.command in ("block", "unblock"):
            changed = [repo_of(repo, args.issue)]
        # tick changes the issue, which a URL can put in another repo too, as comment does.
        if args.command == "tick":
            changed = [repo_of(repo, args.issue)]
        if args.command == "comment":
            changed = [repo_of(repo, args.item)]
        # ask comments on the issue, and both move it on the board.
        if args.command in ("ask", "answered"):
            changed = sorted({repo, repo_of(repo, args.issue)})
        # threads reads, and reply changes, the PR a URL or a thread's id can put in another repo.
        if args.command == "threads":
            changed = [repo_of(repo, args.pr)]
        found = thread_of(args.thread) if args.command == "reply" else None
        if found:
            changed = [found["pullRequest"]["repository"]["nameWithOwner"]]
        admin = args.command == "merging"
        theirs = next(filter(None, (not_mine(r, admin) for r in changed)), None)
        # file, comment, reply, update, new-milestone and edit-milestone post text, and --not-mine is a flag Claude adds
        # itself, so they post only in the user's own repos and on their boards. Anyone can open
        # an issue in a public repo, and a board's owner can give the user a say on it.
        if theirs and args.command == "file":
            raise Fail(
                f"{theirs}, so board.py doesn't file issues there, even with --not-mine. "
                "File one by the repo's own process with gh issue create, which the skills "
                "don't pre-approve, so the user sees it first"
            )
        if theirs and args.command == "comment":
            raise Fail(
                f"{theirs}, so board.py doesn't comment there, even with --not-mine. "
                "Comment by the repo's own process with gh issue comment, which the skills "
                "don't pre-approve, so the user sees it first"
            )
        if theirs and args.command == "ask":
            raise Fail(
                f"{theirs}, so board.py doesn't ask there, even with --not-mine, as it posts "
                "the question as a comment. Ask the user in your reply instead"
            )
        if theirs and args.command == "reply":
            raise Fail(
                f"{theirs}, so board.py doesn't reply there, even with --not-mine. Reply on "
                "the PR's page, so the user sees it first"
            )
        if theirs and args.command == "update":
            raise Fail(
                f"{theirs}, so board.py doesn't post status updates there, even with "
                "--not-mine. The user can post one on the board's page"
            )
        if theirs and args.command in ("new-milestone", "edit-milestone"):
            raise Fail(
                f"{theirs}, so board.py doesn't make or change milestones there, even with "
                "--not-mine. Its maintainers make its milestones"
            )
        if theirs and args.command == "merging":
            raise Fail(
                f"{theirs}, so board.py reads and sets merge settings only in your own "
                "repos: GitHub shows them only to admins, and its maintainers set them"
            )
        # show, milestones and merging with no changes only read.
        reads = args.command in ("show", "milestones", "changes", "threads") or (
            args.command == "labels" and not (args.apply or args.merge)
        )
        if theirs and not reads and not args.not_mine:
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
                if agent_of():
                    print(
                        f"Signed in as your own account: the user is @{agent_of()}",
                        flush=True,
                    )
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
                        args.body,
                        labels,
                        args.priority,
                        args.status,
                        said,
                        args.not_mine,
                        args.milestone,
                    )
                )
            elif args.command == "move":
                out = "\n".join(move(repo, args.project, args.items, args.status, said))
            elif args.command == "sync":
                out = "\n".join(sync(repo, args.project, said, label=not theirs))
            elif args.command == "priority":
                out = "\n".join(
                    priority(repo, args.project, args.item, args.priority, said)
                )
            elif args.command == "sub":
                out = "\n".join(sub(repo, args.parent, args.children, said))
            elif args.command in ("block", "unblock"):
                out = "\n".join(
                    block(
                        repo,
                        args.issue,
                        args.blockers,
                        said,
                        unblock=args.command == "unblock",
                    )
                )
            elif args.command == "tick":
                out = tick(repo, args.issue, None if args.all else args.items)
            elif args.command == "comment":
                out = comment(repo, args.item, args.body)
            elif args.command == "ask":
                out = "\n".join(ask(repo, args.project, args.issue, args.body, said))
            elif args.command == "answered":
                out = "\n".join(
                    answered(repo, args.project, args.issue, args.status, said)
                )
            elif args.command == "threads":
                out = threads(repo, args.pr)
            elif args.command == "reply":
                out = reply(repo, args.thread, found, args.body, said)
            elif args.command == "milestones":
                out = milestones(repo, theirs)
            elif args.command == "milestone":
                out = "\n".join(in_milestone(repo, args.items, args.title, said))
            elif args.command == "new-milestone":
                out = new_milestone(repo, args.title, args.description, args.due)
            elif args.command == "edit-milestone":
                out = edit_milestone(
                    repo, args.title, args.new_title, args.description, args.due
                )
            elif args.command == "close-milestone":
                out = close_milestone(repo, args.title)
            elif args.command == "merging":
                out = merging(repo, [], said)
            elif args.command == "changes":
                out = changes(repo, args.project, args.since)
            elif args.command == "labels":
                out = set_up_labels(repo, args.apply, args.merge, said)
            elif args.command == "label":
                out = "\n".join(add_label(repo, args.items, args.name, said))
            elif args.command == "views":
                try:
                    out = "\n".join(views(repo, args.project, said))
                except Rerun as unsure:
                    raise Fail(
                        f"{str(unsure).rstrip('.')}. Run board.py views again, which makes only "
                        "the views the board still needs"
                    ) from None
            else:
                out = update(repo, args.project, args.status, args.body)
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
    # Windows would use an old code page here, which lacks many characters, such as arrows
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
