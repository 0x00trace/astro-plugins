"""Tests for skills/start/scripts/launch.py: the goal it reads from a plan, the
launch options it repeats, and the commands it builds for Claude Code and
Antigravity. Nothing here starts Claude Code or Antigravity."""

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = (
    Path(__file__).resolve().parents[1] / "skills" / "start" / "scripts" / "launch.py"
)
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

CLEAN_ENV = {
    "CLAUDE_CODE_SESSION_ID": "",
    "CLAUDE_PID": "",
    "ANTIGRAVITY_AGENT": "",
    "ANTIGRAVITY_CONVERSATION_ID": "",
}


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
        for plan in (
            "## Limits\n\nnone\n",
            "# Goal\n\n## Limits\n",
            "# Goal\n\n<the condition>\n",
        ):
            with self.assertRaises(ValueError):
                launch.goal(plan)


class KeptOptionsTest(unittest.TestCase):
    def test_keeps_what_decides_what_a_session_may_do(self):
        argv = [
            "claude",
            "--plugin-dir",
            "/p/a",
            "--plugin-dir=/p/b",
            "--disallowedTools",
            "Bash(rm *)",
            "WebFetch",
            "--permission-mode",
            "acceptEdits",
            "--strict-mcp-config",
            "--settings",
            "s.json",
        ]
        self.assertEqual(launch.kept_options(argv), argv[1:])

    def test_keeps_the_callers_system_prompt(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "rules.md").write_text("Ask before pushing.")
            caller = [
                "claude",
                "--system-prompt-file",
                "base.md",
                "--append-system-prompt",
                "Never commit.",
                "--append-system-prompt-file",
                "rules.md",
            ]
            command = launch.build(Path("fix.md"), PLAN, caller, None, None, Path(root))
        self.assertIn("--system-prompt-file", command)
        self.assertIn(str(Path(root) / "base.md"), command)
        appended = command[command.index("--append-system-prompt") + 1]
        self.assertTrue(
            appended.startswith("Never commit.\n\nAsk before pushing.\n\n# Long run")
        )
        self.assertEqual(command.count("--append-system-prompt"), 1)

    def test_compaction_off(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "s.json").write_text('{"autoCompactEnabled": false}')
            self.assertEqual(
                launch.compaction_off(
                    ["claude", "--settings", ' {"autoCompactEnabled": false}']
                ),
                "inline --settings JSON",
            )
            self.assertEqual(
                launch.compaction_off(["claude", "--settings=s.json"], Path(root)),
                str(Path(root) / "s.json"),
            )
            self.assertIsNone(
                launch.compaction_off(
                    ["claude", "--settings", '{"autoCompactEnabled": true}']
                )
            )
            self.assertIsNone(launch.compaction_off(["claude"]))

    def test_leaves_json_with_leading_space_as_it_is(self):
        self.assertEqual(launch.absolute(' {"a": 1}', Path("/start")), ' {"a": 1}')

    def test_keeps_restricted_mode(self):
        argv = ["claude", "--restricted", "--tools", "Bash"]
        self.assertEqual(launch.kept_options(argv), argv[1:])

    def test_leaves_out_options_of_one_launch_and_the_prompt(self):
        argv = [
            "claude",
            "--resume",
            "abc",
            "-n",
            "mine",
            "--autocompact",
            "100000",
            "--add-dir",
            "../x",
            "--verbose",
            "fix it",
        ]
        self.assertEqual(launch.kept_options(argv), ["--add-dir", "../x"])

    def test_keeps_the_main_agent_and_plugin_urls(self):
        argv = ["claude", "--agent", "reviewer", "--plugin-url", "https://x/p.zip"]
        self.assertEqual(launch.kept_options(argv), argv[1:])

    def test_stops_at_the_end_of_options(self):
        argv = ["claude", "--model", "sonnet", "--", "--dangerously-skip-permissions"]
        self.assertEqual(launch.kept_options(argv), ["--model", "sonnet"])

    def test_makes_relative_paths_absolute(self):
        argv = [
            "claude",
            "--plugin-dir",
            "plugins/x",
            '--settings={"a": 1}',
            "--add-dir",
            "../y",
            "/abs",
            "--mcp-config=m.json",
        ]
        self.assertEqual(
            launch.kept_options(argv, base=Path("/start")),
            [
                "--plugin-dir",
                "/start/plugins/x",
                '--settings={"a": 1}',
                "--add-dir",
                "/start/../y",
                "/abs",
                "--mcp-config=/start/m.json",
            ],
        )

    def test_keeps_an_empty_value(self):
        self.assertEqual(
            launch.kept_options(["claude", "--setting-sources", "", "--model", "s"]),
            ["--setting-sources", "", "--model", "s"],
        )

    def test_drops_what_the_caller_sets_again(self):
        argv = [
            "claude",
            "--model",
            "sonnet",
            "--effort=low",
            "--tools",
            "Read",
            "Bash",
        ]
        self.assertEqual(
            launch.kept_options(argv, drop={"--model", "--effort"}),
            ["--tools", "Read", "Bash"],
        )


