"""Tests for skills/usage/scripts/usage.py. Each test writes transcripts in a temporary
folder laid out as Claude Code or Antigravity writes them, and reads them with the script."""

import contextlib
import importlib.util
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = (
    Path(__file__).resolve().parents[1] / "skills" / "usage" / "scripts" / "usage.py"
)
SPEC = importlib.util.spec_from_file_location("long_run_usage", SCRIPT)
usage = sys.modules["long_run_usage"] = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(usage)


def turn(
    message_id,
    read=0,
    write=0,
    fresh=0,
    out=0,
    model="claude-opus-5-5",
    tools=(),
    stamp=None,
):
    entry = {
        "type": "assistant",
        "message": {
            "id": message_id,
            "model": model,
            "usage": {
                "input_tokens": fresh,
                "cache_creation_input_tokens": write,
                "cache_read_input_tokens": read,
                "output_tokens": out,
            },
            "content": [
                {"type": "tool_use", "id": tid, "name": name} for tid, name in tools
            ],
        },
    }
    if stamp:
        entry["timestamp"] = stamp
    return entry


def result(tool_id, content):
    return {
        "type": "user",
        "message": {
            "content": [
                {"type": "tool_result", "tool_use_id": tool_id, "content": content}
            ]
        },
    }


def prompt(text, **extra):
    return {"type": "user", "message": {"content": text}, **extra}


COMPACT = {
    "type": "system",
    "subtype": "compact_boundary",
    "compactMetadata": {"preTokens": 100000},
}


def agy_user(step, text, stamp="2026-12-02T10:00:00Z"):
    return {
        "step_index": step,
        "source": "USER_EXPLICIT",
        "type": "USER_INPUT",
        "status": "DONE",
        "created_at": stamp,
        "content": f"<USER_REQUEST>\n{text}\n</USER_REQUEST>",
    }


def agy_turn(
    step,
    fresh=0,
    cache=0,
    out=0,
    model="gemini-4-neon-high",
    tools=(),
    stamp="2026-12-02T10:01:00Z",
):
    entry = {
        "step_index": step,
        "source": "MODEL",
        "type": "PLANNER_RESPONSE",
        "status": "DONE",
        "created_at": stamp,
        "model": model,
        "input_tokens": fresh,
        "cache_read_tokens": cache,
        "output_tokens": out,
    }
    if tools:
        entry["tool_calls"] = [{"name": name, "args": args} for name, args in tools]
    return entry


def agy_generic(step, content, stamp="2026-12-02T10:01:05Z"):
    return {
        "step_index": step,
        "source": "MODEL",
        "type": "GENERIC",
        "status": "DONE",
        "created_at": stamp,
        "content": content,
    }


def agy_checkpoint(
    step, fresh=2000, cache=98000, out=1500, stamp="2026-12-02T10:05:00Z"
):
    return {
        "step_index": step,
        "source": "SYSTEM",
        "type": "CHECKPOINT",
        "status": "DONE",
        "created_at": stamp,
        "input_tokens": fresh,
        "cache_read_tokens": cache,
        "output_tokens": out,
        "content": "# Resuming from a compaction",
    }


class Folder:
    def __init__(self, test):
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, rel, entries, extra_lines=()):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps(e) for e in entries] + list(extra_lines)
        path.write_text("\n".join(lines) + "\n")
        return path


