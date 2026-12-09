"""Tests for trio, run against stand-ins for the three harnesses (fake_peer.py)."""

import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

from trio_lib import install, jobs, peers, render, store  # noqa: E402

ENTRY = str(HERE.parent / "scripts" / "trio")


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


class TrioCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp(prefix="trio-test-")))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.saved = dict(os.environ)
        self.addCleanup(self.restore_env)
        self.log = self.tmp / "fake.log"
        bins = self.tmp / "bin"
        bins.mkdir()
        for kind in ("codex", "claude", "agy"):
            script = bins / kind
            script.write_text(
                f'#!/bin/sh\nexec "{sys.executable}" "{HERE / "fake_peer.py"}" {kind} "$@"\n'
            )
            script.chmod(0o755)
            os.environ[f"TRIO_{kind.upper()}_BIN"] = str(script)
        os.environ.update(
            TRIO_HOME=str(self.tmp / "state"),
            XDG_CONFIG_HOME=str(self.tmp / "config"),
            FAKE_LOG=str(self.log),
            TRIO_ENTRY=ENTRY,
        )
        for name in (
            "TRIO_JOB",
            "TRIO_MAX_DEPTH",
            "TRIO_MAX_JOBS",
            "TRIO_JOB_TIMEOUT",
            "TRIO_AS",
        ):
            os.environ.pop(name, None)
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.conn = store.connect()
        self.addCleanup(self.conn.close)
        self.addCleanup(self.stop_jobs)

    def restore_env(self):
        os.environ.clear()
        os.environ.update(self.saved)

    def stop_jobs(self):
        for job in self.conn.execute(
            f"SELECT id FROM jobs WHERE {jobs.ACTIVE}"
        ).fetchall():
            jobs.cancel(self.conn, job["id"])

    def repo(self):
        repo = self.tmp / "repo"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        git(
            repo,
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "init",
        )
        return repo

    def ask(self, peer, prompt, wait=20, caller="user", **kw):
        kw.setdefault("cwd", str(self.work))
        job = jobs.start(self.conn, peer, prompt, caller=caller, **kw)
        return jobs.wait(self.conn, job["id"], wait)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]


class AskTest(TrioCase):
    def test_each_peer_answers_read_only(self):
        expect = {
            "codex": ["-c", 'sandbox_mode="read-only"'],
            "claude": ["--permission-mode", "plan"],
            "agy": ["--settings", '{"permissions": {"deny": ["write_file(*)"]}}'],
        }
        for peer, flags in expect.items():
            job = self.ask(peer, "what is 2+2?")
            self.assertEqual(job["status"], "done", job["error"])
            self.assertEqual(job["answer"], f"{peer} got: what is 2+2?")
            self.assertEqual(job["session"], f"{peer}-session-1")
            call = self.calls()[-1]
            self.assertEqual(call["cwd"], str(self.work))
            self.assertEqual(call["job"], str(job["id"]))
            self.assertIn("read-only request", call["prompt"])
            self.assertIn("user is asking you", call["prompt"])
            joined = " ".join(call["argv"])
            self.assertIn(" ".join(flags), joined)

    def test_write_mode_drops_the_read_only_flags(self):
        for peer in ("codex", "claude", "agy"):
            job = self.ask(peer, "change it", write=True)
            self.assertEqual(job["status"], "done", job["error"])
            call = self.calls()[-1]
            joined = " ".join(call["argv"])
            for word in ("read-only", "plan", "deny"):
                self.assertNotIn(word, joined)
            self.assertIn("only writer", call["prompt"])

    def test_model_and_effort_reach_each_peer(self):
        self.ask("codex", "x", model="m1", effort="low")
        self.assertIn(
            '-m m1 -c model_reasoning_effort="low"', " ".join(self.calls()[-1]["argv"])
        )
        self.ask("claude", "x", model="m1", effort="low")
        self.assertIn("--model m1 --effort low", " ".join(self.calls()[-1]["argv"]))
        self.ask("agy", "x", model="m1", effort="low")
        self.assertIn("--model m1 --effort low", " ".join(self.calls()[-1]["argv"]))

    def test_thread_continues_the_peers_session(self):
        for peer in ("codex", "claude", "agy"):
            first = self.ask(peer, "one", thread="t")
            self.assertIsNone(first["resume"])
            second = self.ask(peer, "two", thread="t")
            self.assertEqual(second["answer"], f"{peer} got: two (resumed)")
            self.assertIn(f"{peer}-session-1", self.calls()[-1]["argv"])
        other = self.tmp / "elsewhere"
        other.mkdir()
        self.assertIsNone(
            self.ask("codex", "three", thread="t", cwd=str(other))["resume"]
        )

    def test_assign_on_a_thread_begun_read_only_can_write(self):
        # codex exec resume keeps the permissions the session last ran with, so a thread opened
        # by ask stayed read-only when assign continued it. A write forks the session instead.
        self.assertEqual(self.ask("codex", "look first", thread="t")["status"], "done")
        made = self.work / "made.txt"
        job = self.ask("codex", f"WRITE={made}", thread="t", write=True)
        self.assertEqual(job["status"], "done", job["error"])
        self.assertTrue(made.exists(), job["answer"])
        self.assertEqual(self.calls()[-1]["argv"][1:3], ["fork", "codex-session-1"])
        self.assertNotIn("sandbox", " ".join(self.calls()[-1]["argv"]))
        self.assertNotEqual(job["session"], "codex-session-1")
        # The thread goes on from the fork, and an ask on it is read-only again.
        other = self.work / "other.txt"
        again = self.ask("codex", f"WRITE={other}", thread="t")
        self.assertEqual(self.calls()[-1]["argv"][1:3], ["resume", job["session"]])
        self.assertIn("Read-only", again["answer"])
        self.assertFalse(other.exists())
        # A forked session that is gone is forgotten like a resumed one.
        self.conn.execute("UPDATE threads SET session='gone-1' WHERE name='t'")
        lost = self.ask("codex", "change it", thread="t", write=True)
        self.assertEqual(lost["status"], "failed")
        self.assertIn("forgot the saved session", lost["error"])
        self.assertIsNone(
            self.ask("codex", "change it", thread="t", write=True)["resume"]
        )

    def test_a_fork_cut_short_keeps_the_thread_on_the_fork(self):
        # The fork holds what the stopped assign already did: the thread must not fall back to
        # the session from before it.
        self.assertEqual(self.ask("codex", "look first", thread="t")["status"], "done")
        job = jobs.start(
            self.conn,
            "codex",
            "SLEEP=30",
            caller="user",
            cwd=str(self.work),
            thread="t",
            write=True,
        )
        out = store.job_dir(job["id"]) / "stdout.log"
        deadline = time.time() + 10
        while time.time() < deadline and not (
            out.exists() and "thread.started" in out.read_text()
        ):
            time.sleep(0.05)
        self.assertEqual(jobs.cancel(self.conn, job["id"])["status"], "cancelled")
        session = self.conn.execute(
            "SELECT session FROM threads WHERE name='t'"
        ).fetchone()["session"]
        self.assertTrue(session.startswith("codex-session-1-fork"), session)
        # So does a fork that runs out of time.
        os.environ["TRIO_JOB_TIMEOUT"] = "1"
        self.assertIn(
            "timed out", self.ask("codex", "SLEEP=30", thread="t", write=True)["error"]
        )
        after = self.conn.execute(
            "SELECT session FROM threads WHERE name='t'"
        ).fetchone()["session"]
        self.assertTrue(after.startswith(session + "-fork"), after)

    def test_a_fork_whose_runner_died_keeps_the_thread_on_the_fork(self):
        self.assertEqual(self.ask("codex", "look first", thread="t")["status"], "done")
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait()
        job_id = self.conn.execute(
            "INSERT INTO jobs (peer, caller, depth, cwd, root, room, writes, thread, resume, timeout,"
            " status, pid, summary, created) VALUES ('codex','user',1,?,?,?,1,'t','codex-session-1',"
            "60,'running',?,'x',?)",
            (str(self.work), str(self.work), str(self.work), gone.pid, time.time()),
        ).lastrowid
        store.job_dir(job_id).mkdir(parents=True)
        (store.job_dir(job_id) / "stdout.log").write_text(
            json.dumps({"type": "thread.started", "thread_id": "codex-fork-9"}) + "\n"
        )
        jobs.reap(self.conn)
        self.assertEqual(jobs.get(self.conn, job_id)["status"], "failed")
        session = self.conn.execute(
            "SELECT session FROM threads WHERE name='t'"
        ).fetchone()["session"]
        self.assertEqual(session, "codex-fork-9")

    def test_a_thread_whose_session_is_gone_starts_fresh(self):
        for peer in ("codex", "claude", "agy"):
            self.assertEqual(self.ask(peer, "zero", thread="old")["status"], "done")
            self.conn.execute(
                "UPDATE threads SET session='gone-1' WHERE peer=? AND name='old'",
                (peer,),
            )
            lost = self.ask(peer, "one", thread="old")
            self.assertEqual(lost["status"], "failed")
            again = self.ask(peer, "two", thread="old")
            self.assertEqual(
                again["status"],
                "done",
                f"{peer}: the thread stayed tied to a session that is gone: {again['error']}",
            )
            self.assertIsNone(again["resume"])
            self.assertIn("forgot the saved session", lost["error"])
        # Any other failure keeps the session: the conversation is still there to resume.
        self.assertEqual(self.ask("codex", "FAIL", thread="old")["status"], "failed")
        self.assertIsNotNone(self.ask("codex", "three", thread="old")["resume"])

    def test_busy_thread_is_refused(self):
        job = jobs.start(
            self.conn, "codex", "SLEEP=5", caller="user", cwd=str(self.work), thread="t"
        )
        with self.assertRaisesRegex(jobs.TrioError, "busy"):
            jobs.start(
                self.conn,
                "codex",
                "again",
                caller="user",
                cwd=str(self.work),
                thread="t",
            )
        jobs.cancel(self.conn, job["id"])

    def test_a_failing_peer_fails_the_job(self):
        job = self.ask("codex", "FAIL")
        self.assertEqual(job["status"], "failed")
        self.assertIn("boom", job["error"])
        text, is_error = render.job_text(job)
        self.assertTrue(is_error)
        self.assertIn("failed", text)

    def test_refusals(self):
        with self.assertRaisesRegex(jobs.TrioError, "no peer named"):
            self.ask("gemini", "x")
        with self.assertRaisesRegex(jobs.TrioError, "ask" + "ing yourself"):
            self.ask("codex", "x", caller="codex")
        with self.assertRaisesRegex(jobs.TrioError, "empty"):
            self.ask("codex", "  ")
        with self.assertRaisesRegex(jobs.TrioError, "not a directory"):
            self.ask("codex", "x", cwd=str(self.tmp / "missing"))
        os.environ["TRIO_AGY_BIN"] = str(self.tmp / "no-such-binary")
        with self.assertRaisesRegex(jobs.TrioError, "not installed"):
            self.ask("agy", "x")

    def test_long_agy_prompt_goes_by_file(self):
        job = self.ask("agy", "x" * (peers.AGY_ARG_LIMIT + 10))
        self.assertEqual(job["status"], "done", job["error"])
        sent = self.calls()[-1]["prompt"]
        self.assertIn("prompt.wrapped.txt", sent)
        path = store.job_dir(job["id"]) / "prompt.wrapped.txt"
        self.assertIn("x" * 1000, path.read_text())

    def test_long_answer_is_cut_with_a_pointer(self):
        job = dict(self.ask("codex", "hello"))
        job["answer"] = "y" * (render.ANSWER_LIMIT + 5)
        text, _ = render.job_text(job)
        self.assertIn("answer.md", text)
        self.assertLess(len(text), render.ANSWER_LIMIT + 400)


