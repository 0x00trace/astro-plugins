#!/usr/bin/env python3
"""Move a repo's work from corkboard to GitHub, and fix what older github-tracking boards left.

scan reads only and prints what run would do. run does it: corkboard's open items become issues
on the board linked to the repo, its releases milestones, epics parent issues with sub-issues, and
blocked_by GitHub's blocked-by links. Each issue carries a marker, so a second run creates nothing
twice. Item IDs in the repo's Markdown become links, .project/docs/ moves to docs/, and the rest of
.project/ goes. Done and cancelled items stay in git history. Stdlib only, for Python 3.11+.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import board as gb
from board import Fail

OPEN = ("backlog", "todo", "in-progress", "waiting")
STATUS = {
    "in-progress": "In Progress",
    "waiting": "In Progress",
    "todo": "Todo",
    "backlog": "Todo",
}
# An issue's marker: its item's ID, a digest of the body before the marker, and the item IDs in
# that body that had no issue or PR to link to, so a later run can link them while no one has
# edited the body. Older versions of migrate.py wrote the ID alone.
MARKER = re.compile(
    r"<!-- corkboard: ([A-Z][A-Z0-9]*-\d+)(?: sha256:([0-9a-f]+))?(?: unlinked:([A-Z0-9,-]+))? -->"
)
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
LIST_ITEM = re.compile(r'\s*("(?:[^"\\]|\\.)*"|[^,]+)\s*(?:,|$)')
LINK = re.compile(r'(\]\()([^)\s]+)((?:\s+"[^"]*")?\))')
IGNORE_LINES = {
    ".project",
    ".project/",
    "/.project",
    "/.project/",
    ".project/**",
    "/.project/**",
}
OLD_DOCS = PurePosixPath(".project/docs")
NEW_DOCS = PurePosixPath("docs")


# ---------------------------------------------------------------- corkboard's files


def unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return re.sub(r'\\(["\\])', r"\1", value[1:-1])
    return value


def header(text: str, path: Path) -> tuple[dict, str]:
    """A corkboard file's strict-YAML header and its body."""
    if not text.startswith("---\n"):
        raise Fail(f"{path} doesn't start with a --- header")
    end = text.find("\n---", 3)
    if end == -1:
        raise Fail(f"{path}'s header has no closing ---")
    fields = {}
    for line in text[4:end].splitlines():
        key, sep, value = line.partition(":")
        if not sep:
            raise Fail(f"{path}: can't read header line {line!r}")
        value = value.strip()
        if value.startswith("[") and value.endswith("]"):
            fields[key.strip()] = [
                unquote(m) for m in LIST_ITEM.findall(value[1:-1]) if m.strip()
            ]
        else:
            fields[key.strip()] = unquote(value)
    return fields, text[end + 4 :].lstrip("\n")


def outside_fences(text: str):
    """Yield (line, in_code) for each line, following CommonMark fences."""
    fence = None
    for line in text.splitlines():
        m = FENCE.match(line)
        if fence:
            closes = (
                m
                and m.group(1)[0] == fence[0]
                and len(m.group(1)) >= len(fence)
                and not m.group(2).strip()
            )
            yield line, True
            if closes:
                fence = None
        elif m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = m.group(1)
            yield line, True
        else:
            yield line, False


def sections(body: str) -> dict[str, str]:
    """An item body's description, ## Subtasks and ## Log."""
    out, current = {"": [], "Subtasks": [], "Log": []}, ""
    for line, code in outside_fences(body):
        if not code and line.strip() in ("## Subtasks", "## Log"):
            current = line.strip()[3:]
            continue
        out[current].append(line)
    return {k: "\n".join(v).strip() for k, v in out.items()}


@dataclass
class Item:
    id: str
    type: str
    title: str
    status: str
    priority: str
    created: str
    path: str
    parent: str = ""
    release: str = ""
    labels: list = field(default_factory=list)
    blocked_by: list = field(default_factory=list)
    related: list = field(default_factory=list)
    duplicate_of: str = ""
    description: str = ""
    subtasks: str = ""
    log: str = ""

    @property
    def open(self) -> bool:
        return self.status in OPEN


@dataclass
class Corkboard:
    prefix: str
    name: str
    items: dict
    releases: dict
    docs: list

    def release_of(self, item: Item) -> str:
        parent = self.items.get(item.parent)
        return item.release or (parent.release if parent else "")


def reject_link(path: Path) -> None:
    """Corkboard inputs can become public issue text or move with the docs."""
    if path.is_symlink():
        raise Fail(f"can't migrate a symlink at {path}. Check its target first")


def local_file(root: Path, path: Path) -> bool:
    """Git can list a symlink, or a path whose parent was replaced by one."""
    return (
        not path.is_symlink()
        and path.is_file()
        and path.resolve() == path
        and path.is_relative_to(root)
    )