class ReadThreadTest(unittest.TestCase):
    def setUp(self):
        self.folder = Folder(self)

    def test_counts_each_message_once_with_the_usage_of_its_last_line(self):
        path = self.folder.write(
            "s.jsonl",
            [
                turn("m1", read=10, out=1),
                turn("m1", read=10, out=5),
                turn("m2", read=30),
            ],
        )
        thread = usage.read_thread(path)
        self.assertEqual(thread.turns, 2)
        self.assertEqual(thread.output, 5)
        self.assertEqual(thread.contexts, [10, 30])

    def test_input_adds_fresh_cache_write_and_cache_read_tokens(self):
        thread = usage.read_thread(
            self.folder.write("s.jsonl", [turn("m1", read=100, write=20, fresh=3)])
        )
        self.assertEqual(thread.taken_in, 123)
        self.assertEqual(thread.peak_context, 123)

    def test_skips_synthetic_messages(self):
        path = self.folder.write(
            "s.jsonl", [turn("m1", read=50), turn("m2", read=999, model="<synthetic>")]
        )
        thread = usage.read_thread(path)
        self.assertEqual((thread.turns, thread.taken_in), (1, 50))
        self.assertEqual(thread.model, "claude-opus-5-5")

    def test_average_and_peak_context(self):
        path = self.folder.write(
            "s.jsonl", [turn("a", read=100), turn("b", read=200), turn("c", read=600)]
        )
        thread = usage.read_thread(path)
        self.assertEqual((thread.avg_context, thread.peak_context), (300, 600))

    def test_counts_compactions(self):
        path = self.folder.write(
            "s.jsonl",
            [
                turn("a", read=1),
                COMPACT,
                prompt("summary", isCompactSummary=True),
                COMPACT,
            ],
        )
        self.assertEqual(usage.read_thread(path).compactions, 2)

    def test_tool_output_by_tool_name_and_big_share(self):
        path = self.folder.write(
            "s.jsonl",
            [
                turn("a", tools=[("t1", "Bash"), ("t2", "REPL")]),
                result("t1", "x" * 12_000),
                result(
                    "t2",
                    [
                        {"type": "text", "text": "y" * 300},
                        {"type": "image", "source": {}},
                    ],
                ),
                result("t9", "z" * 5),
            ],
        )
        thread = usage.read_thread(path)
        self.assertEqual(thread.tool_chars, {"Bash": 12_000, "REPL": 300, "unknown": 5})
        self.assertEqual(thread.big_chars, 12_000)

    def test_label_is_the_first_prompt_on_one_line(self):
        path = self.folder.write(
            "s.jsonl", [prompt("Fix   the\nbuild"), prompt("later")]
        )
        self.assertEqual(usage.read_thread(path).label, "Fix the build")

    def test_ignores_lines_that_are_not_json(self):
        path = self.folder.write(
            "s.jsonl", [turn("a", read=7)], extra_lines=["not json", "[1, 2]", ""]
        )
        self.assertEqual(usage.read_thread(path).taken_in, 7)

    def test_skips_virtual_rows(self):
        virtual_turn = dict(
            turn("v1", read=500, model="claude-opus-5-5"), isVirtual=True
        )
        virtual_result = dict(result("t1", "x" * 20_000), isVirtual=True)
        path = self.folder.write(
            "s.jsonl",
            [
                turn("a", read=10, tools=[("t1", "REPL")]),
                virtual_turn,
                virtual_result,
                result("t1", "y" * 30),
            ],
        )
        thread = usage.read_thread(path)
        self.assertEqual((thread.turns, thread.taken_in), (1, 10))
        self.assertEqual(thread.tool_chars, {"REPL": 30})

    def test_leaves_out_rows_a_fork_copied_from_its_parent(self):
        copied = dict(
            turn("p1", read=777), requestSessionId="parent", sessionId="child"
        )
        own = dict(turn("c1", read=5), requestSessionId="child", sessionId="child")
        path = self.folder.write("child.jsonl", [copied, own, turn("c2", read=1)])
        self.assertEqual(usage.read_thread(path, session="child").taken_in, 6)
        self.assertEqual(usage.read_thread(path).taken_in, 783)

    def test_leaves_out_results_of_tool_calls_a_fork_copied(self):
        copied = dict(
            turn("p1", read=1, tools=[("t1", "Agent")]), requestSessionId="parent"
        )
        path = self.folder.write(
            "child.jsonl",
            [
                copied,
                result("t1", "x" * 1000),
                turn("c1", read=2, tools=[("t2", "Bash")]),
                result("t2", "y" * 10),
            ],
        )
        self.assertEqual(
            usage.read_thread(path, session="child").tool_chars, {"Bash": 10}
        )

    def test_leaves_out_messages_in_skip(self):
        path = self.folder.write(
            "s.jsonl", [turn("shared", read=50), turn("own", read=7)]
        )
        thread = usage.read_thread(path, skip={"shared"})
        self.assertEqual((thread.taken_in, thread.ids), (7, {"own"}))

    def test_a_forks_time_starts_after_the_history_it_copied(self):
        copied = dict(
            turn("p1", read=1, stamp="2026-11-01T10:00:00Z"), requestSessionId="parent"
        )
        own = turn("c1", read=1, stamp="2026-12-02T09:00:00Z")
        path = self.folder.write(
            "child.jsonl",
            [prompt("old", timestamp="2026-11-01T09:59:00Z"), copied, own],
        )
        thread = usage.read_thread(path, session="child")
        self.assertEqual(
            (thread.first, thread.last),
            ("2026-12-02T09:00:00Z", "2026-12-02T09:00:00Z"),
        )

    def test_first_and_last_time(self):
        path = self.folder.write(
            "s.jsonl",
            [
                turn("a", stamp="2026-12-01T10:00:00.000Z"),
                turn("b", stamp="2026-12-01T12:30:00.000Z"),
            ],
        )
        thread = usage.read_thread(path)
        self.assertEqual(
            (thread.first, thread.last),
            ("2026-12-01T10:00:00.000Z", "2026-12-01T12:30:00.000Z"),
        )


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.folder = Folder(self)
        self.main = self.folder.write(
            "projects/-p/abc.jsonl",
            [
                prompt("hello"),
                turn("m1", read=40_000, stamp="2026-12-01T10:00:00Z"),
                turn("m2", read=60_000, stamp="2026-12-01T13:00:00Z"),
            ],
        )
        self.folder.write(
            "projects/-p/abc/subagents/agent-1.jsonl",
            [
                prompt("Your task is to read"),
                turn("s1", read=150_000, model="claude-haiku-5-5"),
                COMPACT,
                turn("s2", read=50_000, model="claude-haiku-5-5"),
            ],
        )
        (self.folder.root / "projects/-p/abc/subagents/agent-1.meta.json").write_text(
            json.dumps({"agentType": "long-run:worker", "description": "Read big file"})
        )
        self.folder.write(
            "projects/-p/abc/subagents/agent-2.jsonl",
            [prompt("Second task"), turn("m2", read=60_000), turn("s3", read=10_000)],
        )
        self.folder.write(
            "projects/-p/abc/subagents/workflows/run1/agent-3.jsonl",
            [prompt("Workflow task"), turn("w1", read=1_000)],
        )
        self.folder.write(
            "projects/-p/abc/subagents/workflows/run1/journal.jsonl",
            [turn("j1", read=99_999)],
        )

    def test_reads_main_thread_and_subagents(self):
        main, subs = usage.read_session(self.main)
        self.assertEqual(main.label, "main thread")
        self.assertEqual(main.taken_in, 100_000)
        self.assertEqual(len(subs), 3)
        self.assertIn("Workflow task", [s.label for s in subs])
        worker = next(s for s in subs if s.agent_type)
        self.assertEqual(
            (worker.agent_type, worker.label, worker.compactions),
            ("long-run:worker", "Read big file", 1),
        )
        other = next(s for s in subs if not s.agent_type)
        self.assertEqual(other.label, "Second task")

    def test_a_renamed_transcript_keeps_its_own_rows(self):
        renamed = self.folder.write(
            "projects/-p/renamed.jsonl",
            [dict(turn("r1", read=5), requestSessionId="abc", sessionId="abc")],
        )
        main, _ = usage.read_session(renamed)
        self.assertEqual(main.taken_in, 5)

    def test_a_renamed_transcript_finds_its_subagents(self):
        renamed = self.folder.write(
            "projects/-p/copy.jsonl", [dict(turn("r1", read=5), sessionId="abc")]
        )
        _, subs = usage.read_session(renamed)
        self.assertEqual(len(subs), 3)

    def test_a_prefix_leaves_out_transcripts_set_aside(self):
        self.folder.write(
            "projects/-p/abc.orphaned-1700000000-x.jsonl", [turn("o1", read=1)]
        )
        self.assertEqual(
            usage.find_claude_transcript("ab", self.folder.root), self.main
        )

    def test_a_prefix_must_name_one_session_across_both_stores(self):
        claude = Path("/c/projects/-p/abc1.jsonl")
        agy = Path("/g/brain/abc2/.system_generated/logs/transcript_full.jsonl")
        with (
            mock.patch.object(usage, "find_claude_transcript", return_value=claude),
            mock.patch.object(usage, "find_antigravity_transcript", return_value=agy),
        ):
            with self.assertRaises(ValueError):
                usage.find_transcript("abc")
            self.assertEqual(usage.find_transcript("abc1"), claude)

    def test_report(self):
        main, subs = usage.read_session(self.main)
        text = usage.report(main, subs, session="abc")
        self.assertIn(
            "Session abc: 2026-12-01 10:00 to 2026-12-01 13:00 UTC, 3.0 h", text
        )
        self.assertIn("3 subagents", text)
        self.assertIn("main thread 0%, subagents 25%", text)
        lines = text.splitlines()
        first_sub = lines.index("Subagents with the most input (of 3):") + 1
        self.assertIn("long-run:worker: Read big file", lines[first_sub])
        self.assertIn("haiku-5-5", lines[first_sub])

    def test_report_without_subagents(self):
        main = usage.read_thread(self.main)
        text = usage.report(main, [], session="abc")
        self.assertNotIn("subagent", text)

    def test_finds_a_session_under_the_config_folder(self):
        self.assertEqual(usage.find_transcript("abc", self.folder.root), self.main)
        self.assertIsNone(usage.find_transcript("nope", self.folder.root))
        with mock.patch.dict(
            os.environ,
            {
                "CLAUDE_CONFIG_DIR": str(self.folder.root),
                "ANTIGRAVITY_CONVERSATION_ID": "",
                "ANTIGRAVITY_AGENT": "",
            },
        ):
            self.assertEqual(usage.find_transcript("abc"), self.main)

    def test_a_message_in_two_transcripts_counts_once(self):
        _, subs = usage.read_session(self.main)
        second = next(s for s in subs if s.label == "Second task")
        self.assertEqual(second.taken_in, 10_000)

    def test_totals_are_exact(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(
                usage.main(["--transcript", str(self.main), "--totals"]), 0
            )
        self.assertEqual(out.getvalue(), "input 311000\noutput 0\n")

    def test_command_line(self):
        out = io.StringIO()
        env = {
            "CLAUDE_CONFIG_DIR": str(self.folder.root),
            "ANTIGRAVITY_CONVERSATION_ID": "",
            "ANTIGRAVITY_AGENT": "",
            "ANTIGRAVITY_APP_DATA_DIR": str(self.folder.root / "empty"),
        }
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out):
            self.assertEqual(usage.main(["--session", "abc"]), 0)
        self.assertIn("total", out.getvalue())
        err = io.StringIO()
        with mock.patch.dict(os.environ, env), contextlib.redirect_stderr(err):
            self.assertEqual(usage.main(["--session", "missing"]), 2)
        self.assertIn("No transcript found for missing", err.getvalue())

    def test_finds_a_session_by_the_start_of_its_id(self):
        self.assertEqual(usage.find_transcript("ab", self.folder.root), self.main)
        self.folder.write("projects/-q/abz.jsonl", [turn("z", read=1)])
        with self.assertRaises(ValueError):
            usage.find_transcript("ab", self.folder.root)
        self.assertEqual(usage.find_transcript("abc", self.folder.root), self.main)

    def test_session_defaults_to_the_one_running_the_script(self):
        out = io.StringIO()
        env = {
            "CLAUDE_CONFIG_DIR": str(self.folder.root),
            "CLAUDE_CODE_SESSION_ID": "abc",
            "ANTIGRAVITY_CONVERSATION_ID": "",
        }
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out):
            self.assertEqual(usage.main(["--totals"]), 0)
        self.assertTrue(out.getvalue().startswith("input "))
        with (
            mock.patch.dict(
                os.environ,
                {"CLAUDE_CODE_SESSION_ID": "", "ANTIGRAVITY_CONVERSATION_ID": ""},
            ),
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit),
        ):
            usage.main([])


