#!/usr/bin/env python3
"""Report where a Claude Code session's tokens went.

Reads a session's transcript and its subagents' transcripts, and prints for the
main thread and each subagent: turns, the tokens each turn took in, context size,
compactions, and which tool output entered the context. It only reads files.
Python 3.11 or later, standard library only.

    usage.py --session SESSION_ID
    usage.py --transcript PATH/TO/SESSION.jsonl
    usage.py            (the session that runs it, from $CLAUDE_CODE_SESSION_ID)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

BIG_OUTPUT = 10_000  # characters: a tool output larger than this counts as big
WIDE_TURN = 100_000  # tokens: a turn that took in more than this counts as wide
INPUT_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


@dataclass
class Thread:
    """One conversation: the main thread or one subagent."""

    label: str = ""
    agent_type: str = ""
    model: str = ""
    turns: int = 0
    taken_in: int = 0
    output: int = 0
    contexts: list[int] = field(default_factory=list)
    compactions: int = 0
    tool_chars: Counter = field(default_factory=Counter)
    big_chars: int = 0
    first: str | None = None
    last: str | None = None
    ids: set = field(default_factory=set)

    @property
    def avg_context(self) -> int:
        return sum(self.contexts) // len(self.contexts) if self.contexts else 0

    @property
    def peak_context(self) -> int:
        return max(self.contexts, default=0)


def text_length(content: object) -> int:
    """Characters of text in a message's content: a string or a list of blocks."""
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        return sum(
            len(block.get("text") or "")
            for block in content
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        )
    return 0


def first_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                return str(block.get("text") or "")
    return ""


def one_line(text: str, width: int = 70) -> str:
    line = " ".join(text.split())
    return line if len(line) <= width else line[: width - 3] + "..."


def read_thread(path: Path, session: str | None = None, skip: set | None = None) -> Thread:
    """Read one transcript. A message that appears on several lines counts once,
    with the usage of its last line. Synthetic messages hold no real usage.

    With session, a row whose requestSessionId names another session is left out,
    with the results of its tool calls: a session made with --fork-session copies
    its parent's messages, with the parent's id there. Messages whose ids are in
    skip are left out too: a fork subagent's transcript repeats the message that
    started it."""
    thread = Thread()
    skip = skip or set()
    inherited: set = set()
    usages: dict[str, dict] = {}
    models: dict[str, str] = {}
    tool_names: dict[str, str] = {}
    prompt = None
    with path.open(encoding="utf-8", errors="replace") as lines:
        for number, line in enumerate(lines):
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict) or entry.get("isVirtual"):
                continue  # REPL mode copies the calls made inside a script as virtual rows
            owner = entry.get("requestSessionId")
            copied = bool(session and owner and owner != session)
            stamp = entry.get("timestamp")
            if copied:
                thread.first = None  # a fork's own time starts after the history it copied
            elif isinstance(stamp, str):
                thread.first = thread.first or stamp
                thread.last = stamp
            kind = entry.get("type")
            if kind == "system" and entry.get("subtype") == "compact_boundary":
                thread.compactions += 1
            message = entry.get("message")
            if not isinstance(message, dict):
                continue
            content = message.get("content")
            blocks = content if isinstance(content, list) else []
            if kind == "user":
                if prompt is None and not entry.get("isCompactSummary"):
                    prompt = first_text(content) or None
                for block in blocks:
                    if isinstance(block, dict) and block.get("type") == "tool_result":
                        if block.get("tool_use_id") in inherited:
                            continue
                        size = text_length(block.get("content"))
                        name = tool_names.get(block.get("tool_use_id"), "unknown")
                        thread.tool_chars[name] += size
                        if size > BIG_OUTPUT:
                            thread.big_chars += size
            elif kind == "assistant":
                for block in blocks:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        tool_names[block.get("id")] = str(block.get("name") or "unknown")
                        if copied:
                            inherited.add(block.get("id"))
                usage = message.get("usage")
                model = message.get("model")
                key = str(message.get("id") or f"line {number}")
                if copied or key in skip or model == "<synthetic>" or not isinstance(usage, dict):
                    continue
                usages[key] = usage  # dicts keep the order of first insertion
                models[key] = str(model or "")
    for key, usage in usages.items():
        taken = sum(int(usage.get(name) or 0) for name in INPUT_KEYS)
        thread.turns += 1
        thread.taken_in += taken
        thread.output += int(usage.get("output_tokens") or 0)
        thread.contexts.append(taken)
    counts = Counter(model for model in models.values() if model)
    thread.model = counts.most_common(1)[0][0] if counts else ""
    thread.label = one_line(prompt or "")
    thread.ids = set(usages)
    return thread


