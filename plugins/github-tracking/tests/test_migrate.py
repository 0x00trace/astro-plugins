import contextlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path, PurePosixPath
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))
import board
import migrate

URL = "https://github.com/me/game"


class FakeGitHub:
    """The GitHub calls migrate.py makes, kept in memory, with every change logged."""

    def __init__(self, linked=True):
        self.repo, self.owner, self.name, self.project = "me/game", "me", "game", None
        self.calls = []
        self.issue_list = []  # {number, id, state, body, title, labels, milestone, parent, blocked_by}
        self.prs = []
        self.milestone_list = []
        self.label_set = {"bug"}
        self.project_list = []
        self.board_items = {}  # issue number -> status
        self.closed_items = []  # {number, state, status}, on the board already
        self.views = {v["name"] for v in board.VIEWS}
        self.views_to_update = []
        # The board's Status options.
        self.statuses = ["Waiting on you", "Todo", "In Progress", "In Review", "Done"]
        self.workflows_off = []
        self.latest_update = None
        self.linked = linked
        self.next_number = 100

    def log(self, *call):
        self.calls.append(call)

    # reads
    def issues(self):
        return [
            {k: i[k] for k in ("number", "id", "state", "body", "parent", "blocked_by")}
            for i in self.issue_list
        ]

    def merged_prs(self):
        return list(self.prs)

    def milestones(self):
        return [dict(m) for m in self.milestone_list]

    def labels(self):
        return {x.casefold() for x in self.label_set}

    def board(self):
        if not self.linked:
            return None
        return {
            "id": "PB",
            "number": 7,
            "title": "game",
            "field": {
                "id": "F",
                "options": [{"id": s, "name": s} for s in self.statuses],
            },
        }

    def board_state(self, b):
        return {
            "views": set(self.views),
            "views_to_update": list(self.views_to_update),
            "workflows_off": list(self.workflows_off),
            "items": [
                {"number": n, "repo": self.repo, "state": "OPEN", "status": st}
                for n, st in self.board_items.items()
            ]
            + [{"repo": self.repo} | i for i in self.closed_items],
            "latest_update": self.latest_update,
        }

    def projects(self):
        return list(self.project_list)

    # writes
    def link_project(self, number):
        self.log("link_project", number)
        self.linked = True

    def create_project(self, title):
        self.log("create_project", title)
        self.linked = True
        return 9

    def add_views(self, said=None):
        self.log("add_views")
        self.views = {v["name"] for v in board.VIEWS}
        self.views_to_update = []
        self.statuses = ["Waiting on you", "Todo", "In Progress", "In Review", "Done"]
        return []

    def create_milestone(self, title, description):
        self.log("create_milestone", title, description)
        number = len(self.milestone_list) + 1
        self.milestone_list.append(
            {
                "number": number,
                "title": title,
                "state": "open",
                "open_issues": 0,
                "closed_issues": 0,
            }
        )
        return number

    def set_milestone_state(self, number, state):
        self.log("set_milestone_state", number, state)

    def create_label(self, name):
        self.log("create_label", name)
        self.label_set.add(name)

    def create_issue(self, title, body, labels, milestone):
        self.next_number += 1
        n = self.next_number
        self.log("create_issue", n, title)
        self.issue_list.append(
            {
                "number": n,
                "id": f"I{n}",
                "state": "OPEN",
                "body": body,
                "title": title,
                "labels": labels,
                "milestone": milestone,
                "parent": None,
                "blocked_by": set(),
            }
        )
        return n, f"I{n}"

    def issue(self, number):
        return next(i for i in self.issue_list if i["number"] == number)

    def by_node(self, node):
        return next(i for i in self.issue_list if i["id"] == node)

    def edit_body(self, number, body):
        self.log("edit_body", number)
        self.issue(number)["body"] = body

    def add_to_board(self, b, node, status):
        self.log("add_to_board", node, status)
        self.board_items[self.by_node(node)["number"]] = status

    def add_sub_issue(self, parent, child):
        self.log("add_sub_issue", parent, child)
        self.by_node(child)["parent"] = self.by_node(parent)["number"]

    def add_blocked_by(self, issue, blocker):
        self.log("add_blocked_by", issue, blocker)
        self.by_node(issue)["blocked_by"].add(self.by_node(blocker)["number"])

    def move(self, number, status):
        self.log("move", number, status)

    def writes(self):
        return [c for c in self.calls]


def item(id, type="task", status="todo", body="", **fields):
    lines = [
        "---",
        f"id: {id}",
        f"type: {type}",
        f"title: {fields.pop('title', 'Do ' + id)}",
        f"status: {status}",
        "priority: medium",
        "owner: claude",
        "created: 2026-11-15",
    ]
    lines += [f"{k}: {v}" for k, v in fields.items()]
    return "\n".join(lines) + "\n---\n" + body


class RepoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "game"
        self.root.mkdir()
        self.git("init", "-q")
        self.gh = FakeGitHub()

    def git(self, *args):
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
            cwd=self.root,
            check=True,
            capture_output=True,
        )

    def write(self, files):
        for path, text in files.items():
            f = self.root / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "files", "--allow-empty")

    def run_migrate(self, command, *args):
        out, err = io.StringIO(), io.StringIO()
        with (
            contextlib.chdir(self.root),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = migrate.main([command, *args], github=self.gh)
        return code, out.getvalue(), err.getvalue()

    def read(self, path):
        return (self.root / path).read_text()

    def tree(self):
        return sorted(
            p.relative_to(self.root).as_posix()
            for p in self.root.rglob("*")
            if p.is_file() and ".git" not in p.relative_to(self.root).parts
        )


class CorkboardRepo(RepoTest):
    """A repo like project-spaceport: open and done items, a release, docs and an ignore line."""

    def setUp(self):
        super().setUp()
        self.gh.prs = [{"number": 12, "title": "feat: drag cards (EX-2)"}]
        self.write(
            {
                ".project/config.yml": "name: Game\nprefix: EX\n",
                ".project/releases/alpha.md": "---\nname: alpha\nstatus: planned\n---\n"
                "Players log in. Design: [0001](../docs/decisions/0001-logins.md).\n",
                ".project/items/EX-1-accounts.md": item(
                    "EX-1", "epic", "in-progress", "Accounts.\n", release="alpha"
                ),
                ".project/items/EX-2-drag.md": item(
                    "EX-2", status="done", body="Done work.\n"
                ),
                ".project/items/EX-3-login.md": item(
                    "EX-3",
                    status="in-progress",
                    title='"Log in: with a screen"',
                    parent="EX-1",
                    labels="[ui, accounts]",
                    blocked_by="[EX-2, EX-4]",
                    body="Builds on EX-2 and EX-4. See [the spec](../docs/accounts.md).\n\n"
                    "```\nEX-4 in code stays\n```\n\n## Subtasks\n- [ ] Screen\n- [x] Server\n\n"
                    "## Log\n- 2026-11-15 17:50 claude: created\n",
                ),
                ".project/items/EX-4-server.md": item(
                    "EX-4", "bug", "todo", "The server drops.\n", parent="EX-1"
                ),
                ".project/items/EX-5-old.md": item("EX-5", status="cancelled"),
                ".project/docs/accounts.md": "# Accounts\n\nEX-3 adds the screen. See [CLI](cli.md), "
                "[the code](../../src/login.py) and [EX-1](../items/EX-1-accounts.md).\n",
                ".project/docs/decisions/0001-logins.md": "# Logins\n\nSee [accounts](../accounts.md).\n",
                ".project/docs/cli.md": "# CLI\n\n`EX-4` in code stays, EX-9 has no issue.\n",
                "PROJECT.md": "# Game\n\nSee [0001](.project/docs/decisions/0001-logins.md). "
                "EX-1 is in progress, EX-2 merged, and [EX-3](https://x.example/EX-3) is linked already.\n",
                "src/login.py": "print('EX-3')\n",
                ".prettierignore": "dist/\n# corkboard writes these files and owns their format\n.project/\n",
                "CLAUDE.md": "# Rules\n\nTrack work with corkboard.\n",
            }
        )


class MigrationLinkTest(CorkboardRepo):
    def test_reject_linked_issue_input_before_any_write(self):
        outside = self.root.parent / "private.md"
        outside.write_text(item("EX-6", body="Private notes."))
        (self.root / ".project/items/EX-6.md").symlink_to(outside)
        code, _, err = self.run_migrate("scan")
        self.assertNotEqual(code, 0)
        self.assertIn("symlink", err)
        self.assertEqual(self.gh.calls, [])

    def test_leave_linked_text_and_ignore_files_alone(self):
        for name, text in (
            ("notes.md", "EX-1"),
            ("mkdocs.yml", "docs_dir: .project/docs"),
            (".customignore", ".project/\n"),
        ):
            outside = self.root.parent / name
            outside.write_text(text)
            (self.root / name).symlink_to(outside)
        self.write({})
        code, _, err = self.run_migrate("run")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.read("notes.md"), "EX-1")
        self.assertEqual(self.read("mkdocs.yml"), "docs_dir: .project/docs")
        self.assertEqual(self.read(".customignore"), ".project/\n")

    def test_stop_before_planning_a_move_to_a_linked_docs_folder(self):
        outside = self.root.parent / "elsewhere"
        outside.mkdir()
        (self.root / "docs").symlink_to(outside, target_is_directory=True)
        code, _, err = self.run_migrate("scan")
        self.assertNotEqual(code, 0)
        self.assertIn("symlink", err)


class ScanTest(CorkboardRepo):
    def test_scan_says_what_run_would_do_and_changes_nothing(self):
        before = {p: self.read(p) for p in self.tree()}
        code, out, err = self.run_migrate("scan")
        self.assertEqual(code, 0, err)
        self.assertEqual({p: self.read(p) for p in self.tree()}, before)
        self.assertEqual(self.gh.calls, [])
        self.assertIn(
            "corkboard in .project/: 5 items (3 open), 1 releases, 3 docs, IDs EX-N",
            out,
        )
        self.assertIn("1. make milestone alpha", out)
        self.assertIn("make labels accounts, ui", out)
        self.assertIn(
            "open 3 issues (1 epic, 1 task, 1 bug) on the board (2 In Progress, 1 Todo)",
            out,
        )
        self.assertIn("make 2 sub-issues and 1 blocked-by links", out)
        self.assertIn(
            "move .project/docs/ (3 files) to docs/ and fix the links to and from it",
            out,
        )
        self.assertIn(
            "remove .project/items, .project/releases, .project/config.yml", out
        )
        self.assertIn("remove the .project/ lines from .prettierignore", out)
        self.assertIn("CLAUDE.md:3 names corkboard: Track work with corkboard.", out)
        self.assertIn(
            "no open item or merged PR to link these IDs to, so they stay as text: EX-9",
            out,
        )