class LockTest(TrioCase):
    def test_one_writer_per_worktree(self):
        repo = self.repo()
        sub = repo / "sub"
        sub.mkdir()
        git(repo, "worktree", "add", "-q", str(self.tmp / "wt"), "-b", "other")
        first = jobs.start(
            self.conn, "codex", "SLEEP=4", caller="claude", cwd=str(repo), write=True
        )
        with self.assertRaisesRegex(
            jobs.TrioError, rf"codex \(job j{first['id']}\) is changing files"
        ):
            jobs.start(
                self.conn, "agy", "edit", caller="claude", cwd=str(sub), write=True
            )
        reader = self.ask("agy", "look", caller="claude", cwd=str(repo))
        self.assertEqual(reader["status"], "done", reader["error"])
        elsewhere = self.ask(
            "agy", "edit", caller="claude", cwd=str(self.tmp / "wt"), write=True
        )
        self.assertEqual(elsewhere["status"], "done", elsewhere["error"])
        self.assertEqual(jobs.wait(self.conn, first["id"], 20)["status"], "done")
        after = self.ask("agy", "edit", caller="claude", cwd=str(repo), write=True)
        self.assertEqual(after["status"], "done", after["error"])
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM locks").fetchone()[0], 0
        )

    def test_a_checkout_inside_another_shares_its_lock(self):
        repo = self.repo()
        inner, sibling = (
            repo / ".claude" / "worktrees" / "a",
            repo / ".claude" / "worktrees" / "b",
        )
        git(repo, "worktree", "add", "-q", str(inner), "-b", "a")
        git(repo, "worktree", "add", "-q", str(sibling), "-b", "b")
        outer = jobs.start(
            self.conn, "codex", "SLEEP=4", caller="claude", cwd=str(repo), write=True
        )
        with self.assertRaisesRegex(jobs.TrioError, "which overlaps"):
            jobs.start(
                self.conn, "agy", "edit", caller="claude", cwd=str(inner), write=True
            )
        jobs.cancel(self.conn, outer["id"])
        nested = jobs.start(
            self.conn, "codex", "SLEEP=4", caller="claude", cwd=str(inner), write=True
        )
        with self.assertRaisesRegex(jobs.TrioError, "which overlaps"):
            jobs.start(
                self.conn, "agy", "edit", caller="claude", cwd=str(repo), write=True
            )
        beside = self.ask("agy", "edit", caller="claude", cwd=str(sibling), write=True)
        self.assertEqual(beside["status"], "done", beside["error"])
        jobs.cancel(self.conn, nested["id"])

    def test_cancel_stops_the_peer_and_frees_the_lock(self):
        marker = self.tmp / "late"
        job = jobs.start(
            self.conn,
            "codex",
            f"SLEEP=3 TOUCH={marker}",
            caller="user",
            cwd=str(self.work),
            write=True,
        )
        deadline = time.time() + 10
        while (
            not jobs.get(self.conn, job["id"])["child_pid"] and time.time() < deadline
        ):
            time.sleep(0.05)
        done = jobs.cancel(self.conn, job["id"])
        self.assertEqual(done["status"], "cancelled")
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM locks").fetchone()[0], 0
        )
        time.sleep(3.5)
        self.assertFalse(marker.exists(), "the peer kept running after cancel")

    def test_cancel_before_the_runner_starts(self):
        marker = self.tmp / "never"
        job_id = self.conn.execute(
            "INSERT INTO jobs (peer, caller, depth, cwd, root, room, writes, timeout, status, summary,"
            " created) VALUES ('codex','user',1,?,?,?,1,60,'queued','x',?)",
            (str(self.work), str(self.work), str(self.work), time.time()),
        ).lastrowid
        self.conn.execute(
            "INSERT INTO locks (root, job) VALUES (?,?)", (str(self.work), job_id)
        )
        store.job_dir(job_id).mkdir(parents=True)
        (store.job_dir(job_id) / "prompt.txt").write_text(f"TOUCH={marker}")
        self.assertEqual(jobs.cancel(self.conn, job_id)["status"], "cancelled")
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM locks").fetchone()[0], 0
        )
        late_runner = subprocess.run(
            [sys.executable, ENTRY, "_run", str(job_id)], check=False
        )
        self.assertEqual(late_runner.returncode, 1)
        self.assertFalse(marker.exists(), "a cancelled job still ran its peer")
        self.assertEqual(jobs.get(self.conn, job_id)["status"], "cancelled")

    def test_timeout_fails_the_job(self):
        os.environ["TRIO_JOB_TIMEOUT"] = "1"
        job = self.ask("codex", "SLEEP=30", write=True)
        self.assertEqual(job["status"], "failed")
        self.assertIn("timed out", job["error"])
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM locks").fetchone()[0], 0
        )

    def test_a_dead_runner_is_reaped(self):
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait()
        job_id = self.conn.execute(
            "INSERT INTO jobs (peer, caller, depth, cwd, root, room, writes, timeout, status, pid,"
            " summary, created) VALUES ('codex','user',1,?,?,?,1,60,'running',?,'x',?)",
            (str(self.work), str(self.work), str(self.work), gone.pid, time.time()),
        ).lastrowid
        self.conn.execute(
            "INSERT INTO locks (root, job) VALUES (?,?)", (str(self.work), job_id)
        )
        job = self.ask("agy", "edit", write=True)
        self.assertEqual(job["status"], "done", job["error"])
        self.assertEqual(jobs.get(self.conn, job_id)["status"], "failed")

    def test_job_limit(self):
        os.environ["TRIO_MAX_JOBS"] = "1"
        jobs.start(self.conn, "codex", "SLEEP=5", caller="user", cwd=str(self.work))
        with self.assertRaisesRegex(jobs.TrioError, "limit"):
            jobs.start(self.conn, "agy", "x", caller="user", cwd=str(self.work))