class KeptAgyOptionsTest(unittest.TestCase):
    def test_keeps_what_decides_what_an_agy_session_may_do(self):
        argv = [
            "agy",
            "--mode",
            "auto",
            "--sandbox",
            "--dangerously-skip-permissions",
            "--add-dir",
            "/a",
            "--add-dir=/b",
            "--project",
            "p1",
            "--agent",
            "coder",
            "--settings",
            "s.json",
        ]
        self.assertEqual(launch.kept_agy_options(argv), argv[1:])

    def test_reads_agy_flags_written_with_one_dash(self):
        argv = ["agy", "-mode=plan", "-sandbox", "-add-dir", "/a", "-p", "hi"]
        self.assertEqual(
            launch.kept_agy_options(argv),
            ["--mode=plan", "--sandbox", "--add-dir", "/a"],
        )

    def test_leaves_out_one_launch_agy_options(self):
        argv = [
            "agy",
            "-c",
            "--continue",
            "-r",
            "abc",
            "--conversation",
            "xyz",
            "-p",
            "hi",
            "--output-format",
            "json",
            "--disable-slash-commands",
            "--remote-agent",
            "--remote-control",
            "--mode",
            "accept-edits",
            "--log-file",
            "/tmp/x.log",
        ]
        self.assertEqual(launch.kept_agy_options(argv), ["--mode", "accept-edits"])

    def test_resolves_relative_paths_and_leaves_inline_json(self):
        argv = [
            "agy",
            "--add-dir",
            "../lib",
            "--settings=s.json",
            "--settings",
            '{"toolPermission":"auto"}',
        ]
        self.assertEqual(
            launch.kept_agy_options(argv, base=Path("/work")),
            [
                "--add-dir",
                "/work/../lib",
                "--settings=/work/s.json",
                "--settings",
                '{"toolPermission":"auto"}',
            ],
        )

    def test_drops_overridden_model_and_effort_and_stops_at_separator(self):
        argv = [
            "agy",
            "--model",
            "gemini-4-hydrogen-low",
            "--effort=low",
            "--sandbox",
            "--",
            "--dangerously-skip-permissions",
        ]
        self.assertEqual(
            launch.kept_agy_options(argv, drop={"--model", "--effort"}), ["--sandbox"]
        )


