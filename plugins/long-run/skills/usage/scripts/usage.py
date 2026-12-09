#!/usr/bin/env python3
"""Report where a Claude Code or Antigravity session's tokens went.

Reads a session's transcript and its subagents' transcripts, and prints for the
main thread and each subagent: turns, the tokens each turn took in, context size,
compactions, and which tool output entered the context. It only reads files.
Python 3.11 or later, standard library only.

    usage.py --session SESSION_ID
    usage.py --transcript PATH/TO/TRANSCRIPT.jsonl
    usage.py            (the session that runs it, from $CLAUDE_CODE_SESSION_ID or $ANTIGRAVITY_CONVERSATION_ID)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

BIG_OUTPUT = 10_000  # characters: a tool output larger than this counts as big
WIDE_TURN = 100_000  # tokens: a turn that took in more than this counts as wide
INPUT_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
ANTIGRAVITY_TYPES = {
    "USER_INPUT",
    "PLANNER_RESPONSE",
    "GENERIC",
    "SYSTEM_MESSAGE",
    "CHECKPOINT",
}
USER_REQUEST_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.DOTALL)
SYSTEM_CONTENT_RE = re.compile(r"\bcontent=(.*?)(?:</SYSTEM_MESSAGE>|$)", re.DOTALL)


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


def unquote_arg(value: object) -> str:
    """Compact Antigravity transcripts wrap tool arg values in JSON quotes; full ones do not."""
    if not isinstance(value, str):
        return str(value or "")
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            return value
        if isinstance(decoded, str):
            return decoded
    return value


def extract_antigravity_prompt(content: str) -> str:
    match = USER_REQUEST_RE.search(content)
    if match:
        return match.group(1)
    match = SYSTEM_CONTENT_RE.search(content)
    if match:
        return match.group(1)
    return content


def extract_subagent_launch(content: str) -> tuple[str, str] | None:
    marker = "Created the following subagent:"
    pos = content.find(marker)
    if pos < 0:
        return None
    brace = content.find("{", pos + len(marker))
    if brace < 0:
        return None
    try:
        info, _ = json.JSONDecoder().raw_decode(content, brace)
    except json.JSONDecodeError:
        return None
    if not isinstance(info, dict) or not info.get("conversationId"):
        return None
    return str(info["conversationId"]), str(info.get("logAbsoluteUri") or "")


def is_antigravity_transcript(path: Path) -> bool:
    """True when the first JSON object line looks like an Antigravity transcript step."""
    try:
        with path.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(entry, dict):
                    return (
                        "step_index" in entry or entry.get("type") in ANTIGRAVITY_TYPES
                    )
    except OSError:
        return False
    return False


def read_antigravity_thread(path: Path) -> tuple[Thread, list[dict[str, str]]]:
    """Read one Antigravity transcript and return the thread plus spawned subagent records."""
    thread = Thread()
    models: Counter = Counter()
    pending_tools: deque[tuple[str, dict]] = deque()
    spawned: list[dict[str, str]] = []
    prompt = None
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict):
                continue
            stamp = entry.get("created_at")
            if isinstance(stamp, str) and stamp:
                thread.first = thread.first or stamp
                thread.last = stamp
            kind = entry.get("type")
            if kind == "PLANNER_RESPONSE":
                pending_tools.clear()
                for call in entry.get("tool_calls") or []:
                    if isinstance(call, dict):
                        args = (
                            call.get("args")
                            if isinstance(call.get("args"), dict)
                            else {}
                        )
                        pending_tools.append((str(call.get("name") or "unknown"), args))
                in_tok = entry.get("input_tokens")
                cache_tok = entry.get("cache_read_tokens")
                out_tok = entry.get("output_tokens")
                if in_tok is not None or cache_tok is not None or out_tok is not None:
                    taken = int(in_tok or 0) + int(cache_tok or 0)
                    thread.turns += 1
                    thread.taken_in += taken
                    thread.output += int(out_tok or 0)
                    thread.contexts.append(taken)
                    model = str(entry.get("model") or "")
                    if model:
                        models[model] += 1
            elif kind == "CHECKPOINT":
                thread.compactions += 1
                in_tok = entry.get("input_tokens")
                cache_tok = entry.get("cache_read_tokens")
                out_tok = entry.get("output_tokens")
                if in_tok is not None or cache_tok is not None or out_tok is not None:
                    thread.taken_in += int(in_tok or 0) + int(cache_tok or 0)
                    thread.output += int(out_tok or 0)
            elif kind == "GENERIC":
                name, args = (
                    pending_tools.popleft() if pending_tools else ("unknown", {})
                )
                content = entry.get("content")
                size = text_length(content)
                thread.tool_chars[name] += size
                if size > BIG_OUTPUT:
                    thread.big_chars += size
                # Only a subagent launch announces a child; other tools can return such text, as when reading an old log.
                if isinstance(content, str) and name == "invoke_subagent":
                    launch = extract_subagent_launch(content)
                    if launch:
                        conv_id, log_uri = launch
                        spawned.append(
                            {
                                "id": conv_id,
                                "log_uri": log_uri,
                                "agent_type": unquote_arg(args.get("TypeName")),
                                "role": unquote_arg(args.get("Role")),
                            }
                        )
            elif kind in ("USER_INPUT", "SYSTEM_MESSAGE") and prompt is None:
                content = entry.get("content")
                if isinstance(content, str) and content.strip():
                    prompt = extract_antigravity_prompt(content) or None
    thread.model = models.most_common(1)[0][0] if models else ""
    thread.label = one_line(prompt or "")
    return thread, spawned


def read_claude_thread(
    path: Path, session: str | None = None, skip: set | None = None
) -> Thread:
    """Read one Claude Code transcript. A message that appears on several lines counts once,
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
                thread.first = (
                    None  # a fork's own time starts after the history it copied
                )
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
                        tool_names[block.get("id")] = str(
                            block.get("name") or "unknown"
                        )
                        if copied:
                            inherited.add(block.get("id"))
                usage = message.get("usage")
                model = message.get("model")
                key = str(message.get("id") or f"line {number}")
                if (
                    copied
                    or key in skip
                    or model == "<synthetic>"
                    or not isinstance(usage, dict)
                ):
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


