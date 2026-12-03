#!/usr/bin/env python3
"""Start a long run as a background Claude Code session.

Reads the goal's condition from the plan file and runs `claude --bg` in the
current folder, with:
- the options the calling session started with that decide what a session may
  do, such as --plugin-dir, --settings, --permission-mode and --disallowedTools
- compaction at 100k tokens
- the run's instructions, run.md, added to the system prompt
- `/goal <condition>` as the first prompt

Then it waits until the run's screen shows that /goal took the condition.
It refuses to start the run when it can't read the calling session's options,
unless --without-launch-options says to start without them.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN = HERE.parent / "run.md"
USAGE = HERE.parent.parent / "usage" / "scripts" / "usage.py"

# Launch options a background run repeats, by how many values each takes.
ONE_VALUE = {
    "--settings",
    "--setting-sources",
    "--permission-mode",
    "--plugin-dir",
    "--plugin-url",
    "--agents",
    "--agent",
    "--model",
    "--effort",
}
SEVERAL_VALUES = {
    "--add-dir",
    "--mcp-config",
    "--tools",
    "--allowedTools",
    "--allowed-tools",
    "--disallowedTools",
    "--disallowed-tools",
}
NO_VALUE = {"--strict-mcp-config", "--dangerously-skip-permissions", "--allow-dangerously-skip-permissions"}
# Options whose values can be paths, which the run resolves from another folder.
PATH_VALUES = {"--settings", "--plugin-dir", "--mcp-config", "--add-dir"}
GOAL_LIMIT = 4000  # characters /goal accepts in a condition
ESCAPES = re.compile(r"\x1b(\[[0-9;?]*[ -/]*[@-~]|\][^\x07\x1b]*(\x07|\x1b\\)|.)")


def goal(plan: str) -> str:
    """The text under the plan's "# Goal" heading, on one line."""
    lines = plan.splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.strip().lower() == "# goal") + 1
    except StopIteration:
        raise ValueError('the plan has no "# Goal" heading') from None
    body = []
    for line in lines[start:]:
        if line.startswith("#"):
            break
        body.append(line.strip())
    text = " ".join(part for part in body if part)
    if not text or text.startswith("<"):
        raise ValueError('the plan\'s "# Goal" section holds no condition')
    if len(text) > GOAL_LIMIT:
        raise ValueError(f"the goal's condition has {len(text)} characters, and /goal takes at most {GOAL_LIMIT}")
    return text


def absolute(value: str, base: Path | None) -> str:
    """A relative path made absolute from base; JSON, URLs and absolute paths as they are."""
    if base is None or not value or value[0] in "{[/~" or "://" in value:
        return value
    return str(base / value)


def kept_options(argv: list[str], drop: set[str] = frozenset(), base: Path | None = None) -> list[str]:
    """The options in a claude command line that a background run repeats, with
    relative paths made absolute from base, the folder the command ran in.

    Everything else is left out: the prompt, --resume, --name, --autocompact and
    other options that belong to one launch. Nothing after a bare -- counts."""
    kept: list[str] = []
    i = 1
    while i < len(argv):
        if argv[i] == "--":
            break
        name, has_value, _ = argv[i].partition("=")
        i += 1
        if name in NO_VALUE:
            group = [argv[i - 1]]
        elif name in ONE_VALUE:
            if has_value:
                group = [argv[i - 1]]
            else:
                group = [name, *argv[i : i + 1]]
                i += 1
        elif name in SEVERAL_VALUES:
            if has_value:
                group = [argv[i - 1]]
            else:
                end = i
                while end < len(argv) and not argv[end].startswith("-"):
                    end += 1
                group = [name, *argv[i:end]]
                i = end
        else:
            continue
        if name in PATH_VALUES:
            if has_value:
                group = [f"{name}={absolute(group[0].partition('=')[2], base)}"]
            else:
                group = [group[0], *(absolute(value, base) for value in group[1:])]
        if name not in drop:
            kept += group
    return kept


