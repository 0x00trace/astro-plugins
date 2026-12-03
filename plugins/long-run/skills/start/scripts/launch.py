#!/usr/bin/env python3
"""Start a long run as a background Claude Code or Antigravity session.

Reads the goal's condition from the plan file and starts a background run in
the current folder, with:
- the options the calling session started with that decide what a session may
  do (Claude Code: --plugin-dir, --settings, --permission-mode, --disallowedTools, ...;
  Antigravity: --mode, --settings, --sandbox, --add-dir, --project, ...)
- compaction at 100k tokens (Claude Code: --autocompact 100000;
  Antigravity: AGY_CLI_AUTO_COMPACT_OVERRIDE=100000)
- the run's instructions (run.md or run-antigravity.md)
- `/goal <condition>` as the first prompt

Then it waits until the run confirms that /goal took the condition.
It refuses to start the run when it can't read the calling session's options,
unless --without-launch-options says to start without them.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN = HERE.parent / "run.md"
RUN_ANTIGRAVITY = HERE.parent / "run-antigravity.md"
USAGE = HERE.parent.parent / "usage" / "scripts" / "usage.py"

# Claude Code launch options a background run repeats, by how many values each takes.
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
NO_VALUE = {"--strict-mcp-config", "--restricted", "--dangerously-skip-permissions", "--allow-dangerously-skip-permissions"}
# Options whose values can be paths, which the run resolves from another folder.
PATH_VALUES = {"--settings", "--plugin-dir", "--mcp-config", "--add-dir"}

# Antigravity CLI launch options a background run repeats.
AGY_ONE_VALUE = {
    "--add-dir",
    "--agent",
    "--effort",
    "--mode",
    "--model",
    "--project",
    "--settings",
}
AGY_NO_VALUE = {"--dangerously-skip-permissions", "--sandbox"}
AGY_PATH_VALUES = {"--add-dir", "--settings"}
# A long agy flag written with one dash, such as -mode=plan or -sandbox.
AGY_SINGLE_DASH = re.compile(r"-[a-z][a-z-]+(=.*)?", re.DOTALL)
# The built-in tools of a lean run. Claude Code's default tools and every plugin and MCP server add
# to what each turn reads: 33k tokens before any work, against 14k for a lean run (measured 2026-12-03).
LEAN_TOOLS = ("Bash", "Read", "Edit", "Write", "Glob", "Grep", "Agent", "TaskStop")
AGY_STRIP_ENV = {
    "ANTIGRAVITY_AGENT",
    "ANTIGRAVITY_CONVERSATION_ID",
    "ANTIGRAVITY_CSRF_TOKEN",
    "ANTIGRAVITY_LS_ADDRESS",
    "ANTIGRAVITY_SOURCE_METADATA",
    "ANTIGRAVITY_TRAJECTORY_ID",
}

GOAL_LIMIT = 4000  # characters /goal accepts in a condition
ESCAPES = re.compile(r"\x1b(\[[0-9;?]*[ -/]*[@-~]|\][^\x07\x1b]*(\x07|\x1b\\)|.)")


def detect_runtime(requested: str = "auto") -> str:
    if requested != "auto":
        return requested
    if os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CLAUDE_PID"):
        return "claude"
    if os.environ.get("ANTIGRAVITY_CONVERSATION_ID") or os.environ.get("ANTIGRAVITY_AGENT"):
        return "antigravity"
    return "claude"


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


def _filter_options(
    argv: list[str],
    one_value: set[str],
    several_values: set[str],
    no_value: set[str],
    path_values: set[str],
    drop: set[str] = frozenset(),
    base: Path | None = None,
) -> list[str]:
    kept: list[str] = []
    i = 1
    while i < len(argv):
        if argv[i] == "--":
            break
        name, has_value, _ = argv[i].partition("=")
        i += 1
        if name in no_value:
            group = [argv[i - 1]]
        elif name in one_value:
            if has_value:
                group = [argv[i - 1]]
            else:
                group = [name, *argv[i : i + 1]]
                i += 1
        elif name in several_values:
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
        if name in path_values:
            if has_value:
                group = [f"{name}={absolute(group[0].partition('=')[2], base)}"]
            else:
                group = [group[0], *(absolute(value, base) for value in group[1:])]
        if name not in drop:
            kept += group
    return kept


def kept_options(argv: list[str], drop: set[str] = frozenset(), base: Path | None = None) -> list[str]:
    """The options in a claude command line that a background run repeats, with
    relative paths made absolute from base, the folder the command ran in.

    Everything else is left out: the prompt, --resume, --name, --autocompact and
    other options that belong to one launch. Nothing after a bare -- counts."""
    return _filter_options(argv, ONE_VALUE, SEVERAL_VALUES, NO_VALUE, PATH_VALUES, drop, base)


def kept_agy_options(argv: list[str], drop: set[str] = frozenset(), base: Path | None = None) -> list[str]:
    """The options in an agy command line that a background run repeats, with
    relative paths made absolute from base, the folder the command ran in.

    Everything else is left out: -p, --resume, --conversation, --output-format and
    other options that belong to one launch. Nothing after a bare -- counts. agy reads
    its flags with Go's flag package, which takes -mode as well as --mode, so a long flag
    with one dash counts as the same flag with two."""
    argv = argv[:1] + [f"-{part}" if AGY_SINGLE_DASH.fullmatch(part) else part for part in argv[1:]]
    return _filter_options(argv, AGY_ONE_VALUE, set(), AGY_NO_VALUE, AGY_PATH_VALUES, drop, base)


def _read_proc_cmdline(pdir: Path) -> list[str]:
    raw = (pdir / "cmdline").read_bytes()
    parts = raw.split(b"\0")
    if parts and parts[-1] == b"":
        parts.pop()  # the NUL that ends the last argument; an empty argument stays
    return [part.decode(errors="replace") for part in parts]


def own_command_line(pid: str | None) -> tuple[list[str], Path] | None:
    """The command line and folder of the Claude Code process with this pid, if Linux shows them."""
    if not pid:
        return None
    pdir = Path(f"/proc/{pid}")
    try:
        return _read_proc_cmdline(pdir), Path(os.readlink(pdir / "cwd"))
    except OSError:
        return None


def agy_command_line(start_pid: int | None = None, proc_root: Path = Path("/proc")) -> tuple[list[str], Path] | None:
    """Walk ancestor processes in /proc to find the calling agy process's command line and folder."""
    hint = os.environ.get("ANTIGRAVITY_AGENTAPI_EXE")
    targets = {"agy"}
    if hint:
        targets.add(Path(hint).name)
    pid = os.getppid() if start_pid is None else start_pid
    seen: set[int] = set()
    while pid > 1 and pid not in seen:
        seen.add(pid)
        pdir = proc_root / str(pid)
        try:
            argv = _read_proc_cmdline(pdir)
            if argv and Path(argv[0]).name in targets:
                return argv, Path(os.readlink(pdir / "cwd"))
            stat = (pdir / "stat").read_text(encoding="utf-8", errors="replace")
            after = stat.rsplit(")", 1)[1].split()
            pid = int(after[1])
        except (OSError, ValueError, IndexError):
            return None
    return None


