"""Tests for scripts/merge.py. Each test makes an origin repository, a main checkout with a run
in its state file, a pull request's branch in its own worktree, and a stand-in for gh that
answers from a JSON file and logs how it was called."""

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "merge.py"
SPEC = importlib.util.spec_from_file_location("orchestrate_merge", SCRIPT)
merge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(merge)

FAKE_GH = """#!/usr/bin/env python3
import json, os, sys
path = os.environ["FAKE_GH"]
spec = json.load(open(path))
args = sys.argv[1:]
with open(path + ".log", "a") as log:
    log.write(json.dumps(args) + "\\n")
print("A new release of gh is available", file=sys.stderr)
key = " ".join(args[:2])
if key == "pr view" and "mergeCommit" in args[args.index("--json") + 1]:
    if spec.get("merged_exit"):
        sys.exit(spec["merged_exit"])
    print(json.dumps(spec["merged"]))
elif key == "pr view":
    views = spec["views"]
    n = spec.get("seen", 0)
    spec["seen"] = n + 1
    json.dump(spec, open(path, "w"))
    print(json.dumps(views[min(n, len(views) - 1)]))
elif key == "repo view":
    print(json.dumps(spec.get("repo", {"squashMergeAllowed": True})))
elif key == "pr list":
    if spec.get("list_exit"):
        sys.exit(spec["list_exit"])
    print(json.dumps(spec.get("based", [])))
elif key == "pr merge":
    sys.exit(spec.get("merge_exit", 0))
"""


def git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