def load_corkboard(root: Path) -> Corkboard | None:
    base = root / ".project"
    reject_link(base)
    for name in ("config.yml", "items", "releases", "docs"):
        reject_link(base / name)
    if not (base / "config.yml").is_file() and not (base / "items").is_dir():
        return None
    config = {}
    if (base / "config.yml").is_file():
        for line in (base / "config.yml").read_text().splitlines():
            key, sep, value = line.partition(":")
            if sep:
                config[key.strip()] = unquote(value)
    items = {}
    for path in sorted((base / "items").glob("*.md")):
        reject_link(path)
        fields, body = header(path.read_text(), path)
        parts = sections(body)
        known = {k: v for k, v in fields.items() if k in Item.__dataclass_fields__}
        item = Item(
            **known,
            path=path.relative_to(root).as_posix(),
            description=parts[""],
            subtasks=parts["Subtasks"],
            log=parts["Log"],
        )
        items[item.id] = item
    releases = {}
    for path in sorted((base / "releases").glob("*.md")):
        reject_link(path)
        fields, body = header(path.read_text(), path)
        releases[fields.get("name", path.stem)] = (
            body.strip(),
            path.relative_to(root).as_posix(),
        )
    docs = []
    for path in sorted((base / "docs").rglob("*")):
        reject_link(path)
        if path.is_file():
            docs.append(path)
    prefix = config.get("prefix") or (next(iter(items)).split("-")[0] if items else "")
    return Corkboard(prefix, config.get("name", root.name), items, releases, docs)


# ---------------------------------------------------------------- GitHub


def every_node(
    node: str, kind: str, field: str, fields: str, first: dict
) -> list[dict]:
    """A connection's nodes on a node, from its first page and every page after it. A connection
    gives at most 100 a page, and GitHub sets no limit on blocked-by links or a board's repos."""
    nodes, page = list(first["nodes"]), first["pageInfo"]
    while page["hasNextPage"]:
        found = gb.graphql(
            f"query($i:ID!,$after:String){{node(id:$i){{... on {kind}{{{field}"
            f"(first:100,after:$after){{pageInfo{{hasNextPage endCursor}} nodes{{{fields}}}}}}}}}}}",
            i=node,
            after=page["endCursor"],
        )["node"]
        found = (found or {}).get(field)
        if not found:
            raise Fail(f"the {kind} {node} went while its {field} were read")
        nodes += found["nodes"]
        page = found["pageInfo"]
    return nodes


def blockers(issue: str) -> set[str]:
    """The node ids of the issues an issue is blocked by."""
    found = gb.graphql(
        "query($i:ID!){node(id:$i){... on Issue{blockedBy(first:100){"
        "pageInfo{hasNextPage endCursor} nodes{id}}}}}",
        i=issue,
    )["node"]
    if not (found or {}).get("blockedBy"):
        return set()
    return {
        b["id"]
        for b in every_node(issue, "Issue", "blockedBy", "id", found["blockedBy"])
    }