class RunTest(CorkboardRepo):
    def setUp(self):
        super().setUp()
        self.code, self.out, self.err = self.run_migrate("run")
        self.assertEqual(self.code, 0, self.err)
        self.issues = {i["title"]: i for i in self.gh.issue_list}

    def test_open_items_become_issues_and_done_ones_stay_in_history(self):
        self.assertEqual(
            sorted(self.issues), ["Do EX-1", "Do EX-4", "Log in: with a screen"]
        )

    def test_an_issue_keeps_the_items_text_its_labels_and_its_milestone(self):
        login = self.issues["Log in: with a screen"]
        self.assertEqual(login["labels"], ["ui", "accounts"])
        self.assertEqual(login["milestone"], 1)  # its epic's release
        body = login["body"]
        self.assertIn("## Subtasks\n- [ ] Screen\n- [x] Server", body)
        self.assertIn(
            "<details><summary>Corkboard log</summary>\n\n- 2026-11-15 17:50 claude: created",
            body,
        )
        self.assertRegex(
            body,
            r"Moved from corkboard EX-3 · priority medium · created 2026-11-15\n"
            r"<!-- corkboard: EX-3 sha256:[0-9a-f]{16} -->\Z",
        )
        self.assertEqual(self.issues["Do EX-4"]["labels"], ["bug"])

    def test_ids_in_an_issue_link_to_issues_and_prs_but_not_inside_code(self):
        body = self.issues["Log in: with a screen"]["body"]
        server = self.issues["Do EX-4"]["number"]
        self.assertIn(
            f"Builds on [EX-2]({URL}/pull/12) and [EX-4]({URL}/issues/{server}).", body
        )
        self.assertIn("```\nEX-4 in code stays\n```", body)
        self.assertIn(f"[the spec]({URL}/blob/HEAD/docs/accounts.md)", body)

    def test_the_milestone_links_the_moved_docs(self):
        made = next(c for c in self.gh.calls if c[0] == "create_milestone")
        self.assertEqual(
            made[2],
            f"Players log in. Design: [0001]({URL}/blob/HEAD/docs/decisions/0001-logins.md).",
        )

    def test_statuses_parents_and_blockers(self):
        accounts, login, server = (
            self.issues[t] for t in ("Do EX-1", "Log in: with a screen", "Do EX-4")
        )
        self.assertEqual(self.gh.board_items[accounts["number"]], "In Progress")
        self.assertEqual(self.gh.board_items[login["number"]], "In Progress")
        self.assertEqual(self.gh.board_items[server["number"]], "Todo")
        self.assertEqual(login["parent"], accounts["number"])
        self.assertEqual(server["parent"], accounts["number"])
        # EX-2 is done, so only the open blocker becomes a link.
        self.assertEqual(login["blocked_by"], {server["number"]})

    def test_docs_move_with_their_links_fixed(self):
        self.assertFalse((self.root / ".project").exists())
        accounts = self.issues["Do EX-1"]["number"]
        login = self.issues["Log in: with a screen"]["number"]
        self.assertEqual(
            self.read("docs/accounts.md"),
            f"# Accounts\n\n[EX-3]({URL}/issues/{login}) adds the screen. See [CLI](cli.md), "
            f"[the code](../src/login.py) and [EX-1]({URL}/issues/{accounts}).\n",
        )
        self.assertEqual(
            self.read("docs/decisions/0001-logins.md"),
            "# Logins\n\nSee [accounts](../accounts.md).\n",
        )
        self.assertEqual(
            self.read("docs/cli.md"),
            "# CLI\n\n`EX-4` in code stays, EX-9 has no issue.\n",
        )

    def test_project_md_links_the_moved_docs_and_the_ids(self):
        accounts = self.issues["Do EX-1"]["number"]
        self.assertEqual(
            self.read("PROJECT.md"),
            f"# Game\n\nSee [0001](docs/decisions/0001-logins.md). [EX-1]({URL}/issues/{accounts}) is in "
            f"progress, [EX-2]({URL}/pull/12) merged, and [EX-3](https://x.example/EX-3) is linked already.\n",
        )
        self.assertEqual(self.read("src/login.py"), "print('EX-3')\n")

    def test_the_move_is_a_git_rename_and_the_rest_of_project_is_removed(self):
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertIn(
            "R  .project/docs/decisions/0001-logins.md -> docs/decisions/0001-logins.md",
            status,
        )
        self.assertIn("D  .project/items/EX-1-accounts.md", status)
        self.assertIn("D  .project/config.yml", status)

    def test_the_ignore_line_and_its_corkboard_comment_go(self):
        self.assertEqual(self.read(".prettierignore"), "dist/\n")

    def test_a_second_run_changes_nothing(self):
        calls = len(self.gh.calls)
        before = {p: self.read(p) for p in self.tree()}
        code, _out, err = self.run_migrate("run")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.gh.calls[calls:], [])
        self.assertEqual({p: self.read(p) for p in self.tree()}, before)


class PagesTest(CorkboardRepo):
    """GitHub's REST lists give 100 a page, and the rest only when the next page is asked for."""

    def read_pages(self, milestones=(), labels=()):
        """Have the fake read the repo's milestones and labels with migrate.GitHub's own calls,
        from a gh that gives 100 a page."""
        lists = {"milestones": list(milestones), "labels": list(labels)}

        def gh(*args, **_):
            self.assertEqual(args[0], "api")
            url = args[1]
            what = url.split("?")[0].rsplit("/", 1)[1]
            page = re.search(r"[?&]page=(\d+)", url)
            at = (int(page.group(1)) - 1) * 100 if page else 0
            return json.dumps(lists[what][at : at + 100])

        patcher = mock.patch.object(board, "gh", gh)
        patcher.start()
        self.addCleanup(patcher.stop)
        real = migrate.GitHub(self.gh.repo, None)
        self.gh.milestones, self.gh.labels = real.milestones, real.labels

    def milestone(self, number, title, state="closed", open_issues=0, closed_issues=1):
        return {
            "number": number,
            "title": title,
            "state": state,
            "open_issues": open_issues,
            "closed_issues": closed_issues,
        }

    def test_scan_sees_milestones_past_the_first_100(self):
        milestones = [self.milestone(n, f"M{n}") for n in range(1, 121)]
        milestones[109] = self.milestone(110, "alpha", "open", 1, 0)
        milestones[114] = self.milestone(115, "Shipped", "open", 0, 3)
        self.read_pages(milestones=milestones, labels=[{"name": "bug"}])
        code, out, err = self.run_migrate("scan")
        self.assertEqual(code, 0, err)
        self.assertNotIn("make milestone alpha", out)
        self.assertIn(
            "close milestone Shipped, whose 3 issues and PRs are all closed", out
        )

    def test_run_makes_no_label_the_repo_has_past_the_first_100(self):
        labels = [{"name": f"l{n}"} for n in range(120)]
        labels[5], labels[50], labels[110] = (
            {"name": "bug"},
            {"name": "accounts"},
            {"name": "UI"},
        )
        self.read_pages(labels=labels)
        code, _, err = self.run_migrate("run")
        self.assertEqual(code, 0, err)
        self.assertEqual([c for c in self.gh.calls if c[0] == "create_label"], [])


