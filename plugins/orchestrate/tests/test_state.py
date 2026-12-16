"""Tests for scripts/state.py. Each test makes a git repository in a temporary folder and runs
the script's commands in it, as the orchestrate skill does."""

import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "state.py"
SPEC = importlib.util.spec_from_file_location("orchestrate_state", SCRIPT)
state = sys.modules["orchestrate_state"] = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(state)

HEAD = "0123456789abcdef0123456789abcdef01234567"
OTHER = "fedcba9876543210fedcba9876543210fedcba98"


def git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


class Repo(unittest.TestCase):
    """A git repository with one commit, and a helper that runs the script in it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "start")
        patcher = mock.patch.object(state, "now", return_value="2026-12-15T10:00Z")
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_script(self, *argv, cwd=None):
        """Returns the exit code, stdout and stderr."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = state.main(["-C", str(cwd or self.repo), *argv])
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue()

    def ok(self, *argv, cwd=None):
        code, out, err = self.run_script(*argv, cwd=cwd)
        self.assertEqual(code, 0, err or out)
        return out

    def refused(self, *argv, code=2):
        got, out, err = self.run_script(*argv)
        self.assertEqual(got, code, out)
        return err or out

    @property
    def path(self):
        return self.repo / ".orchestrate" / "run.md"

    def read(self):
        return state.parse("run", self.path.read_text(encoding="utf-8"))

    def started(self, *issues, max_=3):
        self.ok("init", "run", *map(str, issues), "--repo", "o/r", "--branch", "main",
                "--max", str(max_), "--session", "s1")  # fmt: skip

    def passed(self, pr="10", commit=HEAD):
        """A verifier of the PR records a pass at commit."""
        self.ok("start", "run", f"v{pr}", "--role", "verifier", "--pr", pr, "--model", "opus",
                "--effort", "high")  # fmt: skip
        self.ok(
            "verify",
            "run",
            pr,
            "--commit",
            commit,
            "--result",
            "pass",
            "--agent",
            f"v{pr}",
        )

    def with_pr(self):
        """Run with #1 queued, author a1 who opened PR #10 for it."""
        self.started(1, 2)
        self.ok("start", "run", "a1", "--role", "author", "--issue", "1", "--model", "opus",
                "--effort", "xhigh", "--worktree", "/w/a1")  # fmt: skip
        self.ok(
            "pr", "run", "10", "--issue", "1", "--agent", "a1", "--branch", "feat/1-x"
        )


class InitTest(Repo):
    def test_writes_a_file_that_git_ignores(self):
        out = self.ok("init", "run", "3", "4", "--max", "2")
        self.assertEqual(out, "Created .orchestrate/run.md, which git ignores. "
                         "Running 0/2; queue #3 #4.\n")  # fmt: skip
        self.assertTrue(self.path.is_file())
        self.assertEqual(git(self.repo, "check-ignore", ".orchestrate/run.md"),
                         ".orchestrate/run.md\n")  # fmt: skip
        self.assertEqual(git(self.repo, "status", "--porcelain", "--ignored=no"), "")
        run = self.read()
        self.assertEqual(run.run["status"], "running")
        self.assertEqual([r["Issue"] for r in run.rows[state.ISSUES]], ["#3", "#4"])
        self.assertEqual(
            run.journal, ["2026-12-15T10:00Z start run run: issues #3 #4, max 2"]
        )

    def test_from_a_worktree_writes_in_the_main_checkout(self):
        worktree = Path(self.tmp.name) / "wt"
        git(self.repo, "worktree", "add", "-q", str(worktree))
        self.ok("init", "run", "1", cwd=worktree)
        self.assertTrue(self.path.is_file())
        self.assertFalse((worktree / ".orchestrate").exists())
        self.assertIn("run: running", self.ok("list", cwd=worktree))

    def test_refuses_a_run_that_exists(self):
        self.started(1)
        before = self.path.read_text(encoding="utf-8")
        self.assertIn("run run exists", self.refused("init", "run", "2"))
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)

    def test_refuses_names_that_could_leave_the_folder(self):
        for name in ("../x", "a/b", ".hidden", "", "a b", "x" * 65, "a\\b", "x\n"):
            with self.subTest(name=name):
                self.assertIn("isn't valid", self.refused("init", name))
        self.assertEqual(
            sorted(p.name for p in Path(self.tmp.name).iterdir()), ["repo"]
        )
        self.assertFalse((self.repo / ".orchestrate").exists())
        for name in ("v0.4", "run-2026-12-15", "A_1"):
            with self.subTest(name=name):
                self.ok("init", name)

    def test_refuses_a_symlinked_folder_or_file(self):
        elsewhere = Path(self.tmp.name) / "elsewhere"
        elsewhere.mkdir()
        (self.repo / ".orchestrate").symlink_to(elsewhere)
        self.assertIn("symlink", self.refused("init", "run"))
        self.assertEqual(list(elsewhere.iterdir()), [])
        (self.repo / ".orchestrate").unlink()
        (self.repo / ".orchestrate").mkdir()
        secret = Path(self.tmp.name) / "secret"
        secret.write_text("# x\n## Run\n- status: running\n", encoding="utf-8")
        self.path.symlink_to(secret)
        self.assertIn("symlink", self.refused("show", "run"))
        self.assertIn("symlink", self.refused("log", "run", "hi"))

    def test_refuses_outside_a_repository(self):
        code, _, err = self.run_script("init", "run", cwd=Path(self.tmp.name))
        self.assertEqual(code, 2)
        self.assertIn("isn't in a git repository", err)

    def test_checks_its_values(self):
        self.assertIn("--repo", self.refused("init", "run", "--repo", "not a repo"))
        self.assertIn("--max", self.refused("init", "run", "--max", "0"))
        self.assertEqual(self.run_script("init", "run", "x1")[0], 2)