class GitHub:
    """Every call the migration makes to GitHub, through the gh CLI."""

    def __init__(self, repo: str, project: int | None):
        self.repo, self.project = repo, project
        self.owner, self.name = repo.split("/")

    def paged(self, query: str, path: list[str]) -> list[dict]:
        nodes, after = [], None
        while True:
            data = gb.graphql(
                query,
                owner=self.owner,
                name=self.name,
                **({"after": after} if after else {}),
            )
            for key in path:
                data = data[key]
            nodes += data["nodes"]
            if not data["pageInfo"]["hasNextPage"]:
                return nodes
            after = data["pageInfo"]["endCursor"]

    def issues(self) -> list[dict]:
        found = self.paged(
            """query($owner:String!,$name:String!,$after:String){repository(owner:$owner,name:$name){
            issues(first:100,after:$after){pageInfo{hasNextPage endCursor}
            nodes{number id state body parent{number}
            blockedBy(first:100){pageInfo{hasNextPage endCursor} nodes{number}}}}}}""",
            ["repository", "issues"],
        )
        return [
            {
                "number": i["number"],
                "id": i["id"],
                "state": i["state"],
                "body": i["body"],
                "parent": (i["parent"] or {}).get("number"),
                "blocked_by": {
                    b["number"]
                    for b in every_node(
                        i["id"], "Issue", "blockedBy", "number", i["blockedBy"]
                    )
                },
            }
            for i in found
        ]

    def merged_prs(self) -> list[dict]:
        return self.paged(
            """query($owner:String!,$name:String!,$after:String){repository(owner:$owner,name:$name){
            pullRequests(first:100,after:$after,states:MERGED){pageInfo{hasNextPage endCursor}
            nodes{number title}}}}""",
            ["repository", "pullRequests"],
        )

    def every_page(self, path: str) -> list[dict]:
        """Every page of one of the repo's REST lists, which GitHub gives 100 at a time."""
        found, page = [], 1
        join = "&" if "?" in path else "?"
        while True:
            batch = json.loads(
                gb.gh("api", f"repos/{self.repo}/{path}{join}per_page=100&page={page}")
            )
            found += batch
            if len(batch) < 100:
                return found
            page += 1

    def milestones(self) -> list[dict]:
        return self.every_page("milestones?state=all")

    def labels(self) -> set[str]:
        return {label["name"].casefold() for label in self.every_page("labels")}

    def board(self) -> dict | None:
        try:
            return gb.board(self.repo, self.project)
        except gb.NoBoard:
            if gb.agent_in(self.repo):
                raise  # it may only lack access to the board, so plan no second one
            return None

    def board_state(self, b: dict) -> dict:
        items, after, page = [], None, None
        while True:
            page = gb.graphql(
                gb.ITEMS, id=b["id"], **({"after": after} if after else {})
            )["node"]
            items += page["items"]["nodes"]
            if not page["items"]["pageInfo"]["hasNextPage"]:
                break
            after = page["items"]["pageInfo"]["endCursor"]
        updates = page["statusUpdates"]["nodes"]
        return {
            "views": {v["name"] for v in page["views"]["nodes"]},
            "views_to_update": gb.views_to_update(page),
            "workflows_off": gb.workflows_off(page),
            "items": [
                {
                    "number": (i["content"] or {}).get("number"),
                    # A board can hold items from other repos, whose numbers name other
                    # issues here.
                    "repo": ((i["content"] or {}).get("repository") or {}).get(
                        "nameWithOwner"
                    )
                    or self.repo,
                    "state": (i["content"] or {}).get("state"),
                    "status": (i["status"] or {}).get("name"),
                }
                for i in items
                if (i["content"] or {}).get("number")
            ],
            "latest_update": updates[0]["createdAt"][:10] if updates else None,
        }

    def projects(self) -> list[dict]:
        """The owner's projects, each with the repos linked to it."""
        found, after = [], None
        while True:
            page = gb.graphql(
                """query($owner:String!,$after:String){repositoryOwner(login:$owner){
                ... on ProjectV2Owner{projectsV2(first:100,after:$after){
                pageInfo{hasNextPage endCursor} nodes{id number title closed items{totalCount}
                repositories(first:100){pageInfo{hasNextPage endCursor} nodes{nameWithOwner}}}}}}}""",
                owner=self.owner,
                **({"after": after} if after else {}),
            )["repositoryOwner"]["projectsV2"]
            found += page["nodes"]
            if not page["pageInfo"]["hasNextPage"]:
                break
            after = page["pageInfo"]["endCursor"]
        return [
            {
                "number": x["number"],
                "title": x["title"],
                "closed": x["closed"],
                "items": x["items"]["totalCount"],
                "repos": [
                    r["nameWithOwner"]
                    for r in every_node(
                        x["id"],
                        "ProjectV2",
                        "repositories",
                        "nameWithOwner",
                        x["repositories"],
                    )
                ],
            }
            for x in found
        ]

    def link_project(self, number: int) -> None:
        gb.gh(
            "project", "link", str(number), "--owner", self.owner, "--repo", self.repo
        )

    def create_project(self, title: str) -> int:
        made = gb.gh(
            "project",
            "create",
            "--owner",
            self.owner,
            "--title",
            title,
            "--format",
            "json",
            once=True,
        )
        number = json.loads(made)["number"]
        self.link_project(number)
        return number

    def add_views(self, said: list[str] | None = None) -> list[str]:
        return gb.views(self.repo, self.project, said)

    def post(self, path: str, payload: dict, method: str = "POST") -> dict:
        # A POST makes something new, which a second one would make again. A PATCH sets
        # what's there, so it can be made again.
        return json.loads(
            gb.gh(
                "api",
                "-X",
                method,
                f"repos/{self.repo}/{path}",
                "--input",
                "-",
                input=json.dumps(payload),
                once=method == "POST",
            )
        )

    def create_milestone(self, title: str, description: str) -> int:
        return self.post("milestones", {"title": title, "description": description})[
            "number"
        ]

    def set_milestone_state(self, number: int, state: str) -> None:
        self.post(f"milestones/{number}", {"state": state}, "PATCH")

    def create_label(self, name: str) -> None:
        self.post("labels", {"name": name, "color": "ededed"})

    def create_issue(
        self, title: str, body: str, labels: list[str], milestone: int | None
    ) -> tuple[int, str]:
        payload = {"title": title, "body": body, "labels": labels}
        if milestone:
            payload["milestone"] = milestone
        made = self.post("issues", payload)
        return made["number"], made["node_id"]

    def edit_body(self, number: int, body: str) -> None:
        self.post(f"issues/{number}", {"body": body}, "PATCH")

    def add_to_board(self, b: dict, node: str, status: str) -> None:
        option = next(
            (
                o
                for o in b["field"]["options"]
                if o["name"].casefold() == status.casefold()
            ),
            None,
        )
        if not option:
            raise Fail(f"the board {b['title']} has no status {status!r}")
        item = gb.graphql(
            "mutation($p:ID!,$c:ID!){addProjectV2ItemById(input:{projectId:$p,contentId:$c}){item{id}}}",
            p=b["id"],
            c=node,
        )["addProjectV2ItemById"]["item"]["id"]
        gb.graphql(
            """mutation($p:ID!,$i:ID!,$f:ID!,$o:String!){updateProjectV2ItemFieldValue(input:{projectId:$p,
            itemId:$i,fieldId:$f,value:{singleSelectOptionId:$o}}){projectV2Item{id}}}""",
            p=b["id"],
            i=item,
            f=b["field"]["id"],
            o=option["id"],
        )

    def add_sub_issue(self, parent: str, child: str) -> None:
        gb.change(
            lambda: gb.graphql(
                "mutation($p:ID!,$c:ID!){addSubIssue(input:{issueId:$p,subIssueId:$c}){issue{id}}}",
                p=parent,
                c=child,
            ),
            lambda: gb.parent_of(child) == parent,
        )

    def add_blocked_by(self, issue: str, blocker: str) -> None:
        gb.change(
            lambda: gb.graphql(
                "mutation($i:ID!,$b:ID!){addBlockedBy(input:{issueId:$i,blockingIssueId:$b}){issue{id}}}",
                i=issue,
                b=blocker,
            ),
            lambda: blocker in blockers(issue),
        )

    def move(self, ref: str, status: str) -> None:
        """ref: an issue or PR as board.py takes it, such as #12 or OWNER/NAME#12."""
        gb.move(self.repo, self.project, [ref], status)


# ---------------------------------------------------------------- text