class WorkflowsOffTest(unittest.TestCase):
    def test_scan_names_only_the_workflows_init_asks_for(self):
        # GitHub makes some workflows off, such as Auto-archive items, which init doesn't ask
        # for, so naming them would contradict doctor (review of #341).
        page = {
            "createdAt": "2026-10-01T00:00:00Z",
            "workflows": {
                "nodes": [
                    {"name": "Item closed", "enabled": False},
                    {"name": "Auto-archive items", "enabled": False},
                ]
            },
            "views": {"nodes": []},
            "fields": {"nodes": []},
            "statusUpdates": {"nodes": []},
            "items": {"pageInfo": {"hasNextPage": False}, "nodes": []},
        }
        with mock.patch.object(board, "graphql", return_value={"node": page}):
            state = migrate.GitHub("me/game", None).board_state({"id": "P"})
        self.assertEqual(
            state["workflows_off"],
            ["Item closed", "Pull request merged", "Auto-add sub-issues to project"],
        )

    def test_scan_counts_a_workflow_the_board_doesn_t_list_as_off(self):
        page = {
            "createdAt": "2026-10-01T00:00:00Z",
            "workflows": {
                "nodes": [
                    {"name": "Item closed", "enabled": True},
                    {"name": "Auto-add sub-issues to project", "enabled": True},
                ]
            },
            "views": {"nodes": []},
            "fields": {"nodes": []},
            "statusUpdates": {"nodes": []},
            "items": {"pageInfo": {"hasNextPage": False}, "nodes": []},
        }
        with mock.patch.object(board, "graphql", return_value={"node": page}):
            state = migrate.GitHub("me/game", None).board_state({"id": "P"})
        self.assertEqual(state["workflows_off"], ["Pull request merged"])


class GraphQLPagesTest(unittest.TestCase):
    """GitHub's GraphQL connections give at most 100 a page, and the rest from a cursor."""

    def setUp(self):
        # An owner with 120 boards, the last linked to 150 repos, and an issue blocked by 120.
        self.boards = [f"B{n}" for n in range(1, 121)]
        self.repos = [f"me/r{n}" for n in range(150)]
        self.blockers = list(range(1000, 1120))
        patcher = mock.patch.object(board, "graphql", self.graphql)
        patcher.start()
        self.addCleanup(patcher.stop)

    def page(self, items, query, field, after, node):
        first = int(re.search(rf"{field}\(first:(\d+)", query).group(1))
        at = int(after) if after else 0
        return {
            "pageInfo": {
                "hasNextPage": at + first < len(items),
                "endCursor": str(at + first),
            },
            "nodes": [node(x) for x in items[at : at + first]],
        }

    def graphql(self, query, *, once=False, **vars):
        after = vars.get("after")
        repos = lambda after: self.page(
            self.repos, query, "repositories", after, lambda r: {"nameWithOwner": r}
        )
        blocked = lambda after: self.page(
            self.blockers,
            query,
            "blockedBy",
            after,
            lambda n: {"number": n, "id": f"I{n}"},
        )
        if "node(id:" in query and getattr(self, "gone", False) and after:
            return {"node": None}
        if "node(id:" in query:
            return {
                "node": {
                    "repositories" if "repositories(" in query else "blockedBy": (
                        repos(after) if "repositories(" in query else blocked(after)
                    )
                }
            }
        if "projectsV2(" in query:
            return {
                "repositoryOwner": {
                    "projectsV2": self.page(
                        self.boards,
                        query,
                        "projectsV2",
                        after,
                        lambda b: {
                            "id": b,
                            "number": int(b[1:]),
                            "title": b,
                            "closed": False,
                            "items": {"totalCount": 0},
                            "repositories": repos(None),
                        },
                    )
                }
            }
        if "issues(" in query:
            issue = {
                "number": 1,
                "id": "I1",
                "state": "OPEN",
                "body": "",
                "parent": None,
                "blockedBy": blocked(None),
            }
            return {
                "repository": {
                    "issues": {"pageInfo": {"hasNextPage": False}, "nodes": [issue]}
                }
            }
        raise AssertionError(query)

    def test_projects_reads_every_board_and_every_repo_linked_to_one(self):
        found = migrate.GitHub("me/game", None).projects()
        self.assertEqual([x["title"] for x in found], self.boards)
        self.assertEqual(found[-1]["repos"], self.repos)

    def test_issues_reads_every_issue_an_issue_is_blocked_by(self):
        found = migrate.GitHub("me/game", None).issues()
        self.assertEqual(found[0]["blocked_by"], set(self.blockers))

    def test_an_issue_gone_while_its_links_are_read_is_an_error(self):
        # Deleted between two pages: a Fail, which add_blocked_by's check after a gateway error
        # turns into that error, not a TypeError that hides it.
        self.gone = True
        with self.assertRaisesRegex(board.Fail, "went while its blockedBy were read"):
            migrate.blockers("I1")

    def test_blockers_reads_every_one(self):
        self.assertEqual(migrate.blockers("I1"), {f"I{n}" for n in self.blockers})


class RerunTest(CorkboardRepo):
    def test_a_run_cut_short_finishes_what_is_missing_and_opens_no_duplicates(self):
        self.run_migrate("run")
        login = next(
            i for i in self.gh.issue_list if i["title"] == "Log in: with a screen"
        )
        login["parent"] = None
        login["body"] = "Edited by hand.\n<!-- corkboard: EX-3 -->"
        self.git(
            "reset", "-q", "--hard"
        )  # the files as they were, as if run stopped before them
        self.gh.calls.clear()
        code, _out, err = self.run_migrate("run")
        self.assertEqual(code, 0, err)
        self.assertEqual(len(self.gh.issue_list), 3)
        made = [c[0] for c in self.gh.calls]
        self.assertNotIn("create_issue", made)
        self.assertNotIn(
            "edit_body", made
        )  # an issue made before is the user's to edit
        self.assertEqual(made.count("add_sub_issue"), 1)
        self.assertEqual(login["body"], "Edited by hand.\n<!-- corkboard: EX-3 -->")
        self.assertFalse((self.root / ".project").exists())


