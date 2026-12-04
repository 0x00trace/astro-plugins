"""A stand-in for codex, claude and agy: prints what each prints, and obeys words in the prompt.

SLEEP=<seconds> waits first, FAIL exits 1 with no answer, TOUCH=<path> makes a file,
HELPER=<path> leaves a child that ignores SIGTERM and makes a file 4 seconds later, and
NEST=<peer> asks that peer through the trio command (ASSIGN makes it an assign, and NOENV
hides TRIO_JOB from it first; $FAKE_NESTED replaces the nested prompt). Told to resume a
session whose id starts with "gone", it fails the way the real CLI does for a missing session.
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
session = resumed or f"{kind}-session-1"

with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
    record = {"kind": kind, "argv": argv, "prompt": prompt, "cwd": os.getcwd(), "job": os.environ.get("TRIO_JOB")}
    log.write(json.dumps(record) + "\n")

if resumed and resumed.startswith("gone"):
    if kind == "codex":
        print(f"Error: thread/resume: thread/resume failed: no rollout found for thread id {resumed} (code -32600)", file=sys.stderr)
    elif kind == "claude":
        print(f"No conversation found with session ID: {resumed}")
    else:
        missing = f'conversation "{resumed}" not found'
        print(f"error: {missing}", file=sys.stderr)
        print(json.dumps({"conversation_id": resumed, "status": "ERROR", "response": "", "error": missing}))
    sys.exit(1)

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
if "FAIL" in prompt:
    print("boom", file=sys.stderr)
    sys.exit(1)

answer = f"{kind} got: {prompt.strip().splitlines()[-1]}" + (" (resumed)" if resumed else "")
found = re.search(r"NEST=(\w+)", prompt)
if found:
    env = dict(os.environ)
    if "NOENV" in prompt:
        env.pop("TRIO_JOB", None)
    run = subprocess.run(
        [sys.executable, os.environ["TRIO_ENTRY"], "assign" if "ASSIGN" in prompt else "ask",
         found.group(1), os.environ.get("FAKE_NESTED", "nested question"), "--as", kind],
        capture_output=True, text=True, env=env, check=False,
    )
    answer = f"nested rc={run.returncode}: {(run.stdout + run.stderr).strip()}"

if kind == "codex":
    print(json.dumps({"type": "thread.started", "thread_id": session}))
    print(json.dumps({"type": "item.completed", "item": {"type": "error", "message": "a hook warning"}}))
    print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "working"}}))
    print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": answer}}))
    print(json.dumps({"type": "turn.completed", "usage": {}}))
elif kind == "claude":
    print(json.dumps({"type": "result", "result": answer, "session_id": session, "is_error": False}))
else:
    print(json.dumps({"conversation_id": session, "status": "SUCCESS", "response": answer + "\n"}))