class StepsTest(Repo):
    def test_a_run_from_start_to_merge(self):
        self.with_pr()
        self.ok("start", "run", "v1", "--role", "verifier", "--pr", "10", "--model", "opus",
                "--effort", "high")  # fmt: skip
        out = self.ok("verify", "run", "10", "--commit", HEAD, "--result", "pass",
                      "--agent", "v1")  # fmt: skip
        self.assertEqual(
            out, "verify PR #10 at 0123456: pass by v1. Running 0/3; queue #2.\n"
        )
        self.assertEqual(self.ok("can-merge", "run", "10", "--head", HEAD),
                         "yes: PR #10 for #1 by a1, verified at 0123456\n")  # fmt: skip
        self.ok("merged", "run", "10", "--commit", OTHER)
        run = self.read()
        issue = run.find(state.ISSUES, "Issue", "#1")
        self.assertEqual((issue["State"], issue["PR"]), ("merged", "#10"))
        self.assertEqual([r["State"] for r in run.rows[state.AGENTS]], ["done", "done"])
        pr = run.find(state.PRS, "PR", "#10")
        self.assertEqual((pr["Verified"], pr["Result"], pr["Go-ahead"], pr["Merged"]),
                         (HEAD, "pass", "yes", OTHER))  # fmt: skip
        self.assertEqual(
            [line.split(" ", 1)[1] for line in run.journal],
            [
                "start run run: issues #1 #2, max 3",
                "start author a1 for #1 (opus xhigh)",
                "PR #10 for #1 by a1",
                "start verifier v1 for PR #10 (opus high)",
                "verify PR #10 at 0123456: pass by v1",
                "merged PR #10 as fedcba9",
            ],
        )

    def test_each_change_prints_one_line(self):
        self.with_pr()
        for argv in (
            ("take", "run", "5"),
            ("issue", "run", "2", "needs-user", "which", "API?"),
            ("set", "run", "max=4"),
            ("log", "run", "rebased", "#10"),
            ("go-ahead", "run", "10", "no", "the user QAs it"),
            ("stop", "run", "every", "issue", "merged"),
        ):
            with self.subTest(argv=argv):
                self.assertEqual(self.ok(*argv).count("\n"), 1)

    def test_the_limit_holds(self):
        self.started(1, 2, max_=1)
        self.ok("start", "run", "a1", "--role", "author", "--issue", "1", "--model", "m",
                "--effort", "e")  # fmt: skip
        err = self.refused("start", "run", "a2", "--role", "author", "--issue", "2",
                           "--model", "m", "--effort", "e")  # fmt: skip
        self.assertIn("1/1 running", err)
        out = self.ok("end", "run", "a1", "unresolved:", "no", "cause")
        self.assertEqual(out, "end a1: unresolved: no cause. #1 is back in the queue. "
                         "Running 0/1; queue #1 #2.\n")  # fmt: skip
        self.ok("start", "run", "a2", "--role", "author", "--issue", "2", "--model", "m",
                "--effort", "e")  # fmt: skip

    def test_an_author_woken_again_keeps_its_row(self):
        self.with_pr()
        out = self.ok("start", "run", "a1", "--role", "fix", "--pr", "10", "--model", "opus",
                      "--effort", "xhigh")  # fmt: skip
        self.assertTrue(out.startswith("start fix a1 for PR #10 (opus xhigh), again."))
        agents = self.read().rows[state.AGENTS]
        self.assertEqual(len(agents), 1)
        self.assertEqual((agents[0]["Role"], agents[0]["State"], agents[0]["Worktree"]),
                         ("fix", "running", "/w/a1"))  # fmt: skip
        self.assertIn("already running", self.refused("start", "run", "a1", "--role", "fix",
                      "--pr", "10", "--model", "m", "--effort", "e"))  # fmt: skip

    def test_start_checks_what_it_is_for(self):
        self.started(1)
        cases = (
            (("--role", "author", "--pr", "1"), "takes --issue"),
            (("--role", "verifier", "--issue", "1"), "takes --pr"),
            (("--role", "verifier", "--pr", "9"), "PR #9 isn't in run run's file"),
            (("--role", "author", "--issue", "7"), "#7 isn't one of run run's issues"),
        )
        for extra, message in cases:
            with self.subTest(extra=extra):
                err = self.refused(
                    "start", "run", "x", *extra, "--model", "m", "--effort", "e"
                )
                self.assertIn(message, err)

    def test_a_pr_needs_an_author_of_the_run(self):
        self.with_pr()
        self.ok("take", "run", "3")
        self.ok("start", "run", "v1", "--role", "verifier", "--pr", "10", "--model", "m",
                "--effort", "e")  # fmt: skip
        cases = (
            (("11", "--issue", "1", "--agent", "stranger"), "agent stranger isn't in"),
            (("11", "--issue", "1", "--agent", "v1"), "is a verifier"),
            (("11", "--issue", "3", "--agent", "a1"), "works on #1, not #3"),
            (("10", "--issue", "2", "--agent", "a1"), "works on #1, not #2"),
        )
        for argv, message in cases:
            with self.subTest(argv=argv):
                self.assertIn(message, self.refused("pr", "run", *argv))
        self.assertIn("already recorded",
                      self.ok("pr", "run", "10", "--issue", "1", "--agent", "a1"))  # fmt: skip

    def test_an_issue_merges_when_all_its_prs_merge(self):
        self.with_pr()
        self.ok("start", "run", "a1", "--role", "fix", "--pr", "10", "--model", "m",
                "--effort", "e")  # fmt: skip
        self.ok("pr", "run", "11", "--issue", "1", "--agent", "a1")
        self.ok("merged", "run", "10", "--commit", OTHER)
        self.assertEqual(
            self.read().find(state.ISSUES, "Issue", "#1")["State"], "review"
        )
        self.ok("merged", "run", "11", "--commit", HEAD)
        self.assertEqual(
            self.read().find(state.ISSUES, "Issue", "#1")["State"], "merged"
        )

    def test_take_adds_only_new_or_dropped_issues(self):
        self.started(1, 2)
        self.ok("issue", "run", "2", "dropped")
        self.assertTrue(self.ok("take", "run", "1", "2", "3").startswith("take #2 #3."))
        self.assertIn("already in the run", self.ok("take", "run", "1"))
        self.assertEqual(self.read().queue(), ["#1", "#2", "#3"])

    def test_set_checks_keys_and_values(self):
        self.started(1)
        self.assertIn("isn't KEY=VALUE", self.refused("set", "run", "status=done"))
        self.assertIn("max must be", self.refused("set", "run", "max=0"))
        self.ok("set", "run", "max=5", "branch=trunk")
        self.assertEqual(
            (self.read().run["max"], self.read().run["branch"]), ("5", "trunk")
        )


