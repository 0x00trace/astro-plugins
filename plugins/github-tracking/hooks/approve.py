#!/usr/bin/env python3
"""Approve, in later turns, the Bash commands the track skill's allowed-tools approve, and hold
back gh issue commands until the session has loaded the skill.

A skill's allowed-tools approve its commands only in the turn the skill was invoked in, so a later
turn's board.py show or update stopped for a permission prompt. This PreToolUse hook approves a
command that starts with one of the track skill's allowed-tools, once the session has loaded the
skill, when the rest of the command can run nothing else: plain words and quoted text with nothing
expanded in it, quoted the same way in every shell. Anything else, such as &&, ;, a pipe, a
redirect, a substitution or a heredoc, gets no answer, and Claude Code asks as it would without
the hook. The user's deny and ask rules still apply. Stdlib only, as it runs on every Bash call.

Given "start #12", Claude read the issue with gh issue view and loaded the skill after, so the
skill's rules came after the commands they're for. So the hook denies a gh issue command in the
main session until the skill is loaded, with a reason that tells Claude to load it first.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path

SKILL = Path("skills/track/SKILL.md")
# A rule the hook can follow: Bash(PREFIX *), as the track skill writes each of its rules.
RULE = re.compile(r"Bash\(([^()]+?) \*\)")
# Characters a word may hold outside quotes, none of which a shell treats as syntax.
BARE = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_@%+=:,./#-"
)


def rules(skill: str, root: str) -> list[str]:
    """The command prefixes of the skill's allowed-tools, with the plugin's folder put in."""
    front = re.match(r"---\n(.*?)\n---\n", skill, re.DOTALL)
    line = re.search(r"^allowed-tools:(.*)$", front[1] if front else "", re.MULTILINE)
    if not line:
        return []
    return [p.replace("${CLAUDE_PLUGIN_ROOT}", root) for p in RULE.findall(line[1])]


def inert(text: str) -> bool:
    """Whether every shell would run nothing in text but hand it to the command as arguments:
    words of BARE, text in single quotes, a quote written as \', and text in double quotes with
    none of $, backtick, backslash or ! in it. A heredoc isn't taken: shells end one at different
    lines, and bash ends one in $(...) at a line that only starts with its word."""
    if "\0" in text:
        return False
    i, start = 0, True
    while i < len(text):
        c = text[i]
        if c in " \t":
            i, start = i + 1, True
            continue
        if c == "'":
            end = text.find("'", i + 1)
            if end < 0:
                return False
            i, start = end + 1, False
            continue
        if text.startswith("\\'", i):
            i, start = i + 2, False
            continue
        if c == '"':
            end = i + 1
            while end < len(text) and text[end] != '"':
                if text[end] in "$`\\!":
                    return False
                end += 1
            if end == len(text):
                return False
            i, start = end + 1, False
            continue
        # A # that starts a word starts a comment, and zsh reads =WORD as the path of WORD.
        if c in BARE and not (c in "#=" and start):
            i, start = i + 1, False
            continue
        return False
    return True


# A repo as gh takes it with -R: OWNER/NAME. HOST/OWNER/NAME would send the call to another host.
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def on_github(words: list[str]) -> bool:
    """Whether a gh read stays on github.com and in the terminal: no -R or --repo naming another
    host, no URL of another host, no --web or -w, which opens a browser at its URL, and no --jq,
    -q, --template or -t, whose jq and templates read the environment, such as GH_TOKEN."""
    for i, word in enumerate(words):
        if "://" in word and not word.startswith("https://github.com/"):
            return False
        repo = None
        if word.startswith("--"):
            name, eq, value = word[2:].partition("=")
            if name in ("web", "jq", "template"):
                return False
            if name == "repo":
                repo = value if eq else (words[i + 1] if i + 1 < len(words) else "")
        elif word.startswith("-") and len(word) > 1:
            # One-letter flags run together, up to the first that takes the rest as its value:
            # -R, or one followed by what isn't a letter, as in -L5 or a search's -label:x.
            for k, letter in enumerate(word[1:], 1):
                if letter in "wqt":
                    return False
                if letter == "R":
                    rest = word[k + 1 :].removeprefix("=")
                    repo = rest or (words[i + 1] if i + 1 < len(words) else "")
                    break
                if not letter.isalpha():
                    break
        if repo is not None and not REPO.fullmatch(repo):
            return False
    return True


def approves(command: str, prefixes: list[str]) -> bool:
    for prefix in prefixes:
        if command == prefix:
            return True
        rest = command[len(prefix) + 1 :]
        if not command.startswith(prefix + " ") or not inert(rest):
            continue
        if not prefix.startswith("gh ") or on_github(shlex.split(rest)):
            return True
    return False


# A gh issue command where a command starts: at the start, or after ;, &, |, (, a backtick or a
# line break, past any VAR=value words. It's matched in code(command), with the text that runs
# nothing taken out, such as a commit message that names the command.
ISSUE = re.compile(
    r"(?:^|[;&|(`\n])\s*(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*gh\s+issue(?![^\s;&|)`])"
)
HOLD = (
    "Load the github-tracking:track skill before you run a gh issue command: it says how this "
    "repo's issues and board work. Call the Skill tool for it on its own, then run this command "
    "again in a later call, as the skill counts as loaded once that call has returned."
)


# A heredoc's body, up to the line that starts with its word, with any tabs before it.
HEREDOC = re.compile(
    r"(?<!<)<<-?[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1([^\n]*)\n.*?(?:\n[ \t]*\2(?![A-Za-z0-9_])|\Z)",
    re.DOTALL,
)


def code(command: str) -> str:
    """The command with the text that runs nothing taken out: heredoc bodies, text in single
    quotes, and text in double quotes but for the $(...) and backtick substitutions in it."""
    command = HEREDOC.sub(lambda m: f"<<{m[2]}{m[3]}\n{m[2]}", command)
    out, i, quoted = [], 0, False
    while i < len(command):
        c = command[i]
        if c == "\\":
            out.append("" if quoted else command[i : i + 2])
            i += 2
        elif c == '"':
            quoted = not quoted
            out.append(c)
            i += 1
        elif c == "'" and not quoted:
            end = command.find("'", i + 1)
            i = len(command) if end < 0 else end + 1
            out.append("''")
        elif quoted and command.startswith("$(", i):
            depth, j = 0, i + 1
            while j < len(command):
                depth += {"(": 1, ")": -1}.get(command[j], 0)
                if depth == 0:
                    break
                j += 1
            out.append(command[i : j + 1])
            i = j + 1
        elif quoted and c == "`":
            end = command.find("`", i + 1)
            end = len(command) if end < 0 else end + 1
            out.append(command[i:end])
            i = end
        else:
            out.append("" if quoted else c)
            i += 1
    return "".join(out)


def holds_back(command: str) -> bool:
    return ISSUE.search(code(command)) is not None


def loaded(transcript: str, root: str) -> bool:
    """Whether the session has loaded the track skill: the text block Claude Code adds to the
    conversation when it does, which starts with the skill's folder. Text Claude reads, such as an
    issue body, comes back inside a tool result, never as such a block."""
    mark = f"Base directory for this skill: {root}/skills/track"
    with open(transcript, encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if "Base directory for this skill: " not in line:
                continue
            entry = json.loads(line)
            # Claude Code marks the block it adds as meta; a prompt that starts with the mark isn't.
            if entry.get("type") != "user" or entry.get("isMeta") is not True:
                continue
            content = entry.get("message", {}).get("content")
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict) or block.get("type") != "text":
                    continue
                text = block.get("text")
                if isinstance(text, str) and (
                    text == mark or text.startswith(mark + "\n")
                ):
                    return True
    return False


def decide(event: dict) -> tuple[str, str] | None:
    """The hook's answer to a tool call, or None to leave it to Claude Code's own check."""
    command = event.get("tool_input", {}).get("command")
    if event.get("tool_name") != "Bash" or not isinstance(command, str):
        return None
    root = os.environ.get("CLAUDE_PLUGIN_ROOT") or str(
        Path(__file__).resolve().parent.parent
    )
    # A subagent, such as a code reviewer reading a linked issue, isn't starting work.
    if (
        "agent_id" not in event
        and holds_back(command)
        and not loaded(event["transcript_path"], root)
    ):
        return "deny", HOLD
    if event.get("permission_mode") == "plan":
        return None
    prefixes = rules((Path(root) / SKILL).read_text(encoding="utf-8"), root)
    if approves(command, prefixes) and loaded(event["transcript_path"], root):
        return "allow", "the github-tracking track skill's allowed-tools"
    return None


def main() -> int:
    try:
        answer = decide(json.load(sys.stdin))
    except Exception:  # noqa: BLE001 - any failure leaves the call to Claude Code's own check
        return 0
    if answer is None:
        return 0
    decision, reason = answer
    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": decision,
                "permissionDecisionReason": reason,
            }
        },
        sys.stdout,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
