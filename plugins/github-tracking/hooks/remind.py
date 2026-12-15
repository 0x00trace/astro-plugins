#!/usr/bin/env python3
"""After a Bash command that opened or merged a pull request, add a line to the conversation that
says what the board needs next.

The track skill's rules for what follows a pull request hold only as long as Claude remembers
them, often many turns after it loaded the skill: move the issue to In Review, tick its criteria,
move merged work to Done, and post the status update after the last merge. About half the sessions
that opened a PR never moved its issue to In Review, and about half that merged one posted no
status update (#273). So this PostToolUse hook reminds Claude right after the command.

It finds gh pr create and gh pr merge as approve.py's hold finds gh issue, in a command's head, up
to its first quote or heredoc, so one in a commit message or a PR's body doesn't count. It reads
the merge's own words with their quotes taken off, as Code Mode's $ quotes each value it splices
in, to tell a merge from one that turns auto-merge on or off. It adds nothing for a
subagent's command or one that failed, and any failure of its own leaves the command's result as
it was. Stdlib only, as it runs after every Bash call.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from approve import HEAD_END, loaded

# gh pr create or gh pr merge where a command starts, as approve.ISSUE finds gh issue, and the
# rest of that command, up to the next one.
PR = re.compile(
    r"(?:^|[;&|(`\n])\s*(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*gh\s+pr\s+(create|merge)"
    r"(?![^\s;&|)`])([^;&|)`\n]*)"
)
# gh pr merge's flags that take a value, as the word after them or after =.
VALUED = frozenset(
    ("-R", "--repo", "-b", "--body", "-F", "--body-file", "-t", "--subject", "-A")
    + ("--author-email", "--match-head-commit")
)


# Where a command ends, and where a word ends.
ENDS = ";&|()\n"
BREAKS = " \t\r<>" + ENDS
# A redirect, such as > FILE, 2>/dev/null or 2>&1, whose target is in it when it ends in &N.
REDIRECT = re.compile(r"\d*(?:>>|>\||<>|<<<|[<>])(&\d*-?)?")


def word_at(rest: str, i: int) -> tuple[str | None, int]:
    """The word that starts at i, with its quotes taken off as a shell does, and where it ends.
    None for a word with $ or a backtick outside single quotes, which only the shell can fill in.
    Raises ValueError at an unclosed quote."""
    out, filled = [], False
    while i < len(rest) and rest[i] not in BREAKS:
        c = rest[i]
        if c == "'":
            end = rest.index("'", i + 1)
            out.append(rest[i + 1 : end])
            i = end + 1
        elif c == '"':
            i += 1
            while rest[i] != '"':
                if rest[i] == "\\" and rest[i + 1] in '"\\$`':
                    i += 1
                elif rest[i] in "$`":
                    filled = True
                out.append(rest[i])
                i += 1
            i += 1
        elif c == "\\" and i + 1 < len(rest):
            out.append(rest[i + 1])
            i += 2
        else:
            filled = filled or c in "$`"
            out.append(c)
            i += 1
    return (None if filled else "".join(out)), i


def words_of(rest: str) -> list[str | None]:
    """The words of a command up to the next one, as word_at gives them, as Code Mode's $
    single-quotes each value it splices in. A redirect and its target aren't words, and an
    unclosed quote ends them."""
    words, i = [], 0
    try:
        while i < len(rest):
            if rest[i] in " \t\r":
                i += 1
                continue
            if rest[i] in ENDS:
                break
            redirect = REDIRECT.match(rest, i)
            if redirect:
                i = redirect.end()
                if not redirect[1]:
                    while i < len(rest) and rest[i] in " \t":
                        i += 1
                    _, i = word_at(rest, i)
                continue
            word, i = word_at(rest, i)
            words.append(word)
    except (ValueError, IndexError):
        pass
    return words


def merge_target(words: list[str | None]) -> tuple[str | None, list[str | None]]:
    """gh pr merge's PR, as its number, URL or branch, "" for the current branch's, or None when
    the shell fills it in, and its -R option as gh pr checks and gh pr view take it, or none."""
    ref, repo, i = "", [], 0
    while i < len(words):
        word = words[i]
        if word is not None and word.startswith("-R") and len(word) > 2:
            repo = ["-R", word[2:].removeprefix("=")]
        elif word is not None and word.startswith("-"):
            name, eq, value = word.partition("=")
            if name in VALUED and not eq:
                value = words[i + 1] if i + 1 < len(words) else ""
                i += 1
            if name in ("-R", "--repo"):
                repo = ["-R", value]
        elif ref == "":
            ref = word
        i += 1
    return ref, repo


def reminder(command: str, root: str, has_track: bool) -> str | None:
    """The line for a command that opened or merged a PR, or None for any other."""
    joined = command.replace("\\\n", " ")
    head = HEAD_END.split(joined, maxsplit=1)[0]
    found = PR.search(head)
    if not found:
        return None
    verb, words = found[1], words_of(joined[found.end(1) :])
    board = f"python3 {root}/scripts/board.py"
    theirs = "In a repo that isn't theirs, change its board only as they asked."
    if verb == "create":
        line = (
            f"A pull request was opened. In the user's own repo, run `{board} sync` now, "
            "which moves the issue it closes to In Review, and tick the issue's acceptance "
            f"criteria you've checked with `{board} tick`. {theirs}"
        )
    elif "--disable-auto" in words:
        return None
    elif "--auto" in words:
        ref, repo = merge_target(words)
        # What the shell fills in stays a placeholder, said after the commands.
        given = ([ref] if ref != "" else []) + repo
        filled = {"N": None in given[:1], "OWNER/NAME": None in repo}
        pr = " ".join(
            "N"
            if w is None and k == 0 and ref is None
            else "OWNER/NAME"
            if w is None
            else shlex.quote(w)
            for k, w in enumerate(given)
        )
        pr = f" {pr}" if pr else ""
        placeholders = " and ".join(
            f"{p} the pull request's {'number' if p == 'N' else 'repo'}"
            for p, used in filled.items()
            if used
        )
        line = (
            "Auto-merge is on, so the pull request merges once the checks its default branch "
            f"requires pass. Wait for the merge (`gh pr checks{pr} --watch`, then "
            f"`gh pr view{pr} --json state`"
            + (f", with {placeholders}" if placeholders else "")
            + f"). Then, in the user's own repo, run `{board} sync` and post the status "
            f"update. {theirs}"
        )
    else:
        line = (
            f"A pull request was merged. In the user's own repo, run `{board} sync` now, which "
            "moves what it closed to Done, and once the last merge the user asked for is done, "
            "post the board's status update by the update skill (`github-tracking:update`). "
            + theirs
        )
    if not has_track:
        line = (
            "Load the github-tracking:track skill first, on its own: it has the rules for the "
            "board. " + line
        )
    return "github-tracking: " + line


def failed(response: object) -> bool:
    """Whether the command's result says it failed or was stopped."""
    if not isinstance(response, dict):
        return False
    if (
        response.get("interrupted")
        or response.get("is_error")
        or response.get("isError")
    ):
        return True
    return any(
        isinstance(response.get(key), int) and response[key] != 0
        for key in ("exitCode", "exit_code", "returnCode")
    )


def decide(event: dict) -> str | None:
    """The line to add after a tool call, or None to add nothing."""
    command = event.get("tool_input", {}).get("command")
    if event.get("tool_name") != "Bash" or not isinstance(command, str):
        return None
    # A subagent, such as a reviewer, doesn't open or merge the work.
    if "agent_id" in event or failed(event.get("tool_response")):
        return None
    root = os.environ.get("CLAUDE_PLUGIN_ROOT") or str(
        Path(__file__).resolve().parent.parent
    )
    # Most commands aren't these, so the transcript is read only for one that is.
    if reminder(command, root, True) is None:
        return None
    try:
        has_track = loaded(event["transcript_path"], root)
    except (OSError, KeyError, ValueError):
        has_track = False
    return reminder(command, root, has_track)


def main() -> int:
    try:
        line = decide(json.load(sys.stdin))
    except Exception:  # noqa: BLE001 - any failure leaves the command's result as it was
        return 0
    if line:
        json.dump(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PostToolUse",
                    "additionalContext": line,
                }
            },
            sys.stdout,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