class CanMergeTest(Repo):
    def verified(self):
        self.with_pr()
        self.passed()

    def answer(self, pr="10", head=HEAD):
        code, out, err = self.run_script("can-merge", "run", pr, "--head", head)
        self.assertIn(code, (0, 1), err)
        return code, out

    def test_a_pr_not_in_the_file_is_never_merged(self):
        self.verified()
        code, out = self.answer("11")
        self.assertEqual(code, 1)
        self.assertIn("isn't in run run's file", out)

    def test_refuses_until_verified_at_the_head(self):
        self.with_pr()
        self.assertEqual(self.answer(), (1, "no: PR #10 isn't verified\n"))
        self.ok("verify", "run", "10", "--commit", HEAD, "--result", "fail")
        self.assertEqual(self.answer(), (1, "no: PR #10 failed at 0123456\n"))
        self.passed()
        self.assertEqual(self.answer()[0], 0)
        code, out = self.answer(head=OTHER)
        self.assertEqual(code, 1)
        self.assertIn("isn't the commit verified", out)

    def test_refuses_a_held_or_merged_pr(self):
        self.verified()
        self.ok("go-ahead", "run", "10", "no", "the user QAs it first")
        self.assertEqual(self.answer(), (1, "no: the go-ahead doesn't cover PR #10\n"))
        self.ok("go-ahead", "run", "10", "yes")
        self.assertEqual(self.answer()[0], 0)
        self.ok("merged", "run", "10", "--commit", OTHER)
        self.assertEqual(self.answer(), (1, "no: PR #10 is merged\n"))

    def test_reads_without_changing_the_file(self):
        self.verified()
        before = self.path.read_text(encoding="utf-8")
        self.answer()
        self.answer("11")
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)