class GuardTest(TrioCase):
    """The lock must not outlive its promise: no writer left running once it is free."""

    def running(self, prompt, **kw):
        job = jobs.start(
            self.conn,
            "codex",
            prompt,
            caller="user",
            cwd=str(self.work),
            write=True,
            **kw,
        )
        deadline = time.time() + 10
        while (
            not jobs.get(self.conn, job["id"])["child_pid"] and time.time() < deadline
        ):
            time.sleep(0.05)
        return jobs.get(self.conn, job["id"])

    def test_reaping_a_dead_runner_stops_its_peer(self):
        marker = self.tmp / "late"
        job = self.running(f"SLEEP=2 TOUCH={marker}")
        os.kill(job["pid"], 9)
        time.sleep(0.3)
        second = self.ask("agy", "edit", write=True)
        self.assertEqual(second["status"], "done", second["error"])
        self.assertEqual(jobs.get(self.conn, job["id"])["status"], "failed")
        time.sleep(2.5)
        self.assertFalse(
            marker.exists(),
            "the first writer kept running after its lock was given away",
        )

    def test_cancel_rereads_a_job_that_started_meanwhile(self):
        marker = self.tmp / "late"
        job = self.running(f"SLEEP=2 TOUCH={marker}")
        stale = dict(job, status="queued", pid=None, child_pid=None)
        real, calls = jobs.get, []

        def get_stale_once(conn, job_id):
            calls.append(job_id)
            return stale if len(calls) == 1 else real(conn, job_id)

        jobs.get = get_stale_once
        self.addCleanup(setattr, jobs, "get", real)
        self.assertEqual(jobs.cancel(self.conn, job["id"])["status"], "cancelled")
        time.sleep(2.5)
        self.assertFalse(
            marker.exists(), "cancel reported success and the peer kept running"
        )

    def test_cancel_stops_the_peers_children(self):
        marker = self.tmp / "helper"
        job = self.running(f"HELPER={marker} SLEEP=30")
        time.sleep(0.5)
        self.assertEqual(jobs.cancel(self.conn, job["id"])["status"], "cancelled")
        time.sleep(4.5)
        self.assertFalse(
            marker.exists(), "a child of the peer outlived the cancelled job"
        )

    def test_a_finished_peer_leaves_nothing_running(self):
        marker = self.tmp / "helper"
        job = self.ask("codex", f"HELPER={marker}", write=True)
        self.assertEqual(job["status"], "done", job["error"])
        time.sleep(4.5)
        self.assertFalse(
            marker.exists(),
            "a child of the peer was still running after the lock was freed",
        )

    def test_reaping_stops_what_a_dead_peer_left(self):
        marker = self.tmp / "helper"
        job = self.running(f"HELPER={marker} SLEEP=30")
        time.sleep(0.5)
        os.kill(job["pid"], 9)
        os.kill(job["child_pid"], 9)
        time.sleep(0.3)
        second = self.ask("agy", "edit", write=True)
        self.assertEqual(second["status"], "done", second["error"])
        time.sleep(4.5)
        self.assertFalse(
            marker.exists(),
            "a child of the dead peer kept running after its lock was given away",
        )

    def insert_job(self, status, pid, age=0.0):
        job_id = self.conn.execute(
            "INSERT INTO jobs (peer, caller, depth, cwd, root, room, writes, timeout, status, pid,"
            " summary, created) VALUES ('codex','user',1,?,?,?,1,60,?,?,'x',?)",
            (
                str(self.work),
                str(self.work),
                str(self.work),
                status,
                pid,
                time.time() - age,
            ),
        ).lastrowid
        self.conn.execute(
            "INSERT INTO locks (root, job) VALUES (?,?)", (str(self.work), job_id)
        )
        return job_id

    def running_parent(self):
        """A running job with a live process that looks like its runner, and no lock."""
        parent = self.insert_job("running", None)
        self.conn.execute("DELETE FROM locks")
        runner = self.bystander("_run", str(parent))
        self.conn.execute("UPDATE jobs SET pid=? WHERE id=?", (runner.pid, parent))
        return parent

    def bystander(self, *args):
        proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)", *args]
        )
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return proc

    def test_reap_decides_on_the_job_as_it_is_now(self):
        job_id = self.insert_job("queued", None, age=30)
        runner = self.bystander("_run", str(job_id))
        other = store.connect()
        self.addCleanup(other.close)
        done = []

        class Spy:
            def __init__(self, conn):
                self.conn = conn

            def __getattr__(self, name):
                return getattr(self.conn, name)

            def execute(self, sql, *args):
                cur = self.conn.execute(sql, *args)
                if (
                    not done
                    and sql.startswith("SELECT")
                    and "FROM jobs WHERE status IN" in sql
                ):
                    cur = list(cur)  # read the rows, then the runner claims the job
                    done.append(
                        other.execute(
                            "UPDATE jobs SET status='running', pid=? WHERE id=?",
                            (runner.pid, job_id),
                        )
                    )
                    return iter(cur) if False else _Rows(cur)
                return cur

        class _Rows(list):
            def fetchall(self):
                return list(self)

            def fetchone(self):
                return self[0] if self else None

        jobs.reap(Spy(self.conn))
        self.assertEqual(
            jobs.get(self.conn, job_id)["status"],
            "running",
            "reap failed a job its runner had claimed",
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM locks").fetchone()[0], 1
        )

    def test_cancel_does_not_signal_a_stranger(self):
        stranger = self.bystander()
        job_id = self.insert_job("running", stranger.pid)
        self.assertEqual(jobs.cancel(self.conn, job_id)["status"], "cancelled")
        time.sleep(0.3)
        self.assertIsNone(
            stranger.poll(), "cancel signalled a process that is not the job's runner"
        )

    def test_a_job_cancelled_during_setup_never_starts_its_peer(self):
        import signal

        marker = self.tmp / "started"
        job_id = self.insert_job("queued", None)
        store.job_dir(job_id).mkdir(parents=True)
        (store.job_dir(job_id) / "prompt.txt").write_text(f"TOUCH={marker}")
        self.addCleanup(signal.signal, signal.SIGTERM, signal.getsignal(signal.SIGTERM))
        real = peers.build

        def build_after_sigterm(*args, **kw):
            os.kill(os.getpid(), signal.SIGTERM)
            return real(*args, **kw)

        peers.build = build_after_sigterm
        self.addCleanup(setattr, peers, "build", real)
        jobs.run(job_id)
        time.sleep(0.5)
        self.assertEqual(jobs.get(self.conn, job_id)["status"], "cancelled")
        self.assertFalse(
            marker.exists(), "the peer was started after the job was cancelled"
        )

    @unittest.skipUnless(shutil.which("bwrap"), "needs bubblewrap")
    def test_a_read_only_agy_cannot_write_through_its_shell(self):
        made = self.work / "made"
        self.ask("agy", f"TOUCH={made}")
        self.assertFalse(made.exists(), "a read-only ask changed the checkout")
        job = self.ask("agy", f"TOUCH={made}", write=True)
        self.assertEqual(job["status"], "done", job["error"])
        self.assertTrue(made.exists())

    def test_the_peer_does_not_start_before_its_pid_is_recorded(self):
        import signal

        marker = self.tmp / "started"
        job_id = self.insert_job("queued", None)
        # agy takes its prompt as an argument, so nothing but the gate holds it back
        self.conn.execute("UPDATE jobs SET peer='agy' WHERE id=?", (job_id,))
        store.job_dir(job_id).mkdir(parents=True)
        (store.job_dir(job_id) / "prompt.txt").write_text(f"TOUCH={marker}")
        self.addCleanup(signal.signal, signal.SIGTERM, signal.getsignal(signal.SIGTERM))
        real = store.connect

        class DiesRecordingThePeer:
            def __init__(self, conn):
                self.conn = conn

            def __getattr__(self, name):
                return getattr(self.conn, name)

            def execute(self, sql, *args):
                if sql.startswith("UPDATE jobs SET child_pid"):
                    raise RuntimeError("the runner died here")
                return self.conn.execute(sql, *args)

        store.connect = lambda: DiesRecordingThePeer(real())
        self.addCleanup(setattr, store, "connect", real)
        with self.assertRaisesRegex(RuntimeError, "died here"):
            jobs.run(job_id)
        time.sleep(1)
        self.assertFalse(
            marker.exists(), "the peer ran although its pid was never recorded"
        )

    def test_a_cancel_while_the_peer_is_recorded_keeps_the_gate_shut(self):
        import signal

        marker = self.tmp / "started"
        quick = self.tmp / "bin" / "quick"
        quick.write_text(
            f'#!/bin/sh\n: > "{marker}"\necho \'{{"status":"SUCCESS","response":"x"}}\'\n'
        )
        quick.chmod(0o755)
        os.environ["TRIO_AGY_BIN"] = str(quick)
        job_id = self.insert_job("queued", None)
        self.conn.execute("UPDATE jobs SET peer='agy' WHERE id=?", (job_id,))
        store.job_dir(job_id).mkdir(parents=True)
        (store.job_dir(job_id) / "prompt.txt").write_text("go")
        self.addCleanup(signal.signal, signal.SIGTERM, signal.getsignal(signal.SIGTERM))
        real = store.connect

        class CancelledWhileRecording:
            def __init__(self, conn):
                self.conn = conn

            def __getattr__(self, name):
                return getattr(self.conn, name)

            def execute(self, sql, *args):
                if sql.startswith("UPDATE jobs SET child_pid"):
                    os.kill(os.getpid(), signal.SIGTERM)
                return self.conn.execute(sql, *args)

        store.connect = lambda: CancelledWhileRecording(real())
        self.addCleanup(setattr, store, "connect", real)
        jobs.run(job_id)
        time.sleep(0.5)
        self.assertEqual(jobs.get(self.conn, job_id)["status"], "cancelled")
        self.assertFalse(
            marker.exists(), "the peer was started after the job was cancelled"
        )

    def test_a_queued_job_does_not_start_under_a_stopped_parent(self):
        def queued_child(parent_status, marker):
            parent = self.insert_job(parent_status, None)
            self.conn.execute("DELETE FROM locks")
            child = self.insert_job("queued", None)
            self.conn.execute(
                "UPDATE jobs SET parent=?, peer='agy' WHERE id=?", (parent, child)
            )
            store.job_dir(child).mkdir(parents=True)
            (store.job_dir(child) / "prompt.txt").write_text(f"TOUCH={marker}")
            subprocess.run([sys.executable, ENTRY, "_run", str(child)], check=False)
            return jobs.get(self.conn, child)

        stopped = self.tmp / "under-a-stopped-parent"
        self.assertEqual(queued_child("cancelled", stopped)["status"], "cancelled")
        self.assertFalse(
            stopped.exists(), "the job started although its parent had been cancelled"
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM locks").fetchone()[0], 0
        )
        finished = self.tmp / "under-a-finished-parent"
        self.assertEqual(queued_child("done", finished)["status"], "done")
        self.assertTrue(
            finished.exists(), "a job that its parent left running must still run"
        )

    def test_no_job_starts_under_a_parent_that_has_ended(self):
        parent = self.running_parent()
        os.environ["TRIO_JOB"] = str(parent)
        real = store.worktree_root

        def parent_ends_meanwhile(cwd):
            jobs.finalize(store.connect(), parent, "cancelled")
            return real(cwd)

        store.worktree_root = parent_ends_meanwhile
        self.addCleanup(setattr, store, "worktree_root", real)
        with self.assertRaisesRegex(jobs.TrioError, "has ended"):
            jobs.start(
                self.conn, "agy", "TOUCH=/dev/null", caller="codex", cwd=str(self.work)
            )
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM jobs WHERE parent=?", (parent,)
            ).fetchone()[0],
            0,
        )

    def test_reap_cancels_a_job_whose_parent_was_stopped(self):
        parent = self.running_parent()
        os.environ["TRIO_JOB"] = str(parent)
        child = jobs.start(
            self.conn, "agy", "SLEEP=30", caller="codex", cwd=str(self.work)
        )
        del os.environ["TRIO_JOB"]
        self.conn.execute(
            "UPDATE jobs SET status='failed', ended=? WHERE id=?", (time.time(), parent)
        )
        jobs.reap(self.conn)
        self.assertEqual(jobs.wait(self.conn, child["id"], 10)["status"], "cancelled")

    @unittest.skipUnless(shutil.which("bwrap"), "needs bubblewrap")
    def test_a_read_only_agy_cannot_write_a_linked_worktrees_git_data(self):
        repo = self.repo()
        git(repo, "worktree", "add", "-q", str(self.tmp / "wt"), "-b", "other")
        probe = repo / ".git" / "trio-probe"
        job = self.ask("agy", f"TOUCH={probe}", cwd=str(self.tmp / "wt"))
        self.assertFalse(
            probe.exists(), "a read-only ask changed the repository's git data"
        )
        job = self.ask("agy", "git works", cwd=str(self.tmp / "wt"))
        self.assertEqual(job["status"], "done", job["error"])

    def test_cancelling_a_job_cancels_the_jobs_it_started(self):
        marker = self.tmp / "nested"
        os.environ["FAKE_NESTED"] = f"SLEEP=3 TOUCH={marker}"
        parent = jobs.start(
            self.conn,
            "codex",
            "NEST=agy",
            caller="claude",
            cwd=str(self.work),
            write=True,
        )
        deadline = time.time() + 15
        child = None
        while time.time() < deadline and not (child and child["child_pid"]):
            child = self.conn.execute(
                "SELECT * FROM jobs WHERE parent=?", (parent["id"],)
            ).fetchone()
            time.sleep(0.05)
        self.assertIsNotNone(child, "the nested job never started")
        self.assertEqual(jobs.cancel(self.conn, parent["id"])["status"], "cancelled")
        self.assertEqual(
            jobs.get(self.conn, child["id"])["status"],
            "cancelled",
            "cancel returned while a job the parent had started was still running",
        )
        time.sleep(3.5)
        self.assertFalse(
            marker.exists(),
            "a delegated job kept running after its parent was cancelled",
        )

    def test_a_job_and_its_thread_close_together(self):
        job_id = self.conn.execute(
            "INSERT INTO jobs (peer, caller, depth, cwd, root, room, writes, thread, timeout, status,"
            " pid, summary, created) VALUES ('codex','user',1,?,?,?,0,'t',60,'running',?,'x',?)",
            (str(self.work), str(self.work), str(self.work), os.getpid(), time.time()),
        ).lastrowid
        watch = store.connect()
        self.addCleanup(watch.close)
        seen = []

        class Spy:
            def __init__(self, conn):
                self.conn = conn

            def __getattr__(self, name):
                return getattr(self.conn, name)

            def execute(self, sql, *args):
                cur = self.conn.execute(sql, *args)
                if sql.startswith("UPDATE jobs SET status=?"):
                    status = watch.execute(
                        "SELECT status FROM jobs WHERE id=?", (job_id,)
                    ).fetchone()[0]
                    thread = watch.execute("SELECT COUNT(*) FROM threads").fetchone()[0]
                    seen.append((status, thread))
                return cur

        jobs.finalize(Spy(self.conn), job_id, "done", "answer", "session-9")
        self.assertEqual(
            seen,
            [("running", 0)],
            "another process saw the job done before its thread was saved",
        )
        row = watch.execute("SELECT session FROM threads WHERE name='t'").fetchone()
        self.assertEqual(row["session"], "session-9")

    def test_a_job_that_cannot_be_set_up_frees_its_lock(self):
        (store.home() / "jobs").write_text("in the way")
        with self.assertRaisesRegex(jobs.TrioError, "could not start"):
            jobs.start(
                self.conn,
                "codex",
                "edit",
                caller="user",
                cwd=str(self.work),
                write=True,
            )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM locks").fetchone()[0], 0
        )
        self.assertEqual(
            self.conn.execute("SELECT status FROM jobs").fetchone()[0], "failed"
        )

    def test_state_is_private(self):
        old = os.umask(0o022)
        self.addCleanup(os.umask, old)
        os.environ["TRIO_HOME"] = str(self.tmp / "fresh")
        store.connect().close()
        self.assertEqual((self.tmp / "fresh").stat().st_mode & 0o077, 0)
        os.chmod(self.tmp / "fresh", 0o755)
        store.connect().close()
        self.assertEqual((self.tmp / "fresh").stat().st_mode & 0o077, 0)

    def test_old_jobs_are_dropped_without_the_mcp_server(self):
        long_ago = time.time() - 40 * 86400
        old = self.conn.execute(
            "INSERT INTO jobs (peer, caller, depth, cwd, root, room, writes, timeout, status, summary,"
            " created, ended) VALUES ('codex','user',1,'/x','/x','/x',0,60,'done','x',?,?)",
            (long_ago, long_ago),
        ).lastrowid
        store.job_dir(old).mkdir(parents=True)
        self.conn.execute(
            "INSERT INTO messages (room, sender, recipient, kind, text, ts) VALUES ('/x','a','all','msg','old',?)",
            (long_ago,),
        )
        self.ask("codex", "hello")
        self.assertIsNone(jobs.get(self.conn, old))
        self.assertFalse(store.job_dir(old).exists())
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM messages WHERE text='old'"
            ).fetchone()[0],
            0,
        )


