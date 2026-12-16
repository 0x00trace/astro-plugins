#!/usr/bin/env python3
"""Starts an orchestrate run as a background Claude Code session, with long-run's launch.py.

The run's state file must exist first: the skill makes it with state.py init. This script
writes a plan for long-run at .orchestrate/background/orchestrate-NAME.md in the main
checkout, which git ignores with the rest of .orchestrate, and runs long-run's launch.py on it
with --lean. launch.py starts "claude --bg" with a compaction window of 100k tokens and a /goal
that holds once state.py stop has ended the run. When launch.py's output names the new
session's id, the script adds it to the run's journal.

Exit codes: launch.py's own, so 0 when the run started and its /goal took the condition, 3
when it started without that check, and 1 or 2 when it didn't start. This script returns 2
itself when the run doesn't exist, long-run isn't on or the plan's path is a symlink, and 3
when it hasn't finished in LAUNCH_TIMEOUT seconds, claude plugin list included, or launch.py
fails after its output named the new session. A dry run writes its plan in a temporary folder.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import re
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "scripts" / "state.py"
SKILL = ROOT / "skills" / "orchestrate" / "SKILL.md"
RESUME = SKILL.with_name("resume.md")
LAUNCH = Path("skills") / "start" / "scripts" / "launch.py"
PLANS = "background"
STARTED = re.compile(r"backgrounded\W+([0-9a-f]{6,})")
NO_LONG_RUN = (
    "background runs need the long-run plugin, and it isn't on. Install it or turn it on "
    "with /plugin, or run in this session instead: /orchestrate:orchestrate resume {name}"
)
# The whole start has this long: claude plugin list here, then launch.py, which runs claude
# plugin list and claude --bg, then up to 20 rounds of claude logs and a 2-second pause while it
# waits for the goal to take. The skill's Bash call waits a minute longer.
LAUNCH_TIMEOUT = 300
TIMED_OUT = (
    "launch.py didn't finish in time: background.py waits {seconds} seconds in all. The "
    "session may have started anyway: "
    "check with claude agents."
)
FAILED_AFTER_START = (
    "launch.py failed after the session started, so it runs anyway: check it with "
    "claude agents."
)


def load_state():
    spec = importlib.util.spec_from_file_location("orchestrate_state", STATE)
    module = sys.modules["orchestrate_state"] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


state = load_state()


def plugins(listing=None, timeout=120):
    """The enabled plugins, from claude plugin list --json or from a file holding its output."""
    try:
        if listing:
            text = Path(listing).read_text(encoding="utf-8")
        else:
            done = subprocess.run(
                ["claude", "plugin", "list", "--json"],
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            if done.returncode:
                raise state.Fail(
                    f"claude plugin list failed: {(done.stderr or done.stdout).strip()}"
                )
            text = done.stdout
        entries = json.loads(text)
    except (OSError, subprocess.TimeoutExpired, ValueError) as e:
        raise state.Fail(f"can't list the plugins with claude plugin list: {e}") from e
    if not isinstance(entries, list):
        raise state.Fail("claude plugin list --json didn't print a list")
    return [p for p in entries if isinstance(p, dict) and p.get("enabled")]


def folders(entry):
    """The folders a plugin loads from: its marketplace folder first, then its install."""
    for key in ("readFromFolder", "installPath"):
        if isinstance(entry.get(key), str) and entry[key]:
            yield Path(entry[key])


def find_launch(entries):
    """long-run's launch.py, from the first enabled long-run plugin that has one."""
    for entry in entries:
        if str(entry.get("id", "")).startswith("long-run@"):
            for where in folders(entry):
                if (where / LAUNCH).is_file():
                    return where / LAUNCH
    return None


def keep_ids(entries):
    """The plugins a lean run keeps on beside long-run: this one, which also gives the run the
    Skill tool, and github-tracking, whose track skill the board steps load."""
    keep = []
    for entry in entries:
        id_ = str(entry.get("id", ""))
        mine = any(where.resolve() == ROOT for where in folders(entry))
        if (mine or id_.startswith("github-tracking@")) and id_ not in keep:
            keep.append(id_)
    return keep


