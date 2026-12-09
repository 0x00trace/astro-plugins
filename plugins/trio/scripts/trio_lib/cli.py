"""The trio command: the same tools as the MCP server, for a shell or a script."""

import argparse
import os
import signal
import sys

from . import install, jobs, mcp, render, store, version


def _prompt(words: list[str]) -> str:
    text = " ".join(words)
    return sys.stdin.read() if text == "-" else text


def _me(args) -> str:
    return args.me or os.environ.get("TRIO_AS") or "user"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="trio", description="One pipe between Claude Code, Codex and Antigravity."
    )
    parser.add_argument("--version", action="version", version=version())
    sub = parser.add_subparsers(dest="cmd", required=True)

    def add(name, help_text, me=False):
        p = sub.add_parser(name, help=help_text)
        if me:
            p.add_argument(
                "--as", dest="me", help="who is speaking (default: $TRIO_AS or user)"
            )
        return p

    p = add("mcp", "run the MCP server on stdio")
    p.add_argument(
        "--as", dest="me", required=True, help="the harness this server runs in"
    )
    p.add_argument(
        "--max-wait",
        type=int,
        default=50,
        help="longest a tool call may block, in seconds",
    )

    for name, text in (
        ("ask", "ask a peer a question, read-only, and print its answer"),
        ("assign", "hand a peer a task that changes files, and print its answer"),
    ):
        p = add(name, text, me=True)
        p.add_argument("peer")
        p.add_argument("prompt", nargs="+", help="the task, or - to read it from stdin")
        p.add_argument("--cwd")
        p.add_argument("--thread", help="continue the conversation of this name")
        p.add_argument("--model")
        p.add_argument("--effort")
        p.add_argument(
            "--wait", type=float, help="seconds to wait (default: until it ends)"
        )

    p = add("wait", "wait for a job and print its answer")
    p.add_argument("job")
    p.add_argument("--wait", type=float)

    p = add("cancel", "stop a job")
    p.add_argument("job")

    p = add("jobs", "list jobs")
    p.add_argument("--all", action="store_true", help="include finished jobs")

    p = add("post", "put a message on the repository's board", me=True)
    p.add_argument("text", nargs="+")
    p.add_argument("--to", default="all")
    p.add_argument("--cwd")

    p = add("read", "read the repository's board")
    p.add_argument("--after", type=int)
    p.add_argument("--wait", type=float, default=0)
    p.add_argument("--cwd")

    add("peers", "who the agents are and the rules", me=True)
    add("install", "register trio with every harness that is installed")
    add("uninstall", "remove trio from the harnesses")
    add("doctor", "check that each harness is installed and has trio")
    p = sub.add_parser("_run")
    p.add_argument("job", type=int)

    args = parser.parse_args(argv)
    try:
        return _run(args)
    except jobs.TrioError as exc:
        print(f"trio: {exc}", file=sys.stderr)
        return 2


def _run(args) -> int:
    if args.cmd == "mcp":
        return mcp.serve(args.me, args.max_wait)
    if args.cmd == "_run":
        return jobs.run(args.job)
    if args.cmd in ("install", "uninstall", "doctor"):
        return getattr(install, args.cmd)()

    conn = store.connect()
    forever = 10**9
    if args.cmd in ("ask", "assign"):
        job = jobs.start(
            conn,
            args.peer,
            _prompt(args.prompt),
            caller=_me(args),
            cwd=args.cwd,
            write=args.cmd == "assign",
            thread=args.thread,
            model=args.model,
            effort=args.effort,
        )
        # Ctrl-C, a hangup or a kill ends this command before it has shown the job's id, so
        # stop the job too instead of leaving it to run unattended.
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, _interrupt)
        try:
            return _show(
                jobs.wait(conn, job["id"], forever if args.wait is None else args.wait)
            )
        except KeyboardInterrupt:
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            print(render.job_text(jobs.cancel(conn, job["id"]))[0], file=sys.stderr)
            return 130
    if args.cmd == "wait":
        job_id = jobs.parse_id(args.job)
        return _show(
            jobs.wait(conn, job_id, forever if args.wait is None else args.wait)
        )
    if args.cmd == "cancel":
        print(render.job_text(jobs.cancel(conn, jobs.parse_id(args.job)))[0])
        return 0
    if args.cmd == "jobs":
        jobs.reap(conn)
        where = "" if args.all else f"WHERE {jobs.ACTIVE}"
        print(
            render.jobs_text(
                conn.execute(f"SELECT * FROM jobs {where} ORDER BY id").fetchall()
            )
        )
        return 0
    if args.cmd == "peers":
        print(render.peers_text(conn, _me(args)))
        return 0
    room = store.room_for(os.path.realpath(args.cwd or os.getcwd()))
    if args.cmd == "post":
        mid = store.post(conn, room, _me(args), " ".join(args.text), to=args.to)
        print(f"Posted #{mid} on the board for {room}.")
        return 0
    if args.cmd == "read":
        if args.after is not None:
            jobs.wait_message(conn, room, args.after, args.wait)
        print(render.board_text(store.read(conn, room, args.after), room))
        return 0
    return 2


def _interrupt(_sig, _frame):
    raise KeyboardInterrupt


def _show(job) -> int:
    text, is_error = render.job_text(job)
    print(text, file=sys.stderr if is_error else sys.stdout)
    if job["status"] == "done":
        return 0
    return 1 if job["status"] in jobs.FINAL else 3