class CutShortTest(CorkboardRepo):
    """A run that stops after opening EX-1's issue, before EX-3's and EX-4's."""

    def setUp(self):
        super().setUp()
        self.write(
            {
                ".project/items/EX-1-accounts.md": item(
                    "EX-1",
                    "epic",
                    "in-progress",
                    "Accounts: EX-3, EX-4 and EX-5. See [the login](EX-3-login.md).\n",
                )
            }
        )
        create = self.gh.create_issue

        def create_one(title, *args):
            if self.gh.issue_list:
                raise board.Fail("gh: Something went wrong (HTTP 400)")
            return create(title, *args)

        self.gh.create_issue = create_one
        code, _out, err = self.run_migrate("run")
        self.assertEqual(code, 1)
        self.assertIn("HTTP 400", err)
        self.accounts = self.gh.issue_list[0]
        self.gh.create_issue = create
        self.gh.calls.clear()

    def numbers(self):
        return [
            next(i for i in self.gh.issue_list if i["title"] == t)["number"]
            for t in ("Log in: with a screen", "Do EX-4")
        ]

    def test_the_issue_says_which_ids_it_couldn_t_link_yet(self):
        self.assertIn("Accounts: EX-3, EX-4 and EX-5.", self.accounts["body"])
        self.assertRegex(
            self.accounts["body"],
            r"\n<!-- corkboard: EX-1 sha256:[0-9a-f]{16} unlinked:EX-3,EX-4,EX-5 -->\Z",
        )

    def test_a_rerun_links_them_once_they_have_issues(self):
        _, scan, _ = self.run_migrate("scan")
        self.assertIn(
            f"link the item IDs in the new issues and in #{self.accounts['number']}, which an "
            "earlier run opened, to their issues and PRs",
            scan,
        )
        code, _out, err = self.run_migrate("run")
        self.assertEqual(code, 0, err)
        login, server = self.numbers()
        body = self.accounts["body"]
        self.assertIn(
            f"Accounts: [EX-3]({URL}/issues/{login}), [EX-4]({URL}/issues/{server}) and EX-5. "
            f"See [the login]({URL}/issues/{login}).",
            body,
        )
        # EX-5 is cancelled with no PR, so it's still waiting for a link.
        self.assertRegex(
            body,
            r"Moved from corkboard EX-1 · priority medium · created 2026-11-15\n"
            r"<!-- corkboard: EX-1 sha256:[0-9a-f]{16} unlinked:EX-5 -->\Z",
        )
        self.assertEqual(migrate.MARKER.search(body).group(1), "EX-1")

    def test_a_pr_merged_since_is_linked_too(self):
        self.gh.prs.append({"number": 13, "title": "fix: tidy up (EX-5)"})
        code, _out, err = self.run_migrate("run")
        self.assertEqual(code, 0, err)
        self.assertIn(f"and [EX-5]({URL}/pull/13).", self.accounts["body"])
        self.assertRegex(
            self.accounts["body"], r"\n<!-- corkboard: EX-1 sha256:[0-9a-f]{16} -->\Z"
        )

    def test_an_issue_edited_since_is_left_and_named(self):
        self.accounts["body"] = self.accounts["body"].replace("Accounts", "Edited")
        before = self.accounts["body"]
        code, out, err = self.run_migrate("run")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.accounts["body"], before)
        self.assertIn(
            f"#{self.accounts['number']} (EX-1) has EX-3, EX-4 as text, which run doesn't "
            "link, as it has been edited since migrate opened it: link them to their issues "
            "and PRs by hand",
            out,
        )

    def test_an_edit_in_github_s_web_editor_or_without_the_footer_is_named(self):
        # The web editor can save a body with Windows line ends, and the footer is the user's to
        # take out.
        body = self.accounts["body"]
        for edited in (
            body.replace("Accounts", "Edited").replace("\n", "\r\n"),
            re.sub(r"\n\nMoved from corkboard [^\n]*", "", body),
            re.sub(r"^Accounts:[^\n]*", "Accounts.", body).replace(
                "\n<!-- corkboard", "\n\nAlso see EX-3, EX-4.\n<!-- corkboard"
            ),
        ):
            with self.subTest(edited=edited):
                self.accounts["body"] = edited
                _, out, _ = self.run_migrate("scan")
                self.assertIn(
                    f"#{self.accounts['number']} (EX-1) has EX-3, EX-4 as text", out
                )

    def test_text_added_after_the_marker_is_an_edit(self):
        self.accounts["body"] += "\nA note of mine."
        before = self.accounts["body"]
        code, out, err = self.run_migrate("run")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.accounts["body"], before)
        self.assertIn("has been edited since migrate opened it", out)

    def test_ids_linked_by_hand_since_aren_t_named(self):
        login = self.gh.next_number + 1
        self.accounts["body"] = self.accounts["body"].replace(
            "EX-3,", f"[EX-3]({URL}/issues/{login}),", 1
        )
        code, out, err = self.run_migrate("run")
        self.assertEqual(code, 0, err)
        self.assertIn(
            f"#{self.accounts['number']} (EX-1) has EX-4 as text, which run doesn't link",
            out,
        )

    def test_an_issue_an_older_migrate_opened_is_named_not_changed(self):
        # Its marker says neither what it left as text nor whether it has been edited since.
        self.accounts["body"] = re.sub(
            r"<!-- corkboard: EX-1 [^>]*-->",
            "<!-- corkboard: EX-1 -->",
            self.accounts["body"],
        )
        before = self.accounts["body"]
        code, out, err = self.run_migrate("run")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.accounts["body"], before)
        self.assertIn(
            f"#{self.accounts['number']} (EX-1) has EX-3, EX-4 as text, which run doesn't "
            "link, as an older migrate.py opened it: link them to their issues and PRs by hand",
            out,
        )