def plan_text(name, repo):
    """The plan launch.py starts the run with. Its goal is one paragraph under /goal's limit."""
    script = f"python3 {shlex.quote(str(STATE))} -C {shlex.quote(str(repo))}"
    run_file = repo / state.FOLDER / f"{name}.md"
    goal = (
        f"Orchestrate run {name} has ended: {script} show {name} prints "
        f'"run {name}: stopped", and the last line of the Journal in {run_file}, which '
        f"state.py stop wrote, says why: every issue the run took is merged or needs the "
        f"user, a limit was reached, or a question only the user can answer blocks the rest."
    )
    return f"""# Orchestrate run {name} in the background

This session runs orchestrate run {name} on its own, and nobody watches it. The run's state is
in {run_file}, which state.py keeps. This plan says how to run it here.

# Goal

{goal}

## Steps

1. Before the first step and after each compaction, read the orchestrate skill at {SKILL}
   with the Read tool, and follow it. It is for users only, so the Skill tool can't load it,
   and where it says ${{CLAUDE_PLUGIN_ROOT}}, use {ROOT}; where it says ${{CLAUDE_SESSION_ID}}, use
   "$CLAUDE_CODE_SESSION_ID"; and where it says tools.Agent, call the Agent tool.
2. Pick the run up as the Resume section of {RESUME} says, but skip its step 2: the
   session that started this one handed the run over. Its step 3 here is
   `{script} resume {name} --session "$CLAUDE_CODE_SESSION_ID"`.
3. Work the run as the skill says, with its subagents, model table, checks and merges, and not
   as long-run:worker steps. The state file is the run's journal: write to it only with
   state.py. Right before each subagent starts, author, fix or verifier, run
   `{script} check {name} --role ROLE` and follow the skill's "Run limits" when it doesn't
   exit 0. At exit 1 or 2, start nothing new, let the running subagents finish, and go to
   step 6 with the line check printed as the reason.
4. When an issue needs the user, record the question with
   `{script} issue {name} N needs-user '<question>'` and go on with the others. Don't
   wait for an answer, and don't ask with a tool call that waits.
5. This session may have no SendMessage or ListAgents tool. Without them, use
   `claude agents` to see which sessions run. Where the skill says to send a running
   subagent news or findings, wait for it to report, and give them in the prompt of the next
   subagent you start for that issue. Tell each author in its prompt to fetch and rebase onto
   the default branch before it pushes.
6. When every issue the run took is merged or needs the user, a limit is reached, or only the
   user can unblock the rest, run `{script} stop {name} '<reason>'`, then
   `{script} show {name} --journal 1`, and end your turn. Write nothing to the state
   file after the stop: its last journal line says why the run ended.

## Limits

The limits in the state file's Run section: max, and max-hours, max-tokens and max-prs when
they are set. `{script} check {name} --role ROLE` checks them before each start, as step 3
says. This session's tokens count toward max-tokens.

## Ask the user before

What the skill and the repository's CLAUDE.md say needs the user. Record it as in step 4.

## Journal

- The run's journal is the Journal section of {run_file}. Add nothing here.
"""


def record(repo, name, text):
    """Adds a line to the run's journal; returns state.py's error, if any."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = state.main(["-C", str(repo), "log", name, text])
    return err.getvalue().strip() if code else ""


def write_plan(repo, name, folder):
    """Writes the plan for long-run in folder and returns its path."""
    if folder.is_symlink():
        raise state.Fail(f"{folder} is a symlink; remove it and start again")
    folder.mkdir(exist_ok=True)
    plan = folder / f"orchestrate-{name}.md"
    if plan.is_symlink():
        raise state.Fail(f"{plan} is a symlink; remove it and start again")
    plan.write_text(plan_text(name, repo), encoding="utf-8")
    return plan


def start(command, repo, timeout):
    """Runs launch.py and returns its exit code, None if it took too long, and its output."""
    try:
        done = subprocess.run(
            command,
            cwd=repo,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=max(timeout, 0),
            check=False,
        )
    except subprocess.TimeoutExpired as e:
        output = e.stdout or ""
        if isinstance(output, bytes):
            output = output.decode("utf-8", "replace")
        return None, output
    return done.returncode, done.stdout


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="background.py",
        description="Start an orchestrate run as a background session with long-run.",
    )
    p.add_argument("name", help="the run's name, as state.py init gave it")
    p.add_argument("-C", dest="directory", default=".", help="run as if started here")
    p.add_argument(
        "--model", help="the run's model; the one this session started with by default"
    )
    p.add_argument("--effort", help="the run's effort level")
    p.add_argument(
        "--without-launch-options",
        action="store_true",
        help="start it without this session's launch options, when launch.py can't read them",
    )
    p.add_argument("--dry-run", action="store_true", help="show the options only")
    p.add_argument(
        "--launch",
        type=Path,
        help="long-run's launch.py, if not the one the installed long-run plugin has",
    )
    p.add_argument("--plugins-json", help="claude plugin list --json output, for tests")
    args = p.parse_args(argv)
    deadline = time.monotonic() + LAUNCH_TIMEOUT
    with tempfile.TemporaryDirectory() as scratch:
        try:
            repo = state.main_checkout(Path(args.directory))
            state.load(repo, args.name)
            entries = plugins(args.plugins_json, deadline - time.monotonic())
            launch = args.launch or find_launch(entries)
            if launch is None:
                raise state.Fail(NO_LONG_RUN.format(name=args.name))
            # A dry run writes nothing in the repository.
            folder = Path(scratch) if args.dry_run else state.folder(repo) / PLANS
            plan = write_plan(repo, args.name, folder)
        except state.Fail as e:
            print(f"background.py: {e}", file=sys.stderr)
            return e.code
        except OSError as e:
            print(f"background.py: {e}", file=sys.stderr)
            return 2
        # -u: launch.py prints with print(), which a pipe buffers, and a timeout kills it.
        command = [
            sys.executable,
            "-u",
            str(launch),
            str(plan),
            "--runtime",
            "claude",
            "--lean",
        ]
        for id_ in keep_ids(entries):
            command += ["--keep-plugin", id_]
        for option in ("model", "effort"):
            if getattr(args, option):
                command += [f"--{option}", getattr(args, option)]
        if args.without_launch_options:
            command.append("--without-launch-options")
        if args.dry_run:
            command.append("--dry-run")
        code, output = start(command, repo, deadline - time.monotonic())
    output = output.strip()
    if output:
        print(output)
    found = STARTED.search(output)
    if found and not args.dry_run:
        error = record(
            repo,
            args.name,
            f"background run long-run-orchestrate-{args.name}, id {found.group(1)}",
        )
        if error:
            print(f"background.py: the run started, but {error}", file=sys.stderr)
    if code is None:
        print(TIMED_OUT.format(seconds=LAUNCH_TIMEOUT))
        return 3
    if found and not args.dry_run and code not in (0, 3):
        print(FAILED_AFTER_START)
        return 3
    return code


if __name__ == "__main__":
    sys.exit(main())
