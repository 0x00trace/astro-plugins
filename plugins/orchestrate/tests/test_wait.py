"""Tests for scripts/wait.py. Each test makes a git repository with a run in it and a Claude
Code config folder with the transcripts of the run's subagents, as Claude Code writes them."""

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "wait.py"
SPEC = importlib.util.spec_from_file_location("orchestrate_wait", SCRIPT)
wait = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wait)
state = wait.state

SESSION = "0b1c2d3e-4f50-6172-8394-a5b6c7d8e9f0"


def git(cwd, *args):
    subprocess.run(
        ["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        capture_output=True,
        check=True,
    )


def line(kind, stop=None, at="2026-12-16T02:49:03.070Z"):
    message = {"role": kind, "content": [{"type": "text", "text": "x"}]}
    if kind == "assistant":
        message["stop_reason"] = stop
    return {"type": kind, "timestamp": at, "message": message}


class Wait(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "start")
        self.config = self.tmp / "config"
        self.subagents = (
            self.config / "projects" / "-home-u-repo" / SESSION / "subagents"
        )
        self.subagents.mkdir(parents=True)
        (self.config / "projects" / "-home-u-other").mkdir()
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.config)})
        env.start()
        self.addCleanup(env.stop)
        self.state("init", "run", "1", "2", "--repo", "o/r", "--branch", "main",
                   "--session", SESSION)  # fmt: skip

    def state(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(state.main(["-C", str(self.repo), *argv]), 0)

    def author(self, agent, issue="1"):
        self.state("start", "run", agent, "--role", "author", "--issue", issue,
                   "--model", "opus", "--effort", "high")  # fmt: skip

    def transcript(self, agent, *entries, meta=None):
        path = self.subagents / f"agent-{agent}.jsonl"
        path.write_text(
            "".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8"
        )
        if meta is not None:
            self.meta(agent, meta)
        return path

    def meta(self, agent, info, mtime=None):
        path = self.subagents / f"agent-{agent}.meta.json"
        path.write_text(json.dumps(info), encoding="utf-8")
        if mtime is not None:
            os.utime(path, (mtime, mtime))

    def run_wait(self, *argv, timeout="0.6"):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = wait.main(["-C", str(self.repo), "run", "--timeout", timeout, *argv])
        return code, out.getvalue() + err.getvalue()

    def test_a_finished_subagent_ends_the_wait(self):
        self.author("a1")
        self.transcript("a1", line("assistant", "tool_use"), meta={"finished": True})
        code, out = self.run_wait()
        self.assertEqual(code, 0, out)
        self.assertEqual(out.strip(), "ended: a1 (author for #1)")

    def test_a_final_answer_after_the_meta_file_ends_the_wait(self):
        # The transcript's end_turn comes a few hundredths of a second before "finished".
        self.author("a1")
        self.transcript("a1", line("user"), line("assistant", "end_turn"))
        self.meta("a1", {"agentType": "general-purpose"}, mtime=1765853000)
        code, out = self.run_wait()
        self.assertEqual(code, 0, out)

    def test_a_working_subagent_keeps_it_waiting(self):
        self.author("a1")
        self.transcript("a1", line("assistant", "tool_use"), meta={"agentType": "x"})
        code, out = self.run_wait()
        self.assertEqual(code, 3, out)
        self.assertIn("running: a1 (author for #1)", out)

    def test_a_tool_result_after_the_answer_keeps_it_waiting(self):
        self.author("a1")
        self.transcript("a1", line("assistant", "end_turn"), line("user"))
        code, _ = self.run_wait()
        self.assertEqual(code, 3)

    def test_a_subagent_woken_by_sendmessage_keeps_it_waiting(self):
        # SendMessage rewrites the meta file without "finished" before the new message lands.
        self.author("a1")
        self.transcript(
            "a1", line("assistant", "end_turn", at="2026-12-16T02:49:03.070Z")
        )
        self.meta("a1", {"agentType": "x"}, mtime=time.time())
        code, _ = self.run_wait()
        self.assertEqual(code, 3)

    def test_it_returns_as_a_subagent_ends(self):
        self.author("a1")
        self.author("a2", issue="2")
        self.transcript("a1", line("assistant", "tool_use"), meta={})
        self.transcript("a2", line("assistant", "tool_use"), meta={})
        timer = threading.Timer(0.5, self.meta, ("a2", {"finished": True}))
        timer.start()
        self.addCleanup(timer.cancel)
        began = time.monotonic()
        code, out = self.run_wait(timeout="10")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.strip(), "ended: a2 (author for #2)")
        self.assertLess(time.monotonic() - began, 3)

    def test_only_running_subagents_count(self):
        self.author("a1")
        self.author("a2", issue="2")
        self.state("pr", "run", "5", "--issue", "1", "--agent", "a1")
        self.transcript("a1", line("assistant", "end_turn"), meta={"finished": True})
        self.transcript("a2", line("assistant", "tool_use"), meta={})
        code, out = self.run_wait()
        self.assertEqual(code, 3, out)
        self.assertNotIn("a1", out)

    def test_a_wrong_session_in_the_file(self):
        self.state("set", "run", "session=0f9c41")
        self.author("a1")
        self.transcript("a1", line("assistant", "tool_use"), meta={"finished": True})
        code, out = self.run_wait()
        self.assertEqual(code, 0, out)

    def test_a_subagent_that_had_ended_waits_for_the_next(self):
        # Its report is on the way already, and a result now would come on its own.
        self.author("a1")
        self.author("a2", issue="2")
        self.transcript("a1", line("assistant", "end_turn"), meta={"finished": True})
        self.transcript("a2", line("assistant", "tool_use"), meta={})
        timer = threading.Timer(
            0.5,
            lambda: self.transcript(
                "a2", line("assistant", "end_turn"), meta={"finished": True}
            ),
        )
        timer.start()
        self.addCleanup(timer.cancel)
        code, out = self.run_wait()
        self.assertEqual(code, 0, out)
        self.assertIn("ended: a2", out)
        self.assertNotIn("a1", out)

    def test_one_that_had_ended_counts_once_the_others_cant_be_found(self):
        self.author("a1")
        self.author("a2", issue="2")
        self.transcript("a1", line("assistant", "end_turn"), meta={"finished": True})
        with mock.patch.object(wait, "FIND_TIMEOUT", 0.3):
            code, out = self.run_wait(timeout="3")
        self.assertEqual(code, 0, out)
        self.assertIn("ended: a1", out)

    def test_one_that_had_ended_waits_while_another_found_works(self):
        self.author("a1")
        self.author("a2", issue="2")
        self.state("take", "run", "3")
        self.author("a3", issue="3")
        self.transcript("a1", line("assistant", "end_turn"), meta={"finished": True})
        self.transcript("a2", line("assistant", "tool_use"), meta={})
        with mock.patch.object(wait, "FIND_TIMEOUT", 0.3):
            code, out = self.run_wait(timeout="1")
        self.assertEqual(code, 3, out)

    def test_nothing_running(self):
        code, out = self.run_wait()
        self.assertEqual(code, 1)
        self.assertIn("no subagent of run run is running", out)

    def test_no_transcript_to_watch(self):
        self.author("a1")
        with mock.patch.object(wait, "FIND_TIMEOUT", 0.3):
            code, out = self.run_wait(timeout="5")
        self.assertEqual(code, 2)
        self.assertIn("can't find the transcript of a1", out)

    def test_an_id_that_isnt_a_file_name_is_not_looked_up(self):
        self.assertIsNone(wait.transcript(self.config / "projects", SESSION, "../a1"))
        self.assertIsNone(wait.transcript(self.config / "projects", "..", "a1"))

    def test_a_long_last_line_is_read_whole(self):
        self.author("a1")
        big = line("assistant", "end_turn")
        big["message"]["content"][0]["text"] = "x" * (wait.TAIL + 10)
        self.transcript("a1", line("user"), big, {"type": "attachment"})
        self.meta("a1", {}, mtime=1765853000)
        code, out = self.run_wait()
        self.assertEqual(code, 0, out)

    def test_a_run_that_doesnt_exist(self):
        out = io.StringIO()
        with contextlib.redirect_stderr(out):
            code = wait.main(["-C", str(self.repo), "nope"])
        self.assertEqual(code, 2)
        self.assertIn("there's no run nope", out.getvalue())


if __name__ == "__main__":
    unittest.main()