def read_thread(
    path: Path, session: str | None = None, skip: set | None = None
) -> Thread:
    """Read one transcript, detecting Antigravity or Claude Code format automatically."""
    if is_antigravity_transcript(path):
        return read_antigravity_thread(path)[0]
    return read_claude_thread(path, session=session, skip=skip)


def prefer_full_transcript(path: Path) -> Path:
    """Use transcript_full.jsonl beside transcript.jsonl when available for exact tool sizes."""
    if path.name == "transcript.jsonl":
        full = path.with_name("transcript_full.jsonl")
        if full.is_file():
            return full
    return path


def file_uri_to_path(uri: str) -> Path | None:
    if not uri:
        return None
    if uri.startswith("file://"):
        parsed = urlparse(uri)
        return Path(unquote(parsed.path))
    return Path(uri)


def antigravity_session_id(transcript: Path) -> str:
    """The conversation id for an Antigravity brain transcript, or the file stem otherwise."""
    resolved = transcript.resolve()
    if (
        resolved.parent.name == "logs"
        and resolved.parent.parent.name == ".system_generated"
    ):
        return resolved.parent.parent.parent.name
    return transcript.stem


def antigravity_brain_dir(transcript: Path) -> Path | None:
    resolved = transcript.resolve()
    if (
        resolved.parent.name == "logs"
        and resolved.parent.parent.name == ".system_generated"
    ):
        return resolved.parent.parent.parent.parent
    return None