def wait_for_goal(run_id: str, tries: int = 20, pause: float = 2.0) -> str | None:
    """What the run's screen says about /goal: "set", the error it shows, or None."""
    for _ in range(tries):
        shown = subprocess.run(["claude", "logs", run_id], check=False, capture_output=True, text=True).stdout or ""
        text = " ".join(ESCAPES.sub(" ", shown).split())
        # The prompt is on the screen too; the command's answer follows a ⎿ mark.
        if re.search(r"⎿\s*Goal set\b", text):
            return "set"
        refused = re.search(r"(Goal condition is limited[^.]*|/goal (?:is )?(?:not available|unavailable)[^.]*)", text)
        if refused:
            return refused.group(1)
        time.sleep(pause)
    return None


def wait_for_agy_goal(
    log_path: Path, proc: subprocess.Popen, tries: int = 30, pause: float = 1.0
) -> tuple[str, str, str, str]:
    """Wait for an agy stream-json background run to confirm /goal in its init event.

    Returns (conversation_id, status, permission_mode, detail) where status is
    "set", "no-goal", "error", "exited", or "timeout".
    """
    conv_id = ""
    perm_mode = ""
    for _ in range(tries):
        text = ""
        try:
            text = log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
        # A terminal error can follow init in the same read, so read every line first.
        started: tuple[str, str] | None = None
        for line in text.splitlines():
            line = line.strip()
            if not line or not line.startswith("{"):
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict):
                continue
            kind = event.get("event")
            if kind == "init":
                conv_id = str(event.get("conversation_id") or "")
                init = event.get("init") if isinstance(event.get("init"), dict) else {}
                perm_mode = str(init.get("permission_mode") or "")
                expanded = {
                    str(item.get("name"))
                    for item in init.get("expanded_commands") or []
                    if isinstance(item, dict) and item.get("name")
                }
                if "goal" in expanded:
                    started = ("set", "")
                else:
                    started = ("no-goal", "/goal did not expand; check disableSlashCommands")
            if kind == "result":
                res = event.get("result") if isinstance(event.get("result"), dict) else {}
                cid = str(res.get("conversation_id") or conv_id)
                if res.get("status") == "ERROR":
                    return cid, "error", perm_mode, str(res.get("error") or "run failed")
        if started:
            return conv_id, started[0], perm_mode, started[1]
        if proc.poll() is not None:
            detail = " ".join(text.split())[:300] or f"exited with code {proc.returncode}"
            return conv_id, "exited", perm_mode, detail
        time.sleep(pause)
    return conv_id, "timeout", perm_mode, "no init event yet"