def resolve(target: str, old_file: PurePosixPath) -> PurePosixPath | None:
    """A relative link's target as a path from the repo root, or None for a URL or anchor."""
    if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.IGNORECASE) or target.startswith(
        ("#", "/")
    ):
        return None
    parts = []
    for part in (old_file.parent / target.split("#")[0]).parts:
        if part == "..":
            if not parts:
                return None
            parts.pop()
        elif part != ".":
            parts.append(part)
    return PurePosixPath(*parts) if parts else None


def moved(path: PurePosixPath, move: bool) -> PurePosixPath:
    if move and path.is_relative_to(OLD_DOCS):
        return NEW_DOCS / path.relative_to(OLD_DOCS)
    return path


def relink(
    text: str,
    old_file: PurePosixPath,
    new_file: PurePosixPath | None,
    url: str,
    links: dict,
    move: bool,
    missing: set | None = None,
) -> str:
    """Point relative links at where their targets are once the docs have moved.

    new_file is where the text will live in the repo; None means on GitHub, where a relative link
    becomes a URL. A link to a corkboard item becomes a link to its issue or PR, when it has one,
    and its ID goes in missing when it has none.
    """

    def fix(m: re.Match) -> str:
        target = resolve(m.group(2), old_file)
        if target is None:
            return m.group(0)
        anchor = "#" + m.group(2).split("#", 1)[1] if "#" in m.group(2) else ""
        if target.parent == PurePosixPath(".project/items"):
            found = re.match(r"[A-Z][A-Z0-9]*-\d+", target.name)
            link = links.get(found.group(0)) if found else None
            if found and not link and missing is not None:
                missing.add(found.group(0))
            return m.group(1) + link + m.group(3) if link else m.group(0)
        target = moved(target, move)
        if new_file is None:
            new = f"{url}/blob/HEAD/{target}"
        else:
            new = Path(os.path.relpath(target, new_file.parent)).as_posix()
        if new == m.group(2).split("#")[0]:
            return m.group(0)
        return m.group(1) + new + anchor + m.group(3)

    return LINK.sub(fix, text)


def link_ids(
    text: str, prefix: str, links: dict, missing: set | None = None
) -> tuple[str, int]:
    """Turn each bare item ID outside code, links and URLs into a link to its issue or PR.

    An ID with no link is left as it is, and added to missing.
    """
    if not prefix:
        return text, 0
    pattern = re.compile(
        rf"(\[[^\]]*\]\([^)]*\))|(https?://\S+)|((?<![\w/#-]){re.escape(prefix)}-\d+(?![\w-]))"
    )
    count = 0

    def fix(m: re.Match) -> str:
        nonlocal count
        if m.group(3) and m.group(3) in links:
            count += 1
            return f"[{m.group(3)}]({links[m.group(3)]})"
        if m.group(3) and missing is not None:
            missing.add(m.group(3))
        return m.group(0)

    out = []
    for line, code in outside_fences(text):
        if code:
            out.append(line)
            continue
        pieces = re.split(r"(`+[^`]*`+)", line)
        out.append(
            "".join(p if p.startswith("`") else pattern.sub(fix, p) for p in pieces)
        )
    return "\n".join(out) + ("\n" if text.endswith("\n") else ""), count


def issue_body(item: Item, prefix: str, links: dict, url: str, move: bool) -> str:
    parts = []
    if item.description:
        parts.append(item.description)
    if item.subtasks:
        parts.append("## Subtasks\n" + item.subtasks)
    if item.related:
        parts.append("Related: " + ", ".join(item.related))
    if item.duplicate_of:
        parts.append("Duplicate of " + item.duplicate_of)
    if item.log:
        parts.append(
            "<details><summary>Corkboard log</summary>\n\n"
            + item.log
            + "\n\n</details>"
        )
    missing = set()
    text = relink(
        "\n\n".join(parts), PurePosixPath(item.path), None, url, links, move, missing
    )
    text, _ = link_ids(text, prefix, links, missing)
    footer = f"Moved from corkboard {item.id} · priority {item.priority} · created {item.created}"
    head = (text + "\n\n" if text else "") + footer
    return head + "\n" + marker(item.id, head, missing)


def by_number(ids) -> list[str]:
    return sorted(ids, key=lambda x: (x.split("-")[0], int(x.split("-")[1])))


def digest(head: str) -> str:
    return hashlib.sha256(head.encode()).hexdigest()[:16]


def marker(item_id: str, head: str, unlinked: set) -> str:
    """The marker that ends an issue's body. head is the body before it."""
    ids = f" unlinked:{','.join(by_number(unlinked))}" if unlinked else ""
    return f"<!-- corkboard: {item_id} sha256:{digest(head)}{ids} -->"


def unlinked(body: str) -> tuple[str, list[str], bool | None]:
    """What an issue's marker says: the body before it, the item IDs the run that wrote the body
    had no issue or PR to link to, and whether the body is still as that run wrote it, with
    nothing added before or after the marker. None for an older migrate.py's marker, which can't
    say."""
    found = MARKER.search(body)
    if not found:
        return body, [], None
    head = body[: found.start()].removesuffix("\n")
    if not found.group(2):
        return head, [], None
    ids = found.group(3).split(",") if found.group(3) else []
    intact = digest(head) == found.group(2) and not body[found.end() :].strip()
    return head, ids, intact


def as_text(head: str, ids, prefix: str, links: dict) -> list[str]:
    """Those of ids with an issue or PR to link to that are still text in head. Line ends as
    GitHub's web editor can save them are read as plain ones."""
    text = head.replace("\r\n", "\n")
    return [
        i
        for i in by_number(ids)
        if i in links and link_ids(text, prefix, {i: links[i]})[1]
    ]


