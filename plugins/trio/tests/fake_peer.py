"""A stand-in for codex, claude and agy: prints what each prints, and obeys words in the prompt.

SLEEP=<seconds> waits first, FAIL exits 1 with no answer, TOUCH=<path> makes a file,
HELPER=<path> leaves a child that ignores SIGTERM and makes a file 4 seconds later, and
NEST=<peer> asks that peer through the trio command (ASSIGN makes it an assign, and NOENV
hides TRIO_JOB from it first; $FAKE_NESTED replaces the nested prompt). Told to resume a
session whose id starts with "gone", it fails the way the real CLI does for a missing session.
WRITE=<path> makes a file unless codex's sandbox is read-only. Like codex 0.174, the fake codex
resumes a session under the sandbox it last ran with unless -c sandbox_mode names one, while a
fork (a new session id) takes the sandbox from the config.
"""

import json
import os
import re
import subprocess
import sys
import time

kind, argv = sys.argv[1], sys.argv[2:]
prompt = argv[argv.index("-p") + 1] if kind == "agy" else sys.stdin.read()
flag = {"codex": "resume", "claude": "--resume", "agy": "--conversation"}[kind]
resumed = argv[argv.index(flag) + 1] if flag in argv else None
forked = kind == "codex" and argv[1:2] == ["fork"]
if forked:
    resumed = argv[2]
session = (
    f"{resumed}-fork{time.time_ns()}" if forked else resumed or f"{kind}-session-1"
)

with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
    record = {
        "kind": kind,
        "argv": argv,
        "prompt": prompt,
        "cwd": os.getcwd(),
        "job": os.environ.get("TRIO_JOB"),
    }
    log.write(json.dumps(record) + "\n")

sandbox = None
if kind == "codex":
    saved_path = os.environ["FAKE_LOG"] + ".sandboxes.json"
    try:
        with open(saved_path, encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        saved = {}
    found = re.search(r'sandbox_mode="([^"]+)"', " ".join(argv))
    if found:
        sandbox = found.group(1)
    else:
        sandbox = (
            "from-config"
            if forked or not resumed
            else saved.get(resumed, "from-config")
        )
    saved[session] = sandbox
    with open(saved_path, "w", encoding="utf-8") as f:
        json.dump(saved, f)

if resumed and resumed.startswith("gone"):
    if kind == "codex":
        verb = "fork" if forked else "resume"
        print(
            f"Error: thread/{verb}: thread/{verb} failed: no rollout found for thread id {resumed} (code -32600)",
            file=sys.stderr,
        )
    elif kind == "claude":
        print(f"No conversation found with session ID: {resumed}")
    else:
        missing = f'conversation "{resumed}" not found'
        print(f"error: {missing}", file=sys.stderr)
        print(
            json.dumps(
                {
                    "conversation_id": resumed,
                    "status": "ERROR",
                    "response": "",
                    "error": missing,
                }
            )
        )
    sys.exit(1)

if kind == "codex":
    # Like the real CLI, name the session first, before any work.
    print(json.dumps({"type": "thread.started", "thread_id": session}), flush=True)

found = re.search(r"HELPER=(\S+)", prompt)
if found:
    helper = "import signal,sys,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(4); open(sys.argv[1], 'w').close()"
    subprocess.Popen([sys.executable, "-c", helper, found.group(1)])
found = re.search(r"SLEEP=([\d.]+)", prompt)
if found:
    time.sleep(float(found.group(1)))
found = re.search(r"TOUCH=(\S+)", prompt)
if found:
    open(found.group(1), "w", encoding="utf-8").close()
found = re.search(r"WRITE=(\S+)", prompt)
write_error = None
if found:
    if sandbox == "read-only":
        write_error = f"cannot write {found.group(1)}: Read-only file system"
    else:
        open(found.group(1), "w", encoding="utf-8").close()
if "FAIL" in prompt:
    print("boom", file=sys.stderr)
    sys.exit(1)

answer = f"{kind} got: {prompt.strip().splitlines()[-1]}" + (
    " (forked)" if forked else " (resumed)" if resumed else ""
)
if write_error:
    answer = write_error
found = re.search(r"NEST=(\w+)", prompt)
if found:
    env = dict(os.environ)
    if "NOENV" in prompt:
        env.pop("TRIO_JOB", None)
    run = subprocess.run(
        [
            sys.executable,
            os.environ["TRIO_ENTRY"],
            "assign" if "ASSIGN" in prompt else "ask",
            found.group(1),
            os.environ.get("FAKE_NESTED", "nested question"),
            "--as",
            kind,
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    answer = f"nested rc={run.returncode}: {(run.stdout + run.stderr).strip()}"

if kind == "codex":
    print(
        json.dumps(
            {
                "type": "item.completed",
                "item": {"type": "error", "message": "a hook warning"},
            }
        )
    )
    print(
        json.dumps(
            {
                "type": "item.completed",
                "item": {"type": "agent_message", "text": "working"},
            }
        )
    )
    print(
        json.dumps(
            {
                "type": "item.completed",
                "item": {"type": "agent_message", "text": answer},
            }
        )
    )
    print(json.dumps({"type": "turn.completed", "usage": {}}))
elif kind == "claude":
    print(
        json.dumps(
            {
                "type": "result",
                "result": answer,
                "session_id": session,
                "is_error": False,
            }
        )
    )
else:
    print(
        json.dumps(
            {"conversation_id": session, "status": "SUCCESS", "response": answer + "\n"}
        )
    )