def db_child_conversations(app_data_dir: Path, parent_id: str) -> list[dict[str, str]]:
    """Child conversations recorded in Antigravity's conversation_summaries.db, if readable."""
    db = app_data_dir / "conversation_summaries.db"
    if not db.is_file():
        return []
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=1.0)
        try:
            rows = con.execute(
                "SELECT conversation_id, agent_name, title FROM conversation_summaries WHERE parent_conversation_id = ?",
                (parent_id,),
            ).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return []
    return [
        {
            "id": str(cid),
            "log_uri": "",
            "agent_type": str(agent or ""),
            "role": str(title or ""),
        }
        for cid, agent, title in rows
        if cid
    ]


def resolve_antigravity_transcript(
    conv_id: str, brain_dir: Path | None, log_uri: str = ""
) -> Path | None:
    candidates: list[Path] = []
    if log_uri:
        uri_path = file_uri_to_path(log_uri)
        if uri_path is not None:
            candidates.append(prefer_full_transcript(uri_path))
            candidates.append(uri_path)
    if brain_dir is not None:
        logs = brain_dir / conv_id / ".system_generated" / "logs"
        candidates.extend([logs / "transcript_full.jsonl", logs / "transcript.jsonl"])
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def read_antigravity_session(transcript: Path) -> tuple[Thread, list[Thread]]:
    """The main thread and descendant subagents of an Antigravity conversation."""
    main, spawned = read_antigravity_thread(transcript)
    main.label = "main thread"
    root_id = antigravity_session_id(transcript)
    brain_dir = antigravity_brain_dir(transcript)
    app_data_dir = brain_dir.parent if brain_dir is not None else None

    visited = {root_id}
    queue: deque[dict[str, str]] = deque()
    queued: set[str] = set()

    def enqueue(records: list[dict[str, str]]) -> None:
        for rec in records:
            cid = rec["id"]
            if cid and cid not in visited and cid not in queued:
                queued.add(cid)
                queue.append(rec)

    enqueue(spawned)
    if app_data_dir is not None:
        enqueue(db_child_conversations(app_data_dir, root_id))

    subagents: list[Thread] = []
    while queue:
        rec = queue.popleft()
        cid = rec["id"]
        if cid in visited:
            continue
        visited.add(cid)
        child_path = resolve_antigravity_transcript(
            cid, brain_dir, rec.get("log_uri", "")
        )
        if child_path is None:
            continue
        thread, child_spawned = read_antigravity_thread(child_path)
        if rec.get("agent_type"):
            thread.agent_type = rec["agent_type"]
        if rec.get("role"):
            thread.label = one_line(rec["role"])
        subagents.append(thread)
        enqueue(child_spawned)
        if app_data_dir is not None:
            enqueue(db_child_conversations(app_data_dir, cid))
    return main, subagents


def recorded_session(transcript: Path) -> str:
    """The sessionId a Claude Code transcript records, or its file name's stem if it records none.
    With --transcript the file can have any name, so the name alone can't tell a fork's own rows."""
    with transcript.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict) and entry.get("sessionId"):
                return str(entry["sessionId"])
    return transcript.stem


def read_session(transcript: Path) -> tuple[Thread, list[Thread]]:
    """The main thread and the subagents, for either Claude Code or Antigravity transcripts."""
    if is_antigravity_transcript(transcript):
        return read_antigravity_session(transcript)
    session = recorded_session(transcript)
    main = read_claude_thread(transcript, session=session)
    main.label = "main thread"
    seen = set(main.ids)
    subagents = []
    # Workflow agents are in subagents/workflows/<run>/, beside files such as journal.jsonl.
    folder = transcript.with_suffix("")
    if not (folder / "subagents").is_dir():
        # A renamed transcript keeps its subagents beside it, under the session's recorded id.
        folder = transcript.with_name(session)
    for path in sorted((folder / "subagents").rglob("agent-*.jsonl")):
        thread = read_claude_thread(path, skip=seen)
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


