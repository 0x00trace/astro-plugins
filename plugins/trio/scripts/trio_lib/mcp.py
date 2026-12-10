"""The MCP server: trio's tools over stdio, one newline-delimited JSON-RPC message per line."""

import json
import os
import signal
import sys
import threading

from . import jobs, peers, render, store, version

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")


class Server:
    def __init__(self, me: str, max_wait: int, out=None):
        self.me = me
        self.max_wait = max_wait
        self.out = out or sys.stdout.buffer
        self.write_lock = threading.Lock()
        self.stops: dict = {}
        self.workers: set = set()
        self.quitting = False

    # --- protocol ---

    def send(self, message: dict) -> None:
        data = (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")
        with self.write_lock:
            self.out.write(data)
            self.out.flush()

    def quit(self, _sig=None, _frame=None) -> None:
        """Signal handler: end serve() once, and ignore the signals a harness sends after."""
        if not self.quitting:
            self.quitting = True
            raise KeyboardInterrupt

    def serve(self, inp=None) -> None:
        try:
            for raw in inp or sys.stdin.buffer:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    message = json.loads(raw)
                except ValueError:
                    self.send(
                        {
                            "jsonrpc": "2.0",
                            "id": None,
                            "error": {"code": -32700, "message": "parse error"},
                        }
                    )
                    continue
                for one in message if isinstance(message, list) else [message]:
                    if isinstance(one, dict):
                        self.dispatch(one)
        except KeyboardInterrupt:
            pass  # told to stop by a signal: the same as a closed connection
        self.quitting = True
        # The client is gone, and the calls still waiting can't deliver their result. Stop
        # them: an ask or assign whose job id never reached the caller must not run on.
        for stop in list(self.stops.values()):
            stop.set()
        for worker in list(self.workers):
            worker.join(timeout=30)

    def dispatch(self, message: dict) -> None:
        method, rid, params = (
            message.get("method"),
            message.get("id"),
            message.get("params") or {},
        )
        if method is None:
            return
        if method == "tools/call":
            stop = threading.Event()
            self.stops[rid] = stop
            worker = threading.Thread(
                target=self.call, args=(rid, params, stop), daemon=True
            )
            self.workers.add(worker)
            worker.start()
            return
        if method == "notifications/cancelled":
            stop = self.stops.get(params.get("requestId"))
            if stop:
                stop.set()
            return
        if rid is None:
            return
        if method == "initialize":
            asked = params.get("protocolVersion")
            result = {
                "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "trio", "version": version()},
                "instructions": self.instructions(),
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": self.tools()}
        else:
            self.send(
                {
                    "jsonrpc": "2.0",
                    "id": rid,
                    "error": {"code": -32601, "message": f"no method {method}"},
                }
            )
            return
        self.send({"jsonrpc": "2.0", "id": rid, "result": result})

    def call(self, rid, params: dict, stop: threading.Event) -> None:
        name, args = params.get("name"), params.get("arguments") or {}
        handler = getattr(self, f"tool_{name}", None) if isinstance(name, str) else None
        conn = None
        try:
            if handler is None:
                raise jobs.TrioError(f"trio has no tool named {name!r}")
            conn = store.connect()
            text, is_error = handler(conn, args, stop)
        except jobs.TrioError as exc:
            text, is_error = str(exc), True
        except Exception as exc:  # noqa: BLE001 - a tool error must reach the agent, not kill the server
            text, is_error = (
                f"trio failed inside {name}: {type(exc).__name__}: {exc}",
                True,
            )
        finally:
            if conn is not None:
                conn.close()
            self.stops.pop(rid, None)
            self.workers.discard(threading.current_thread())
        try:
            self.send(
                {
                    "jsonrpc": "2.0",
                    "id": rid,
                    "result": {
                        "content": [{"type": "text", "text": text}],
                        "isError": is_error,
                    },
                }
            )
        except (OSError, ValueError):
            pass  # the client closed the pipe

    # --- what the agent is told ---

    def others(self) -> list[str]:
        return [name for name in peers.roster() if name != self.me]

    def instructions(self) -> str:
        names = " and ".join(self.others())
        return (
            f"trio links this session to the user's other coding agents on this machine: {names}. "
            "ask puts a question to one of them and returns its answer, assign hands one a task "
            "that changes files, and post and read are a message board that the agents working "
            "in the same repository share. Call peers before your first ask: it says what each "
            "agent is best handed, and the rules that keep the agents out of each other's way."
        )

    def tools(self) -> list[dict]:
        others = self.others()
        names = ", ".join(others)
        cwd = {
            "type": "string",
            "description": (
                "Absolute path of the directory this is about: your own working directory now, "
                "which is not always the one this session started in."
            ),
        }
        waiting = {
            "type": "integer",
            "description": f"Seconds to wait before returning, at most {self.max_wait} (the default).",
        }
        task = {
            "peer": {"type": "string", "enum": others, "description": "Who gets it."},
            "prompt": {"type": "string", "description": "The whole task or question."},
            "cwd": cwd,
            "thread": {
                "type": "string",
                "description": (
                    "A name for this conversation. Use the same peer, thread and cwd again and "
                    "the peer continues with what it already knows."
                ),
            },
            "model": {
                "type": "string",
                "description": "A model other than the peer's default.",
            },
            "effort": {
                "type": "string",
                "description": "Reasoning effort: low, medium, high or xhigh.",
            },
            "wait_seconds": {
                **waiting,
                "description": waiting["description"]
                + " 0 returns the job id at once, to run two peers at the same time.",
            },
        }
        read_only = {"readOnlyHint": True}
        return [
            {
                "name": "peers",
                "annotations": read_only,
                "description": (
                    f"Who the other coding agents on this machine are ({names}), what to hand each, "
                    "the rules for working together, and what is running now. Call it before your first ask."
                ),
                "inputSchema": {"type": "object", "properties": {}},
            },
            {
                "name": "ask",
                "annotations": {
                    "title": "Ask a peer (read-only)",
                    "readOnlyHint": True,
                    "openWorldHint": True,
                },
                "description": (
                    f"Ask another coding agent ({names}) a question or for a review, research or a "
                    "diagnosis, and get its answer. It runs headless and read-only in cwd with its own "
                    "tools, and sees none of this conversation, so make the prompt complete: the goal, "
                    "the paths, what you know, what to send back. Returns the answer, or a job id when "
                    "it is still running after wait_seconds: then call wait."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": task,
                    "required": ["peer", "prompt", "cwd"],
                },
            },
            {
                "name": "assign",
                "annotations": {
                    "title": "Assign a peer work that changes files",
                    "readOnlyHint": False,
                    "openWorldHint": True,
                },
                "description": (
                    f"Hand another coding agent ({names}) a task that changes files in cwd. Like ask, "
                    "but the peer may write, with the permissions the user gave that agent. The job "
                    "holds the lock on its git worktree until it ends, so stay out of that checkout "
                    "meanwhile, and a second assign there is refused: give each writer its own git "
                    "worktree to run two at once. Check the result yourself when the job ends."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": task,
                    "required": ["peer", "prompt", "cwd"],
                },
            },
            {
                "name": "wait",
                "annotations": read_only,
                "description": "Wait for a job that ask or assign left running, and get its answer when it ends.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "job": {
                            "type": "string",
                            "description": "The job id, like j12.",
                        },
                        "wait_seconds": waiting,
                    },
                    "required": ["job"],
                },
            },
            {
                "name": "cancel",
                "annotations": {"readOnlyHint": False, "destructiveHint": True},
                "description": "Stop a running job and free its write lock.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "job": {
                            "type": "string",
                            "description": "The job id, like j12.",
                        }
                    },
                    "required": ["job"],
                },
            },
            {
                "name": "post",
                "annotations": {"readOnlyHint": False, "destructiveHint": False},
                "description": (
                    "Put a message on the repository's board for the other agents and sessions working "
                    "in it: what you are changing, a finding, a question, a handoff."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "to": {
                            "type": "string",
                            "enum": ["all", *peers.roster()],
                            "description": "Who it is for. Default all.",
                        },
                        "cwd": cwd,
                    },
                    "required": ["text", "cwd"],
                },
            },
            {
                "name": "read",
                "annotations": read_only,
                "description": (
                    "Read the repository's board: messages from the other agents, and a line for each "
                    "ask that started or ended. With after and wait_seconds it waits for a newer message."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "after": {
                            "type": "integer",
                            "description": "Only messages with an id above this one.",
                        },
                        "wait_seconds": {
                            "type": "integer",
                            "description": f"With after: wait up to this long (at most {self.max_wait}) for a newer message.",
                        },
                        "cwd": cwd,
                    },
                    "required": ["cwd"],
                },
            },
        ]

    # --- tools ---

    def _wait(self, args: dict, default: int | None = None) -> int:
        value = args.get("wait_seconds", self.max_wait if default is None else default)
        try:
            return max(0, min(int(value), self.max_wait))
        except (TypeError, ValueError):
            return self.max_wait

    def _cwd(self, args: dict) -> str:
        """The caller's directory. Never this server's own: a harness starts the server once,
        and the session may since have moved to another checkout, such as a git worktree."""
        cwd = args.get("cwd")
        if not isinstance(cwd, str) or not os.path.isabs(cwd):
            raise jobs.TrioError(
                "pass cwd: the absolute path of the directory you are working in"
            )
        return os.path.realpath(cwd)

    def _room(self, args: dict) -> str:
        return store.room_for(self._cwd(args))

    def _sender(self, conn) -> str:
        job = jobs.calling_job(conn)
        return f"{self.me} (j{job['id']})" if job else self.me

    def tool_peers(self, conn, args, stop):
        return render.peers_text(conn, self.me), False

    def _start(self, conn, args, stop, write):
        if stop.is_set():
            raise jobs.TrioError("cancelled before it started")
        job = jobs.start(
            conn,
            args.get("peer"),
            args.get("prompt"),
            caller=self.me,
            cwd=self._cwd(args),
            write=write,
            thread=args.get("thread"),
            model=args.get("model"),
            effort=args.get("effort"),
        )
        job = jobs.wait(conn, job["id"], self._wait(args), stop)
        if stop.is_set() and job["status"] not in jobs.FINAL:
            # The caller gave up before it learned the job's id: nobody could wait for it or
            # stop it, so it must not run on.
            job = jobs.cancel(conn, job["id"])
        return render.job_text(job)

    def tool_ask(self, conn, args, stop):
        return self._start(conn, args, stop, False)

    def tool_assign(self, conn, args, stop):
        return self._start(conn, args, stop, True)

    def tool_wait(self, conn, args, stop):
        return render.job_text(
            jobs.wait(conn, jobs.parse_id(args.get("job")), self._wait(args), stop)
        )

    def tool_cancel(self, conn, args, stop):
        text, _ = render.job_text(jobs.cancel(conn, jobs.parse_id(args.get("job"))))
        return text, False

    def tool_post(self, conn, args, stop):
        text = str(args.get("text") or "").strip()
        if not text:
            raise jobs.TrioError("the message is empty")
        room = self._room(args)
        mid = store.post(
            conn, room, self._sender(conn), text, to=args.get("to") or "all"
        )
        return f"Posted #{mid} on the board for {room}.", False

    def tool_read(self, conn, args, stop):
        room = self._room(args)
        after = args.get("after")
        if after is not None:
            after = int(after)
            jobs.wait_message(conn, room, after, self._wait(args, 0), stop)
        return render.board_text(store.read(conn, room, after), room), False


def serve(me: str, max_wait: int) -> int:
    conn = store.connect()
    store.prune(conn)
    conn.close()
    server = Server(me, max_wait)
    # A harness may stop its MCP servers with a signal instead of closing the pipe.
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, server.quit)
    server.serve()
    return 0
