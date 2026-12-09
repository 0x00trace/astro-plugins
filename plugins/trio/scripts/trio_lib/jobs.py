"""Jobs: one headless run of a peer, started by ask and carried out by a detached runner."""

import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import peers, store

FINAL = ("done", "failed", "cancelled")
ACTIVE = "status IN ('queued','running')"
ENTRY = str(Path(__file__).resolve().parent.parent / "trio")
# The peer starts behind a gate: a shell that waits for "go" on stdin and then becomes the peer.
# The runner opens it only after recording the process, so a peer never runs untracked, and a
# runner that dies first closes the pipe and the shell exits without starting anything.
GATE = 'IFS= read -r go && [ "$go" = go ] || exit 125; exec "$@"'


class TrioError(Exception):
    """A refusal or a failure, worded for the agent that asked."""


def _limit(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _stat(pid: int) -> list[str]:
    """/proc/<pid>/stat after the command name: [state, ppid, ...]; empty when unreadable."""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as f:
            text = f.read()
        return text[text.rindex(")") + 2 :].split()
    except (OSError, ValueError):
        return []


def _alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    stat = _stat(pid)
    return not (stat and stat[0] == "Z")


def _runner_alive(job) -> bool:
    """Whether the job's runner still runs. A live process with the runner's number but another
    command line is a stranger that got the number after the runner died."""
    pid = job["pid"]
    if not _alive(pid):
        return False
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            argv = f.read().split(b"\0")
    except OSError:
        return True
    return any(
        argv[n : n + 2] == [b"_run", str(job["id"]).encode()] for n in range(len(argv))
    )


def _is_peer(pid: int | None, job_id: int) -> bool:
    """Whether pid provably works for the job: it carries the TRIO_JOB the runner gave its peer."""
    if not _alive(pid):
        return False
    try:
        with open(f"/proc/{pid}/environ", "rb") as f:
            return b"TRIO_JOB=" + str(job_id).encode() in f.read().split(b"\0")
    except OSError:
        return False


def _session_pids(sid: int) -> list[int]:
    """The live processes of a session, from /proc."""
    found = []
    for name in os.listdir("/proc"):
        if name.isdigit():
            stat = _stat(int(name))
            if len(stat) > 3 and stat[3] == str(sid) and stat[0] != "Z":
                found.append(int(name))
    return found


def _signal_all(pids: list[int], sig: int) -> None:
    for pid in pids:
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError):
            pass


def _clear_session(sid: int, grace: float) -> None:
    """Stop whatever still runs in a peer's session: SIGTERM, a grace, then SIGKILL until it is
    empty. The peer leads a session of its own, so this reaches its shells and what they left
    in the background. A process that started its own session is left alone: that is how the
    harnesses' daemons detach, and they serve other sessions too."""
    _signal_all(_session_pids(sid), signal.SIGTERM)
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline and _session_pids(sid):
        time.sleep(0.1)
    for _ in range(40):
        left = _session_pids(sid)
        if not left:
            return
        _signal_all(left, signal.SIGKILL)
        time.sleep(0.05)


def _stop_orphans(job) -> None:
    """Stop what a job's peer left when no runner is there to do it. Only a session that is
    provably the job's is touched: its leader, or one of its members, carries the job's
    TRIO_JOB. A session number alone could by now belong to someone else."""
    sid = job["child_pid"]
    if sid and (
        _is_peer(sid, job["id"])
        or any(_is_peer(pid, job["id"]) for pid in _session_pids(sid))
    ):
        _clear_session(sid, 0)


def get(conn, job_id: int):
    return conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()


def parse_id(value) -> int:
    text = str(value).strip().lower().lstrip("j")
    if not text.isdigit():
        raise TrioError(f"{value!r} is not a job id: they look like j12")
    return int(text)


def calling_job(conn):
    """The running trio job this process works for, if any: named in TRIO_JOB, or found by
    walking up the process tree to a job's runner (some harnesses start MCP servers with a
    clean environment)."""
    named = os.environ.get("TRIO_JOB", "")
    if named.isdigit():
        job = get(conn, int(named))
        if job and job["status"] not in FINAL:
            return job
    by_pid = {}
    for job in conn.execute(f"SELECT * FROM jobs WHERE {ACTIVE}"):
        for pid in (job["pid"], job["child_pid"]):
            if pid:
                by_pid[pid] = job
    pid = os.getpid()
    for _ in range(64):
        stat = _stat(pid)
        pid = int(stat[1]) if len(stat) > 1 and stat[1].isdigit() else 0
        if pid <= 1:
            return None
        if pid in by_pid:
            return by_pid[pid]
    return None