def own_command_line(pid: str | None) -> tuple[list[str], Path] | None:
    """The command line and folder of the Claude Code process with this pid, if Linux shows them."""
    if not pid:
        return None
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
        folder = Path(os.readlink(f"/proc/{pid}/cwd"))
    except OSError:
        return None
    parts = raw.split(b"\0")
    if parts and parts[-1] == b"":
        parts.pop()  # the NUL that ends the last argument; an empty argument stays
    return [part.decode(errors="replace") for part in parts], folder


def wait_for_goal(run_id: str, tries: int = 20, pause: float = 2.0) -> str | None:
    """What the run's screen says about /goal: "set", the error it shows, or None."""
    for _ in range(tries):
        shown = subprocess.run(["claude", "logs", run_id], capture_output=True, text=True).stdout or ""
        text = " ".join(ESCAPES.sub(" ", shown).split())
        if re.search(r"Goal set\b", text):
            return "set"
        refused = re.search(r"(Goal condition is limited[^.]*|/goal (?:is )?(?:not available|unavailable)[^.]*)", text)
        if refused:
            return refused.group(1)
        time.sleep(pause)
    return None


def build(
    plan: Path, plan_text: str, caller: list[str], model: str | None, effort: str | None, base: Path | None = None
) -> list[str]:
    drop = {name for name, value in (("--model", model), ("--effort", effort)) if value}
    # The absolute path still finds the plan, which git ignores, if the run moves into a worktree.
    plan = plan.resolve()
    instructions = RUN.read_text(encoding="utf-8").replace("{plan}", str(plan)).replace("{usage}", str(USAGE))
    command = ["claude", "--bg", "--name", f"long-run-{plan.stem}", "--autocompact", "100000"]
    command += kept_options(caller, drop, base)
    if model:
        command += ["--model", model]
    if effort:
        command += ["--effort", effort]
    return command + ["--append-system-prompt", instructions, f"/goal {goal(plan_text)}"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("plan", type=Path, help="the plan file, such as .long-run/fix-tests-1a2b3c4d.md")
    parser.add_argument("--model", help="the model the run uses; the calling session's by default")
    parser.add_argument("--effort", help="the effort level the run uses")
    parser.add_argument("--dry-run", action="store_true", help="print the options instead of starting the run")
    parser.add_argument(
        "--without-launch-options",
        action="store_true",
        help="start the run without this session's launch options when they can't be read; only with the user's consent",
    )
    args = parser.parse_args(argv)
    try:
        plan_text = args.plan.read_text(encoding="utf-8")
        caller = own_command_line(os.environ.get("CLAUDE_PID"))
        if caller is None and not args.without_launch_options:
            raise ValueError(
                "this session's command line can't be read, so the run would start without its launch options, "
                "such as --permission-mode or --disallowedTools. Ask the user, and start it with "
                "--without-launch-options only if they agree"
            )
        argv_, base = caller or ([], None)
        command = build(args.plan, plan_text, argv_, args.model, args.effort, base)
    except (OSError, ValueError) as error:
        print(f"Can't start the run: {error}.", file=sys.stderr)
        return 2
    # Option values can hold secrets, such as inline JSON for --settings: show only the names.
    names = sorted({part.partition("=")[0] for part in command[6:-3] if part.startswith("--")})
    print(f"Run: long-run-{args.plan.stem}, with claude --bg, --autocompact 100000 and {', '.join(names) or 'no other options'}.")
    if args.dry_run:
        return 0
    done = subprocess.run(command, capture_output=True, text=True)
    print((done.stdout + done.stderr).strip())
    if done.returncode != 0:
        return done.returncode
    found = re.search(r"backgrounded\W+([0-9a-f]{6,})", done.stdout)
    if not found:
        print("Started, but the output names no run id: check with claude agents.")
        return 3
    state = wait_for_goal(found.group(1))
    if state == "set":
        print("The run's /goal took the condition.")
        return 0
    print(f"The run started as {found.group(1)}, but /goal didn't confirm the condition: {state or 'no answer yet'}.")
    return 3


if __name__ == "__main__":
    sys.exit(main())