def antigravity_dirs() -> list[Path]:
    """Candidate Antigravity app data directories, active one first."""
    candidates: list[Path] = []
    env_dir = os.environ.get("ANTIGRAVITY_APP_DATA_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    home = Path.home() / ".gemini"
    for name in ("antigravity-cli", "antigravity", "antigravity-ide"):
        candidates.append(home / name)
    seen: set[Path] = set()
    unique: list[Path] = []
    for path in candidates:
        resolved = path.expanduser()
        if resolved not in seen:
            seen.add(resolved)
            unique.append(resolved)
    return unique


def find_antigravity_transcript(
    session: str, roots: list[Path] | None = None
) -> Path | None:
    """Find an Antigravity conversation's transcript by full id or unambiguous prefix."""
    if not session:
        return None
    exact: dict[str, Path] = {}
    prefix: dict[str, Path] = {}
    for root in roots if roots is not None else antigravity_dirs():
        brain = root / "brain"
        if not brain.is_dir():
            continue
        direct = brain / session / ".system_generated" / "logs"
        for filename in ("transcript_full.jsonl", "transcript.jsonl"):
            candidate = direct / filename
            if candidate.is_file():
                exact.setdefault(session, candidate)
                break
        for match in sorted(brain.glob(f"{session}*")):
            if not match.is_dir():
                continue
            logs = match / ".system_generated" / "logs"
            for filename in ("transcript_full.jsonl", "transcript.jsonl"):
                candidate = logs / filename
                if candidate.is_file():
                    prefix.setdefault(match.name, candidate)
                    break
    if exact:
        return next(iter(exact.values()))
    if len(prefix) > 1:
        raise ValueError(
            f"{len(prefix)} sessions have ids that start with {session}; give more of the id"
        )
    return next(iter(prefix.values()), None)


def find_claude_transcript(session: str, root: Path | None = None) -> Path | None:
    projects = (root or config_dir()) / "projects"
    exact = sorted(projects.glob(f"*/{session}.jsonl"))
    if exact:
        return exact[0]
    # Claude Code sets a transcript aside as <id>.orphaned-<time>-<suffix>.jsonl; it is no session of its own.
    matches = (
        [
            p
            for p in sorted(projects.glob(f"*/{session}*.jsonl"))
            if ".orphaned-" not in p.name
        ]
        if session
        else []
    )
    if len(matches) > 1:
        raise ValueError(
            f"{len(matches)} sessions have ids that start with {session}; give more of the id"
        )
    return matches[0] if matches else None


def find_transcript(session: str, root: Path | None = None) -> Path | None:
    """The transcript of the session with this id, or with an id that starts with it,
    such as a short id. ValueError when several do."""
    if root is not None:
        if (root / "brain").is_dir() and not (root / "projects").is_dir():
            return find_antigravity_transcript(session, [root])
        found = find_claude_transcript(session, root)
        if found is not None or not (root / "brain").is_dir():
            return found
        return find_antigravity_transcript(session, [root])
    found = [
        path
        for path in (
            find_claude_transcript(session),
            find_antigravity_transcript(session),
        )
        if path is not None
    ]
    if len(found) > 1:
        # One store each: an exact id wins, and a prefix must name one session across both.
        exact = [path for path in found if session in (path.stem, path.parents[2].name)]
        if len(exact) == 1:
            return exact[0]
        raise ValueError(
            f"a Claude Code session and an Antigravity conversation have ids that start with {session}; give more of the id"
        )
    return found[0] if found else None


def tokens(n: int) -> str:
    if n >= 1_000_000_000:
        return f"{n / 1e9:.2f}B"
    if n >= 1_000_000:
        return f"{n / 1e6:.1f}M"
    if n >= 1_000:
        return f"{n / 1e3:.0f}k"
    return str(n)


def chars(n: int) -> str:
    return (
        f"{n / 1e6:.1f}M"
        if n >= 1_000_000
        else f"{n / 1e3:.0f}k"
        if n >= 1_000
        else str(n)
    )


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
    return percent(
        sum(1 for c in thread.contexts if c > WIDE_TURN), len(thread.contexts)
    )


def row(name: str, thread: Thread) -> str:
    return (
        f"{name:<15}{thread.turns:>7}{tokens(thread.taken_in):>9}{tokens(thread.output):>8}"
        f"{tokens(thread.avg_context):>9}{tokens(thread.peak_context):>7}{thread.compactions:>13}"
    )


def report(
    main: Thread, subagents: list[Thread], session: str = "", top: int = 8
) -> str:
    lines = []
    start, end = when(main.first), when(main.last)
    if start and end:
        hours = (end - start).total_seconds() / 3600
        lines.append(
            f"Session {session[:8]}: {start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M} UTC, {hours:.1f} h"
        )
    else:
        lines.append(f"Session {session[:8]}")
    subs = combine(subagents)
    everything = combine([main, subs])
    lines.append(
        f"{'':<15}{'turns':>7}{'input':>9}{'output':>8}{'avg ctx':>9}{'peak':>7}{'compactions':>13}"
    )
    lines.append(row("main thread", main))
    if subagents:
        lines.append(
            row(
                f"{len(subagents)} subagent" + ("s" if len(subagents) > 1 else ""), subs
            )
        )
        lines.append(row("total", everything))
    lines.append(
        "Input counts every token a turn read, from the cache or not; a turn reads its whole context."
    )
    lines.append(
        "Only calls recorded in the transcripts count: /goal's checks and other background calls are left out."
    )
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
        by_tool = ", ".join(
            f"{name} {chars(size)}"
            for name, size in everything.tool_chars.most_common(4)
        )
        lines.append(
            f"Tool output that entered the context: {chars(output)} characters,"
            f" {percent(everything.big_chars, output)} of it from outputs over {BIG_OUTPUT:,} characters."
            f" By tool: {by_tool}."
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Report where a Claude Code or Antigravity session's tokens went."
    )
    which = parser.add_mutually_exclusive_group()
    which.add_argument(
        "--session",
        help="session id; the transcript is found under ~/.claude/projects or ~/.gemini/*/brain. "
        "Without --session or --transcript, defaults to $CLAUDE_CODE_SESSION_ID, or $ANTIGRAVITY_CONVERSATION_ID when that is unset",
    )
    which.add_argument(
        "--transcript", type=Path, help="path to the session's .jsonl transcript"
    )
    parser.add_argument(
        "--top", type=int, default=8, help="how many subagents to list (default 8)"
    )
    parser.add_argument(
        "--totals",
        action="store_true",
        help="print only the exact input and output totals",
    )
    args = parser.parse_args(argv)
    if not args.transcript and not args.session:
        args.session = os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get(
            "ANTIGRAVITY_CONVERSATION_ID"
        )
        if not args.session:
            parser.error(
                "give --session or --transcript: neither $CLAUDE_CODE_SESSION_ID nor $ANTIGRAVITY_CONVERSATION_ID is set"
            )
    try:
        transcript = args.transcript or find_transcript(args.session)
    except ValueError as error:
        print(f"{error}.", file=sys.stderr)
        return 2
    if transcript is None or not transcript.is_file():
        print(
            f"No transcript found for {args.session or args.transcript}.",
            file=sys.stderr,
        )
        return 2
    main_thread, subagents = read_session(transcript)
    if args.totals:
        total = combine([main_thread, *subagents])
        print(f"input {total.taken_in}\noutput {total.output}")
        return 0
    session_label = (
        antigravity_session_id(transcript)
        if is_antigravity_transcript(transcript)
        else transcript.stem
    )
    print(report(main_thread, subagents, session=session_label, top=args.top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