def link_unlinked(
    item: Item,
    head: str,
    ids: list[str],
    prefix: str,
    links: dict,
    url: str,
    move: bool,
) -> str:
    """An issue's body, from head, its body before the marker, with each of ids that has an issue
    or PR now linked, and a marker naming the rest. Only the text above the footer changes."""
    now = {i: links[i] for i in ids if i in links}
    text, sep, footer = head.rpartition("\n\n")
    if not sep:
        text, footer = "", head
    missing = set()
    text = relink(text, PurePosixPath(item.path), None, url, now, move, missing)
    text, _ = link_ids(text, prefix, now, missing)
    head = (text + "\n\n" if text else "") + footer
    return head + "\n" + marker(item.id, head, missing & set(ids))


# ---------------------------------------------------------------- the plan


@dataclass
class Plan:
    root: Path
    gh: GitHub
    cork: Corkboard | None
    prefix: str = ""
    docs_move: bool = False
    actions: list = field(default_factory=list)  # (description, function)
    notes: list = field(default_factory=list)  # for the user to look at
    found: list = field(default_factory=list)  # what the scan saw
    board: dict | None = None
    milestones: dict = field(default_factory=dict)  # release name -> milestone number
    links: dict = field(default_factory=dict)  # item ID -> issue or PR URL
    planned: dict = field(default_factory=dict)  # links, with the issues run will open
    issues: dict = field(default_factory=dict)  # item ID -> issue
    on_board: set | None = None  # issue numbers on the board, when it's known

    def do(self, description: str, function) -> None:
        self.actions.append((description, function))

    @property
    def url(self) -> str:
        return f"https://github.com/{self.gh.repo}"


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, encoding="utf-8", check=False
    )
    if done.returncode != 0:
        raise Fail(done.stderr.strip() or f"git {args[0]} failed")
    return done.stdout


def tracked(root: Path, *suffixes: str) -> list[PurePosixPath]:
    return [
        PurePosixPath(p)
        for p in git(root, "ls-files", "-z").split("\0")
        if p and (not suffixes or p.endswith(suffixes)) and local_file(root, root / p)
    ]


def add_views(gh: GitHub) -> None:
    """Make the board's views with board.py views, and print what it did and says, such as which
    view the board opens on, even when it stops partway."""
    said: list[str] = []
    try:
        gh.add_views(said)
    finally:
        for line in said:
            print(f"   {line}")


def ours(gh: GitHub, items: list[dict]) -> set[int]:
    """The numbers of the board's items that are in the repo, as board_state gives them."""
    return {i["number"] for i in items if i["repo"].casefold() == gh.repo.casefold()}


def plan_board(p: Plan) -> None:
    gh = p.gh
    p.board = gh.board()
    if p.board:
        state = gh.board_state(p.board)
        p.on_board = ours(gh, state["items"])
        p.found.append(
            f"board {p.board['number']} ({p.board['title']}) is linked to {gh.repo}"
        )
        missing = [v["name"] for v in gb.VIEWS if v["name"] not in state["views"]]
        update = state["views_to_update"]
        lacking = gb.missing_statuses(p.board)
        status = (
            (
                f"add the status {lacking[0]} to the board"
                if len(lacking) == 1
                else f"add the statuses {' and '.join(lacking)} to the board"
            )
            if lacking
            else ""
        )
        if missing or update or status:
            what = " and ".join(
                part
                for part in (
                    status,
                    missing and f"add the board's missing views: {', '.join(missing)}",
                    update and f"update its views: {', '.join(update)}",
                )
                if part
            )
            p.do(
                f"{what}, with board.py views, which also gives the board a Priority field "
                "if it has none",
                lambda: add_views(gh),
            )
        stale = [
            i
            for i in state["items"]
            if i["state"] in ("CLOSED", "MERGED") and not gb.at_done(i["status"])
        ]
        if stale:
            refs = [gb.named(gh.repo, i["repo"], i["number"]) for i in stale]
            numbers = ", ".join(refs)

            def done():
                for ref in refs:
                    gh.move(ref, "Done")

            p.do(f"move {len(stale)} closed issues and PRs to Done: {numbers}", done)
        if state["workflows_off"]:
            p.notes.append(
                "the board's workflows that are off: "
                + ", ".join(state["workflows_off"])
                + ". The API can't turn one on: switch them on in the board's Workflows settings"
            )
        if state["latest_update"]:
            p.notes.append(
                f"the board's latest status update is from {state['latest_update']}"
            )
        return
    names = {gh.name.casefold()} | ({p.cork.name.casefold()} if p.cork else set())
    named = [
        x for x in gh.projects() if not x["closed"] and x["title"].casefold() in names
    ]
    # A project another repo is linked to is that repo's board, not this one's.
    candidates = [x for x in named if not x["repos"]]
    for x in named:
        if x["repos"]:
            p.notes.append(
                f"project {x['number']} ({x['title']}) has the repo's name but is linked to "
                f"{', '.join(x['repos'])}, so run leaves it alone"
            )
    if candidates:
        pick = candidates[0]
        p.found.append(
            f"no board is linked to {gh.repo}, but project {pick['number']} "
            f"({pick['title']}, {pick['items']} items) has its name"
        )

        def link():
            gh.link_project(pick["number"])
            p.board = gh.board()

        p.do(f"link project {pick['number']} ({pick['title']}) to {gh.repo}", link)
    else:
        title = p.cork.name if p.cork else gh.name
        p.found.append(f"no board is linked to {gh.repo}")

        def create():
            gh.create_project(title)
            p.board = gh.board()

        p.do(f"make a board named {title} and link it to {gh.repo}", create)
    p.do(
        "give the board a Priority field with "
        + ", ".join(p[0] for p in gb.PRIORITIES)
        + " if it has none, the statuses "
        + " and ".join(name for name, *_ in gb.STATUSES)
        + " if it lacks them, and any of its views it lacks: "
        + ", ".join(v["name"] for v in gb.VIEWS),
        lambda: add_views(gh),
    )