class EditedTest(CorkboardRepo):
    def test_a_rerun_leaves_out_a_link_the_user_took_out(self):
        self.run_migrate("run")
        login = next(
            i for i in self.gh.issue_list if i["title"] == "Log in: with a screen"
        )
        server = next(i for i in self.gh.issue_list if i["title"] == "Do EX-4")
        # EX-4's issue was opened after #login, so a cut-short run could have left it as text.
        login["body"] = login["body"].replace(
            f"[EX-4]({URL}/issues/{server['number']})", "EX-4"
        )
        login["parent"] = None  # so the rerun has something to do
        self.git("reset", "-q", "--hard")
        self.gh.calls.clear()
        code, out, err = self.run_migrate("run")
        self.assertEqual(code, 0, err)
        self.assertNotIn("edit_body", [c[0] for c in self.gh.calls])
        self.assertIn(f"Builds on [EX-2]({URL}/pull/12) and EX-4.", login["body"])
        self.assertNotIn("by hand", out)


class OffBoardTest(CorkboardRepo):
    def test_a_rerun_puts_an_issue_opened_before_on_the_board(self):
        self.run_migrate("run")
        accounts = next(i for i in self.gh.issue_list if i["title"] == "Do EX-1")
        del self.gh.board_items[
            accounts["number"]
        ]  # as if run stopped before putting it there
        self.git("reset", "-q", "--hard")
        self.gh.calls.clear()
        _, scan, _ = self.run_migrate("scan")
        self.assertIn(
            f"put 1 issues opened before on the board, if they aren't on it: #{accounts['number']}",
            scan,
        )
        self.run_migrate("run")
        self.assertEqual(self.gh.board_items[accounts["number"]], "In Progress")
        self.assertEqual([c[0] for c in self.gh.calls].count("add_to_board"), 1)

    def test_an_item_from_another_repo_with_its_number_isn_t_it(self):
        # A board can hold items from other repos, whose numbers name other issues here.
        self.run_migrate("run")
        accounts = next(i for i in self.gh.issue_list if i["title"] == "Do EX-1")
        del self.gh.board_items[accounts["number"]]
        self.gh.closed_items = [
            {
                "number": accounts["number"],
                "repo": "me/other",
                "state": "OPEN",
                "status": "Todo",
            }
        ]
        self.git("reset", "-q", "--hard")
        self.gh.calls.clear()
        self.run_migrate("run")
        self.assertEqual(self.gh.board_items.get(accounts["number"]), "In Progress")