class AntigravityTest(unittest.TestCase):
    def setUp(self):
        self.folder = Folder(self)
        self.sub1_id = "sub11111-0000-0000-0000-000000000001"
        self.sub2_id = "sub22222-0000-0000-0000-000000000002"
        self.main_id = "abcd1234-0000-0000-0000-000000000000"
        sub1_compact = self.folder.write(
            f"brain/{self.sub1_id}/.system_generated/logs/transcript.jsonl",
            [agy_turn(1, fresh=999)],
        )
        self.sub1_full = self.folder.write(
            f"brain/{self.sub1_id}/.system_generated/logs/transcript_full.jsonl",
            [
                {
                    "step_index": 0,
                    "source": "SYSTEM",
                    "type": "SYSTEM_MESSAGE",
                    "status": "DONE",
                    "created_at": "2026-12-02T10:02:00Z",
                    "content": "<SYSTEM_MESSAGE>\n[Message] sender=main content=Run parser tests\n</SYSTEM_MESSAGE>",
                },
                agy_turn(
                    1,
                    fresh=20_000,
                    cache=100_000,
                    out=500,
                    model="gemini-4-hydrogen-medium",
                    tools=[("run_command", {})],
                ),
                agy_generic(2, "x" * 12_000),
                agy_checkpoint(3, fresh=1_000, cache=99_000, out=1_000),
                agy_turn(
                    4, fresh=25_000, cache=0, out=300, model="gemini-4-hydrogen-medium"
                ),
            ],
        )
        # Child discovered via conversation_summaries.db (such as a workflow/swarm child).
        self.sub2_full = self.folder.write(
            f"brain/{self.sub2_id}/.system_generated/logs/transcript_full.jsonl",
            [
                agy_turn(
                    1, fresh=5_000, cache=10_000, out=200, model="gemini-4-hydrogen-low"
                ),
            ],
        )
        sub1_result = (
            "Created the following subagent:\n"
            + json.dumps(
                {
                    "conversationId": self.sub1_id,
                    "logAbsoluteUri": f"file://{sub1_compact}",
                }
            )
            + "\nThe subagent will send you a message when it has completed."
        )
        self.main = self.folder.write(
            f"brain/{self.main_id}/.system_generated/logs/transcript_full.jsonl",
            [
                agy_user(0, "Fix the parser tests", stamp="2026-12-02T10:00:00Z"),
                agy_turn(
                    1,
                    fresh=30_000,
                    cache=0,
                    out=400,
                    tools=[
                        ("read_file", {}),
                        (
                            "invoke_subagent",
                            {"TypeName": '"worker"', "Role": '"Parser Fixer"'},
                        ),
                    ],
                    stamp="2026-12-02T10:01:00Z",
                ),
                agy_generic(2, "a" * 500),
                agy_generic(3, sub1_result),
                agy_turn(
                    4, fresh=10_000, cache=30_000, out=200, stamp="2026-12-02T12:00:00Z"
                ),
            ],
        )
        db = self.folder.root / "conversation_summaries.db"
        con = sqlite3.connect(db)
        con.execute(
            "CREATE TABLE conversation_summaries (conversation_id text, title text, agent_name text, parent_conversation_id text)"
        )
        con.execute(
            "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?)",
            (self.sub2_id, "Workflow worker", "research", self.main_id),
        )
        con.commit()
        con.close()

    def test_reads_antigravity_thread_tokens_checkpoints_and_tools(self):
        thread = usage.read_thread(self.sub1_full)
        self.assertEqual(thread.turns, 2)
        self.assertEqual(thread.contexts, [120_000, 25_000])
        self.assertEqual(thread.taken_in, 245_000)  # 120k + 25k + 100k checkpoint
        self.assertEqual(thread.output, 1_800)  # 500 + 300 + 1000 checkpoint
        self.assertEqual(thread.compactions, 1)
        self.assertEqual(thread.tool_chars, {"run_command": 12_000})
        self.assertEqual(thread.big_chars, 12_000)
        self.assertEqual(thread.label, "Run parser tests")

    def test_finds_children_only_in_subagent_launch_results(self):
        quoted = "Created the following subagent:\n" + json.dumps(
            {"conversationId": self.sub1_id, "logAbsoluteUri": "file:///x"}
        )
        other = self.folder.write(
            "brain/other/.system_generated/logs/transcript_full.jsonl",
            [
                agy_user(0, "Read the old log"),
                agy_turn(1, fresh=1_000, tools=[("read_file", {})]),
                agy_generic(2, quoted),
            ],
        )
        _, subs = usage.read_session(other)
        self.assertEqual(subs, [])

    def test_reads_antigravity_session_and_subagents(self):
        main, subs = usage.read_session(self.main)
        self.assertEqual(main.label, "main thread")
        self.assertEqual(main.taken_in, 70_000)
        self.assertEqual(len(subs), 2)
        worker = next(s for s in subs if s.agent_type == "worker")
        self.assertEqual(
            (worker.label, worker.compactions, worker.taken_in),
            ("Parser Fixer", 1, 245_000),
        )
        research = next(s for s in subs if s.agent_type == "research")
        self.assertEqual(
            (research.label, research.taken_in), ("Workflow worker", 15_000)
        )

    def test_finds_antigravity_transcript_by_full_id_and_prefix(self):
        self.assertEqual(
            usage.find_antigravity_transcript(self.main_id, [self.folder.root]),
            self.main,
        )
        self.assertEqual(
            usage.find_antigravity_transcript("abcd1234", [self.folder.root]), self.main
        )
        self.assertEqual(usage.find_transcript("abcd1234", self.folder.root), self.main)
        self.folder.write(
            "brain/abcd9999/.system_generated/logs/transcript.jsonl",
            [agy_turn(1, fresh=1)],
        )
        with self.assertRaises(ValueError):
            usage.find_antigravity_transcript("abcd", [self.folder.root])

    def test_cli_defaults_to_antigravity_conversation_id_and_formats_session_id(self):
        out = io.StringIO()
        env = {
            "CLAUDE_CODE_SESSION_ID": "",
            "ANTIGRAVITY_CONVERSATION_ID": self.main_id,
            "ANTIGRAVITY_APP_DATA_DIR": str(self.folder.root),
            "ANTIGRAVITY_AGENT": "1",
        }
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out):
            self.assertEqual(usage.main([]), 0)
        text = out.getvalue()
        self.assertIn(
            "Session abcd1234: 2026-12-02 10:00 to 2026-12-02 12:00 UTC, 2.0 h", text
        )
        self.assertIn("2 subagents", text)
        self.assertIn("worker: Parser Fixer", text)
        self.assertIn("research: Workflow worker", text)

        totals_out = io.StringIO()
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(totals_out):
            self.assertEqual(usage.main(["--totals"]), 0)
        self.assertEqual(totals_out.getvalue(), "input 330000\noutput 2600\n")


class FormatTest(unittest.TestCase):
    def test_tokens(self):
        self.assertEqual(
            [usage.tokens(n) for n in (950, 12_400, 3_450_000, 1_470_000_000)],
            ["950", "12k", "3.5M", "1.47B"],
        )

    def test_one_line_cuts_long_text(self):
        self.assertEqual(usage.one_line("a " * 50, width=10), "a a a a...")


if __name__ == "__main__":
    unittest.main()