class ChainTest(TrioCase):
    def test_a_peer_may_consult_the_third_agent(self):
        job = self.ask("codex", "NEST=agy", caller="claude")
        self.assertEqual(job["status"], "done", job["error"])
        self.assertIn("nested rc=0: agy got: nested question", job["answer"])
        nested = self.conn.execute("SELECT * FROM jobs WHERE peer='agy'").fetchone()
        self.assertEqual(
            (nested["caller"], nested["depth"], nested["parent"]),
            ("codex", 2, job["id"]),
        )

    def test_a_peer_cannot_ask_its_caller_back(self):
        job = self.ask("codex", "NEST=claude", caller="claude")
        self.assertIn("nested rc=2", job["answer"])
        self.assertIn("already waiting", job["answer"])

    def test_the_caller_is_found_without_the_environment(self):
        job = self.ask("codex", "NEST=claude NOENV", caller="claude")
        self.assertIn("already waiting", job["answer"])

    def test_a_read_only_job_cannot_assign(self):
        job = self.ask("codex", "NEST=agy ASSIGN", caller="claude")
        self.assertIn("nested rc=2", job["answer"])
        self.assertIn("asked read-only", job["answer"])
        job = self.ask("codex", "NEST=agy ASSIGN", caller="claude", write=True)
        self.assertNotIn("asked read-only", job["answer"])
        self.assertIn(f"codex (job j{job['id']}) is changing files", job["answer"])

    def test_depth_limit(self):
        os.environ["TRIO_MAX_DEPTH"] = "1"
        job = self.ask("codex", "NEST=agy", caller="claude")
        self.assertIn("nested rc=2", job["answer"])
        self.assertIn("deep", job["answer"])


