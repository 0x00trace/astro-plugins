#!/usr/bin/env python3
"""Waits until one of an orchestrate run's running subagents ends, so that the orchestrator's
main thread wakes once for each report.

Claude Code wakes the main thread when a subagent ends, with a notification that holds its
report, and again when a script that the main thread started ends. A script that records a
report and starts the next subagent ends with this one, so that its result comes as the next
subagent ends, together with that subagent's notification, and the two take one turn.

The run's state file names the running subagents (state.py start) and the session that runs
them. Each subagent's transcript is <config>/projects/<project>/<session>/subagents/
agent-<id>.jsonl, where <config> is $CLAUDE_CONFIG_DIR or ~/.claude. When the file's session
doesn't hold it, such as when the session id given to state.py init was wrong, the script looks
for it in every session, as agent ids are unique.

It waits for a subagent that ends after it starts. One that had already ended counts only when
none of the others is still working.

A subagent has ended when the .meta.json file beside its transcript says "finished": true, or
when the transcript's last message is its final answer (stop reason end_turn), written after
that file last changed.
Claude Code writes both within a few hundredths of a second of the notification, and rewrites
the .meta.json file without "finished" when SendMessage wakes the subagent again.

Prints one line. Exit codes: 0 when a subagent ended, 1 when none of the run's subagents is
running, 3 when none ended within --timeout seconds, and 2 when it can't wait, such as when it
finds none of their transcripts.

Runs on Python 3.11 with only the standard library.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

STATE = Path(__file__).resolve().parent / "state.py"
# The seconds between looks, the seconds to find a transcript Claude Code hasn't written yet,
# and the default timeout: under the hour that a REPL script's shell call can be given.
INTERVAL = 0.2
# How long to wait after a subagent ends, so that this ends after its report is sent.
SETTLE = 0.15
FIND_TIMEOUT = 60
TIMEOUT = 3300
# How much of a transcript's end to read for its last message, before reading it all.
TAIL = 256 * 1024
# A session or agent id, as it appears in a file name.
ID = re.compile(r"[A-Za-z0-9_-]{1,100}")


def load_state():
    spec = importlib.util.spec_from_file_location("orchestrate_state", STATE)
    module = sys.modules["orchestrate_state"] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


state = load_state()


def projects():
    return (
        Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
        / "projects"
    )


def transcript(root, session, agent):
    """The subagent's transcript, or None: in the run's session when the file names the right
    one, or else in whichever session holds it, as agent ids are unique."""
    if not ID.fullmatch(agent):
        return None
    name = f"agent-{agent}.jsonl"
    if ID.fullmatch(session):
        try:
            folders = sorted(root.iterdir())
        except OSError:
            return None
        for project in folders:
            path = project / session / "subagents" / name
            if path.is_file():
                return path
    return next(
        (p for p in sorted(root.glob(f"*/*/subagents/{name}")) if p.is_file()), None
    )


def seconds(stamp):
    try:
        return datetime.fromisoformat(stamp).timestamp()
    except (TypeError, ValueError):
        return 0.0


def message(line):
    """The type, stop reason and time of a transcript line that is a message, or None."""
    try:
        entry = json.loads(line)
    except ValueError:
        return None
    if not isinstance(entry, dict) or entry.get("type") not in ("user", "assistant"):
        return None
    body = entry.get("message")
    stop = body.get("stop_reason") if isinstance(body, dict) else None
    return entry["type"], stop, seconds(entry.get("timestamp"))


def last_message(path):
    """The transcript's last message, user or assistant, or None."""
    with path.open("rb") as f:
        size = f.seek(0, os.SEEK_END)
        for start in (max(0, size - TAIL), 0):
            f.seek(start)
            lines = f.read(size - start).split(b"\n")
            if start:
                lines = lines[1:]  # The first line may start mid-line.
            for line in reversed(lines):
                found = message(line)
                if found:
                    return found
            if not start:
                break
    return None


def ended(path):
    meta = path.with_name(path.name.removesuffix(".jsonl") + ".meta.json")
    try:
        info = json.loads(meta.read_text(encoding="utf-8"))
        changed = meta.stat().st_mtime
    except (OSError, ValueError):
        info, changed = None, 0.0
    if isinstance(info, dict) and info.get("finished") is True:
        return True
    try:
        last = last_message(path)
    except OSError:
        return False
    return (
        last is not None and last[:2] == ("assistant", "end_turn") and last[2] > changed
    )


def describe(run, agent):
    row = run.find(state.AGENTS, "Agent", agent) or {}
    return f"{agent} ({row.get('Role', '?')} for {row.get('For', '?')})"


def parser():
    p = argparse.ArgumentParser(
        prog="wait.py",
        description="Wait until one of an orchestrate run's running subagents ends.",
    )
    p.add_argument(
        "-C", dest="directory", default=".", help="run as if started in DIRECTORY"
    )
    p.add_argument("name", help="the run's name")
    p.add_argument(
        "--timeout",
        type=float,
        default=TIMEOUT,
        help=f"seconds to wait at most (default {TIMEOUT})",
    )
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        run = state.load(state.main_checkout(Path(args.directory)), args.name)
    except (state.Fail, OSError) as e:
        print(f"wait.py: {e}", file=sys.stderr)
        return 2
    agents = [row["Agent"] for row in run.running()]
    if not agents:
        print(f"wait.py: no subagent of run {args.name} is running")
        return 1
    session = run.run.get("session", "")
    root = projects()
    start = time.monotonic()
    found, looked, before = {}, None, None
    while True:
        now = time.monotonic()
        if looked is None or now - looked >= 2:
            for agent in agents:
                if agent not in found:
                    path = transcript(root, session, agent)
                    if path:
                        found[agent] = path
            looked = now
        done = [agent for agent, path in found.items() if ended(path)]
        if before is None:
            # A subagent that had ended before this wait began, while another still works, has
            # its report on the way already: this wait ends with the next one, so that its result
            # comes with that report instead of on its own.
            before = set(done) if len(done) < len(agents) else set()
        if (
            before
            and set(found) <= before
            and len(found) < len(agents)
            and now - start >= FIND_TIMEOUT
        ):
            before = set()  # the others can't be found, so none of them may end
        done = [agent for agent in done if agent not in before]
        if done:
            # Claude Code sends the report within a few hundredths of a second of these writes.
            # Ending after it lets the report and this result wake the session together.
            time.sleep(SETTLE)
            print("ended: " + ", ".join(describe(run, agent) for agent in done))
            return 0
        if not found and now - start >= FIND_TIMEOUT:
            print(
                f"wait.py: can't find the transcript of {', '.join(agents)}: wait for "
                "their reports instead",
                file=sys.stderr,
            )
            return 2
        if now - start >= args.timeout:
            print(
                f"no subagent ended in {args.timeout / 60:.0f} minutes; running: "
                + ", ".join(describe(run, agent) for agent in agents)
            )
            return 3
        time.sleep(INTERVAL)


if __name__ == "__main__":
    sys.exit(main())
