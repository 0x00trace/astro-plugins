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

    def test_refuses_a_condition_too_long_for_goal(self):
        with self.assertRaises(ValueError):
            launch.goal("# Goal\n\n" + "x" * 4001 + "\n")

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

    def test_keeps_the_main_agent_and_plugin_urls(self):
        argv = ["claude", "--agent", "reviewer", "--plugin-url", "https://x/p.zip"]
        self.assertEqual(launch.kept_options(argv), argv[1:])

    def test_stops_at_the_end_of_options(self):
        argv = ["claude", "--model", "sonnet", "--", "--dangerously-skip-permissions"]
        self.assertEqual(launch.kept_options(argv), ["--model", "sonnet"])

    def test_makes_relative_paths_absolute(self):
        argv = ["claude", "--plugin-dir", "plugins/x", "--settings={\"a\": 1}", "--add-dir", "../y", "/abs", "--mcp-config=m.json"]
        self.assertEqual(
            launch.kept_options(argv, base=Path("/start")),
            ["--plugin-dir", "/start/plugins/x", "--settings={\"a\": 1}", "--add-dir", "/start/../y", "/abs", "--mcp-config=/start/m.json"],
        )

    def test_keeps_an_empty_value(self):
        self.assertEqual(launch.kept_options(["claude", "--setting-sources", "", "--model", "s"]), ["--setting-sources", "", "--model", "s"])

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
        self.assertIn(str(plan.resolve()), command[13])
        self.assertIn(str(launch.USAGE), command[13])
        self.assertNotIn("{usage}", command[13])
        self.assertEqual(command[14], "/goal " + launch.goal(PLAN))
        self.assertTrue(launch.USAGE.is_file())

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.plan = Path(self.folder.name) / "fix.md"
        self.plan.write_text(PLAN, encoding="utf-8")

    def tearDown(self):
        self.folder.cleanup()

    def run_main(self, args, caller, responses=()):
        """main with a caller command line, and a subprocess.run that answers in turn."""
        calls = []

        def fake_run(command, **_):
            calls.append(command)
            stdout = responses[len(calls) - 1] if len(calls) <= len(responses) else ""
            return mock.Mock(returncode=0, stdout=stdout, stderr="")

        out = io.StringIO()
        with mock.patch.object(launch, "own_command_line", return_value=caller), mock.patch.object(
            launch.subprocess, "run", side_effect=fake_run
        ), mock.patch.object(launch.time, "sleep"), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = launch.main([str(self.plan), *args])
        return code, out.getvalue(), calls

    def test_refuses_without_the_callers_options(self):
        code, out, calls = self.run_main([], None)
        self.assertEqual((code, calls), (2, []))
        self.assertIn("--without-launch-options", out)

    def test_dry_run_shows_option_names_only(self):
        caller = (["claude", "--settings", '{"env": {"KEY": "secret"}}', "--permission-mode", "plan"], Path("/start"))
        code, out, calls = self.run_main(["--dry-run"], caller)
        self.assertEqual((code, calls), (0, []))
        self.assertIn("long-run-fix", out)
        self.assertIn("--permission-mode, --settings", out)
        self.assertNotIn("secret", out)

    def test_starts_and_waits_for_the_goal(self):
        started = "backgrounded · 947ebcf3 · long-run-fix\n"
        screen = "\x1b[1B❯ /goal tests pass\n\x1b[38;2;1;1;1m  ⎿  \x1b[39mGoal\x1b[11Gset:\x1b[16Gtests pass"
        code, out, calls = self.run_main([], (["claude"], Path("/start")), [started, "", screen])
        self.assertEqual(code, 0)
        self.assertEqual(calls[0][:2], ["claude", "--bg"])
        self.assertEqual(calls[1:], [["claude", "logs", "947ebcf3"]] * 2)
        self.assertIn("took the condition", out)

    def test_reports_a_goal_the_run_refused(self):
        started = "backgrounded · 947ebcf3 · long-run-fix\n"
        screen = "  ⎿  Goal condition is limited to 4000 characters. Shorten it"
        code, out, _ = self.run_main(["--without-launch-options"], None, [started, screen])
        self.assertEqual(code, 3)
        self.assertIn("Goal condition is limited to 4000 characters", out)

    def test_missing_plan(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(launch.main(["/nonexistent/plan.md", "--dry-run"]), 2)
        self.assertIn("Can't start the run", err.getvalue())


if __name__ == "__main__":
    unittest.main()