def agy_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Environment for an independent background agy run with 100k auto-compaction."""
    env = {k: v for k, v in (os.environ if base_env is None else base_env).items() if k not in AGY_STRIP_ENV}
    env["AGY_CLI_AUTO_COMPACT_OVERRIDE"] = "100000"
    return env


def enabled_plugins() -> list[str]:
    """The ids of the plugins Claude Code has enabled, from claude plugin list --json."""
    done = subprocess.run(["claude", "plugin", "list", "--json"], check=False, capture_output=True, text=True)
    if done.returncode != 0:
        raise ValueError(f"claude plugin list failed: {' '.join((done.stdout + done.stderr).split())[:200]}")
    return [str(p["id"]) for p in json.loads(done.stdout) if isinstance(p, dict) and p.get("enabled") and p.get("id")]


def lean_options(
    kept: list[str], plugins: list[str], keep: list[str] = (), keep_mcp: bool = False
) -> tuple[list[str], list[str]]:
    """Options that make each turn of a run read less: no MCP servers, no plugin but
    long-run and the ones in keep, and LEAN_TOOLS in place of the default tools.
    An option the caller's kept options already set stays as the caller set it.
    Returns the options and a note for each one left to the caller."""
    names = {part.partition("=")[0] for part in kept if part.startswith("--")}
    options: list[str] = []
    notes: list[str] = []
    if not keep_mcp and "--strict-mcp-config" not in names:
        options.append("--strict-mcp-config")
    if "--tools" in names or "--restricted" in names:
        notes.append("--tools stays as this session set it, so a --restricted run gets no tool it removed")
    else:
        tools = LEAN_TOOLS + (("Skill",) if keep else ()) + (("ToolSearch",) if keep_mcp else ())
        options += ["--tools", ",".join(tools)]
    off = {p: False for p in plugins if not p.startswith("long-run@") and p not in keep}
    if "--settings" in names:
        notes.append("plugins stay on, since this session's --settings can't be merged with another")
    elif off:
        options += ["--settings", json.dumps({"enabledPlugins": off}, separators=(",", ":"))]
    return options, notes


def build(
    plan: Path,
    plan_text: str,
    caller: list[str],
    model: str | None,
    effort: str | None,
    base: Path | None = None,
    extra: list[str] = (),
) -> list[str]:
    drop = {name for name, value in (("--model", model), ("--effort", effort)) if value}
    # The absolute path still finds the plan, which git ignores, if the run moves into a worktree.
    plan = plan.resolve()
    instructions = RUN.read_text(encoding="utf-8").replace("{plan}", str(plan)).replace("{usage}", str(USAGE))
    command = ["claude", "--bg", "--name", f"long-run-{plan.stem}", "--autocompact", "100000"]
    command += kept_options(caller, drop, base) + list(extra)
    if model:
        command += ["--model", model]
    if effort:
        command += ["--effort", effort]
    return command + ["--append-system-prompt", instructions, f"/goal {goal(plan_text)}"]


def build_antigravity(
    plan: Path, plan_text: str, caller: list[str], model: str | None, effort: str | None, base: Path | None = None
) -> list[str]:
    drop = {name for name, value in (("--model", model), ("--effort", effort)) if value}
    plan = plan.resolve()
    instructions = (
        RUN_ANTIGRAVITY.read_text(encoding="utf-8").replace("{plan}", str(plan)).replace("{usage}", str(USAGE))
    )
    prompt = f"/goal {goal(plan_text)}\n\n{instructions}"
    command = ["agy", "--output-format", "stream-json"]
    command += kept_agy_options(caller, drop, base)
    if model:
        command += ["--model", model]
    if effort:
        command += ["--effort", effort]
    return command + ["-p", prompt]


def _run_claude(args: argparse.Namespace, plan_text: str) -> int:
    caller = own_command_line(os.environ.get("CLAUDE_PID"))
    if caller is None and not args.without_launch_options:
        raise ValueError(
            "this session's command line can't be read, so the run would start without its launch options, "
            "such as --permission-mode or --disallowedTools. Ask the user, and start it with "
            "--without-launch-options only if they agree"
        )
    argv_, base = caller or ([], None)
    extra: list[str] = []
    notes: list[str] = []
    if args.lean:
        kept = kept_options(argv_, set(), base)
        extra, notes = lean_options(kept, enabled_plugins(), args.keep_plugin, args.keep_mcp)
    command = build(args.plan, plan_text, argv_, args.model, args.effort, base, extra)
    # Option values can hold secrets, such as inline JSON for --settings: show only the names.
    names = sorted({part.partition("=")[0] for part in command[6:-3] if part.startswith("--")})
    print(f"Run: long-run-{args.plan.stem}, with claude --bg, --autocompact 100000 and {', '.join(names) or 'no other options'}.")
    for note in notes:
        print(f"Lean: {note}.")
    if args.dry_run:
        return 0
    done = subprocess.run(command, check=False, capture_output=True, text=True)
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


def _run_antigravity(args: argparse.Namespace, plan_text: str) -> int:
    caller = agy_command_line()
    if caller is None and not args.without_launch_options:
        raise ValueError(
            "this session's command line can't be read, so the run would start without its launch options, "
            "such as --mode, --sandbox or --settings. Ask the user, and start it with "
            "--without-launch-options only if they agree"
        )
    argv_, base = caller or ([], None)
    command = build_antigravity(args.plan, plan_text, argv_, args.model, args.effort, base)
    # Option values can hold secrets, such as inline JSON for --settings: show only the names.
    names = sorted({part.partition("=")[0] for part in command[3:-2] if part.startswith("--")})
    print(
        f"Run: long-run-{args.plan.stem}, with agy -p, AGY_CLI_AUTO_COMPACT_OVERRIDE=100000"
        f" and {', '.join(names) or 'no other options'}."
    )
    if args.dry_run:
        return 0
    plan_resolved = args.plan.resolve()
    log_path = plan_resolved.with_suffix(".log")
    pid_path = plan_resolved.with_suffix(".pid")
    with log_path.open("w", encoding="utf-8") as log_file:
        proc = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=agy_env(),
        )
    pid_path.write_text(f"{proc.pid}\n", encoding="utf-8")
    conv_id, status, perm_mode, detail = wait_for_agy_goal(log_path, proc)
    if status == "set":
        print(f"Started background run {conv_id} (pid {proc.pid}, log {log_path}).")
        print("The run's /goal took the condition.")
        if perm_mode in {"request-review", "strict"}:
            print(
                f"Note: headless permission mode is {perm_mode}, so tools that need approval "
                "will be soft-denied unless allowed by settings or flags."
            )
        return 0
    if status == "exited" and not conv_id:
        print(f"Can't start the run: {detail}.", file=sys.stderr)
        return 2
    who = conv_id or f"pid {proc.pid}"
    print(f"The run started as {who} (log {log_path}), but /goal didn't confirm the condition: {detail}.")
    return 3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("plan", type=Path, help="the plan file, such as .long-run/fix-tests-1a2b3c4d.md")
    parser.add_argument("--model", help="the model the run uses; the calling session's by default")
    parser.add_argument("--effort", help="the effort level the run uses")
    parser.add_argument(
        "--runtime",
        choices=("auto", "claude", "antigravity"),
        default="auto",
        help="which CLI to launch (default: detect from the current session's environment)",
    )
    parser.add_argument("--dry-run", action="store_true", help="print the options instead of starting the run")
    parser.add_argument(
        "--lean",
        action="store_true",
        help="Claude Code only: make each turn read less, with no MCP servers, no plugin but long-run, "
        f"and only the built-in tools {', '.join(LEAN_TOOLS)}",
    )
    parser.add_argument(
        "--keep-plugin",
        action="append",
        default=[],
        metavar="ID",
        help="with --lean, keep this plugin on too, such as gdh@gdh, and add the Skill tool (repeatable)",
    )
    parser.add_argument(
        "--keep-mcp",
        action="store_true",
        help="with --lean, keep the MCP servers and add the ToolSearch tool; keep a plugin that provides one with --keep-plugin",
    )
    parser.add_argument(
        "--without-launch-options",
        action="store_true",
        help="start the run without this session's launch options when they can't be read; only with the user's consent",
    )
    args = parser.parse_args(argv)
    try:
        plan_text = args.plan.read_text(encoding="utf-8")
        runtime = detect_runtime(args.runtime)
        if runtime == "antigravity":
            if args.lean:
                print("--lean applies to Claude Code only, so the run starts without it.")
            return _run_antigravity(args, plan_text)
        return _run_claude(args, plan_text)
    except (OSError, ValueError) as error:
        print(f"Can't start the run: {error}.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
