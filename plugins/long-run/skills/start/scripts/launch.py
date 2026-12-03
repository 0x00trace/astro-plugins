#!/usr/bin/env python3
"""Start a long run as a background Claude Code session.

Reads the goal's condition from the plan file and runs `claude --bg` in the
current folder, with:
- the options the calling session started with that decide what a session may
  do, such as --plugin-dir, --settings, --permission-mode and --disallowedTools
- compaction at 100k tokens
- the run's instructions, run.md, added to the system prompt
- `/goal <condition>` as the first prompt
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN = HERE.parent / "run.md"
USAGE = HERE.parent.parent / "usage" / "scripts" / "usage.py"

# Launch options a background run repeats, by how many values each takes.
ONE_VALUE = {"--settings", "--setting-sources", "--permission-mode", "--plugin-dir", "--agents", "--model", "--effort"}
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
    return text


def kept_options(argv: list[str], drop: set[str] = frozenset()) -> list[str]:
    """The options in a claude command line that a background run repeats.

    Everything else is left out: the prompt, --resume, --name, --autocompact and
    other options that belong to one launch."""
    kept: list[str] = []
    i = 1
    while i < len(argv):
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
        if name not in drop:
            kept += group
    return kept


def own_command_line(pid: str | None) -> list[str] | None:
    """The command line of the Claude Code process with this pid, if Linux shows it."""
    if not pid:
        return None
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return None
    return [part.decode(errors="replace") for part in raw.split(b"\0") if part]


def build(plan: Path, plan_text: str, caller: list[str], model: str | None, effort: str | None) -> list[str]:
    drop = {name for name, value in (("--model", model), ("--effort", effort)) if value}
    instructions = RUN.read_text(encoding="utf-8").replace("{plan}", str(plan)).replace("{usage}", str(USAGE))
    command = ["claude", "--bg", "--name", f"long-run-{plan.stem}", "--autocompact", "100000"]
    command += kept_options(caller, drop)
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
    args = parser.parse_args(argv)
    try:
        plan_text = args.plan.read_text(encoding="utf-8")
        caller = own_command_line(os.environ.get("CLAUDE_PID"))
        command = build(args.plan, plan_text, caller or [], args.model, args.effort)
    except (OSError, ValueError) as error:
        print(f"Can't start the run: {error}.", file=sys.stderr)
        return 2
    if caller is None:
        print("Couldn't read this session's command line, so the run starts without its launch options.")
    shown = [part for part in command[1:-3]] + ["--append-system-prompt", "<run.md>", command[-1]]
    print("claude " + " ".join(shown))
    if args.dry_run:
        return 0
    done = subprocess.run(command, capture_output=True, text=True)
    print((done.stdout + done.stderr).strip())
    return done.returncode


if __name__ == "__main__":
    sys.exit(main())