class BoardTest(TrioCase):
    def test_post_and_read(self):
        room = store.room_for(str(self.work))
        first = store.post(self.conn, room, "claude", "taking the parser")
        store.post(self.conn, room, "codex", "found a bug in lexer.py", to="claude")
        text = render.board_text(store.read(self.conn, room), room)
        self.assertIn("claude: taking the parser", text)
        self.assertIn("codex -> claude: found a bug", text)
        newer = store.read(self.conn, room, after=first)
        self.assertEqual([row["sender"] for row in newer], ["codex"])
        self.assertEqual(store.read(self.conn, "/another/room"), [])

    def test_worktrees_share_a_room_and_jobs_are_announced(self):
        repo = self.repo()
        git(repo, "worktree", "add", "-q", str(self.tmp / "wt"), "-b", "other")
        self.assertEqual(store.room_for(str(self.tmp / "wt")), str(repo))
        self.assertEqual(
            store.worktree_root(str(self.tmp / "wt")), str(self.tmp / "wt")
        )
        job = self.ask(
            "codex", "check the diff", caller="claude", cwd=str(self.tmp / "wt")
        )
        lines = [row["text"] for row in store.read(self.conn, str(repo))]
        self.assertIn(
            f"j{job['id']} claude asked codex (read) in {self.tmp / 'wt'}: check the diff",
            lines[0],
        )
        self.assertRegex(lines[1], rf"j{job['id']} codex answered in \d+s")

    def test_waiting_for_a_message(self):
        room = str(self.work)
        last = store.post(self.conn, room, "claude", "one")
        threading.Timer(
            0.5, lambda: store.post(store.connect(), room, "codex", "two")
        ).start()
        began = time.time()
        jobs.wait_message(self.conn, room, last, 10)
        self.assertLess(time.time() - began, 5)
        self.assertEqual(store.read(self.conn, room, after=last)[0]["text"], "two")