def _callers(conn, job) -> set[str]:
    """Every agent waiting on the chain of asks that leads to job."""
    seen = set()
    while job:
        seen.add(job["caller"])
        job = get(conn, job["parent"]) if job["parent"] else None
    return seen


def finalize(
    conn,
    job_id: int,
    status: str,
    answer=None,
    session=None,
    error=None,
    queued_only=False,
) -> bool:
    """Close a job once, in one transaction, so no other process sees it half closed: record
    its outcome, free its lock, remember its thread, tell the board. False when another
    process closed it first (or, with queued_only, when it has started)."""
    own = not conn.in_transaction
    if own:
        conn.execute("BEGIN IMMEDIATE")
    try:
        open_states = "status='queued'" if queued_only else ACTIVE
        cur = conn.execute(
            f"UPDATE jobs SET status=?, answer=?, session=?, error=?, ended=? WHERE id=? AND {open_states}",
            (status, answer, session, error, time.time(), job_id),
        )
        if cur.rowcount:
            conn.execute("DELETE FROM locks WHERE job=?", (job_id,))
            job = get(conn, job_id)
            if job["thread"] and session:
                conn.execute(
                    "INSERT OR REPLACE INTO threads (cwd, peer, name, session, updated) VALUES (?,?,?,?,?)",
                    (job["cwd"], job["peer"], job["thread"], session, time.time()),
                )
            took = int(job["ended"] - (job["started"] or job["created"]))
            if status == "done":
                note = f"answered in {took}s"
            elif status == "cancelled":
                note = "was cancelled"
            else:
                first = ((error or "").strip().splitlines() or [""])[0][:200]
                note = f"failed: {first}" if first else "failed"
            store.post(
                conn, job["room"], "trio", f"j{job_id} {job['peer']} {note}", kind="job"
            )
        if own:
            conn.execute("COMMIT")
        return bool(cur.rowcount)
    except BaseException:
        if own:
            conn.execute("ROLLBACK")
        raise


def _cancel_children(conn, job_id: int) -> None:
    """Cancel the jobs that a stopped job had started: nobody is left to read their answers,
    and one that writes would go on unattended."""
    rows = conn.execute(
        f"SELECT id FROM jobs WHERE parent=? AND {ACTIVE}", (job_id,)
    ).fetchall()
    for row in rows:
        cancel(conn, row["id"])


def reap(conn) -> None:
    """Fail the jobs whose runner is gone, so their locks and threads free up. What the peer
    left running is stopped first: nothing would record its answer, and its lock is about to
    go to someone else."""
    for row in conn.execute(f"SELECT id FROM jobs WHERE {ACTIVE}").fetchall():
        failed = False
        conn.execute("BEGIN IMMEDIATE")
        try:
            # Read it again here: until this commits, no runner can claim the job.
            job = get(conn, row["id"])
            stale = job["status"] == "running" or time.time() - job["created"] > 20
            if job["status"] not in FINAL and stale and not _runner_alive(job):
                _stop_orphans(job)
                failed = finalize(
                    conn,
                    job["id"],
                    "failed",
                    session=_resumed_session(job, store.job_dir(job["id"])),
                    error="its runner process died",
                )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        if failed:
            _cancel_children(conn, row["id"])
    # No job runs on under a parent that was stopped, however the two got out of step.
    abandoned = conn.execute(
        "SELECT c.id FROM jobs c JOIN jobs p ON p.id=c.parent"
        " WHERE c.status IN ('queued','running') AND p.status IN ('cancelled','failed')"
    ).fetchall()
    for row in abandoned:
        cancel(conn, row["id"])
    conn.execute(
        f"DELETE FROM locks WHERE job NOT IN (SELECT id FROM jobs WHERE {ACTIVE})"
    )