def plan_milestones(p: Plan) -> None:
    gh, cork = p.gh, p.cork
    milestones = gh.milestones()
    by_title = {m["title"].casefold(): m for m in milestones}
    wanted = (
        sorted({cork.release_of(i) for i in cork.items.values() if i.open} - {""})
        if cork
        else []
    )
    for name in wanted:
        existing = by_title.get(name.casefold())
        if existing:
            p.milestones[name] = existing["number"]
            if existing["state"] == "closed":
                p.do(
                    f"reopen milestone {name}",
                    lambda n=existing["number"]: gh.set_milestone_state(n, "open"),
                )
            continue
        body, path = cork.releases.get(name, ("", ".project/releases/x.md"))
        text = relink(body, PurePosixPath(path), None, p.url, {}, p.docs_move)

        def make(name=name, text=text):
            p.milestones[name] = gh.create_milestone(name, text)

        p.do(f"make milestone {name}", make)
    wanted_titles = {w.casefold() for w in wanted}
    for m in milestones:
        if (
            m["state"] == "open"
            and gb.milestone_done(m)
            and m["title"].casefold() not in wanted_titles
        ):
            p.do(
                f"close milestone {m['title']}, whose {m['closed_issues']} issues and PRs are all closed",
                lambda n=m["number"]: gh.set_milestone_state(n, "closed"),
            )


def pr_links(p: Plan, ids: set[str]) -> None:
    """Link each ID to the first merged PR whose title names it, unless it has a link already."""
    if not p.prefix:
        return
    for pr in sorted(p.gh.merged_prs(), key=lambda x: x["number"]):
        for item_id in re.findall(rf"\b{re.escape(p.prefix)}-\d+\b", pr["title"]):
            if item_id in ids and item_id not in p.links:
                p.links[item_id] = f"{p.url}/pull/{pr['number']}"


def plan_issues(p: Plan, issues: list[dict]) -> None:
    gh, cork = p.gh, p.cork
    marked = {}
    for issue in issues:
        found = MARKER.search(issue["body"] or "")
        if found:
            marked[found.group(1)] = issue
    p.issues = dict(marked)
    for item_id, issue in marked.items():
        p.links[item_id] = f"{p.url}/issues/{issue['number']}"
    pr_links(p, {i.id for i in cork.items.values() if not i.open})
    open_items = sorted(
        (i for i in cork.items.values() if i.open),
        key=lambda i: int(i.id.split("-")[1]),
    )
    todo = [i for i in open_items if i.id not in marked]
    if len(todo) < len(open_items):
        p.found.append(
            f"{len(open_items) - len(todo)} open items already have issues: "
            + ", ".join(
                f"{i.id} (#{marked[i.id]['number']})"
                for i in open_items
                if i.id in marked
            )
        )
    p.planned = {**p.links, **{i.id: f"{p.url}/issues/new" for i in todo}}

    have = gh.labels()
    wanted = sorted(
        {lb for i in todo for lb in i.labels + (["bug"] if i.type == "bug" else [])}
    )
    new_labels = [lb for lb in wanted if lb.casefold() not in have]
    if new_labels:

        def labels():
            for lb in new_labels:
                gh.create_label(lb)

        p.do(f"make labels {', '.join(new_labels)}", labels)
    if todo:
        kinds = [
            (t, sum(1 for i in todo if i.type == t)) for t in ("epic", "task", "bug")
        ]
        states = [
            (s, sum(1 for i in todo if STATUS[i.status] == s))
            for s in ("In Progress", "Todo")
        ]

        def create():
            for item in todo:
                labels = item.labels + (["bug"] if item.type == "bug" else [])
                milestone = p.milestones.get(cork.release_of(item))
                body = issue_body(item, cork.prefix, p.links, p.url, p.docs_move)
                number, node = gh.create_issue(item.title, body, labels, milestone)
                p.issues[item.id] = {
                    "number": number,
                    "id": node,
                    "parent": None,
                    "blocked_by": set(),
                    "body": body,
                    "new": True,
                }
                p.links[item.id] = f"{p.url}/issues/{number}"
                gh.add_to_board(p.board, node, STATUS[item.status])
                print(f"   #{number} {item.id} {item.title} ({STATUS[item.status]})")

        p.do(
            f"open {len(todo)} issues ("
            + ", ".join(f"{n} {k}{'s' if n != 1 else ''}" for k, n in kinds if n)
            + ") on the board ("
            + ", ".join(f"{n} {s}" for s, n in states if n)
            + ")",
            create,
        )

    subs = [
        i for i in open_items if i.parent in cork.items and cork.items[i.parent].open
    ]
    blocks = [
        (i, b)
        for i in open_items
        for b in i.blocked_by
        if b in cork.items and cork.items[b].open
    ]
    off_board = [
        i
        for i in open_items
        if i.id in marked and marked[i.id]["number"] not in (p.on_board or set())
    ]
    if off_board:

        def board_them():
            # Checked again now, as a board linked by this run may hold some already.
            have = ours(gh, gh.board_state(p.board)["items"])
            for item in off_board:
                if marked[item.id]["number"] not in have:
                    gh.add_to_board(p.board, marked[item.id]["id"], STATUS[item.status])

        p.do(
            f"put {len(off_board)} issues opened before on the board, if they aren't on it: "
            + ", ".join(f"#{marked[i.id]['number']}" for i in off_board),
            board_them,
        )
    new_subs = [i for i in subs if i.id not in marked or marked[i.id]["parent"] is None]
    new_blocks = [
        (i, b)
        for i, b in blocks
        if i.id not in marked
        or b not in marked
        or marked[b]["number"] not in marked[i.id]["blocked_by"]
    ]
    if new_subs or new_blocks:

        def relate():
            for item in new_subs:
                gh.add_sub_issue(p.issues[item.parent]["id"], p.issues[item.id]["id"])
            for item, blocker in new_blocks:
                gh.add_blocked_by(p.issues[item.id]["id"], p.issues[blocker]["id"])

        p.do(
            f"make {len(new_subs)} sub-issues and {len(new_blocks)} blocked-by links",
            relate,
        )
    # Issues an earlier run opened with item IDs it had nothing to link to yet, as a run cut short
    # leaves them. Their markers name those IDs, so only they are linked, and only in a body no
    # one has edited since: an edited one is the user's.
    earlier = []
    for item in open_items:
        if item.id not in marked:
            continue
        issue = marked[item.id]
        head, ids, intact = unlinked(issue["body"] or "")
        if intact:
            if any(i in p.planned for i in ids):
                earlier.append(item)
            continue
        # Edited since, or opened by an older migrate.py, whose marker doesn't list the IDs it
        # left as text: name the ones still text that have something to link to now.
        # The footer names the issue's own ID, which is never one to link.
        left = as_text(
            head,
            (set(ids) if intact is False else set(p.planned)) - {item.id},
            cork.prefix,
            p.planned,
        )
        if left:
            why = (
                "it has been edited since migrate opened it"
                if intact is False
                else "an older migrate.py opened it"
            )
            p.notes.append(
                f"#{issue['number']} ({item.id}) has {', '.join(left)} as text, which run "
                f"doesn't link, as {why}: link them to their issues and PRs by hand"
            )
    if todo or earlier:

        def bodies():
            for item in todo:
                issue = p.issues[item.id]
                body = issue_body(item, cork.prefix, p.links, p.url, p.docs_move)
                if body != issue["body"]:
                    gh.edit_body(issue["number"], body)
            for item in earlier:
                issue = marked[item.id]
                head, ids, intact = unlinked(issue["body"] or "")
                if not intact:
                    continue
                body = link_unlinked(
                    item, head, ids, cork.prefix, p.links, p.url, p.docs_move
                )
                if body != issue["body"]:
                    gh.edit_body(issue["number"], body)

        where = []
        if todo:
            where.append("the new issues")
        if earlier:
            where.append(
                ", ".join(f"#{marked[i.id]['number']}" for i in earlier)
                + ", which an earlier run opened,"
            )
        p.do(
            f"link the item IDs in {' and in '.join(where)} to their issues and PRs",
            bodies,
        )


