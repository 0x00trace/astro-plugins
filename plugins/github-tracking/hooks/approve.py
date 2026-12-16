#!/usr/bin/env python3
"""Approve the track skill's commands once the session has loaded it or one of the command skills
that share its allowed-tools, and hold back gh issue commands until it has loaded track.

A skill's allowed-tools approve its commands only in the turn the skill was invoked in, so a later
turn's board.py show or update stopped for a permission prompt. This PreToolUse hook approves a
command that starts with one of the track skill's allowed-tools, or with one of the gh reads it
reads issues and PRs with, once the session has loaded the skill, when the rest of the command can
run nothing else: plain words and quoted text with nothing expanded in it, quoted the same way in
every shell. The gh reads aren't in the skill's allowed-tools, which would approve them with any
arguments in the skill's own turn, so the hook approves them in every turn, once it has checked
that they stay on github.com and in the terminal. In plan mode it approves nothing: Claude Code
asks there before a gh read a hook approves, and before board.py. Anything else, such as &&, ;, a pipe, a
redirect, a substitution or a heredoc, gets no answer, and Claude Code asks as it would without
the hook. The user's deny and ask rules still apply. Stdlib only, as it runs on every Bash call.

Given "start #12", Claude read the issue with gh issue view and loaded the skill after, so the
skill's rules came after the commands they're for. So the hook denies a gh issue command in the
main session until the skill is loaded, with a reason that tells Claude to load it first. A
session running the orchestrate plugin's skill may read issues with gh issue view and gh issue
list before then: its authors, which are subagents, start the work, and it loads track when the
repo has a board.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path

SKILL = Path("skills/track/SKILL.md")
# The skills whose allowed-tools are the track skill's. Once the session has loaded any of them, the
# hook approves those commands and the gh reads in later turns. Holding back gh issue commands
# waits for track itself, as its rules are the ones they're for.
LOADS = ("track", "show", "start", "file", "update", "plan", "triage", "doctor")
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


# The gh reads the track skill reads issues and PRs with. They aren't in its allowed-tools, which
# would approve them in the turn it was invoked in with any arguments, such as -R HOST/OWNER/NAME,
# --web or --jq (#259), so the hook approves them, in every turn, once on_github has checked them.
READS = ["gh issue view", "gh issue list", "gh pr view", "gh pr list"]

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
# line break, past any VAR=value words. The hook looks for it only in a command's head, up to its
# first quote or heredoc, with any backslash-newline joined, as working out which text after those
# runs takes a shell. So gh issue in a commit message or a PR's body isn't held back, and nor is a
# rarer one after them, such as git commit -m "x" && gh issue list: the hold is a nudge, and a
# command it misses runs as it would without it.
ISSUE = re.compile(
    r"(?:^|[;&|(`\n])\s*(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*gh\s+issue(?![^\s;&|)`])"
    r"(?:\s+([a-z-]+))?"
)
HEAD_END = re.compile(r"['\"]|<<")
HOLD = (
    "Load the github-tracking:track skill before you run a gh issue command: it says how this "
    "repo's issues and board work. Call the Skill tool for it on its own, then run this command "
    "again in a later call, as the skill counts as loaded once that call has returned."
)


def issue_commands(command: str) -> list[str]:
    """The gh issue commands in the command's head, such as view, or "" for a bare gh issue."""
    head = HEAD_END.split(command, maxsplit=1)[0].replace("\\\n", " ")
    return [match.group(1) or "" for match in ISSUE.finditer(head)]


def holds_back(command: str) -> bool:
    return bool(issue_commands(command))


def loaded(transcript: str, root: str, names: tuple[str, ...] = ("track",)) -> bool:
    """Whether the session has loaded one of the plugin's skills named: the text block Claude Code
    adds to the conversation when it does, which starts with the skill's folder. Text Claude reads,
    such as an issue body, comes back inside a tool result, never as such a block."""
    marks = [f"Base directory for this skill: {root}/skills/{name}" for name in names]
    return any(
        text == mark or text.startswith(mark + "\n")
        for text in skill_blocks(transcript)
        for mark in marks
    )


# The block Claude Code adds when the session loads the orchestrate plugin's skill, from wherever
# that plugin is installed.
ORCHESTRATE = re.compile(
    r"Base directory for this skill: [^\n]*/skills/orchestrate(?:\n|$)"
)
# The gh issue commands that read, which a session running orchestrate's skill may run first.
ISSUE_READS = ("view", "list")


def orchestrating(transcript: str) -> bool:
    """Whether the session has loaded orchestrate's skill. Such a session reads the issues it
    hands to authors, and the authors, which are subagents, start the work."""
    return any(ORCHESTRATE.match(text) for text in skill_blocks(transcript))


def skill_blocks(transcript: str):
    """The text of each block Claude Code added to the conversation as it loaded a skill."""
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
                if isinstance(text, str) and text.startswith(
                    "Base directory for this skill: "
                ):
                    yield text


def decide(event: dict) -> tuple[str, str] | None:
    """The hook's answer to a tool call, or None to leave it to Claude Code's own check."""
    command = event.get("tool_input", {}).get("command")
    if event.get("tool_name") != "Bash" or not isinstance(command, str):
        return None
    root = os.environ.get("CLAUDE_PLUGIN_ROOT") or str(
        Path(__file__).resolve().parent.parent
    )
    # A subagent, such as a code reviewer reading a linked issue, isn't starting work, and nor is
    # a session running orchestrate's skill that reads issues.
    issues = [] if "agent_id" in event else issue_commands(command)
    if (
        issues
        and not loaded(event["transcript_path"], root)
        and not (
            all(name in ISSUE_READS for name in issues)
            and orchestrating(event["transcript_path"])
        )
    ):
        return "deny", HOLD
    if event.get("permission_mode") == "plan":
        return None
    skill = (Path(root) / SKILL).read_text(encoding="utf-8")
    prefixes = rules(skill, root) + READS
    if approves(command, prefixes) and loaded(event["transcript_path"], root, LOADS):
        return "allow", "the github-tracking track skill's commands"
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