class ResumeTest(Repo):
    def test_a_new_session_takes_over(self):
        self.with_pr()
        self.passed()
        self.ok("start", "run", "a2", "--role", "author", "--issue", "2", "--model", "sonnet",
                "--effort", "medium", "--worktree", "/w/a2")  # fmt: skip
        self.ok("start", "run", "a1", "--role", "fix", "--pr", "10", "--model", "opus",
                "--effort", "xhigh")  # fmt: skip
        self.ok("stop", "run", "the", "session", "ended")
        out = self.ok("resume", "run", "--session", "s2")
        self.assertEqual(
            out.splitlines(),
            [
                "resume in session s2: lost a1 a2. Running 0/3; queue #2.",
                "lost a1: fix PR #10, worktree /w/a1.",
                "lost a2: author #2, worktree /w/a2. #2 is back in the queue.",
            ],
        )
        run = self.read()
        self.assertEqual((run.run["status"], run.run["session"]), ("running", "s2"))
        self.assertEqual(
            [r["State"] for r in run.rows[state.AGENTS]], ["lost", "done", "lost"]
        )
        self.assertEqual(run.find(state.ISSUES, "Issue", "#1")["State"], "review")
        # The resumed session may merge the run's own verified PR, and no other.
        self.assertEqual(
            self.run_script("can-merge", "run", "10", "--head", HEAD)[0], 0
        )
        self.assertEqual(
            self.run_script("can-merge", "run", "12", "--head", HEAD)[0], 1
        )

    def test_show_names_what_a_new_session_needs(self):
        self.with_pr()
        out = self.ok("show", "run", "--journal", "2")
        self.assertEqual(
            out.splitlines(),
            [
                (
                    "run run: running, max 3, repo o/r, branch main, session s1, "
                    "started 2026-12-15T10:00Z"
                ),
                "issues: review #1; queued #2",
                "running 0/3",
                "PR #10 for #1 by a1: not verified, go-ahead yes",
                "merged PRs: 0",
                "journal, last 2 of 3:",
                "- 2026-12-15T10:00Z start author a1 for #1 (opus xhigh)",
                "- 2026-12-15T10:00Z PR #10 for #1 by a1",
            ],
        )

    def test_list_shows_why_a_run_stopped(self):
        self.started(1)
        self.ok("stop", "run", "every", "issue", "merged")
        self.assertEqual(
            self.ok("list"),
            "run: stopped, 1 issues (0 merged), last: 2026-12-15T10:00Z stop: every issue merged\n",
        )
        self.assertEqual(
            self.read().journal[-1], "2026-12-15T10:00Z stop: every issue merged"
        )


class FormatTest(Repo):
    def test_render_and_parse_round_trip(self):
        self.with_pr()
        self.ok("start", "run", "v1", "--role", "verifier", "--pr", "10", "--model", "m",
                "--effort", "e")  # fmt: skip
        self.ok("verify", "run", "10", "--commit", HEAD, "--result", "fail", "--agent", "v1",
                "--note", "a | b \\ c")  # fmt: skip
        text = self.path.read_text(encoding="utf-8")
        self.assertEqual(state.render(state.parse("run", text)), text)
        self.assertIn("a | b \\ c", self.read().journal[-1])

    def test_keeps_sections_and_columns_it_does_not_know(self):
        self.with_pr()
        text = self.path.read_text(encoding="utf-8")
        text = text.replace(
            "## Issues", "## Limits\n\n- hours: 8\n- tokens: 5M\n\n## Issues"
        )
        text = text.replace("| Issue | State | PR |", "| Issue | State | PR | Title |")
        text = text.replace("| --- | --- | --- |\n", "| --- | --- | --- | --- |\n", 1)
        text = text.replace(
            "| #1 | review | #10 |", "| #1 | review | #10 | Fix a\\|b |"
        )
        text = text.replace("| #2 | queued | - |", "| #2 | queued | - | - |")
        self.path.write_text(text, encoding="utf-8")
        self.ok("log", "run", "still", "here")
        after = self.path.read_text(encoding="utf-8")
        self.assertIn("## Limits\n\n- hours: 8\n- tokens: 5M\n\n## Issues", after)
        self.assertIn("| #1 | review | #10 | Fix a\\|b |", after)
        self.assertEqual(
            self.read().find(state.ISSUES, "Issue", "#1")["Title"], "Fix a|b"
        )
        self.assertIn("other sections: Limits", self.ok("show", "run"))

    def test_refuses_a_newer_format(self):
        self.started(1)
        text = self.path.read_text(encoding="utf-8").replace(
            "- format: 1", "- format: 2"
        )
        self.path.write_text(text, encoding="utf-8")
        self.assertIn("update the orchestrate plugin", self.refused("log", "run", "x"))
        self.assertEqual(self.path.read_text(encoding="utf-8"), text)

    def test_refuses_a_broken_file_and_leaves_it(self):
        self.started(1)
        text = self.path.read_text(encoding="utf-8").replace(
            "| #1 | queued | - |", "| #1 |"
        )
        self.path.write_text(text, encoding="utf-8")
        self.assertIn("has 1 cells, not 3", self.refused("take", "run", "2"))
        self.assertEqual(self.path.read_text(encoding="utf-8"), text)

    def test_free_text_stays_on_its_journal_line(self):
        self.started(1)
        self.ok("log", "run", "one\n## Run\n- status: done\x1b[31m")
        run = self.read()
        self.assertEqual(run.run["status"], "running")
        self.assertEqual(run.order, list(state.ORDER))
        self.assertEqual(
            run.journal[-1], "2026-12-15T10:00Z one ## Run - status: done[31m"
        )
        self.ok("log", "run", "x" * 1000)
        self.assertLessEqual(len(self.read().journal[-1]), 18 + state.TEXT_MAX)

    def test_leaves_no_temporary_files(self):
        self.with_pr()
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir()),
                         [".gitignore", ".lock", "run.md"])  # fmt: skip