def file_edits(p: Plan, links: dict, missing: set | None = None) -> dict:
    """Each changed text file's new text and how many IDs it links, by its path after the move."""
    edits = {}
    for path in tracked(p.root, ".md", ".markdown"):
        if path.is_relative_to(".project/items") or path.is_relative_to(
            ".project/releases"
        ):
            continue
        old = (p.root / path).read_text()
        new_path = moved(path, p.docs_move)
        text = relink(old, path, new_path, p.url, links, p.docs_move)
        text, count = link_ids(text, p.prefix, links, missing)
        if text != old or new_path != path:
            edits[new_path] = (text, count)
    if p.docs_move:
        for name in ("mkdocs.yml", "mkdocs.yaml", "zensical.toml"):
            f = p.root / name
            if local_file(p.root, f) and ".project/docs" in f.read_text():
                edits[PurePosixPath(name)] = (
                    f.read_text().replace(".project/docs", "docs"),
                    0,
                )
    return edits


def plan_files(p: Plan) -> None:
    root, cork = p.root, p.cork
    missing = set()
    preview = file_edits(p, p.planned or p.links, missing)
    linked = {str(k): n for k, (_, n) in preview.items() if n}
    if missing:
        named = []
        for item_id in sorted(missing, key=lambda x: int(x.split("-")[1])):
            item = cork.items.get(item_id) if cork else None
            named.append(f"{item_id} ({item.status})" if item else item_id)
        p.notes.append(
            "no open item or merged PR to link these IDs to, so they stay as text: "
            + ", ".join(named)
        )
    said = []
    if p.docs_move:
        said.append(
            f"move .project/docs/ ({len(cork.docs)} files) to docs/ and fix the links to and from it"
        )
    if linked:
        said.append(
            f"link {sum(linked.values())} item IDs in {len(linked)} files to their issues and PRs: "
            + ", ".join(f"{k} ({n})" for k, n in sorted(linked.items()))
        )
    if not said and preview:
        said.append(f"fix links in {len(preview)} files")
    if said:

        def apply():
            # Worked out from the files as they are before the move, with every issue made.
            edits = file_edits(p, p.links)
            if p.docs_move:
                reject_link(root / "docs")
                if (root / "docs").is_dir():
                    (root / "docs").rmdir()
                git(root, "mv", str(OLD_DOCS), str(NEW_DOCS))
            for path, (text, _) in edits.items():
                write_local(root, root / path, text)

        p.do("; ".join(said), apply)
    if cork:
        gone = [
            x
            for x in (".project/items", ".project/releases", ".project/config.yml")
            if (root / x).exists()
        ]
        if gone:
            p.do(
                "remove " + ", ".join(gone) + " (git history keeps them)",
                lambda: git(root, "rm", "-r", "-q", *gone),
            )


