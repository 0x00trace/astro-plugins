"""Tests for scripts/background.py. Each test makes a git repository with a run in it, a
plugin list and a stand-in for long-run's launch.py that records how it was called."""

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
SCRIPT = HERE / "scripts" / "background.py"
SPEC = importlib.util.spec_from_file_location("orchestrate_background", SCRIPT)
background = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(background)
state = background.state

LAUNCH_PY = (
    HERE.parents[1]
    / "plugins"
    / "long-run"
    / "skills"
    / "start"
    / "scripts"
    / "launch.py"
)
LAUNCH_SPEC = importlib.util.spec_from_file_location("long_run_launch", LAUNCH_PY)
launch = importlib.util.module_from_spec(LAUNCH_SPEC)
LAUNCH_SPEC.loader.exec_module(launch)

FAKE_LAUNCH = """import json, os, sys, time
from pathlib import Path
Path(__file__).with_name("called.json").write_text(
    json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd()})
)
print("Run: long-run-orchestrate-run, with claude --bg.")
if "--dry-run" not in sys.argv:
    print("Session backgrounded · abc12345")
time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
sys.exit(int(os.environ.get("FAKE_EXIT", "0")))
"""


def git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


class Background(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        top = Path(self.tmp.name).resolve()
        self.repo = top / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "start")
        patcher = mock.patch.object(state, "now", return_value="2026-12-15T10:00Z")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.long_run = top / "long-run"
        script = self.long_run / background.LAUNCH
        script.parent.mkdir(parents=True)
        script.write_text(FAKE_LAUNCH, encoding="utf-8")
        self.called = script.with_name("called.json")
        self.entries = [
            {
                "id": "long-run@other",
                "enabled": False,
                "installPath": str(top / "none"),
            },
            {
                "id": "long-run@mine",
                "enabled": True,
                "readFromFolder": str(self.long_run),
            },
            {
                "id": "github-tracking@mine",
                "enabled": True,
                "installPath": str(top / "g"),
            },
            {"id": "orchestrate@mine", "enabled": True, "readFromFolder": str(HERE)},
            {"id": "memory@mine", "enabled": True, "installPath": str(top / "m")},
            {
                "id": "plain-english@mine",
                "enabled": False,
                "installPath": str(top / "p"),
            },
        ]
        self.listing = top / "plugins.json"
        self.write_listing()
        self.assertEqual(self.state("init", "run", "1", "2"), 0)

    def write_listing(self):
        self.listing.write_text(json.dumps(self.entries), encoding="utf-8")

    def state(self, *argv):
        with (
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            return state.main(["-C", str(self.repo), *argv])

    def run_script(self, *argv, cwd=None):
        """Returns the exit code, stdout and stderr."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = background.main(
                [
                    "-C",
                    str(cwd or self.repo),
                    "--plugins-json",
                    str(self.listing),
                    *argv,
                ]
            )
        return code, out.getvalue(), err.getvalue()

    def journal(self):
        text = (self.repo / ".orchestrate" / "run.md").read_text(encoding="utf-8")
        return text.split("## Journal", 1)[1].strip().splitlines()

    def plan(self):
        path = self.repo / ".orchestrate" / "background" / "orchestrate-run.md"
        return path.read_text(encoding="utf-8")

    def test_starts_the_run_with_launch_py(self):
        code, out, err = self.run_script("run", "--model", "opus", "--effort", "high")
        self.assertEqual(code, 0, err)
        self.assertIn("backgrounded", out)
        called = json.loads(self.called.read_text(encoding="utf-8"))
        plan = str(self.repo / ".orchestrate" / "background" / "orchestrate-run.md")
        self.assertEqual(
            called["argv"],
            [plan, "--runtime", "claude", "--lean"]
            + [
                "--keep-plugin",
                "github-tracking@mine",
                "--keep-plugin",
                "orchestrate@mine",
            ]
            + ["--model", "opus", "--effort", "high"],
        )
        self.assertEqual(Path(called["cwd"]), self.repo)

    def test_records_the_run_id_in_the_journal(self):
        code, _, err = self.run_script("run")
        self.assertEqual(code, 0, err)
        self.assertEqual(
            self.journal()[-1],
            "- 2026-12-15T10:00Z background run long-run-orchestrate-run, id abc12345",
        )

    def test_passes_launch_py_exit_code_on(self):
        with mock.patch.dict("os.environ", {"FAKE_EXIT": "3"}):
            code, _, err = self.run_script("run")
        self.assertEqual(code, 3, err)

    def test_dry_run_records_nothing(self):
        before = self.journal()
        code, out, err = self.run_script("run", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn(
            "--dry-run", json.loads(self.called.read_text(encoding="utf-8"))["argv"]
        )
        self.assertNotIn("backgrounded", out)
        self.assertEqual(self.journal(), before)

    def test_dry_run_writes_no_plan(self):
        code, _, err = self.run_script("run", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertFalse((self.repo / ".orchestrate" / "background").exists())
        plan = Path(json.loads(self.called.read_text(encoding="utf-8"))["argv"][0])
        self.assertEqual(plan.name, "orchestrate-run.md")

    def test_passes_without_launch_options_on(self):
        code, _, err = self.run_script("run", "--without-launch-options")
        self.assertEqual(code, 0, err)
        argv = json.loads(self.called.read_text(encoding="utf-8"))["argv"]
        self.assertIn("--without-launch-options", argv)

    def test_stops_waiting_for_launch_py(self):
        env = {"FAKE_SLEEP": "8"}
        with (
            mock.patch.dict("os.environ", env),
            mock.patch.object(background, "LAUNCH_TIMEOUT", 1, create=True),
        ):
            start = time.monotonic()
            code, out, err = self.run_script("run")
            took = time.monotonic() - start
        self.assertLess(took, 5, f"waited {took:.1f} s for launch.py")
        self.assertEqual(code, 3, err)
        self.assertIn("claude agents", out)
        self.assertTrue(self.journal()[-1].endswith("id abc12345"))

    def test_stops_waiting_in_time_when_plugin_list_is_slow(self):
        # The skill's Bash call waits a fixed time, so claude plugin list and launch.py
        # share LAUNCH_TIMEOUT rather than each having a limit of its own.
        bin_dir = Path(self.tmp.name) / "bin"
        bin_dir.mkdir()
        claude = bin_dir / "claude"
        claude.write_text(
            f"#!{sys.executable}\nimport time\ntime.sleep(3)\n"
            f"print(open({str(self.listing)!r}).read())\n",
            encoding="utf-8",
        )
        claude.chmod(0o755)
        env = {"FAKE_SLEEP": "8", "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.dict("os.environ", env),
            mock.patch.object(background, "LAUNCH_TIMEOUT", 5, create=True),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            start = time.monotonic()
            code = background.main(["-C", str(self.repo), "run"])
            took = time.monotonic() - start
        self.assertLess(took, 6.5, f"took {took:.1f} s with a 5-second limit")
        self.assertEqual(code, 3, err.getvalue())
        self.assertIn("claude agents", out.getvalue())

    def test_says_a_session_started_when_launch_py_fails_after_it(self):
        # launch.py can fail after claude --bg has started the session, such as when
        # claude logs breaks. The id it printed means a session runs, so it isn't exit 1.
        with mock.patch.dict("os.environ", {"FAKE_EXIT": "1"}):
            code, out, err = self.run_script("run")
        self.assertEqual(code, 3, err)
        self.assertIn("claude agents", out)
        self.assertTrue(self.journal()[-1].endswith("id abc12345"))

    def test_refuses_a_symlinked_plan_folder(self):
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        (self.repo / ".orchestrate" / "background").symlink_to(outside)
        code, _, err = self.run_script("run")
        self.assertEqual(code, 2, err)
        self.assertIn("symlink", err)
        self.assertEqual(list(outside.iterdir()), [])

    def test_refuses_a_symlinked_plan(self):
        target = Path(self.tmp.name) / "target.txt"
        target.write_text("keep", encoding="utf-8")
        folder = self.repo / ".orchestrate" / "background"
        folder.mkdir()
        (folder / "orchestrate-run.md").symlink_to(target)
        code, _, err = self.run_script("run")
        self.assertEqual(code, 2, err)
        self.assertIn("symlink", err)
        self.assertEqual(target.read_text(encoding="utf-8"), "keep")

    def test_runs_from_the_main_checkout(self):
        tree = Path(self.tmp.name).resolve() / "tree"
        git(self.repo, "worktree", "add", "-q", str(tree))
        code, _, err = self.run_script("run", cwd=tree)
        self.assertEqual(code, 0, err)
        self.assertEqual(Path(json.loads(self.called.read_text())["cwd"]), self.repo)
        self.assertIn(str(self.repo / ".orchestrate" / "run.md"), self.plan())

    def test_refuses_a_run_that_does_not_exist(self):
        code, _, err = self.run_script("other")
        self.assertEqual(code, 2)
        self.assertIn("background.py:", err)
        self.assertFalse(self.called.exists())

    def test_without_long_run_says_so(self):
        self.entries[1]["enabled"] = False
        self.write_listing()
        code, _, err = self.run_script("run")
        self.assertEqual(code, 2)
        self.assertIn("need the long-run plugin", err)
        self.assertIn("/orchestrate:orchestrate resume run", err)
        self.assertFalse(self.called.exists())

    def test_finds_launch_py_in_the_install_folder(self):
        self.entries[1] = {
            "id": "long-run@mine",
            "enabled": True,
            "readFromFolder": str(Path(self.tmp.name) / "gone"),
            "installPath": str(self.long_run),
        }
        self.write_listing()
        code, _, err = self.run_script("run")
        self.assertEqual(code, 0, err)

    def test_bad_plugin_list(self):
        self.listing.write_text("not json", encoding="utf-8")
        code, _, err = self.run_script("run")
        self.assertEqual(code, 2)
        self.assertIn("can't list the plugins", err)

    def test_plan_goal_suits_launch_py(self):
        self.run_script("run")
        goal = launch.goal(self.plan())
        self.assertLessEqual(len(goal), launch.GOAL_LIMIT)
        self.assertIn("run run: stopped", goal)
        self.assertIn(str(self.repo / ".orchestrate" / "run.md"), goal)

    def test_plan_reads_the_skill_by_its_path(self):
        self.run_script("run")
        plan = self.plan()
        self.assertIn(str(background.SKILL), plan)
        self.assertTrue(background.SKILL.is_file())
        self.assertIn(str(background.RESUME), plan)
        self.assertTrue(background.RESUME.is_file())
        self.assertIn("resume run --session", plan)
        self.assertIn("stop run '<reason>'", plan)

    def test_plan_checks_the_run_limits_before_each_start(self):
        self.run_script("run")
        plan = self.plan()
        self.assertIn("check run --role", plan)
        for limit in ("max-hours", "max-tokens", "max-prs"):
            self.assertIn(limit, plan)

    def test_plan_stays_out_of_git(self):
        self.run_script("run")
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")


if __name__ == "__main__":
    unittest.main()