def start(
    conn,
    peer,
    prompt,
    *,
    caller,
    cwd=None,
    write=False,
    thread=None,
    model=None,
    effort=None,
):
    """Check an ask against the rules, record it as a job, and start its runner."""
    roster = peers.roster()
    if peer not in roster:
        raise TrioError(f"no peer named {peer!r}: the peers are {', '.join(roster)}")
    if not prompt or not str(prompt).strip():
        raise TrioError("the prompt is empty")
    binary = peers.exe(peer, roster[peer])
    if shutil.which(binary) is None:
        raise TrioError(f"{peer} is not installed: {binary!r} is not on PATH")

    parent = calling_job(conn)
    if parent:
        caller = parent["peer"]
    if peer == caller:
        raise TrioError(
            f"you are {peer}: use your own subagents instead of asking yourself"
        )
    depth = parent["depth"] + 1 if parent else 1
    max_depth = _limit("TRIO_MAX_DEPTH", 2)
    if depth > max_depth:
        raise TrioError(
            f"this chain of asks is {depth - 1} deep, the limit ({max_depth}): "
            f"answer your caller instead of asking {peer}"
        )
    if parent and write and not parent["writes"]:
        raise TrioError(
            "you were asked read-only, so you can't have another agent change files: "
            "use ask, or say in your answer what should change"
        )
    if parent and peer in _callers(conn, parent):
        raise TrioError(
            f"{peer} is already waiting on this chain of asks: "
            "say what you need from it in your answer instead"
        )

    cwd = os.path.realpath(cwd or os.getcwd())
    if not os.path.isdir(cwd):
        raise TrioError(f"cwd {cwd} is not a directory")
    root = store.worktree_root(cwd)
    room = store.room_for(cwd)
    resume = None
    summary = " ".join(str(prompt).split())[:140]
    max_jobs = _limit("TRIO_MAX_JOBS", 4)
    store.prune(conn)
    reap(conn)

    conn.execute("BEGIN IMMEDIATE")
    try:
        if parent and get(conn, parent["id"])["status"] in FINAL:
            raise TrioError(
                f"job j{parent['id']}, which you are working for, has ended: stop here"
            )
        running = conn.execute(f"SELECT COUNT(*) FROM jobs WHERE {ACTIVE}").fetchone()[
            0
        ]
        if running >= max_jobs:
            raise TrioError(
                f"{running} trio jobs are running, the limit ({max_jobs}): wait for one to finish"
            )
        if (
            thread
            and conn.execute(
                f"SELECT 1 FROM jobs WHERE cwd=? AND peer=? AND thread=? AND {ACTIVE}",
                (cwd, peer, thread),
            ).fetchone()
        ):
            raise TrioError(
                f"thread {thread!r} with {peer} is busy: wait for its job first"
            )
        if thread:
            # Read after the busy check: a job closes together with its thread's session.
            row = conn.execute(
                "SELECT session FROM threads WHERE cwd=? AND peer=? AND name=?",
                (cwd, peer, thread),
            ).fetchone()
            resume = row["session"] if row else None
        if write:
            # A checkout inside another shares its lock: a writer at the outer root can reach
            # the inner files too, as with a worktree kept under .claude/worktrees.
            mine = os.path.join(root, "")
            for held in conn.execute(
                "SELECT j.id, j.peer, l.root FROM locks l JOIN jobs j ON j.id=l.job"
            ).fetchall():
                theirs = os.path.join(held["root"], "")
                if mine.startswith(theirs) or theirs.startswith(mine):
                    where = (
                        root
                        if held["root"] == root
                        else f"{held['root']}, which overlaps {root}"
                    )
                    raise TrioError(
                        f"{held['peer']} (job j{held['id']}) is changing files in {where}. Wait for "
                        f"it, ask read-only, or give {peer} a git worktree of its own that is "
                        "outside that folder, and pass it as cwd"
                    )
        job_id = conn.execute(
            "INSERT INTO jobs (peer, caller, parent, depth, cwd, root, room, writes, thread, resume,"
            " model, effort, timeout, status, summary, created)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'queued',?,?)",
            (
                peer,
                caller,
                parent["id"] if parent else None,
                depth,
                cwd,
                root,
                room,
                int(bool(write)),
                thread or None,
                resume,
                model or None,
                effort or None,
                _limit("TRIO_JOB_TIMEOUT", 1800),
                summary,
                time.time(),
            ),
        ).lastrowid
        if write:
            conn.execute("INSERT INTO locks (root, job) VALUES (?,?)", (root, job_id))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise

    mode = "write" if write else "read"
    try:
        store.post(
            conn,
            room,
            "trio",
            f"j{job_id} {caller} asked {peer} ({mode}) in {root}: {summary}",
            kind="job",
        )
        folder = store.job_dir(job_id)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "prompt.txt").write_text(str(prompt), encoding="utf-8")
        with open(folder / "runner.log", "ab") as log:
            runner = subprocess.Popen(
                [sys.executable, ENTRY, "_run", str(job_id)],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )
    except (OSError, sqlite3.Error) as exc:
        finalize(conn, job_id, "failed", error=f"could not start the job: {exc}")
        raise TrioError(f"could not start the job: {exc}") from exc
    conn.execute(
        "UPDATE jobs SET pid=? WHERE id=? AND pid IS NULL", (runner.pid, job_id)
    )
    threading.Thread(target=runner.wait, daemon=True).start()
    return get(conn, job_id)


