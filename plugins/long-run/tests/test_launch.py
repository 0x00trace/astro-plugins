"""Tests for skills/start/scripts/launch.py: the goal it reads from a plan, the
launch options it repeats, and the command it builds. Nothing here starts Claude Code."""

import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "start" / "scripts" / "launch.py"
SPEC = importlib.util.spec_from_file_location("long_run_launch", SCRIPT)
launch = sys.modules["long_run_launch"] = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(launch)

PLAN = """# Goal

python3 -m unittest passes,
or .long-run/fix-1a2b3c4d.md records that a limit was reached

## Limits

none

## Journal
"""


class GoalTest(unittest.TestCase):
    def test_joins_the_section_into_one_line(self):
        self.assertEqual(
            launch.goal(PLAN),
            "python3 -m unittest passes, or .long-run/fix-1a2b3c4d.md records that a limit was reached",
        )

    def test_refuses_a_plan_without_a_condition(self):
        for plan in ("## Limits\n\nnone\n", "# Goal\n\n## Limits\n", "# Goal\n\n<the condition>\n"):
            with self.assertRaises(ValueError):
                launch.goal(plan)


class KeptOptionsTest(unittest.TestCase):
    def test_keeps_what_decides_what_a_session_may_do(self):
        argv = [
            "claude", "--plugin-dir", "/p/a", "--plugin-dir=/p/b", "--disallowedTools", "Bash(rm *)", "WebFetch",
            "--permission-mode", "acceptEdits", "--strict-mcp-config", "--settings", "s.json",
        ]
        self.assertEqual(launch.kept_options(argv), argv[1:])

    def test_leaves_out_options_of_one_launch_and_the_prompt(self):
        argv = ["claude", "--resume", "abc", "-n", "mine", "--autocompact", "100000", "--add-dir", "../x", "--verbose", "fix it"]
        self.assertEqual(launch.kept_options(argv), ["--add-dir", "../x"])

    def test_drops_what_the_caller_sets_again(self):
        argv = ["claude", "--model", "sonnet", "--effort=low", "--tools", "Read", "Bash"]
        self.assertEqual(launch.kept_options(argv, drop={"--model", "--effort"}), ["--tools", "Read", "Bash"])


class BuildTest(unittest.TestCase):
    def test_command(self):
        plan = Path(".long-run/fix-1a2b3c4d.md")
        command = launch.build(plan, PLAN, ["claude", "--model", "haiku", "--plugin-dir", "/p"], "claude-opus-5-5", "high")
        self.assertEqual(
            command[:12],
            ["claude", "--bg", "--name", "long-run-fix-1a2b3c4d", "--autocompact", "100000", "--plugin-dir", "/p",
             "--model", "claude-opus-5-5", "--effort", "high"],
        )
        self.assertEqual(command[12], "--append-system-prompt")
        self.assertIn(".long-run/fix-1a2b3c4d.md", command[13])
        self.assertIn(str(launch.USAGE), command[13])
        self.assertNotIn("{usage}", command[13])
        self.assertEqual(command[14], "/goal " + launch.goal(PLAN))
        self.assertTrue(launch.USAGE.is_file())

    def test_dry_run_prints_without_starting(self):
        with tempfile.TemporaryDirectory() as folder:
            plan = Path(folder) / "fix.md"
            plan.write_text(PLAN, encoding="utf-8")
            out = io.StringIO()
            with mock.patch.object(launch.subprocess, "run") as run, mock.patch.dict(launch.os.environ, {"CLAUDE_PID": ""}):
                with contextlib.redirect_stdout(out):
                    self.assertEqual(launch.main([str(plan), "--dry-run"]), 0)
            run.assert_not_called()
            self.assertIn("claude --bg --name long-run-fix --autocompact 100000", out.getvalue())
            self.assertIn("without its launch options", out.getvalue())

    def test_missing_plan(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(launch.main(["/nonexistent/plan.md", "--dry-run"]), 2)
        self.assertIn("Can't start the run", err.getvalue())


if __name__ == "__main__":
    unittest.main()
