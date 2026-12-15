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
in, with its quoted text left out, to tell a merge from one that turns auto-merge on or off. It
doesn't name the pull request to wait on: only the shell knows what a variable or a redirect in
the command holds, so Claude, which wrote the command, names it. It adds nothing for a
subagent's command or one that failed, and any failure of its own leaves the command's result as
it was. Stdlib only, as it runs after every Bash call.
"""

from __future__ import annotations

import json
import os
import re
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
# Quoted text, which can't hold an option of the command around it, and where a command ends: at
# ;, |, a parenthesis, a line break, or an & that isn't part of a redirect such as 2>&1.
QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
ENDS = re.compile(r"[;|()\n]|(?<![<>])&")


def options_of(rest: str) -> list[str]:
    """The words of a command up to the next one, with its quoted text left out: enough to tell
    --auto from text that holds it, as in --body 'use --auto', whatever Code Mode's $ quoted."""
    return ENDS.split(QUOTED.sub(" ", rest), maxsplit=1)[0].split()


def reminder(command: str, root: str, has_track: bool) -> str | None:
    """The line for a command that opened or merged a PR, or None for any other."""
    joined = command.replace("\\\n", " ")
    head = HEAD_END.split(joined, maxsplit=1)[0]
    # One call can hold several PR commands: answer the most pressing, a merge before auto-merge
    # turned on, and that before a PR opened. Turning auto-merge off does nothing to answer.
    kinds = []
    for found in PR.finditer(head):
        words = options_of(joined[found.end(1) :])
        if found[1] == "create":
            kinds.append("create")
        elif "--auto" in words:
            kinds.append("auto")
        elif "--disable-auto" not in words:
            kinds.append("merge")
    if not kinds:
        return None
    kind = max(kinds, key=("create", "auto", "merge").index)
    board = f"python3 {root}/scripts/board.py"
    theirs = "In a repo that isn't theirs, change its board only as they asked."
    if kind == "create":
        line = (
            f"A pull request was opened. In the user's own repo, run `{board} sync` now, "
            "which moves the issue it closes to In Review, and tick the issue's acceptance "
            f"criteria you've checked with `{board} tick`. {theirs}"
        )
    elif kind == "auto":
        line = (
            "Auto-merge is on, so the pull request merges once the checks its default branch "
            "requires pass. Wait for it to merge, as with `gh pr checks --watch` and then "
            "`gh pr view --json state` on that pull request, before you run "
            f"`{board} sync` and, in the user's own repo, post the status update. {theirs}"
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