class BuildTest(unittest.TestCase):
    def test_command(self):
        plan = Path(".long-run/fix-1a2b3c4d.md")
        command = launch.build(
            plan,
            PLAN,
            ["claude", "--model", "haiku", "--plugin-dir", "/p"],
            "claude-opus-5-5",
            "high",
        )
        self.assertEqual(
            command[:12],
            [
                "claude",
                "--bg",
                "--name",
                "long-run-fix-1a2b3c4d",
                "--autocompact",
                "100000",
                "--plugin-dir",
                "/p",
                "--model",
                "claude-opus-5-5",
                "--effort",
                "high",
            ],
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
        with (
            mock.patch.dict(os.environ, CLEAN_ENV),
            mock.patch.object(launch, "own_command_line", return_value=caller),
            mock.patch.object(launch.subprocess, "run", side_effect=fake_run),
            mock.patch.object(launch.time, "sleep"),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(out),
        ):
            code = launch.main([str(self.plan), *args])
        return code, out.getvalue(), calls

    def test_refuses_without_the_callers_options(self):
        code, out, calls = self.run_main([], None)
        self.assertEqual((code, calls), (2, []))
        self.assertIn("--without-launch-options", out)

    def test_dry_run_shows_option_names_only(self):
        caller = (
            [
                "claude",
                "--settings",
                '{"env": {"KEY": "secret"}}',
                "--permission-mode",
                "plan",
            ],
            Path("/start"),
        )
        code, out, calls = self.run_main(["--dry-run"], caller)
        self.assertEqual((code, calls), (0, []))
        self.assertIn("long-run-fix", out)
        self.assertIn("--permission-mode, --settings", out)
        self.assertNotIn("secret", out)

    def test_lean_options(self):
        plugins = ["gdh@gdh", "long-run@astro-plugins", "codex@openai-codex"]
        options, notes = launch.lean_options([], plugins)
        self.assertEqual(
            options,
            [
                "--strict-mcp-config",
                "--tools",
                "Bash,Read,Edit,Write,Glob,Grep,Agent,TaskStop,EnterWorktree",
                "--settings",
                '{"enabledPlugins":{"gdh@gdh":false,"codex@openai-codex":false}}',
            ],
        )
        self.assertEqual(notes, [])

    def test_lean_options_keep_plugins_and_mcp(self):
        options, _ = launch.lean_options(
            [], ["gdh@gdh", "codex@openai-codex"], ["gdh@gdh"], keep_mcp=True
        )
        self.assertEqual(
            options,
            [
                "--tools",
                "Bash,Read,Edit,Write,Glob,Grep,Agent,TaskStop,EnterWorktree,Skill,ToolSearch",
                "--settings",
                '{"enabledPlugins":{"codex@openai-codex":false}}',
            ],
        )

    def test_lean_options_leave_the_callers_choices(self):
        kept = ["--strict-mcp-config", "--tools", "Bash", "--settings", "/s.json"]
        options, notes = launch.lean_options(kept, ["gdh@gdh"])
        self.assertEqual(options, [])
        self.assertEqual(len(notes), 2)

    def test_lean_options_add_no_tools_to_restricted_mode(self):
        options, notes = launch.lean_options(["--restricted"], [])
        self.assertEqual(options, ["--strict-mcp-config"])
        self.assertIn("--restricted", notes[0])

    def test_dry_run_lean(self):
        with mock.patch.object(
            launch,
            "enabled_plugins",
            return_value=[{"id": "gdh@gdh"}, {"id": "long-run@x"}],
        ):
            code, out, calls = self.run_main(
                ["--dry-run", "--lean"],
                (["claude", "--mcp-config", "m.json"], Path("/start")),
            )
        self.assertEqual((code, calls), (0, []))
        self.assertIn("--settings, --strict-mcp-config, --tools", out)
        self.assertNotIn("--mcp-config", out)

    def test_lean_options_keep_builtin_guarded_and_agent_plugins(self):
        plugins = ["a@x", "b@x", "c@x", "d@x", "privacy@builtin", "long-run@x"]
        options, notes = launch.lean_options(
            ["--agent", "c:reviewer"], plugins, ["a@x"], guarded=["b@x"]
        )
        self.assertEqual(options[-1], '{"enabledPlugins":{"d@x":false}}')
        self.assertIn("b@x", notes[0])

    def test_has_tool_hooks_named_in_the_manifest(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / ".claude-plugin").mkdir()
            (Path(root) / "config").mkdir()
            (Path(root) / "config" / "review.json").write_text(
                '{"hooks": {"PreToolUse": []}}'
            )
            manifest = Path(root) / ".claude-plugin" / "plugin.json"
            manifest.write_text('{"name": "x", "hooks": "./config/review.json"}')
            self.assertTrue(launch.has_tool_hooks({"installPath": root}))
            manifest.write_text('{"name": "x", "hooks": ["./missing.json"]}')
            self.assertTrue(launch.has_tool_hooks({"installPath": root}))
            manifest.write_text('{"name": "x", "hooks": {"Stop": []}}')
            self.assertFalse(launch.has_tool_hooks({"installPath": root}))

    def test_has_tool_hooks(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "hooks").mkdir()
            (Path(root) / "hooks" / "hooks.json").write_text(
                '{"hooks": {"PreToolUse": []}}'
            )
            self.assertTrue(launch.has_tool_hooks({"installPath": root}))
            self.assertFalse(launch.has_tool_hooks({"installPath": root + "/none"}))
            self.assertFalse(launch.has_tool_hooks({}))

    def test_starts_and_waits_for_the_goal(self):
        started = "backgrounded · 947ebcf3 · long-run-fix\n"
        screen = "\x1b[1B❯ /goal tests pass\n\x1b[38;2;1;1;1m  ⎿  \x1b[39mGoal\x1b[11Gset:\x1b[16Gtests pass"
        code, out, calls = self.run_main(
            [], (["claude"], Path("/start")), [started, "", screen]
        )
        self.assertEqual(code, 0)
        self.assertEqual(calls[0][:2], ["claude", "--bg"])
        self.assertEqual(calls[1:], [["claude", "logs", "947ebcf3"]] * 2)
        self.assertIn("took the condition", out)

    def test_reads_the_answer_to_goal_and_not_the_prompt(self):
        started = "backgrounded · 947ebcf3 · long-run-fix\n"
        screen = "❯ /goal Goal set appears in this condition\n  ⎿  Goal condition is limited to 4000 characters. Shorten it"
        code, out, _ = self.run_main(
            ["--without-launch-options"], None, [started, screen]
        )
        self.assertEqual(code, 3)
        self.assertIn("Goal condition is limited", out)

    def test_reports_a_goal_the_run_refused(self):
        started = "backgrounded · 947ebcf3 · long-run-fix\n"
        screen = "  ⎿  Goal condition is limited to 4000 characters. Shorten it"
        code, out, _ = self.run_main(
            ["--without-launch-options"], None, [started, screen]
        )
        self.assertEqual(code, 3)
        self.assertIn("Goal condition is limited to 4000 characters", out)

    def test_missing_plan(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(launch.main(["/nonexistent/plan.md", "--dry-run"]), 2)
        self.assertIn("Can't start the run", err.getvalue())


class AntigravityLaunchTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.plan = Path(self.folder.name) / "fix.md"
        self.plan.write_text(PLAN, encoding="utf-8")

    def tearDown(self):
        self.folder.cleanup()

    def test_detect_runtime(self):
        with mock.patch.dict(
            os.environ, {**CLEAN_ENV, "ANTIGRAVITY_CONVERSATION_ID": "abc"}
        ):
            self.assertEqual(launch.detect_runtime("auto"), "antigravity")
            self.assertEqual(launch.detect_runtime("claude"), "claude")
        with mock.patch.dict(
            os.environ,
            {**CLEAN_ENV, "CLAUDE_CODE_SESSION_ID": "abc", "ANTIGRAVITY_AGENT": "1"},
        ):
            self.assertEqual(launch.detect_runtime("auto"), "claude")
        with mock.patch.dict(os.environ, CLEAN_ENV):
            self.assertEqual(launch.detect_runtime("auto"), "claude")
            self.assertEqual(launch.detect_runtime("antigravity"), "antigravity")

    def test_agy_command_line_walks_proc_ancestors(self):
        proc = Path(self.folder.name) / "proc"
        # child 200 (bash) -> parent 100 (agy)
        (proc / "200").mkdir(parents=True)
        (proc / "200" / "cmdline").write_bytes(b"bash\0-c\0python3 launch.py\0")
        (proc / "200" / "stat").write_text("200 (bash (sub)) S 100 100 100 0\n")
        (proc / "100").mkdir(parents=True)
        (proc / "100" / "cmdline").write_bytes(b"/usr/local/bin/agy\0--mode\0auto\0")
        (proc / "100" / "stat").write_text("100 (agy) S 1 1 1 0\n")
        work = Path(self.folder.name) / "work"
        work.mkdir()
        os.symlink(work, proc / "100" / "cwd")
        found = launch.agy_command_line(start_pid=200, proc_root=proc)
        self.assertEqual(found, (["/usr/local/bin/agy", "--mode", "auto"], work))
        # No agy ancestor returns None.
        (proc / "100" / "cmdline").write_bytes(b"zsh\0")
        self.assertIsNone(launch.agy_command_line(start_pid=200, proc_root=proc))

    def test_agy_env_strips_parent_session_and_sets_compaction(self):
        env = launch.agy_env(
            {
                "PATH": "/bin",
                "ANTIGRAVITY_CONVERSATION_ID": "parent",
                "ANTIGRAVITY_LS_ADDRESS": "localhost:9999",
                "ANTIGRAVITY_CSRF_TOKEN": "tok",
                "ANTIGRAVITY_AGENT": "1",
                "AGY_CLI_AUTO_COMPACT_OVERRIDE": "500000",
            }
        )
        self.assertEqual(env["PATH"], "/bin")
        self.assertEqual(env["AGY_CLI_AUTO_COMPACT_OVERRIDE"], "100000")
        for key in (
            "ANTIGRAVITY_CONVERSATION_ID",
            "ANTIGRAVITY_LS_ADDRESS",
            "ANTIGRAVITY_CSRF_TOKEN",
            "ANTIGRAVITY_AGENT",
        ):
            self.assertNotIn(key, env)

    def test_build_antigravity_command(self):
        command = launch.build_antigravity(
            self.plan,
            PLAN,
            ["agy", "--model", "gemini-4-hydrogen-low", "--mode", "auto"],
            "gemini-4-neon-high",
            "high",
        )
        self.assertEqual(
            command[:9],
            [
                "agy",
                "--output-format",
                "stream-json",
                "--mode",
                "auto",
                "--model",
                "gemini-4-neon-high",
                "--effort",
                "high",
            ],
        )
        self.assertEqual(command[9], "-p")
        self.assertTrue(command[10].startswith("/goal " + launch.goal(PLAN) + "\n\n"))
        self.assertIn(str(self.plan.resolve()), command[10])
        self.assertIn(str(launch.USAGE), command[10])
        self.assertIn("<!-- GOAL_COMPLETE -->", command[10])
        self.assertNotIn("{plan}", command[10])
        self.assertNotIn("{usage}", command[10])
        self.assertTrue(launch.RUN_ANTIGRAVITY.is_file())

    def run_agy_main(self, args, caller, log_lines=(), returncode=None):
        spawned = []
        self.procs = []

        def fake_popen(command, **kwargs):
            spawned.append((command, kwargs))
            stdout_file = kwargs["stdout"]
            for line in log_lines:
                stdout_file.write(line + "\n")
            stdout_file.flush()
            proc = mock.Mock(pid=4242, returncode=returncode)
            proc.poll.return_value = returncode
            self.procs.append(proc)
            return proc

        out = io.StringIO()
        env = {**CLEAN_ENV, "ANTIGRAVITY_CONVERSATION_ID": "parent123"}
        with (
            mock.patch.dict(os.environ, env),
            mock.patch.object(launch, "agy_command_line", return_value=caller),
            mock.patch.object(launch.subprocess, "Popen", side_effect=fake_popen),
            mock.patch.object(launch.time, "sleep"),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(out),
        ):
            code = launch.main([str(self.plan), *args])
        return code, out.getvalue(), spawned

    def test_refuses_without_callers_agy_options(self):
        code, out, spawned = self.run_agy_main([], None)
        self.assertEqual((code, spawned), (2, []))
        self.assertIn("--without-launch-options", out)

    def test_dry_run_hides_agy_setting_values(self):
        caller = (
            ["agy", "--settings", '{"secret": "hunter2"}', "--sandbox"],
            Path("/start"),
        )
        code, out, spawned = self.run_agy_main(["--dry-run"], caller)
        self.assertEqual((code, spawned), (0, []))
        self.assertIn("AGY_CLI_AUTO_COMPACT_OVERRIDE=100000", out)
        self.assertIn("--sandbox, --settings", out)
        self.assertNotIn("hunter2", out)

    def test_starts_detached_agy_and_confirms_goal(self):
        init_line = json.dumps(
            {
                "event": "init",
                "conversation_id": "12345678-aaaa-bbbb-cccc-1234567890ab",
                "init": {
                    "permission_mode": "request-review",
                    "expanded_commands": [{"name": "goal", "type": "system"}],
                },
            }
        )
        code, out, spawned = self.run_agy_main(
            [], (["agy", "--mode", "auto"], Path("/start")), [init_line]
        )
        self.assertEqual(code, 0)
        self.assertEqual(len(spawned), 1)
        cmd, kwargs = spawned[0]
        self.assertEqual(cmd[:3], ["agy", "--output-format", "stream-json"])
        self.assertTrue(kwargs["start_new_session"])
        self.assertEqual(kwargs["env"]["AGY_CLI_AUTO_COMPACT_OVERRIDE"], "100000")
        self.assertEqual(self.plan.with_suffix(".pid").read_text().strip(), "4242")
        self.assertIn("12345678-aaaa-bbbb-cccc-1234567890ab", out)
        self.assertIn("took the condition", out)
        self.assertIn("soft-denied", out)

    def test_reports_when_goal_did_not_expand(self):
        init_line = json.dumps(
            {
                "event": "init",
                "conversation_id": "12345678-aaaa-bbbb-cccc-1234567890ab",
                "init": {"permission_mode": "always-proceed", "expanded_commands": []},
            }
        )
        code, out, _ = self.run_agy_main(
            ["--without-launch-options"], None, [init_line]
        )
        self.assertEqual(code, 3)
        self.assertIn("disableSlashCommands", out)
        self.procs[0].terminate.assert_called_once()

    def test_reports_an_error_that_follows_init_in_the_same_read(self):
        init_line = json.dumps(
            {
                "event": "init",
                "conversation_id": "12345678-aaaa-bbbb-cccc-1234567890ab",
                "init": {
                    "permission_mode": "auto",
                    "expanded_commands": [{"name": "goal", "type": "system"}],
                },
            }
        )
        error_line = json.dumps(
            {
                "event": "result",
                "result": {"status": "ERROR", "error": "quota exhausted"},
            }
        )
        code, out, _ = self.run_agy_main(
            ["--without-launch-options"], None, [init_line, error_line]
        )
        self.assertNotEqual(code, 0)
        self.assertIn("quota exhausted", out)
        self.assertNotIn("took the condition", out)

    def test_reports_early_exit_as_not_started(self):
        code, out, _ = self.run_agy_main(
            ["--without-launch-options"], None, ["error: bad flag"], returncode=2
        )
        self.assertEqual(code, 2)
        self.assertIn("bad flag", out)


class DualPlatformConsistencyTest(unittest.TestCase):
    PLUGIN = Path(__file__).resolve().parents[1]

    @staticmethod
    def body(path: Path) -> str:
        text = path.read_text(encoding="utf-8")
        _, _, rest = text.split("---\n", 2)
        return rest.strip()

    def test_worker_prompt_bodies_stay_in_sync(self):
        agy_worker = self.PLUGIN / "agents" / "worker.md"
        claude_worker = self.PLUGIN / ".claude-plugin" / "agents" / "worker.md"
        self.assertEqual(self.body(agy_worker), self.body(claude_worker))

    def test_plugin_manifest_versions_stay_in_sync(self):
        claude = json.loads(
            (self.PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
        )
        agy = json.loads(
            (self.PLUGIN / ".antigravity-plugin" / "plugin.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(claude["name"], agy["name"])
        self.assertEqual(claude["version"], agy["version"])


if __name__ == "__main__":
    unittest.main()
