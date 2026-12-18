"""Run Codex's installed hook commands against synthetic session logs, without gh."""

import json
import os
import re
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_board import BoardTest, FakeGh

PLUGIN = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((PLUGIN / ".codex-plugin/plugin.json").read_text())
HOOKS = json.loads((PLUGIN / MANIFEST["hooks"]).read_text())["hooks"]
TRACK = PLUGIN / MANIFEST["skills"] / "track/SKILL.md"


class ShowAdvice(BoardTest):
    def test_single_missing_open_issue_goes_to_todo(self):
        show = (TRACK.parents[1] / "show/SKILL.md").read_text()
        row = next(line for line in show.splitlines() if "`Not on the board`" in line)
        example = re.search(r"`board.py (move N [^`]+)`", row)
        self.assertIsNotNone(example)
        self.use(FakeGh())
        code, out, err = self.run_main(*shlex.split(example[1].replace(" N ", " 7 ")))
        self.assertEqual(code, 0, err)
        self.assertIn("Todo", out)


class TrackingHooks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log = Path(folder.name) / "session.jsonl"
        self.record(type="function_call", name="exec_command")

    def record(self, **item):
        with self.log.open("a") as out:
            print(json.dumps({"type": "response_item", "payload": item}), file=out)

    def invoke(self, command, event="PreToolUse", **fields):
        payload = {
            "tool_name": "Bash",
            "hook_event_name": event,
            "tool_input": {"command": command},
            "transcript_path": str(self.log),
            **fields,
        }
        hook = HOOKS[event][0]["hooks"][0]
        result = subprocess.run(
            ["sh", "-c", hook["command"]],
            cwd=self.log.parent,
            env={**os.environ, "PLUGIN_ROOT": str(PLUGIN)},
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            check=True,
            timeout=hook["timeout"],
        )
        return json.loads(result.stdout or "{}").get("hookSpecificOutput")

    def test_waits_for_full_track_read(self):
        self.record(type="function_call_output", output="# Track work on GitHub")
        decision = self.invoke("gh issue list")
        self.assertEqual(decision["permissionDecision"], "deny")
        self.assertIn(str(TRACK), decision["permissionDecisionReason"])
        self.record(
            type="custom_tool_call_output", output=json.dumps(TRACK.read_text())
        )
        self.assertIsNone(self.invoke("gh issue list"))

    def test_explicit_injection(self):
        text = f"<skill>\n<name>github-tracking:track</name>\n<path>{TRACK}</path>\n{TRACK.read_text()}</skill>"
        self.record(type="message", role="user", content=[{"text": text}])
        self.assertIsNone(self.invoke("gh issue view 1"))

    def test_no_hold_for_subagents_prose_or_unavailable_log(self):
        self.assertIsNone(self.invoke("gh issue list", agent_id="child"))
        self.assertIsNone(self.invoke("echo 'gh issue list'"))
        self.assertIsNone(self.invoke("gh issue list", transcript_path=""))

    def test_only_parse_arguments_on_the_pr_command(self):
        for command in (
            "gh pr create --title Fix --body-file - <<'EOF'\nIt's ready.\nEOF",
            "gh pr create --fill\ngh pr view --web",
            "gh pr create --fill # PR\ngh pr view --web",
            "gh pr create --fill #don't forget",
            "gh pr create --fill\n(gh pr view --web)",
            "gh pr create --fill\n>log gh pr view --web",
            "gh pr merge 42 -s && gh pr view --web",
            "gh pr create --fill;\ngh pr view --web",
            "gh pr create --fill &&\ngh pr view --web",
            "gh pr create --body-file - <<EOF\n--help\nEOF",
        ):
            with self.subTest(command=command):
                self.assertIsNotNone(self.invoke(command, "PostToolUse"))
        preview = "gh pr create --body-file - <<EOF --dry-run\nIt's ready.\nEOF"
        self.assertIsNone(self.invoke(preview, "PostToolUse"))
        label = "gh pr create --fill --label '#bug' --dry-run"
        self.assertIsNone(self.invoke(label, "PostToolUse"))
        multiline = "gh pr create --body '\nsummary' --dry-run"
        self.assertIsNone(self.invoke(multiline, "PostToolUse"))

    def test_preview_flags_with_redirection_quotes_and_substitutions(self):
        for command in (
            "gh pr create --body \"$(cat <<'END'\nIt's ready.\nEND\n)\" --dry-run",
            "gh pr create --fill --dry-run>/dev/null",
            "gh pr merge 42 --disable-auto>>log",
            "gh pr create --fill &>/tmp/preview --dry-run",
            'gh pr create --fill --dry-run="true"',
            "gh pr merge 42 --disable-auto='true'",
            'gh pr create --body "$(printf "first\nsecond")" --dry-run',
            'gh pr create --body "$(cat <<\'EOF\'\n"first\nsecond"\nEOF\n)" --dry-run',
        ):
            with self.subTest(command=command):
                self.assertIsNone(self.invoke(command, "PostToolUse"))

    def test_reminder_only_for_real_pr_actions(self):
        for action in ("create", "merge --auto"):
            result = self.invoke(f"gh pr {action}", "PostToolUse")
            self.assertIn(str(TRACK), result["additionalContext"])
            self.assertNotIn("permissionDecision", result)
        for action in (
            "create --dry-run",
            "merge --disable-auto",
            "merge -s --help",
            "view",
            "merge -h",
        ):
            self.assertIsNone(self.invoke(f"gh pr {action}", "PostToolUse"))
        self.assertIsNone(
            self.invoke("gh pr create", "PostToolUse", tool_response={"exit_code": 1})
        )


if __name__ == "__main__":
    unittest.main()