def _exited(proc: subprocess.Popen) -> bool:
    """Whether the peer has exited, without reaping it: while it stays a zombie, its number
    (which is its session's too) can't go to another process."""
    try:
        return (
            os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            is not None
        )
    except ChildProcessError:
        return True


def run(job_id: int) -> int:
    """The runner: run the peer for one queued job and record how it ended."""
    state = {"cancel": False}

    def on_term(_sig, _frame):
        state["cancel"] = True

    signal.signal(signal.SIGTERM, on_term)
    conn = store.connect()
    # The claim fails for a job that was cancelled while it was queued, and for one whose
    # parent was stopped meanwhile. That one is closed here, before any peer starts.
    claimed = conn.execute(
        "UPDATE jobs SET status='running', pid=?, started=? WHERE id=? AND status='queued'"
        " AND NOT EXISTS (SELECT 1 FROM jobs p WHERE p.id=jobs.parent"
        " AND p.status IN ('cancelled','failed'))",
        (os.getpid(), time.time(), job_id),
    )
    if claimed.rowcount == 0:
        finalize(conn, job_id, "cancelled", queued_only=True)
        return 1
    job = get(conn, job_id)
    folder = store.job_dir(job_id)
    prompt = peers.wrap(job, (folder / "prompt.txt").read_text(encoding="utf-8"))
    wrapped = folder / "prompt.wrapped.txt"
    wrapped.write_text(prompt, encoding="utf-8")
    argv, stdin_text = peers.build(
        job, peers.roster().get(job["peer"], {}), prompt, str(wrapped)
    )
    env = dict(os.environ, TRIO_JOB=str(job_id))
    timed_out = False
    if state["cancel"]:
        finalize(conn, job_id, "cancelled")
        return 1
    try:
        with (
            open(folder / "stdout.log", "wb") as out,
            open(folder / "stderr.log", "wb") as err,
        ):
            proc = subprocess.Popen(
                ["/bin/sh", "-c", GATE, "trio-gate", *argv],
                cwd=job["cwd"],
                env=env,
                stdin=subprocess.PIPE,
                stdout=out,
                stderr=err,
                start_new_session=True,
            )
            try:
                conn.execute(
                    "UPDATE jobs SET child_pid=? WHERE id=?", (proc.pid, job_id)
                )
            except BaseException:
                proc.stdin.close()  # the gate stays shut
                proc.wait()
                raise
            if state["cancel"]:
                proc.stdin.close()  # cancelled while the peer was being recorded: never open
            else:
                opener = threading.Thread(
                    target=_feed, args=(proc, "go\n" + (stdin_text or "")), daemon=True
                )
                opener.start()
            deadline = time.monotonic() + job["timeout"]
            while not _exited(proc):
                if state["cancel"] or time.monotonic() > deadline:
                    timed_out = not state["cancel"]
                    _signal_all(_session_pids(proc.pid), signal.SIGTERM)
                    limit = time.monotonic() + 5
                    while not _exited(proc) and time.monotonic() < limit:
                        time.sleep(0.1)
                    break
                time.sleep(0.1)
            # Also after a normal exit: what the peer left running must not outlive the lock.
            _clear_session(proc.pid, 2)
            code = proc.wait()
    except OSError as exc:
        finalize(conn, job_id, "failed", error=f"could not run {argv[0]}: {exc}")
        return 1
    # Close the job before its children: once it is closed no new child can start under it.
    if state["cancel"]:
        finalize(conn, job_id, "cancelled", session=_resumed_session(job, folder))
        _cancel_children(conn, job_id)
        return 1
    if timed_out:
        finalize(
            conn,
            job_id,
            "failed",
            session=_resumed_session(job, folder),
            error=f"timed out after {int(job['timeout'])}s",
        )
        _cancel_children(conn, job_id)
        return 1
    stdout = (folder / "stdout.log").read_text(encoding="utf-8", errors="replace")
    stderr = (folder / "stderr.log").read_text(encoding="utf-8", errors="replace")
    result = peers.parse(job["peer"], stdout, stderr, code)
    if (
        job["resume"]
        and result["error"]
        and peers.session_lost(job["peer"], result["error"])
    ):
        # The harness no longer has the session this thread resumed. Forget it, so the next
        # ask on the thread starts fresh instead of failing the same way every time.
        conn.execute(
            "DELETE FROM threads WHERE cwd=? AND peer=? AND name=? AND session=?",
            (job["cwd"], job["peer"], job["thread"], job["resume"]),
        )
        result["session"] = None
        result["error"] += (
            f"\ntrio forgot the saved session of thread {job['thread']!r}, which {job['peer']} no"
            " longer has. Ask again to start the thread fresh: the peer won't remember the earlier turns."
        )
    if result["answer"]:
        (folder / "answer.md").write_text(result["answer"], encoding="utf-8")
    status = "failed" if result["error"] else "done"
    finalize(conn, job_id, status, result["answer"], result["session"], result["error"])
    if status == "failed":
        _cancel_children(conn, job_id)
    return 0 if status == "done" else 1


