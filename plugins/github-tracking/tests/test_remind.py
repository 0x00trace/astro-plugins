import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
HOOK = PLUGIN / "hooks" / "remind.py"
sys.path.insert(0, str(HOOK.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import approve
from test_approve import skill_loaded, transcript

ROOT = "/plug"
SYNC = f"`python3 {ROOT}/scripts/board.py sync`"


def event(command, loaded=True, **extra):
    """A PostToolUse event for a Bash command that ran, in a session that loaded the track skill
    or none."""
    return {
        "hook_event_name": "PostToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "tool_response": {"stdout": "", "stderr": "", "interrupted": False},
        "transcript_path": transcript(*([skill_loaded(ROOT)] if loaded else [])),
        "permission_mode": "default",
        **extra,
    }


def run(given):
    done = subprocess.run(
        [sys.executable, str(HOOK)],
        input=given if isinstance(given, str) else json.dumps(given),
        capture_output=True,
        text=True,
        env={**os.environ, "CLAUDE_PLUGIN_ROOT": ROOT},
        check=False,
    )
    return done.returncode, done.stdout, done.stderr


def line(command, loaded=True, **extra):
    """What the hook adds to the conversation after the command, or None."""
    code, out, err = run(event(command, loaded, **extra))
    assert (code, err) == (0, ""), (code, err)
    if not out:
        return None
    answer = json.loads(out)["hookSpecificOutput"]
    assert answer["hookEventName"] == "PostToolUse", answer
    return answer["additionalContext"]


class Reminds(unittest.TestCase):
    def test_it_runs_sync_and_posts_updates_only_in_the_user_s_own_repos(self):
        # The track skill changes the board of a repo that isn't the user's only as they ask, and
        # board.py posts no status update there.
        for command in (
            "gh pr create --fill",
            "gh pr merge 12",
            "gh pr merge 12 --auto",
        ):
            with self.subTest(command):
                said = line(command)
                self.assertIn("in the user's own repo", said.lower())
                self.assertIn("isn't theirs", said)

    def test_after_gh_pr_create_or_merge_it_says_what_the_board_needs(self):
        # One line covers opening, merging and turning auto-merge on, as Claude knows which it ran.
        said = line("gh pr create --title 'T' --body 'Closes #12'")
        self.assertTrue(
            said.startswith("github-tracking: gh pr create or gh pr merge ran."), said
        )
        for part in (
            (
                f"once the pull request is open or merged, run {SYNC}, which moves the issue it "
                "closes to In Review, or to Done once it merges"
            ),
            f"`python3 {ROOT}/scripts/board.py tick`",
            (
                "`gh pr merge --auto` only turns auto-merge on: wait for the merge first, as "
                "with `gh pr checks --watch` and then `gh pr view --json state`"
            ),
            (
                "Once the last merge the user asked for is done, post the board's status update "
                "by the update skill (`github-tracking:update`)"
            ),
        ):
            self.assertIn(part, said)
        self.assertNotIn("Load the github-tracking:track skill", said)
        for command in (
            "gh pr merge 12 --squash",
            "gh pr merge '12' --squash --auto",
            'gh pr merge "$PR" --repo="$R" --auto 2>&1',
            "gh pr merge 12 --disable-auto",
            "gh pr create --fill && gh pr merge --squash --auto",
        ):
            with self.subTest(command):
                self.assertEqual(line(command), said)

    def test_a_merge_after_a_quoted_create_or_after_auto_merge_is_read_right(self):
        # Code Mode's $ quotes the create's title, and || runs the merge only if auto-merge failed.
        said = line(
            "gh pr create --title 'Fix x' --body 'Closes #5' && gh pr merge --squash --auto"
        )
        self.assertIn("`gh pr checks --watch`", said)
        said = line("gh pr merge 5 --squash --auto || gh pr merge 5 --squash")
        self.assertNotIn("A pull request was merged.", said)
        self.assertIn("`gh pr checks --watch`", said)

    def test_without_the_track_skill_it_says_to_load_it_first(self):
        for command in ("gh pr create --fill", "gh pr merge 12 --squash"):
            with self.subTest(command):
                self.assertTrue(
                    line(command, loaded=False).startswith(
                        "github-tracking: Load the github-tracking:track skill first, on its "
                        "own"
                    )
                )

    def test_after_reading_an_issue_it_says_to_load_track_before_working_on_it(self):
        # approve.py lets a session read an issue before it loads track, so "start #12" could go
        # on without the rules (#380).
        for command in (
            "gh issue view 12",
            "git fetch && gh issue view 12 --comments",
        ):
            with self.subTest(command):
                self.assertEqual(
                    line(command, loaded=False),
                    "github-tracking: If you're about to work on this issue yourself, load the "
                    "github-tracking:track skill first: it has the rules for its board and PR.",
                )
                self.assertIsNone(line(command))
                self.assertIsNone(line(command, loaded=False, agent_id="a1"))
        self.assertIsNone(line("gh issue list", loaded=False))
        self.assertIsNone(line("gh issue view 12", transcript_path="/nonexistent"))

    def test_it_finds_the_command_after_another_as_code_mode_writes_it(self):
        # Code Mode's $ quotes each value it splices in, in single quotes.
        said = line(
            "git push -u origin feat/12-x && gh pr create --head feat/12-x --title "
            "'github-tracking: x' --body 'Closes #12'"
        )
        self.assertIn("gh pr create or gh pr merge ran.", said)
        self.assertIn(
            "gh pr create or gh pr merge ran.", line("GH_PAGER= gh pr merge 12")
        )

    def test_it_adds_nothing_for_other_commands_or_quoted_text(self):
        for command in (
            "gh pr view 12 --json state",
            "gh pr list",
            "gh pr checks 12 --watch",
            "git commit -m 'run gh pr create next'",
            'echo "gh pr merge 12"',
            "gh issue create --title 'gh pr create'",
            "python3 /plug/scripts/board.py update on-track --body 'gh pr merge 12'",
            "ghx pr create",
        ):
            with self.subTest(command):
                self.assertIsNone(line(command))

    def test_it_adds_nothing_for_a_subagent_or_a_command_that_failed(self):
        self.assertIsNone(line("gh pr create --fill", agent_id="a1"))
        for response in (
            {"stdout": "", "stderr": "", "interrupted": True},
            {"stdout": "", "stderr": "no commits", "exitCode": 1},
            {"stdout": "", "stderr": "x", "is_error": True},
        ):
            with self.subTest(response):
                self.assertIsNone(line("gh pr create --fill", tool_response=response))

    def test_the_board_py_it_names_is_one_the_approve_hook_approves(self):
        # So the sync it asks for runs without a permission prompt once track is loaded.
        rules = approve.rules(
            (PLUGIN / "skills" / "track" / "SKILL.md").read_text(encoding="utf-8"), ROOT
        )
        self.assertTrue(
            approve.approves(f"python3 {ROOT}/scripts/board.py sync", rules)
        )

    def test_a_transcript_it_can_t_read_says_to_load_the_skill(self):
        said = line("gh pr create --fill", transcript_path="/nonexistent/t.jsonl")
        self.assertIn("Load the github-tracking:track skill first", said)


class Hook(unittest.TestCase):
    def test_the_plugin_runs_it_after_each_bash_call_and_no_python3_is_no_error(self):
        hooks = json.loads(
            (PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8")
        )["hooks"]
        command = (
            'python3 "$' + '{CLAUDE_PLUGIN_ROOT}/hooks/remind.py" 2>/dev/null || true'
        )
        self.assertEqual(
            hooks["PostToolUse"],
            [{"matcher": "Bash", "hooks": [{"type": "command", "command": command}]}],
        )
        sh = shutil.which("sh")
        if not sh:
            self.skipTest("needs sh, which Git Bash has on Windows")
        done = subprocess.run(
            [sh, "-c", command],
            input=json.dumps(event("gh pr create --fill")),
            capture_output=True,
            text=True,
            env={"PATH": "/nonexistent", "CLAUDE_PLUGIN_ROOT": str(PLUGIN)},
            check=False,
        )
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def test_input_it_can_t_read_leaves_the_result_as_it_was(self):
        for given in ("not json", "[]", json.dumps({"tool_name": "Bash"})):
            with self.subTest(given):
                self.assertEqual(run(given), (0, "", ""))


class Readme(unittest.TestCase):
    def test_it_says_what_the_hook_adds_and_when(self):
        text = " ".join((PLUGIN / "README.md").read_text(encoding="utf-8").split())
        self.assertIn("`hooks/remind.py`", text)
        self.assertIn(
            "after a Bash command that ran `gh pr create` or `gh pr merge`", text
        )


if __name__ == "__main__":
    unittest.main()