def write_local(root: Path, path: Path, text: str) -> None:
    # Recheck after the GitHub calls and any docs move.
    if not local_file(root, path):
        raise Fail(f"expected a regular file in this checkout at {path}")
    path.write_text(text)


def write_file(root: Path, path: Path, text: str):
    return lambda: write_local(root, path, text)


def plan_ignores(p: Plan) -> None:
    for path in tracked(p.root):
        if not re.fullmatch(r"\.[a-z]*ignore", path.name):
            continue
        lines = (p.root / path).read_text().splitlines(keepends=True)
        keep, dropped = [], False
        for line in lines:
            if line.strip() in IGNORE_LINES:
                dropped = True
                if (
                    keep
                    and keep[-1].lstrip().startswith("#")
                    and "corkboard" in keep[-1].casefold()
                ):
                    keep.pop()
                continue
            keep.append(line)
        if dropped:
            p.do(
                f"remove the .project/ lines from {path}",
                write_file(p.root, p.root / path, "".join(keep)),
            )


def plan_mentions(p: Plan) -> None:
    ignored = {".gitignore", ".prettierignore"}
    for path in tracked(p.root, ".md", ".markdown", ".json", ".yml", ".yaml", ".toml"):
        if path.is_relative_to(".project") or path.name in ignored:
            continue
        text = (p.root / path).read_text(errors="replace")
        for number, line in enumerate(text.splitlines(), 1):
            if "corkboard" in line.casefold():
                p.notes.append(f"{path}:{number} names corkboard: {line.strip()[:160]}")


def make_plan(root: Path, gh: GitHub, prefix: str | None = None) -> Plan:
    p = Plan(root, gh, load_corkboard(root))
    p.prefix = p.cork.prefix if p.cork else (prefix or "")
    issues = gh.issues()
    if p.cork:
        n_open = sum(1 for i in p.cork.items.values() if i.open)
        p.found.append(
            f"corkboard in .project/: {len(p.cork.items)} items ({n_open} open), "
            f"{len(p.cork.releases)} releases, {len(p.cork.docs)} docs, IDs {p.cork.prefix}-N"
        )
        if p.cork.docs:
            reject_link(root / "docs")
            if (root / "docs").exists() and any((root / "docs").iterdir()):
                p.notes.append(
                    "docs/ already has files, so .project/docs/ stays where it is: move its pages by hand"
                )
            else:
                p.docs_move = True
    plan_board(p)
    plan_milestones(p)
    if p.cork:
        plan_issues(p, issues)
    elif p.prefix:
        ids = set()
        for path in tracked(root, ".md", ".markdown"):
            ids |= set(
                re.findall(rf"\b{re.escape(p.prefix)}-\d+\b", (root / path).read_text())
            )
        pr_links(p, ids)
    if p.cork or p.prefix:
        plan_files(p)
    plan_ignores(p)
    plan_mentions(p)
    return p


def report(p: Plan) -> str:
    lines = [f"{p.root} ({p.gh.repo})", "Found:"] + [f"  {x}" for x in p.found]
    if p.actions:
        lines.append("run would:")
        lines += [f"  {n}. {d}" for n, (d, _) in enumerate(p.actions, 1)]
    else:
        lines.append("Nothing to migrate.")
    if p.notes:
        lines.append("For you to look at:")
        lines += [f"  - {x}" for x in p.notes]
    return "\n".join(lines)


def repo_root(cwd: Path) -> Path:
    top = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=cwd,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    if top.returncode != 0:
        raise Fail("not in a git repo")
    return Path(top.stdout.strip())


def main(argv: list[str] | None = None, github=None) -> int:
    parser = argparse.ArgumentParser(
        description="Move a repo's work from corkboard to GitHub, and fix older board setups."
    )
    parser.add_argument(
        "command",
        choices=("scan", "run"),
        help="scan reads only; run makes the changes",
    )
    parser.add_argument(
        "--project", type=int, help="the board's number, when the repo has several"
    )
    parser.add_argument(
        "--prefix",
        help="the item ID prefix, such as AP, to link IDs to PRs in a repo whose .project/ is gone",
    )
    args = parser.parse_args(argv)
    try:
        root = repo_root(Path.cwd())
        os.chdir(root)
        gh = github or GitHub(gb.this_repo(), args.project)
        p = make_plan(root, gh, args.prefix)
        if args.command == "scan":
            print(report(p))
            return 0
        for n, (description, function) in enumerate(p.actions, 1):
            print(f"{n}. {description}")
            function()
        print("Done." if p.actions else "Nothing to migrate.")
        if p.notes:
            print("For you to look at:")
            print("\n".join(f"  - {x}" for x in p.notes))
    except gb.Rerun as problem:
        # What the run did comes before the error when stdout, buffered in a pipe, and stderr
        # go to one place.
        sys.stdout.flush()
        # A run finds what an earlier one made, such as an issue by its marker, and skips it.
        print(
            f"migrate.py: {problem}. Run migrate.py run again, which skips what this run made",
            file=sys.stderr,
        )
        return 1
    except Fail as problem:
        sys.stdout.flush()
        print(f"migrate.py: {problem}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    # Windows would use an old code page here, which lacks many characters, such as arrows
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