def _resumed_session(job, folder: Path) -> str | None:
    """The session a job that continued a thread was in when it was cut short. A codex write
    forks the thread's session into a new one, which holds what the job already did, so the
    thread goes on from there. None for a job that began a thread: it stays as it was."""
    if not job["resume"]:
        return None
    try:
        stdout = (folder / "stdout.log").read_text(encoding="utf-8", errors="replace")
        return peers.parse(job["peer"], stdout, "", 1)["session"]
    # A log cut off mid-line, or anything else wrong in it, must not keep the job from closing.
    except Exception:  # noqa: BLE001
        return None


def _feed(proc: subprocess.Popen, text: str) -> None:
    try:
        proc.stdin.write(text.encode("utf-8"))
        proc.stdin.close()
    except (BrokenPipeError, OSError):
        pass


def wait(conn, job_id: int, seconds: float, stop: threading.Event | None = None):
    """Block until the job ends, the time is up or stop is set; return the job as it is then."""
    deadline = time.monotonic() + max(0.0, seconds)
    while True:
        job = get(conn, job_id)
        if job is None:
            raise TrioError(f"there is no job j{job_id}")
        if job["status"] in FINAL:
            return job
        if time.monotonic() >= deadline or (stop is not None and stop.is_set()):
            return job
        if not _runner_alive(job):
            reap(conn)
        if stop is None:
            time.sleep(0.2)
        else:
            stop.wait(0.2)  # wakes at once when the call is cancelled


def cancel(conn, job_id: int):
    """Stop a job, and the jobs it started, before returning."""
    job = get(conn, job_id)
    if job is None:
        raise TrioError(f"there is no job j{job_id}")
    # A queued job has no peer yet: close it here, and its runner finds nothing to claim.
    if job["status"] not in FINAL and not finalize(
        conn, job_id, "cancelled", queued_only=True
    ):
        job = get(conn, job_id)  # it started meanwhile
        if job["status"] not in FINAL and _runner_alive(job):
            _signal_all([job["pid"]], signal.SIGTERM)
            job = wait(conn, job_id, 15)
            if job["status"] not in FINAL and _runner_alive(job):
                _signal_all([job["pid"]], signal.SIGKILL)  # it is stuck: clean up here
        job = get(conn, job_id)  # as it is now, with the peer its runner recorded
        if job["status"] not in FINAL:
            _stop_orphans(job)
            finalize(
                conn,
                job_id,
                "cancelled",
                session=_resumed_session(job, store.job_dir(job_id)),
            )
    job = get(conn, job_id)
    if job["status"] != "done":
        _cancel_children(conn, job_id)
    return job


def wait_message(conn, room: str, after: int, seconds: float, stop=None) -> None:
    deadline = time.monotonic() + max(0.0, seconds)
    while store.last_id(conn, room) <= after:
        if time.monotonic() >= deadline or (stop is not None and stop.is_set()):
            return
        time.sleep(0.3)