def read_session(transcript: Path) -> tuple[Thread, list[Thread]]:
    """The main thread and the subagents, from <session>.jsonl and <session>/subagents/."""
    main = read_thread(transcript, session=transcript.stem)
    main.label = "main thread"
    seen = set(main.ids)
    subagents = []
    # Workflow agents are in subagents/workflows/<run>/, beside files such as journal.jsonl.
    for path in sorted((transcript.with_suffix("") / "subagents").rglob("agent-*.jsonl")):
        thread = read_thread(path, skip=seen)
        seen |= thread.ids
        meta = path.with_name(path.stem + ".meta.json")
        if meta.is_file():
            try:
                info = json.loads(meta.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                info = {}
            if isinstance(info, dict):
                thread.agent_type = str(info.get("agentType") or "")
                if info.get("description"):
                    thread.label = one_line(str(info["description"]))
        subagents.append(thread)
    return main, subagents


def config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def find_transcript(session: str, root: Path | None = None) -> Path | None:
    """The transcript of the session with this id, or with an id that starts with it,
    such as the short id that claude --bg prints. ValueError when several do."""
    projects = (root or config_dir()) / "projects"
    exact = sorted(projects.glob(f"*/{session}.jsonl"))
    if exact:
        return exact[0]
    matches = sorted(projects.glob(f"*/{session}*.jsonl")) if session else []
    if len(matches) > 1:
        raise ValueError(f"{len(matches)} sessions have ids that start with {session}; give more of the id")
    return matches[0] if matches else None


def tokens(n: int) -> str:
    if n >= 1_000_000_000:
        return f"{n / 1e9:.2f}B"
    if n >= 1_000_000:
        return f"{n / 1e6:.1f}M"
    if n >= 1_000:
        return f"{n / 1e3:.0f}k"
    return str(n)


def chars(n: int) -> str:
    return f"{n / 1e6:.1f}M" if n >= 1_000_000 else f"{n / 1e3:.0f}k" if n >= 1_000 else str(n)


def when(stamp: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(stamp) if stamp else None
    except ValueError:
        return None


def combine(threads: list[Thread]) -> Thread:
    total = Thread()
    for thread in threads:
        total.turns += thread.turns
        total.taken_in += thread.taken_in
        total.output += thread.output
        total.contexts += thread.contexts
        total.compactions += thread.compactions
        total.tool_chars += thread.tool_chars
        total.big_chars += thread.big_chars
    return total


def percent(part: int, whole: int) -> str:
    return f"{round(100 * part / whole)}%" if whole else "0%"


def wide_share(thread: Thread) -> str:
    return percent(sum(1 for c in thread.contexts if c > WIDE_TURN), len(thread.contexts))


def row(name: str, thread: Thread) -> str:
    return (
        f"{name:<15}{thread.turns:>7}{tokens(thread.taken_in):>9}{tokens(thread.output):>8}"
        f"{tokens(thread.avg_context):>9}{tokens(thread.peak_context):>7}{thread.compactions:>13}"
    )


def report(main: Thread, subagents: list[Thread], session: str = "", top: int = 8) -> str:
    lines = []
    start, end = when(main.first), when(main.last)
    if start and end:
        hours = (end - start).total_seconds() / 3600
        lines.append(f"Session {session[:8]}: {start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M} UTC, {hours:.1f} h")
    else:
        lines.append(f"Session {session[:8]}")
    subs = combine(subagents)
    everything = combine([main, subs])
    lines.append(f"{'':<15}{'turns':>7}{'input':>9}{'output':>8}{'avg ctx':>9}{'peak':>7}{'compactions':>13}")
    lines.append(row("main thread", main))
    if subagents:
        lines.append(row(f"{len(subagents)} subagent" + ("s" if len(subagents) > 1 else ""), subs))
        lines.append(row("total", everything))
    lines.append("Input counts every token a turn read, from the cache or not; a turn reads its whole context.")
    lines.append("Only calls recorded in the transcripts count: /goal's checks and other background calls are left out.")
    lines.append(
        f"Turns that read more than {tokens(WIDE_TURN)}: main thread {wide_share(main)}"
        + (f", subagents {wide_share(subs)}" if subagents else "")
        + "."
    )
    if subagents:
        lines.append(f"Subagents with the most input (of {len(subagents)}):")
        for thread in sorted(subagents, key=lambda t: -t.taken_in)[:top]:
            model = thread.model.removeprefix("claude-") or "?"
            kind = f"{thread.agent_type}: " if thread.agent_type else ""
            lines.append(
                f"  {tokens(thread.taken_in):>7} {thread.turns:>5} turns  {model:<11}"
                f" avg {tokens(thread.avg_context):>4} peak {tokens(thread.peak_context):>4}"
                f" {thread.compactions:>2} compactions  {kind}{thread.label}"
            )
    output = sum(everything.tool_chars.values())
    if output:
        by_tool = ", ".join(f"{name} {chars(size)}" for name, size in everything.tool_chars.most_common(4))
        lines.append(
            f"Tool output that entered the context: {chars(output)} characters,"
            f" {percent(everything.big_chars, output)} of it from outputs over {BIG_OUTPUT:,} characters."
            f" By tool: {by_tool}."
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Report where a Claude Code session's tokens went.")
    which = parser.add_mutually_exclusive_group()
    which.add_argument(
        "--session",
        help="session id; the transcript is found under ~/.claude/projects. "
        "Without --session or --transcript, the session that runs this script, from $CLAUDE_CODE_SESSION_ID",
    )
    which.add_argument("--transcript", type=Path, help="path to the session's .jsonl transcript")
    parser.add_argument("--top", type=int, default=8, help="how many subagents to list (default 8)")
    parser.add_argument("--totals", action="store_true", help="print only the exact input and output totals")
    args = parser.parse_args(argv)
    if not args.transcript and not args.session:
        args.session = os.environ.get("CLAUDE_CODE_SESSION_ID")
        if not args.session:
            parser.error("give --session or --transcript: $CLAUDE_CODE_SESSION_ID isn't set")
    try:
        transcript = args.transcript or find_transcript(args.session)
    except ValueError as error:
        print(f"{error}.", file=sys.stderr)
        return 2
    if transcript is None or not transcript.is_file():
        print(f"No transcript found for {args.session or args.transcript}.", file=sys.stderr)
        return 2
    main_thread, subagents = read_session(transcript)
    if args.totals:
        total = combine([main_thread, *subagents])
        print(f"input {total.taken_in}\noutput {total.output}")
        return 0
    print(report(main_thread, subagents, session=transcript.stem, top=args.top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