class ParseTest(unittest.TestCase):
    def test_codex(self):
        out = "\n".join(
            [
                "Reading additional input from stdin...",
                '{"type":"thread.started","thread_id":"abc"}',
                '{"type":"item.completed","item":{"id":"i0","type":"error","message":"clamping hook timeout"}}',
                '{"type":"item.completed","item":{"id":"i1","type":"agent_message","text":"I will look."}}',
                '{"type":"item.completed","item":{"id":"i3","type":"agent_message","text":"pong"}}',
                '{"type":"turn.completed","usage":{"input_tokens":1}}',
            ]
        )
        self.assertEqual(
            peers.parse("codex", out, "", 0),
            {"answer": "pong", "session": "abc", "error": None},
        )
        failed = '{"type":"thread.started","thread_id":"abc"}\n{"type":"turn.failed","error":{"message":"quota"}}'
        self.assertEqual(peers.parse("codex", failed, "", 1)["error"], "quota")

    def test_codex_answer_with_unicode_line_separators(self):
        final = "line one\u2028line two\u2029line three\x85end"
        out = "\n".join(
            [
                json.dumps({"type": "thread.started", "thread_id": "abc"}),
                json.dumps(
                    {
                        "type": "item.completed",
                        "item": {"type": "agent_message", "text": "progress"},
                    }
                ),
                json.dumps(
                    {
                        "type": "item.completed",
                        "item": {"type": "agent_message", "text": final},
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        self.assertEqual(peers.parse("codex", out, "", 0)["answer"], final)

    def test_claude(self):
        out = '{"type":"result","subtype":"success","is_error":false,"result":"pong","session_id":"s1"}'
        self.assertEqual(
            peers.parse("claude", out, "", 0),
            {"answer": "pong", "session": "s1", "error": None},
        )
        bad = '{"type":"result","subtype":"error_max_turns","is_error":true,"result":"","session_id":"s1"}'
        self.assertEqual(peers.parse("claude", bad, "", 1)["error"], "error_max_turns")

    def test_agy(self):
        out = '{"conversation_id":"c1","status":"SUCCESS","response":"pong\\n","num_turns":1}'
        self.assertEqual(
            peers.parse("agy", out, "", 0),
            {"answer": "pong", "session": "c1", "error": None},
        )
        self.assertIn(
            "ERROR",
            peers.parse("agy", '{"conversation_id":"c1","status":"ERROR"}', "", 1)[
                "error"
            ],
        )

    def test_no_output(self):
        self.assertIn(
            "not logged in", peers.parse("codex", "", "not logged in", 1)["error"]
        )

    def test_roster_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            saved = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            try:
                (Path(tmp) / "trio").mkdir()
                (Path(tmp) / "trio" / "peers.json").write_text(
                    json.dumps({"agy": {"disabled": True}, "codex": {"model": "m9"}})
                )
                roster = peers.roster()
            finally:
                if saved is None:
                    del os.environ["XDG_CONFIG_HOME"]
                else:
                    os.environ["XDG_CONFIG_HOME"] = saved
        self.assertNotIn("agy", roster)
        self.assertEqual(roster["codex"]["model"], "m9")


class InstallTest(unittest.TestCase):
    def test_codex_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text(
                'model = "x"\n\n[mcp_servers.trio]\ncommand = "trio"\nargs = ["mcp"]\n\n[other]\na = 1\n'
            )
            self.assertTrue(install.set_codex_timeout(path, 600))
            self.assertIn(
                '[mcp_servers.trio]\ntool_timeout_sec = 600\ncommand = "trio"',
                path.read_text(),
            )
            self.assertTrue(install.set_codex_timeout(path, 300))
            text = path.read_text()
            self.assertEqual(text.count("tool_timeout_sec"), 1)
            self.assertIn("tool_timeout_sec = 300", text)
            self.assertIn("[other]\na = 1", text)
            path.write_text('model = "x"\n')
            self.assertFalse(install.set_codex_timeout(path, 600))

    def test_a_failed_write_leaves_the_codex_config_whole(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            original = "[mcp_servers.trio]\ncommand = 'trio'\n" + "# padding\n" * 2000
            path.write_text(original)
            path.chmod(0o600)
            code = (
                "import resource, signal, sys\n"
                "from pathlib import Path\n"
                f"sys.path.insert(0, {str(HERE.parent / 'scripts')!r})\n"
                "from trio_lib import install\n"
                "signal.signal(signal.SIGXFSZ, signal.SIG_IGN)\n"
                "resource.setrlimit(resource.RLIMIT_FSIZE, (2000, 2000))\n"
                "try:\n    print(install.set_codex_timeout(Path(sys.argv[1]), 600))\n"
                "except OSError as exc:\n    print('raised', exc)\n"
            )
            subprocess.run(
                [sys.executable, "-c", code, str(path)],
                capture_output=True,
                check=False,
            )
            self.assertEqual(
                path.read_text(),
                original,
                "a write that failed part-way damaged the config",
            )
            self.assertEqual(
                sorted(p.name for p in Path(tmp).iterdir()), ["config.toml"]
            )
            self.assertTrue(install.set_codex_timeout(path, 600))
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)


class Client:
    """Talks to a trio MCP server over its pipes."""

    def __init__(self, env, cwd, *args):
        self.proc = subprocess.Popen(
            [sys.executable, ENTRY, "mcp", *args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env=env,
            cwd=cwd,
        )
        self.inbox: queue.Queue = queue.Queue()
        threading.Thread(target=self._pump, daemon=True).start()
        self.next_id = 0

    def _pump(self):
        for line in self.proc.stdout:
            self.inbox.put(json.loads(line))

    def send(self, method, params=None, notify=False):
        message = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notify:
            self.next_id += 1
            message["id"] = self.next_id
        self.proc.stdin.write((json.dumps(message) + "\n").encode())
        self.proc.stdin.flush()
        return self.next_id

    def call(self, method, params=None, timeout=30):
        rid = self.send(method, params)
        while True:
            reply = self.inbox.get(timeout=timeout)
            if reply.get("id") == rid:
                return reply

    def tool(self, name, **arguments):
        result = self.call("tools/call", {"name": name, "arguments": arguments})[
            "result"
        ]
        return result["content"][0]["text"], result["isError"]

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=10)
        self.proc.stdout.close()


class McpTest(TrioCase):
    def client(self, me="claude", max_wait="20"):
        client = Client(
            dict(os.environ), str(self.work), "--as", me, "--max-wait", max_wait
        )
        self.addCleanup(client.close)
        return client

    def test_handshake_and_tools(self):
        client = self.client()
        hello = client.call(
            "initialize", {"protocolVersion": "2025-03-26", "capabilities": {}}
        )["result"]
        self.assertEqual(hello["protocolVersion"], "2025-03-26")
        self.assertEqual(hello["serverInfo"]["name"], "trio")
        self.assertIn("codex and agy", hello["instructions"])
        client.send("notifications/initialized", notify=True)
        self.assertEqual(client.call("ping")["result"], {})
        tools = {
            tool["name"]: tool for tool in client.call("tools/list")["result"]["tools"]
        }
        self.assertEqual(
            sorted(tools), ["ask", "assign", "cancel", "peers", "post", "read", "wait"]
        )
        self.assertEqual(
            tools["ask"]["inputSchema"]["properties"]["peer"]["enum"], ["codex", "agy"]
        )
        self.assertTrue(tools["ask"]["annotations"]["readOnlyHint"])
        self.assertFalse(tools["assign"]["annotations"]["readOnlyHint"])
        self.assertNotIn("write", tools["ask"]["inputSchema"]["properties"])
        for name in ("ask", "assign", "post", "read"):
            self.assertIn("cwd", tools[name]["inputSchema"]["required"])
        self.assertEqual(client.call("resources/list")["error"]["code"], -32601)
        newer = client.call("initialize", {"protocolVersion": "2099-01-01"})["result"]
        self.assertEqual(newer["protocolVersion"], "2025-06-18")

    def test_ask_then_wait(self):
        client = self.client()
        text, is_error = client.tool(
            "ask", peer="codex", prompt="hello there", cwd=str(self.work)
        )
        self.assertFalse(is_error, text)
        self.assertIn("codex got: hello there", text)
        self.assertRegex(text, r"-- codex, job j\d+, \d+s")
        text, is_error = client.tool(
            "ask", peer="agy", prompt="SLEEP=2 slow", cwd=str(self.work), wait_seconds=0
        )
        self.assertFalse(is_error, text)
        self.assertIn("still running", text)
        job = text.split()[1]
        text, is_error = client.tool("wait", job=job)
        self.assertIn("agy got: SLEEP=2 slow", text)

    def test_errors_come_back_as_tool_errors(self):
        client = self.client()
        here = str(self.work)
        for name, arguments, expect in (
            ("ask", {"peer": "claude", "prompt": "x", "cwd": here}, "yourself"),
            ("ask", {"peer": "codex", "prompt": "FAIL", "cwd": here}, "failed"),
            ("ask", {"peer": "codex", "prompt": "x"}, "pass cwd"),
            ("assign", {"peer": "codex", "prompt": "x"}, "pass cwd"),
            (
                "assign",
                {"peer": "codex", "prompt": "x", "cwd": "relative/dir"},
                "pass cwd",
            ),
            ("post", {"text": "hello"}, "pass cwd"),
            ("read", {}, "pass cwd"),
            ("wait", {"job": "nope"}, "not a job id"),
            ("wait", {"job": "j999"}, "no job j999"),
            ("nothing", {}, "no tool named"),
            ("post", {"text": " ", "cwd": here}, "empty"),
        ):
            text, is_error = client.tool(name, **arguments)
            self.assertTrue(is_error, text)
            self.assertIn(expect, text)

    def test_board_and_peers(self):
        claude, codex = self.client("claude"), self.client("codex")
        text, _ = claude.tool("post", text="I own src/parser", cwd=str(self.work))
        self.assertIn("Posted #1", text)
        text, _ = codex.tool("read", cwd=str(self.work))
        self.assertIn("#1", text)
        self.assertIn("claude: I own src/parser", text)
        began = time.time()
        text, _ = codex.tool("read", cwd=str(self.work), after=1, wait_seconds=2)
        self.assertGreater(time.time() - began, 1.5)
        self.assertIn("No messages", text)
        text, _ = codex.tool("peers")
        self.assertIn("You are codex.", text)
        self.assertIn("claude: Claude Code", text)
        self.assertNotIn("codex: Codex CLI", text)
        self.assertIn("Nothing is running now.", text)

    def test_a_cancelled_call_does_not_leave_its_job_running(self):
        from trio_lib import mcp

        server = mcp.Server("claude", 20, out=open(os.devnull, "wb"))
        args = {"peer": "codex", "prompt": "SLEEP=30", "cwd": str(self.work)}
        stop = threading.Event()
        stop.set()
        with self.assertRaisesRegex(jobs.TrioError, "cancelled"):
            server.tool_assign(self.conn, args, stop)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0
        )
        stop = threading.Event()
        threading.Timer(1.0, stop.set).start()
        text, _ = server.tool_assign(self.conn, args, stop)
        job = self.conn.execute("SELECT * FROM jobs").fetchone()
        self.assertEqual(
            job["status"],
            "cancelled",
            "the call was cancelled and its job kept running",
        )
        self.assertIn("was cancelled", text)
        stop = threading.Event()
        threading.Timer(1.0, stop.set).start()
        job = jobs.start(
            self.conn, "codex", "SLEEP=30", caller="claude", cwd=str(self.work)
        )
        server.tool_wait(self.conn, {"job": f"j{job['id']}"}, stop)
        self.assertEqual(
            jobs.get(self.conn, job["id"])["status"],
            "running",
            "a cancelled wait must not stop the job",
        )

    def test_a_call_cut_off_by_a_closed_connection_stops_its_job(self):
        client = Client(
            dict(os.environ), str(self.work), "--as", "claude", "--max-wait", "60"
        )
        client.send(
            "tools/call",
            {
                "name": "assign",
                "arguments": {
                    "peer": "codex",
                    "prompt": "SLEEP=30",
                    "cwd": str(self.work),
                },
            },
        )
        deadline = time.time() + 15
        job = None
        while time.time() < deadline and not (job and job["child_pid"]):
            job = self.conn.execute("SELECT * FROM jobs").fetchone()
            time.sleep(0.05)
        self.assertIsNotNone(job)
        client.proc.stdin.close()
        client.proc.wait(timeout=40)
        client.proc.stdout.close()
        self.assertEqual(
            jobs.get(self.conn, job["id"])["status"],
            "cancelled",
            "the caller went away before it got the job's id, and the job ran on",
        )

    def test_a_signalled_server_stops_the_jobs_its_calls_wait_for(self):
        import signal

        for sig in (signal.SIGTERM, signal.SIGINT):
            client = Client(
                dict(os.environ), str(self.work), "--as", "claude", "--max-wait", "60"
            )
            before = self.conn.execute(
                "SELECT COALESCE(MAX(id), 0) FROM jobs"
            ).fetchone()[0]
            client.send(
                "tools/call",
                {
                    "name": "assign",
                    "arguments": {
                        "peer": "codex",
                        "prompt": "SLEEP=30",
                        "cwd": str(self.work),
                    },
                },
            )
            deadline = time.time() + 15
            job = None
            while time.time() < deadline and not (job and job["child_pid"]):
                job = self.conn.execute(
                    "SELECT * FROM jobs WHERE id>?", (before,)
                ).fetchone()
                time.sleep(0.05)
            self.assertIsNotNone(job)
            client.proc.send_signal(sig)
            client.proc.wait(timeout=40)
            client.proc.stdout.close()
            self.assertEqual(
                jobs.get(self.conn, job["id"])["status"],
                "cancelled",
                f"{sig.name} stopped the server and left its job running",
            )

    def test_cancel_tool(self):
        client = self.client()
        text, _ = client.tool(
            "ask", peer="codex", prompt="quick", cwd=str(self.work), write=True
        )
        self.assertIn(
            "read-only", " ".join(self.calls()[-1]["argv"]), "ask must ignore write"
        )
        text, _ = client.tool(
            "assign",
            peer="codex",
            prompt="SLEEP=30",
            cwd=str(self.work),
            wait_seconds=0,
        )
        self.assertIn("don't change files", text)
        deadline = time.time() + 10
        while len(self.calls()) < 2 and time.time() < deadline:
            time.sleep(0.05)
        self.assertNotIn("read-only", " ".join(self.calls()[-1]["argv"]))
        text, is_error = client.tool("cancel", job=text.split()[1])
        self.assertFalse(is_error)
        self.assertIn("was cancelled", text)


class CliTest(TrioCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, ENTRY, *args],
            capture_output=True,
            text=True,
            cwd=self.work,
            check=False,
        )

    def test_ask_and_jobs(self):
        run = self.run_cli("ask", "codex", "hello", "world")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("codex got: hello world", run.stdout)
        self.assertEqual(self.run_cli("ask", "codex", "FAIL").returncode, 1)
        self.assertEqual(self.run_cli("ask", "nobody", "x").returncode, 2)
        listing = self.run_cli("jobs", "--all").stdout
        self.assertIn("j1 done user -> codex (read)", listing)
        self.assertIn("j2 failed", listing)
        self.assertEqual(self.run_cli("jobs").stdout.strip(), "No jobs.")

    def test_ctrl_c_stops_the_job_it_was_waiting_for(self):
        import signal

        cli = subprocess.Popen(
            [sys.executable, ENTRY, "assign", "codex", "SLEEP=30"],
            cwd=self.work,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.time() + 15
        job = None
        while time.time() < deadline and not (job and job["child_pid"]):
            job = self.conn.execute("SELECT * FROM jobs").fetchone()
            time.sleep(0.05)
        self.assertIsNotNone(job)
        cli.send_signal(signal.SIGINT)
        _, err = cli.communicate(timeout=30)
        self.assertEqual(
            jobs.get(self.conn, job["id"])["status"],
            "cancelled",
            "Ctrl-C ended the command and left its job running",
        )
        self.assertEqual(cli.returncode, 130)
        self.assertIn("was cancelled", err)

    def test_board(self):
        self.assertIn(
            "Posted #1", self.run_cli("post", "hi", "all", "--as", "steve").stdout
        )
        self.assertIn("steve: hi all", self.run_cli("read").stdout)

    def test_assign_lets_the_peer_write(self):
        run = self.run_cli("assign", "agy", "fix it")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn("deny", " ".join(self.calls()[-1]["argv"]))
        self.assertIn(
            "j1 done user -> agy (write)", self.run_cli("jobs", "--all").stdout
        )
        self.assertIn("You are user, outside the trio.", self.run_cli("peers").stdout)


class SkillTest(unittest.TestCase):
    def test_frontmatter_values_are_plain_yaml_scalars(self):
        # A YAML parser rejects an unquoted value holding ": " or " #", and the skill is then
        # skipped by any harness that reads its frontmatter with a strict parser.
        text = (HERE.parent / "skills" / "trio" / "SKILL.md").read_text()
        front = text.split("---\n")[1]
        for line in front.splitlines():
            key, _, value = line.partition(": ")
            if value[:1] in ('"', "'"):
                continue
            with self.subTest(key=key):
                self.assertNotIn(": ", value)
                self.assertNotIn(" #", value)


if __name__ == "__main__":
    unittest.main()
