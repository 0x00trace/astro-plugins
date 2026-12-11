#!/usr/bin/env python3
"""Approve, in any turn, the Bash commands the track skill's allowed-tools approve.

A skill's allowed-tools approve its commands only in the turn the skill was invoked in, so a later
turn's board.py show or update stopped for a permission prompt. This PreToolUse hook reads the
track skill's allowed-tools and approves a command that starts with one of them only when the rest
of it can run nothing else: plain words, quoted text with nothing expanded in it, and the quoted
heredoc the skill passes a body in. Anything else, such as &&, ;, a pipe, a redirect or another
substitution, gets no answer, and Claude Code asks as it would without the hook. The user's deny
and ask rules still apply. Stdlib only, as it runs on every Bash call.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

SKILL = Path("skills/track/SKILL.md")
# A rule the hook can follow: Bash(PREFIX *), as the track skill writes each of its rules.
RULE = re.compile(r"Bash\(([^()]+?) \*\)")
# Characters a word may hold outside quotes, none of which the shell treats as syntax.
BARE = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_@%+=:,./#-"
)
# The body form the track skill gives: --body "$(cat <<'WORD' ... WORD )". The shell expands
# nothing in a heredoc whose word is quoted, and ends it at the first line that reads as the word.
HEREDOC = re.compile(
    r"\"\$\(cat <<'([A-Za-z_][A-Za-z0-9_]*)'\n(.*?)\n\1\n\)\"", re.DOTALL
)


def rules(skill: str, root: str) -> list[str]:
    """The command prefixes of the skill's allowed-tools, with the plugin's folder put in."""
    front = re.match(r"---\n(.*?)\n---\n", skill, re.DOTALL)
    line = re.search(r"^allowed-tools:(.*)$", front[1] if front else "", re.MULTILINE)
    if not line:
        return []
    return [p.replace("${CLAUDE_PLUGIN_ROOT}", root) for p in RULE.findall(line[1])]


def inert(text: str) -> bool:
    """Whether the shell would run nothing in text but hand it to the command as arguments."""
    i, start = 0, True
    while i < len(text):
        c = text[i]
        if c in " \t":
            i, start = i + 1, True
            continue
        if c == '"' and text.startswith("\"$(cat <<'", i):
            m = HEREDOC.match(text, i)
            if not m or m[1] in m[2].split("\n"):
                return False
            i, start = m.end(), False
            continue
        if c == "'":
            end = text.find("'", i + 1)
            if end < 0:
                return False
            i, start = end + 1, False
            continue
        if c == '"':
            end = i + 1
            while end < len(text) and text[end] != '"':
                if text[end] in "$`\\":
                    return False
                end += 1
            if end == len(text):
                return False
            i, start = end + 1, False
            continue
        # A # that starts a word starts a comment.
        if c in BARE and not (c == "#" and start):
            i, start = i + 1, False
            continue
        return False
    return True


def approves(command: str, prefixes: list[str]) -> bool:
    for prefix in prefixes:
        if command == prefix:
            return True
        if command.startswith(prefix + " ") and inert(command[len(prefix) + 1 :]):
            return True
    return False


def main() -> int:
    try:
        event = json.load(sys.stdin)
        if event.get("tool_name") != "Bash" or event.get("permission_mode") == "plan":
            return 0
        command = event.get("tool_input", {}).get("command")
        root = os.environ.get("CLAUDE_PLUGIN_ROOT") or str(
            Path(__file__).resolve().parent.parent
        )
        prefixes = rules((Path(root) / SKILL).read_text(encoding="utf-8"), root)
        if not isinstance(command, str) or not approves(command, prefixes):
            return 0
    except Exception:  # noqa: BLE001 - any failure leaves the call to Claude Code's own check
        # Any failure leaves the call to Claude Code's own check.
        return 0
    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "allow",
                "permissionDecisionReason": "the github-tracking track skill's allowed-tools",
            }
        },
        sys.stdout,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