class BoardTest(RepoTest):
    def setUp(self):
        super().setUp()
        self.write({"README.md": "# Game\n"})

    def test_an_unlinked_project_with_the_repos_name_is_linked(self):
        self.gh.linked = False
        self.gh.project_list = [
            {"number": 3, "title": "Other", "closed": False, "items": 1, "repos": []},
            {"number": 23, "title": "GAME", "closed": False, "items": 62, "repos": []},
        ]
        code, _out, _ = self.run_migrate("run")
        self.assertEqual(code, 0)
        self.assertIn(("link_project", 23), self.gh.calls)
        self.assertIn(("add_views",), self.gh.calls)

    def test_a_project_with_the_repos_name_linked_to_another_repo_is_left_alone(self):
        self.gh.linked = False
        self.gh.project_list = [
            {
                "number": 23,
                "title": "game",
                "closed": False,
                "items": 62,
                "repos": ["me/game-legacy"],
            }
        ]
        _, scan, _ = self.run_migrate("scan")
        self.assertIn(
            "project 23 (game) has the repo's name but is linked to me/game-legacy, so run leaves it alone",
            scan,
        )
        self.run_migrate("run")
        self.assertNotIn(("link_project", 23), self.gh.calls)
        self.assertIn(("create_project", "game"), self.gh.calls)

    def test_with_no_project_to_link_it_makes_one(self):
        self.gh.linked = False
        self.run_migrate("run")
        self.assertIn(("create_project", "game"), self.gh.calls)

    def test_a_linked_board_gets_its_missing_views_and_closed_items_move_to_done(self):
        self.gh.views = {"Open work"}
        self.gh.closed_items = [
            {"number": 5, "state": "CLOSED", "status": "In Progress"},
            {"number": 6, "state": "CLOSED", "status": "Done"},
            {"number": 8, "state": "OPEN", "status": "Todo"},
        ]
        self.gh.workflows_off = ["Auto-add sub-issues"]
        self.gh.latest_update = "2026-11-13"
        self.gh.milestone_list = [
            {
                "number": 1,
                "title": "Factions",
                "state": "open",
                "open_issues": 0,
                "closed_issues": 4,
            },
            {
                "number": 2,
                "title": "Later",
                "state": "open",
                "open_issues": 2,
                "closed_issues": 1,
            },
            {
                "number": 3,
                "title": "Empty",
                "state": "open",
                "open_issues": 0,
                "closed_issues": 0,
            },
        ]
        _, scan, _ = self.run_migrate("scan")
        self.assertIn("add the board's missing views: Milestones, Recently done", scan)
        self.assertIn("move 1 closed issues and PRs to Done: #5", scan)
        self.assertIn(
            "close milestone Factions, whose 4 issues and PRs are all closed", scan
        )
        self.assertIn("workflows that are off: Auto-add sub-issues", scan)
        self.assertIn("latest status update is from 2026-11-13", scan)
        self.run_migrate("run")
        self.assertEqual(
            self.gh.calls,
            [
                ("add_views",),
                ("move", "#5", "Done"),
                ("set_milestone_state", 1, "closed"),
            ],
        )

    def test_a_closed_item_at_a_status_spelled_done_in_any_case_stays(self):
        # move matches a status in any case, so a board's "done" is Done.
        self.gh.closed_items = [
            {"number": 5, "state": "CLOSED", "status": "In Progress"},
            {"number": 6, "state": "CLOSED", "status": "done"},
            {"number": 7, "state": "MERGED", "status": "DONE"},
            {"number": 9, "state": "CLOSED", "status": None},
        ]
        _, scan, _ = self.run_migrate("scan")
        self.assertIn("move 2 closed issues and PRs to Done: #5, #9", scan)
        self.run_migrate("run")
        self.assertEqual(
            self.gh.calls, [("move", "#5", "Done"), ("move", "#9", "Done")]
        )

    def test_a_closed_item_from_another_repo_is_moved_by_its_repo(self):
        # Its number names another issue here, which move N would move instead.
        self.gh.closed_items = [
            {"number": 5, "repo": "me/other", "state": "CLOSED", "status": "Todo"},
            {"number": 6, "repo": "Me/Game", "state": "CLOSED", "status": "Todo"},
        ]
        _, scan, _ = self.run_migrate("scan")
        self.assertIn("move 2 closed issues and PRs to Done: me/other#5, #6", scan)
        self.run_migrate("run")
        self.assertEqual(
            self.gh.calls, [("move", "me/other#5", "Done"), ("move", "#6", "Done")]
        )

    def test_a_linked_board_with_no_in_review_status_gets_one(self):
        self.gh.statuses = ["Waiting on you", "Todo", "In Progress", "Done"]
        _, scan, _ = self.run_migrate("scan")
        self.assertIn(
            "add the status In Review to the board, with board.py views, which also gives "
            "the board a Priority field if it has none",
            scan,
        )
        self.run_migrate("run")
        self.assertEqual(self.gh.calls, [("add_views",)])

    def test_a_linked_board_with_neither_status_gets_both(self):
        self.gh.statuses = ["Todo", "In Progress", "Done"]
        _, scan, _ = self.run_migrate("scan")
        self.assertIn(
            "add the statuses Waiting on you and In Review to the board, with board.py views",
            scan,
        )
        self.run_migrate("run")
        self.assertEqual(self.gh.calls, [("add_views",)])

    def test_a_linked_board_s_views_made_before_priority_are_updated(self):
        self.gh.views_to_update = ["Open work", "Milestones", "Recently done"]
        _, scan, _ = self.run_migrate("scan")
        self.assertIn(
            "update its views: Open work, Milestones, Recently done, with board.py views, "
            "which also gives the board a Priority field if it has none",
            scan,
        )
        self.run_migrate("run")
        self.assertEqual(self.gh.calls, [("add_views",)])

    def test_run_prints_what_views_says_even_when_it_stops(self):
        # Such as which view the board opens on when Open work goes after the views it keeps.
        self.gh.views_to_update = ["Open work"]
        said_by_views = [
            "Added Open work: https://github.com/users/o/projects/20/views/5",
            (
                "r opens on Milestones, its first view. GitHub's API can't move a view, so drag"
                " the Open work tab to the front on GitHub to open the board on Open work"
            ),
        ]
        for stops in (False, True):
            with self.subTest(stops=stops):

                def views(said=None, stops=stops):
                    said = [] if said is None else said
                    said += said_by_views
                    if stops:
                        raise board.Rerun("gh: refused")
                    return said

                self.gh.add_views = views
                code, out, _ = self.run_migrate("run")
                self.assertEqual(code, int(stops))
                for line in said_by_views:
                    self.assertIn(f"\n   {line}\n", out)

    def test_what_a_stopped_run_did_comes_before_its_error_in_one_pipe(self):
        # As when Claude runs migrate.py: stdout to a pipe is buffered, and stderr isn't.
        arrived = []

        class Pipe(io.RawIOBase):
            def writable(self):
                return True

            def write(self, b):
                arrived.append(bytes(b).decode())
                return len(b)

        def refused(said):
            said.append(
                "Added Open work: https://github.com/users/o/projects/20/views/5"
            )
            raise board.Rerun("gh: refused")

        self.gh.views_to_update = ["Open work"]
        self.gh.add_views = refused
        out = io.TextIOWrapper(io.BufferedWriter(Pipe()))
        err = io.TextIOWrapper(io.BufferedWriter(Pipe()), line_buffering=True)
        with (
            contextlib.chdir(self.root),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = migrate.main(["run"], github=self.gh)
        out.flush()
        text = "".join(arrived)
        self.assertEqual(code, 1)
        self.assertLess(text.index("1. update its views"), text.index("migrate.py: "))
        self.assertLess(text.index("   Added Open work"), text.index("migrate.py: "))

    def test_views_stopped_partway_says_to_run_migrate_again(self):
        self.gh.views_to_update = ["Open work"]

        def refused(said=None):
            raise board.Rerun(
                "gh: refused; the board keeps its old views until a run gets through"
            )

        self.gh.add_views = refused
        code, _, err = self.run_migrate("run")
        self.assertEqual(code, 1)
        self.assertIn("Run migrate.py run again", err)

    def test_a_tidy_repo_has_nothing_to_migrate(self):
        code, out, _ = self.run_migrate("run")
        self.assertEqual(code, 0)
        self.assertIn("Nothing to migrate.", out)
        self.assertEqual(self.gh.calls, [])


class PrefixTest(RepoTest):
    def test_without_project_ids_link_to_the_prs_that_name_them(self):
        self.gh.prs = [
            {"number": 120, "title": "feat: review (AP-2)"},
            {"number": 127, "title": "feat: list (AP-28)"},
        ]
        self.write({"docs/notes/n.md": "# N\n\nAP-2, AP-28 and AP-30.\n"})
        _, scan, _ = self.run_migrate("scan", "--prefix", "AP")
        self.assertIn("link 2 item IDs in 1 files", scan)
        self.assertIn(
            "no open item or merged PR to link these IDs to, so they stay as text: AP-30",
            scan,
        )
        self.run_migrate("run", "--prefix", "AP")
        self.assertEqual(
            self.read("docs/notes/n.md"),
            f"# N\n\n[AP-2]({URL}/pull/120), [AP-28]({URL}/pull/127) and AP-30.\n",
        )


class DocsInTheWayTest(RepoTest):
    def test_with_files_in_docs_the_corkboard_docs_stay_put(self):
        self.write(
            {
                ".project/config.yml": "name: Game\nprefix: EX\n",
                ".project/docs/a.md": "# A\n",
                "docs/index.md": "# Home\n",
            }
        )
        _, scan, _ = self.run_migrate("scan")
        self.assertIn(
            "docs/ already has files, so .project/docs/ stays where it is", scan
        )
        self.run_migrate("run")
        self.assertEqual(self.read(".project/docs/a.md"), "# A\n")
        self.assertFalse((self.root / ".project/config.yml").exists())


class ParseTest(unittest.TestCase):
    def test_a_header_reads_quotes_escapes_and_lists(self):
        fields, body = migrate.header(
            '---\nid: EX-1\ntitle: "Fix: \\"drop\\" \\\\ now"\nlabels: ["a, b", ui]\nblocked_by: []\n---\nBody.\n',
            Path("x.md"),
        )
        self.assertEqual(fields["title"], 'Fix: "drop" \\ now')
        self.assertEqual(fields["labels"], ["a, b", "ui"])
        self.assertEqual(fields["blocked_by"], [])
        self.assertEqual(body, "Body.\n")

    def test_a_heading_inside_a_fence_doesnt_start_a_section(self):
        parts = migrate.sections(
            "Top.\n\n````\n## Log\n```\n````\n\n## Subtasks\n- [ ] One\n## Log\n- created\n"
        )
        self.assertEqual(parts[""], "Top.\n\n````\n## Log\n```\n````")
        self.assertEqual(parts["Subtasks"], "- [ ] One")
        self.assertEqual(parts["Log"], "- created")

    def test_link_ids_leaves_code_links_urls_and_longer_ids(self):
        text, count = migrate.link_ids(
            "EX-1, `EX-1`, [EX-1](u), http://x/EX-1, EX-12, EX-1a, #EX-1.\n",
            "EX",
            {"EX-1": "L", "EX-12": "M"},
        )
        self.assertEqual(
            text,
            "[EX-1](L), `EX-1`, [EX-1](u), http://x/EX-1, [EX-12](M), EX-1a, #EX-1.\n",
        )
        self.assertEqual(count, 2)

    def test_relink_moves_paths_inside_and_outside_the_docs(self):
        old = PurePosixPath(".project/docs/guides/a.md")
        new = PurePosixPath("docs/guides/a.md")
        text = "[b](../b.md) [c](../../../src/c.py#L2) [d](https://x/y) [e](#top)"
        self.assertEqual(
            migrate.relink(text, old, new, URL, {}, True),
            "[b](../b.md) [c](../../src/c.py#L2) [d](https://x/y) [e](#top)",
        )


class GatewayTest(unittest.TestCase):
    """GitHub can answer a call with a gateway error (HTTP 502, 503 or 504) after it made the change."""

    def answering(self, answers):
        """Answer gh's calls in turn, each with (exit code, stdout, stderr), without waits."""
        calls = []

        def run(args, **_):
            calls.append(args)
            code, out, err = answers.pop(0)
            return subprocess.CompletedProcess(args, code, out, err)

        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(board.subprocess, "run", run))
        stack.enter_context(mock.patch.object(board.time, "sleep"))
        self.addCleanup(stack.close)
        return calls

    def test_a_link_made_before_the_error_is_made(self):
        gh = migrate.GitHub("me/game", None)
        for what, make, found in (
            (
                "sub-issue",
                lambda: gh.add_sub_issue("P", "C"),
                {"node": {"parent": {"id": "P"}}},
            ),
            (
                "blocked-by",
                lambda: gh.add_blocked_by("C", "B"),
                {
                    "node": {
                        "blockedBy": {
                            "pageInfo": {"hasNextPage": False},
                            "nodes": [{"id": "A"}, {"id": "B"}],
                        }
                    }
                },
            ),
        ):
            with self.subTest(what):
                # Made again after the 502, it's refused, as it's there already.
                self.answering(
                    [
                        (1, "", "gh: HTTP 502: Bad Gateway"),
                        (1, "", "gh: the link is there already"),
                        (0, json.dumps({"data": found}), ""),
                    ]
                )
                make()

    def test_a_check_that_finds_no_issue_gives_the_first_error(self):
        self.answering(
            [
                (1, "", "gh: Could not add the blocker"),
                (0, json.dumps({"data": {"node": None}}), ""),
            ]
        )
        with self.assertRaisesRegex(board.Fail, "Could not add the blocker"):
            migrate.GitHub("me/game", None).add_blocked_by("C", "B")

    def test_a_link_that_isn_t_there_fails(self):
        gh = migrate.GitHub("me/game", None)
        self.answering(
            [
                (1, "", "gh: Sub issue may only have one parent"),
                (0, json.dumps({"data": {"node": {"parent": {"id": "OTHER"}}}}), ""),
            ]
        )
        with self.assertRaisesRegex(board.Fail, "only have one parent"):
            gh.add_sub_issue("P", "C")

    def test_gh_project_s_own_form_of_a_gateway_error(self):
        calls = self.answering(
            [(1, "", 'non-200 OK status code: 502 Bad Gateway body: "{}"')]
        )
        with self.assertRaisesRegex(board.Unsure, "may have made"):
            migrate.GitHub("me/game", None).create_project("game")
        self.assertEqual(len(calls), 1)

    def test_what_a_second_call_would_make_again_is_asked_for_once(self):
        gh = migrate.GitHub("me/game", None)
        for what, make in (
            ("issue", lambda: gh.create_issue("t", "b", [], None)),
            ("milestone", lambda: gh.create_milestone("Slice 1", "")),
            ("label", lambda: gh.create_label("bug")),
            ("project", lambda: gh.create_project("game")),
        ):
            with self.subTest(what):
                calls = []

                def run(args, calls=calls, **_):
                    calls.append(args)
                    return subprocess.CompletedProcess(
                        args, 1, "", "gh: HTTP 502: Bad Gateway"
                    )

                with (
                    mock.patch.object(board.subprocess, "run", run),
                    mock.patch.object(board.time, "sleep"),
                    self.assertRaisesRegex(board.Fail, "may have made"),
                ):
                    make()
                self.assertEqual(len(calls), 1)

    def test_run_says_to_run_it_again(self):
        gh = migrate.GitHub("me/game", None)

        def fail():
            raise board.Unsure("gh: HTTP 502: Bad Gateway")

        with mock.patch.object(migrate, "make_plan") as plan:
            plan.return_value = migrate.Plan(Path("."), gh, None, actions=[("x", fail)])
            err = io.StringIO()
            with (
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(err),
            ):
                self.assertEqual(migrate.main(["run"], github=gh), 1)
        self.assertIn("migrate.py run again", err.getvalue())


if __name__ == "__main__":
    unittest.main()