class LockTest(Repo):
    def test_commands_run_together_lose_no_change(self):
        self.started()
        runs = [
            subprocess.Popen(
                [sys.executable, str(SCRIPT), "take", "run", str(n)],
                cwd=self.repo,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            for n in range(1, 13)
        ]
        for run in runs:
            _, err = run.communicate(timeout=60)
            self.assertEqual(run.returncode, 0, err)
        self.assertEqual(
            sorted(self.read().queue()), sorted(f"#{n}" for n in range(1, 13))
        )
        self.assertEqual(len(self.read().journal), 13)

    def test_a_file_in_the_folder_s_place_is_an_error(self):
        (self.repo / ".orchestrate").write_text("", encoding="utf-8")
        code, out, err = self.run_script("init", "run")
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("state.py: "), err)

    def test_a_question_ends_its_line_once(self):
        self.started(1)
        out = self.ok("issue", "run", "1", "needs-user", "which API?")
        self.assertEqual(out, "#1 needs-user: which API? Running 0/3; queue empty.\n")


class GuardsTest(Repo):
    """Each test here failed before the fix for a /code-review finding."""

    def verifier(self, agent="v1", pr="10"):
        self.ok("start", "run", agent, "--role", "verifier", "--pr", pr, "--model", "opus",
                "--effort", "high")  # fmt: skip

    def test_only_a_verifier_of_the_pr_can_pass_it(self):
        self.with_pr()
        self.ok("pr", "run", "10", "--issue", "1", "--agent", "a1")
        for extra in ((), ("--agent", "a1")):
            with self.subTest(extra=extra):
                self.refused(
                    "verify", "run", "10", "--commit", HEAD, "--result", "pass", *extra
                )
        self.ok("start", "run", "a2", "--role", "author", "--issue", "2", "--model", "m",
                "--effort", "e")  # fmt: skip
        self.ok("pr", "run", "11", "--issue", "2", "--agent", "a2")
        self.verifier("v2", "11")
        self.assertIn("isn't a verifier of PR #10", self.refused("verify", "run", "10",
                      "--commit", HEAD, "--result", "pass", "--agent", "v2"))  # fmt: skip
        self.assertEqual(
            self.run_script("can-merge", "run", "10", "--head", HEAD)[0], 1
        )

    def test_a_new_pr_of_a_held_issue_is_held_too(self):
        self.with_pr()
        self.ok("go-ahead", "run", "10", "no", "the user tests it first")
        self.ok("start", "run", "a1", "--role", "fix", "--pr", "10", "--model", "m",
                "--effort", "e")  # fmt: skip
        out = self.ok("pr", "run", "11", "--issue", "1", "--agent", "a1")
        self.assertIn("go-ahead no", out)
        self.verifier("v1", "11")
        self.ok(
            "verify", "run", "11", "--commit", HEAD, "--result", "pass", "--agent", "v1"
        )
        self.assertEqual(
            self.run_script("can-merge", "run", "11", "--head", HEAD)[0], 1
        )

    def test_an_author_starts_only_on_a_queued_issue(self):
        self.started(1, 2)
        self.ok("start", "run", "a1", "--role", "author", "--issue", "1", "--model", "m",
                "--effort", "e")  # fmt: skip
        self.ok("issue", "run", "1", "queued")
        self.assertIn("already has a running author", self.refused("start", "run", "a2",
                      "--role", "author", "--issue", "1", "--model", "m", "--effort", "e"))  # fmt: skip
        self.ok("issue", "run", "2", "needs-user", "which", "API?")
        self.assertIn("#2 is needs-user", self.refused("start", "run", "a3", "--role",
                      "author", "--issue", "2", "--model", "m", "--effort", "e"))  # fmt: skip

    def test_commits_are_compared_whole(self):
        self.with_pr()
        self.verifier()
        self.refused("verify", "run", "10", "--commit", HEAD[:7], "--result", "pass",
                     "--agent", "v1")  # fmt: skip
        self.ok(
            "verify", "run", "10", "--commit", HEAD, "--result", "pass", "--agent", "v1"
        )
        lookalike = HEAD[:7] + OTHER[7:]
        self.assertEqual(
            self.run_script("can-merge", "run", "10", "--head", lookalike)[0], 1
        )
        self.assertEqual(
            self.run_script("can-merge", "run", "10", "--head", HEAD[:7])[0], 2
        )

    def test_a_stopped_run_merges_nothing(self):
        self.with_pr()
        self.verifier()
        self.ok(
            "verify", "run", "10", "--commit", HEAD, "--result", "pass", "--agent", "v1"
        )
        self.ok("stop", "run", "the", "user", "said", "stop")
        code, out, _ = self.run_script("can-merge", "run", "10", "--head", HEAD)
        self.assertEqual((code, out), (1, "no: run run is stopped: resume it first\n"))
        self.ok("resume", "run", "--session", "s2")
        self.assertEqual(
            self.run_script("can-merge", "run", "10", "--head", HEAD)[0], 0
        )

    def test_a_rebased_commit_keeps_a_pass_only_with_the_same_tree(self):
        self.with_pr()
        first = git(self.repo, "rev-parse", "HEAD").strip()
        tree = git(self.repo, "rev-parse", "HEAD^{tree}").strip()
        rebased = git(
            self.repo, "commit-tree", tree, "-p", first, "-m", "rebased"
        ).strip()
        (self.repo / "f").write_text("x", encoding="utf-8")
        git(self.repo, "add", "f")
        git(self.repo, "commit", "-q", "-m", "other tree")
        changed = git(self.repo, "rev-parse", "HEAD").strip()
        self.refused("verify", "run", "10", "--commit", rebased, "--result", "pass",
                     "--same-tree")  # fmt: skip
        self.passed(commit=first)
        self.assertIn("another tree", self.refused("verify", "run", "10", "--commit", changed,
                      "--result", "pass", "--same-tree"))  # fmt: skip
        out = self.ok("verify", "run", "10", "--commit", rebased, "--result", "pass",
                      "--same-tree")  # fmt: skip
        self.assertIn(f"pass, same tree as {first[:7]}", out)
        self.assertEqual(
            self.run_script("can-merge", "run", "10", "--head", rebased)[0], 0
        )

    def test_an_issue_whose_pull_requests_all_closed_goes_back_to_the_queue(self):
        self.with_pr()
        self.ok("closed", "run", "10", "wrong", "approach")
        self.assertEqual(
            self.read().find(state.ISSUES, "Issue", "#1")["State"], "queued"
        )
        self.ok("start", "run", "a2", "--role", "author", "--issue", "1", "--model", "m",
                "--effort", "e")  # fmt: skip
        self.ok("resume", "run", "--session", "s2")
        self.assertEqual(
            self.read().find(state.ISSUES, "Issue", "#1")["State"], "queued"
        )

    def test_a_verifier_gives_one_verdict_and_never_on_its_own_work(self):
        self.with_pr()
        self.passed()
        self.assertIn("isn't running", self.refused("verify", "run", "10", "--commit", OTHER,
                      "--result", "pass", "--agent", "v10"))  # fmt: skip
        self.assertIn("can't verify", self.refused("start", "run", "a1", "--role", "verifier",
                      "--pr", "10", "--model", "m", "--effort", "e"))  # fmt: skip
        self.assertEqual(
            self.run_script("can-merge", "run", "10", "--head", OTHER)[0], 1
        )

    def test_a_worktree_with_a_line_separator_is_refused(self):
        self.started(1)
        for path in ("/w/a\u2028## Pull requests", "/w/a\x85b", "/w/a\u2029b"):
            with self.subTest(path=path):
                self.refused("start", "run", "a1", "--role", "author", "--issue", "1",
                             "--model", "m", "--effort", "e", "--worktree", path)  # fmt: skip
                self.ok("show", "run")

    def test_a_run_file_that_git_tracks_is_refused(self):
        self.with_pr()
        self.passed()
        (self.path.parent / ".gitignore").unlink()
        git(self.repo, "add", ".orchestrate/run.md")
        git(self.repo, "commit", "-q", "-m", "a run file from the repository")
        (self.path.parent / ".gitignore").write_text("*\n", encoding="utf-8")
        code, out, err = self.run_script("can-merge", "run", "10", "--head", HEAD)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("git tracks", err)
        self.assertNotIn("run: running", self.ok("list"))

    def test_a_closed_pr_leaves_the_run(self):
        self.with_pr()
        self.ok("start", "run", "a1", "--role", "fix", "--pr", "10", "--model", "m",
                "--effort", "e")  # fmt: skip
        self.ok("pr", "run", "11", "--issue", "1", "--agent", "a1")
        self.ok("closed", "run", "10", "replaced", "by", "PR", "11")
        self.assertNotIn("PR #10 for #1 by a1: ", self.ok("show", "run"))
        self.assertEqual(
            self.run_script("can-merge", "run", "10", "--head", HEAD)[0], 1
        )
        self.ok("merged", "run", "11", "--commit", OTHER)
        self.assertEqual(
            self.read().find(state.ISSUES, "Issue", "#1")["State"], "merged"
        )


