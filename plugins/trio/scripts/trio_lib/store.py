"""State shared by every trio process: one SQLite file, and a folder per job."""

import os
import shutil
import sqlite3
import subprocess
import time
from pathlib import Path

KEEP_DAYS = 30

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  peer TEXT NOT NULL, caller TEXT NOT NULL, parent INTEGER, depth INTEGER NOT NULL,
  cwd TEXT NOT NULL, root TEXT NOT NULL, room TEXT NOT NULL,
  writes INTEGER NOT NULL, thread TEXT, resume TEXT, model TEXT, effort TEXT,
  timeout REAL NOT NULL, status TEXT NOT NULL, pid INTEGER, child_pid INTEGER,
  session TEXT, answer TEXT, error TEXT, summary TEXT NOT NULL,
  created REAL NOT NULL, started REAL, ended REAL
);
CREATE TABLE IF NOT EXISTS locks (root TEXT PRIMARY KEY, job INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS threads (
  cwd TEXT NOT NULL, peer TEXT NOT NULL, name TEXT NOT NULL,
  session TEXT NOT NULL, updated REAL NOT NULL,
  PRIMARY KEY (cwd, peer, name)
);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  room TEXT NOT NULL, sender TEXT NOT NULL, recipient TEXT NOT NULL,
  kind TEXT NOT NULL, text TEXT NOT NULL, ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_room ON messages (room, id);
"""


def home() -> Path:
    if os.environ.get("TRIO_HOME"):
        return Path(os.environ["TRIO_HOME"])
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return Path(base) / "trio"


def job_dir(job_id: int) -> Path:
    return home() / "jobs" / str(job_id)


def connect() -> sqlite3.Connection:
    # Prompts and answers can quote private code: keep the folder to its owner.
    home().mkdir(parents=True, exist_ok=True, mode=0o700)
    if home().stat().st_mode & 0o077:
        os.chmod(home(), 0o700)
    conn = sqlite3.connect(home() / "trio.db", timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def _git(cwd: str, *args: str) -> str | None:
    try:
        run = subprocess.run(
            ["git", "-C", cwd, *args],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = run.stdout.strip()
    return out if run.returncode == 0 and out else None


def worktree_root(cwd: str) -> str:
    """The checkout a writer in cwd would change: its git worktree, or cwd outside a repo."""
    top = _git(cwd, "rev-parse", "--show-toplevel")
    return os.path.realpath(top) if top else cwd


def git_common_dir(cwd: str) -> str | None:
    """The repository's own .git folder, which every worktree of it shares."""
    common = _git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return os.path.realpath(common) if common else None


def room_for(cwd: str) -> str:
    """The board for cwd: one per repository, shared by all of its worktrees."""
    common = git_common_dir(cwd)
    if not common:
        return cwd
    return os.path.dirname(common) if os.path.basename(common) == ".git" else common


def post(
    conn, room: str, sender: str, text: str, to: str = "all", kind: str = "msg"
) -> int:
    cur = conn.execute(
        "INSERT INTO messages (room, sender, recipient, kind, text, ts) VALUES (?,?,?,?,?,?)",
        (room, sender, to, kind, text, time.time()),
    )
    return cur.lastrowid


def read(
    conn, room: str, after: int | None = None, limit: int = 30
) -> list[sqlite3.Row]:
    """Messages newer than after, oldest first; with no after, the latest ones."""
    if after is None:
        rows = conn.execute(
            "SELECT * FROM messages WHERE room=? ORDER BY id DESC LIMIT ?",
            (room, limit),
        ).fetchall()
        return rows[::-1]
    return conn.execute(
        "SELECT * FROM messages WHERE room=? AND id>? ORDER BY id LIMIT ?",
        (room, after, limit),
    ).fetchall()


def last_id(conn, room: str) -> int:
    row = conn.execute("SELECT MAX(id) FROM messages WHERE room=?", (room,)).fetchone()
    return row[0] or 0


def prune(conn) -> None:
    """Drop finished jobs and messages older than KEEP_DAYS."""
    cutoff = time.time() - KEEP_DAYS * 86400
    old = conn.execute(
        "SELECT id FROM jobs WHERE ended IS NOT NULL AND ended<?", (cutoff,)
    ).fetchall()
    for row in old:
        shutil.rmtree(job_dir(row["id"]), ignore_errors=True)
    conn.execute("DELETE FROM jobs WHERE ended IS NOT NULL AND ended<?", (cutoff,))
    conn.execute("DELETE FROM messages WHERE ts<?", (cutoff,))