class Merge(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.origin = self.tmp / "origin.git"
        git(self.tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        self.main = self.tmp / "main"
        git(self.tmp, "clone", "-q", str(self.origin), str(self.main))
        git(self.main, "commit", "-q", "--allow-empty", "-m", "start")
        git(self.main, "push", "-q", "origin", "HEAD:main")
        self.tree = self.tmp / "wt"
        git(self.main, "worktree", "add", "-q", "-b", "feat/1-x", str(self.tree))
        (self.tree / "x.py").write_text("x = 1\n")
        git(self.tree, "add", "x.py")
        git(self.tree, "commit", "-q", "-m", "x")
        git(self.tree, "push", "-q", "origin", "feat/1-x")
        self.head = git(self.tree, "rev-parse", "HEAD")
        # GitHub's squash merge: a new commit on origin's main.
        git(self.tree, "push", "-q", "origin", f"{self.head}:refs/heads/main")
        self.merged = self.head
        bin_ = self.tmp / "bin"
        bin_.mkdir()
        (bin_ / "gh").write_text(FAKE_GH)
        (bin_ / "gh").chmod(0o755)
        self.gh = self.tmp / "gh.json"
        self.spec({})
        env = mock.patch.dict(
            os.environ,
            {
                "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}",
                "FAKE_GH": str(self.gh),
            },
        )
        env.start()
        self.addCleanup(env.stop)
        for argv in (
            ["init", "run", "1", "--repo", "o/r", "--branch", "main", "--session", "s"],
            ["start", "run", "a1", "--role", "author", "--issue", "1", "--model", "opus",
             "--effort", "high"],
            ["pr", "run", "4", "--issue", "1", "--agent", "a1", "--branch", "feat/1-x"],
            ["start", "run", "v1", "--role", "verifier", "--pr", "4", "--model", "opus",
             "--effort", "high"],
            ["verify", "run", "4", "--commit", self.head, "--result", "pass", "--agent", "v1"],
        ):  # fmt: skip
            self.state(*argv)

    def state(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()):
            code = merge.state.main(["-C", str(self.main), *argv])
        self.assertEqual(code, 0, argv)

    def spec(self, extra):
        view = {
            "state": "OPEN",
            "mergeStateStatus": "CLEAN",
            "headRefOid": self.head if hasattr(self, "head") else "",
            "headRefName": "feat/1-x",
            "isCrossRepository": False,
        }
        spec = {
            "views": [view],
            "merged": {
                "state": "MERGED",
                "mergeCommit": {"oid": getattr(self, "merged", "")},
            },
        }
        spec.update(extra)
        self.gh.write_text(json.dumps(spec))

    def calls(self):
        log = Path(str(self.gh) + ".log")
        if not log.exists():
            return []
        return [json.loads(x) for x in log.read_text().splitlines()]

    def run_merge(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = merge.main(["-C", str(self.main), "run", "4", "--note", "checked",
                               "--interval", "0", *argv])  # fmt: skip
        return code, out.getvalue() + err.getvalue()

    def merges(self):
        return [c for c in self.calls() if c[:2] == ["pr", "merge"]]

    def test_merges_records_fast_forwards_and_cleans_up(self):
        self.spec({})
        code, out = self.run_merge()
        self.assertEqual(code, 0, out)
        self.assertEqual(
            self.merges(),
            [
                [
                    "pr",
                    "merge",
                    "4",
                    "--repo",
                    "o/r",
                    "--squash",
                    "--match-head-commit",
                    self.head,
                ]
            ],
        )
        review = [c for c in self.calls() if c[:2] == ["pr", "review"]]
        self.assertEqual(review, [["pr", "review", "4", "--repo", "o/r", "--comment", "--body",
                                   "checked"]])  # fmt: skip
        self.assertIn(f"merged PR #4 as {self.merged[:7]}", out)
        self.assertEqual(git(self.main, "rev-parse", "HEAD"), self.merged)
        self.assertFalse(self.tree.exists())
        self.assertEqual(git(self.main, "branch", "--list", "feat/1-x"), "")
        self.assertEqual(
            git(self.main, "ls-remote", "--heads", "origin", "feat/1-x"), ""
        )
        run_file = (self.main / ".orchestrate" / "run.md").read_text()
        self.assertIn("| #4 | #1 | feat/1-x | a1 | merged |", run_file)

    def test_the_method_comes_from_the_repository(self):
        self.spec({"repo": {"squashMergeAllowed": False, "mergeCommitAllowed": True}})
        code, out = self.run_merge()
        self.assertEqual(code, 0, out)
        self.assertIn("--merge", self.merges()[0])

    def test_the_method_given_wins(self):
        self.spec({})
        self.run_merge("--method", "rebase")
        self.assertIn("--rebase", self.merges()[0])

    def test_it_waits_until_github_can_merge(self):
        self.spec({})
        spec = json.loads(self.gh.read_text())
        first = dict(spec["views"][0], mergeStateStatus="UNKNOWN")
        spec["views"] = [first, first, spec["views"][0]]
        self.gh.write_text(json.dumps(spec))
        code, out = self.run_merge()
        self.assertEqual(code, 0, out)
        views = [
            c
            for c in self.calls()
            if c[:2] == ["pr", "view"] and "state,mergeCommit" not in c
        ]
        self.assertEqual(len(views), 3)

    def test_a_conflict_stops_it(self):
        self.spec({})
        spec = json.loads(self.gh.read_text())
        spec["views"][0]["mergeStateStatus"] = "DIRTY"
        self.gh.write_text(json.dumps(spec))
        code, out = self.run_merge()
        self.assertEqual(code, 1)
        self.assertIn("has conflicts", out)
        self.assertEqual(self.merges(), [])

    def test_it_times_out(self):
        self.spec({})
        spec = json.loads(self.gh.read_text())
        spec["views"][0]["mergeStateStatus"] = "BLOCKED"
        self.gh.write_text(json.dumps(spec))
        code, out = self.run_merge("--timeout", "0")
        self.assertEqual(code, 1)
        self.assertIn("still BLOCKED", out)
        self.assertEqual(self.merges(), [])

    def test_can_merge_says_no_for_a_head_not_verified(self):
        self.spec({})
        spec = json.loads(self.gh.read_text())
        spec["views"][0]["headRefOid"] = "f" * 40
        self.gh.write_text(json.dumps(spec))
        code, out = self.run_merge()
        self.assertEqual(code, 1)
        self.assertIn("isn't the commit verified", out)
        self.assertEqual(self.merges(), [])
        self.assertEqual([c for c in self.calls() if c[:2] == ["pr", "review"]], [])

    def test_a_merge_github_refuses(self):
        self.spec({"merge_exit": 1})
        code, out = self.run_merge()
        self.assertEqual(code, 1)
        self.assertIn("gh pr merge failed", out)
        run_file = (self.main / ".orchestrate" / "run.md").read_text()
        self.assertIn("| #4 | #1 | feat/1-x | a1 | open |", run_file)

    def test_a_branch_another_pull_request_is_based_on_stays(self):
        self.spec({"based": [{"number": 5}]})
        code, out = self.run_merge()
        self.assertEqual(code, 0, out)
        self.assertIn("kept the remote branch feat/1-x: #5 is based on it", out)
        self.assertNotEqual(
            git(self.main, "ls-remote", "--heads", "origin", "feat/1-x"), ""
        )

    def test_a_main_checkout_with_changes_isnt_fast_forwarded(self):
        self.spec({})
        (self.main / "note.txt").write_text("mine\n")
        git(self.main, "add", "note.txt")
        before = git(self.main, "rev-parse", "HEAD")
        code, out = self.run_merge()
        self.assertEqual(code, 0, out)
        self.assertIn("not fast-forwarded: it has changes", out)
        self.assertEqual(git(self.main, "rev-parse", "HEAD"), before)

    def test_an_untracked_file_doesnt_stop_the_fast_forward(self):
        # Such as an author's worktree under .claude/worktrees in a repo that doesn't ignore it.
        self.spec({})
        (self.main / "note.txt").write_text("mine\n")
        code, out = self.run_merge()
        self.assertEqual(code, 0, out)
        self.assertEqual(git(self.main, "rev-parse", "HEAD"), self.merged)

    def test_a_failure_after_the_merge_still_records_it(self):
        self.spec({"list_exit": 1})
        code, out = self.run_merge()
        self.assertEqual(code, 0, out)
        self.assertIn("kept the remote branch feat/1-x: gh pr list failed", out)
        run_file = (self.main / ".orchestrate" / "run.md").read_text()
        self.assertIn("| #4 | #1 | feat/1-x | a1 | merged |", run_file)

    def test_a_merge_it_cant_confirm_says_what_is_left(self):
        self.spec({"merged_exit": 1})
        code, out = self.run_merge()
        self.assertEqual(code, 2)
        self.assertIn("gh pr merge merged PR #4, but", out)
        self.assertIn("state.py merged run 4 --commit", out)

    def test_a_fork_branch_is_left_alone(self):
        self.spec({})
        spec = json.loads(self.gh.read_text())
        spec["views"][0]["isCrossRepository"] = True
        self.gh.write_text(json.dumps(spec))
        code, out = self.run_merge()
        self.assertEqual(code, 0, out)
        self.assertIn("left the branch alone", out)
        self.assertTrue(self.tree.exists())


if __name__ == "__main__":
    unittest.main()