class LimitsTest(Repo):
    def limited(self, *limits):
        self.ok("init", "run", "1", "2", "--repo", "o/r", "--branch", "main", "--max", "2",
                "--session", "s1", *limits)  # fmt: skip

    def check(self, role="author", *extra, at=None):
        with mock.patch.object(state, "now", return_value=at or "2026-12-15T10:00Z"):
            code, out, err = self.run_script("check", "run", "--role", role, *extra)
        self.assertIn(code, (0, 1, 3), err)
        return code, out

    def usage(self, body):
        script = Path(self.tmp.name) / "usage.py"
        script.write_text(body, encoding="utf-8")
        return ["--usage", str(script)]

    def test_init_stores_the_limits(self):
        self.limited("--max-hours", "8", "--max-tokens", "2m", "--max-prs", "1")
        run = self.read().run
        self.assertEqual(
            [run["max-hours"], run["max-tokens"], run["max-prs"]], ["8", "2000000", "1"]
        )
        self.assertIn(
            "max-hours 8, max-tokens 2000000, max-prs 1", self.read().journal[0]
        )

    def test_set_changes_clears_and_checks_a_limit(self):
        self.limited("--max-prs", "1")
        self.ok("set", "run", "max-prs=2")
        self.assertEqual(self.read().run["max-prs"], "2")
        self.ok("set", "run", "max-prs=none")
        self.assertEqual(self.read().run["max-prs"], "")
        self.assertIn("whole number", self.refused("set", "run", "max-prs=0"))
        self.refused("set", "run", "max-tokens=lots")
        self.refused("set", "run", "max-hours=-1")
        self.assertEqual(self.check(), (0, "yes: no limits set\n"))

    def test_max_prs_holds_back_authors_then_stops_the_run(self):
        self.with_pr()
        self.ok("set", "run", "max-prs=1")
        code, out = self.check()
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("not now: 0 merged and 1 open or being written"))
        self.assertEqual(self.check("fix"), (0, "yes: 0 of 1 pull requests merged\n"))
        self.passed()
        self.ok("merged", "run", "10", "--commit", OTHER)
        reached = "limit reached: 1 merged pull request, max-prs 1\n"
        self.assertEqual(self.check("fix"), (1, reached))
        self.ok("start", "run", "a2", "--role", "author", "--issue", "2", "--model", "opus",
                "--effort", "xhigh", "--worktree", "/w/a2")  # fmt: skip
        self.ok(
            "pr", "run", "11", "--issue", "2", "--agent", "a2", "--branch", "feat/2-x"
        )
        code, out, _ = self.run_script("can-merge", "run", "11", "--head", HEAD)
        self.assertEqual((code, out), (1, "no: " + reached))

    def test_max_hours(self):
        self.limited("--max-hours", "2")
        self.assertEqual(self.check(), (0, "yes: 0.0 of 2 hours\n"))
        self.assertEqual(
            self.check(at="2026-12-15T12:30Z"),
            (1, "limit reached: 2.5 hours, max-hours 2\n"),
        )

    def test_max_tokens_counts_every_session(self):
        fake = self.usage("import sys\nprint('input 600')\nprint('output 500')\n")
        self.limited("--max-tokens", "2k", *fake)
        self.assertEqual(self.check("author", *fake), (0, "yes: 1100 of 2000 tokens\n"))
        self.ok("stop", "run", "the", "session", "ended")
        self.ok("resume", "run", "--session", "s2")
        self.assertEqual(self.read().run["sessions"], "s1")
        self.assertEqual(
            self.check("author", *fake),
            (1, "limit reached: 2200 tokens, max-tokens 2000\n"),
        )

    def test_tokens_that_cant_be_counted_dont_stop_the_run(self):
        missing = ["--usage", str(Path(self.tmp.name) / "none.py")]
        out = self.ok(
            "init", "run", "1", "--max-tokens", "1k", "--session", "s1", *missing
        )
        self.assertIn(
            "The token limit can't be checked: long-run's usage.py isn't installed.",
            out,
        )
        self.assertEqual(
            self.check("author", *missing),
            (0, ("yes: tokens can't be checked\ncan't check the token limit: "
                 "long-run's usage.py isn't installed\n")),
        )  # fmt: skip
        failing = self.usage("import sys\nsys.exit('No transcript found for s1.')\n")
        self.assertEqual(
            self.check("author", *failing)[1].splitlines()[1],
            "can't check the token limit: usage.py failed for session s1: "
            "No transcript found for s1.",
        )

    def test_a_usage_py_crash_names_its_error_not_the_traceback(self):
        crash = self.usage("raise RuntimeError('transcript is corrupt')\n")
        self.limited("--max-tokens", "2k", *crash)
        self.assertEqual(
            self.check("author", *crash)[1].splitlines()[1],
            "can't check the token limit: usage.py failed for session s1: "
            "RuntimeError: transcript is corrupt",
        )

    def test_a_session_usage_py_cant_read_leaves_the_others_counted(self):
        fake = self.usage(
            "import sys\n"
            "if sys.argv[-1] == 's1':\n"
            "    sys.exit('No transcript found for s1.')\n"
            "print('input 1500')\nprint('output 600')\n"
        )
        self.limited("--max-tokens", "2k", *fake)
        self.ok("set", "run", "session=s2")
        self.assertEqual(
            self.check("author", *fake),
            (1, ("limit reached: 2100 tokens, max-tokens 2000\n"
                 "the token count leaves out: usage.py failed for session s1: "
                 "No transcript found for s1.\n")),
        )  # fmt: skip

    def test_a_stopped_run_starts_nothing_until_resume(self):
        self.limited("--max-hours", "2")
        self.at("2026-12-15T12:00Z", "stop", "run", "limit", "reached")
        self.at("2026-12-15T12:05Z", "set", "run", "max-hours=10")
        code, out = self.check(at="2026-12-15T12:05Z")
        self.assertEqual(code, 1, out)
        self.assertIn("state.py resume", out)

    def at(self, time, *args):
        with mock.patch.object(state, "now", return_value=time):
            self.ok(*args)

    def test_limits_and_hours_hold_after_resume(self):
        self.limited("--max-hours", "8", "--max-prs", "1")
        self.at("2026-12-15T12:00Z", "stop", "run", "the", "session", "ended")
        self.at("2026-12-15T14:00Z", "set", "run", "max-hours=8")
        self.at("2026-12-15T15:00Z", "resume", "run", "--session", "s2")
        run = self.read().run
        self.assertEqual([run["max-hours"], run["max-prs"]], ["8", "1"])
        self.assertEqual(
            self.check("fix", at="2026-12-15T16:00Z"),
            (0, "yes: 3.0 of 8 hours, 0 of 1 pull requests merged\n"),
        )

    def test_a_session_that_ended_without_stop_counts_to_its_last_line(self):
        self.limited("--max-hours", "8")
        self.at("2026-12-15T11:00Z", "log", "run", "still", "going")
        self.at("2026-12-15T15:00Z", "resume", "run", "--session", "s2")
        self.assertEqual(
            self.check(at="2026-12-15T15:30Z"), (0, "yes: 1.5 of 8 hours\n")
        )

    def test_a_resume_in_the_same_session_skips_the_time_it_was_closed(self):
        # claude --resume brings back the same session id after a night away.
        self.limited("--max-hours", "8")
        self.at("2026-12-15T11:00Z", "log", "run", "an", "author", "is", "working")
        for session in (["--session", "s1"], []):
            self.at("2026-12-16T09:00Z", "resume", "run", *session)
            self.assertEqual(
                self.check(at="2026-12-16T09:00Z"), (0, "yes: 1.0 of 8 hours\n")
            )

    def test_a_logged_line_that_starts_with_stop_or_resume_keeps_the_clock(self):
        self.limited("--max-hours", "8")
        for time, words in (("10:30", "stop the flaky verifier"),
                            ("11:00", "resume work on #12")):  # fmt: skip
            with mock.patch.object(state, "now", return_value=f"2026-12-15T{time}Z"):
                code, _, err = self.run_script("log", "run", *words.split())
            self.assertEqual(code, 2)
            self.assertIn("use state.py stop or resume", err)
        self.assertEqual(
            self.check(at="2026-12-15T13:30Z"), (0, "yes: 3.5 of 8 hours\n")
        )

    def test_lines_after_a_stop_dont_restart_the_clock(self):
        self.limited("--max-hours", "8")
        self.at("2026-12-15T12:00Z", "stop", "run", "the", "session", "ended")
        self.at("2026-12-15T12:01Z", "log", "run", "author", "a1", "finished", "late")
        self.at("2026-12-15T15:00Z", "resume", "run")
        self.assertEqual(
            self.check(at="2026-12-15T16:00Z"), (0, "yes: 3.0 of 8 hours\n")
        )

    def test_a_run_from_before_limits_counts_its_hours_from_the_journal(self):
        with mock.patch.object(state, "now", return_value="2026-12-08T10:00Z"):
            self.ok("init", "run", "1", "--session", "s1")
        path = self.repo / ".orchestrate" / "run.md"
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        path.write_text(
            "".join(x for x in lines if not x.startswith(("- max-", "- sessions:"))),
            encoding="utf-8",
        )
        self.at("2026-12-08T11:00Z", "log", "run", "still", "going")
        self.at("2026-12-15T11:00Z", "resume", "run", "--session", "s2")
        self.at("2026-12-15T11:00Z", "set", "run", "max-hours=8")
        self.assertEqual(
            self.check("author", at="2026-12-15T12:00Z"), (0, "yes: 2.0 of 8 hours\n")
        )


class CommandLineTest(Repo):
    def test_runs_as_a_script(self):
        run = subprocess.run(
            [sys.executable, str(SCRIPT), "init", "cli", "7"],
            cwd=self.repo,
            capture_output=True,
            text=True,
            env={**os.environ, "LC_ALL": "C.UTF-8"},
            check=False,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, "Created .orchestrate/cli.md, which git ignores. "
                         "Running 0/3; queue #7.\n")  # fmt: skip


if __name__ == "__main__":
    unittest.main()
