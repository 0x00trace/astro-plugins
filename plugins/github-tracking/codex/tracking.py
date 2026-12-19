"""Codex Bash hook for GitHub Tracking. No writes, network, or permission grants."""

import json
import re
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TRACK = ROOT / "skills" / "track" / "SKILL.md"

# As in the original plugin, inspect just the command head. Quoted prose in a
# commit message, PR body or heredoc must never count as a command.
HEAD_END = re.compile(r"""['"]|<<""")
START = r"(?:^|[;&|(\x60\n])\s*(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*gh\s+"
END = r"(?![^\s;&|)\x60])"
ISSUE = re.compile(START + r"issue" + END)


def subagent(transcript):
    """Codex may identify a child in session metadata instead of the hook event."""
    if not transcript or not Path(transcript).is_file():
        return False
    with open(transcript, encoding="utf-8", errors="replace") as lines:
        first = json.loads(next(lines, "{}"))
    source = first.get("payload", {}).get("source")
    return (
        first.get("type") == "session_meta"
        and isinstance(source, dict)
        and "subagent" in source
    )


def loaded(transcript):
    """Recognize an explicit skill injection or a complete read from the installed file.

    A catalog listing, a prompt naming the skill and the command asking to read
    it don't count. If the host doesn't provide a usable log, skip the hold.
    """
    if not transcript or not Path(transcript).is_file():
        return True
    skill = TRACK.read_text(encoding="utf-8").strip()
    # Code mode may wrap a shell result in another JSON string.
    variants = (
        skill,
        json.dumps(skill, ensure_ascii=False)[1:-1],
        json.dumps(skill)[1:-1],
    )
    seen_call = False
    with open(transcript, encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if '"response_item"' not in line:
                continue
            if '"function_call"' in line or '"custom_tool_call"' in line:
                seen_call = True
            if "# Track work on GitHub" not in line:
                continue
            row = json.loads(line)
            if row.get("type") != "response_item":
                continue
            item = row["payload"]
            if item.get("type") == "message" and item.get("role") == "user":
                for block in item.get("content", []):
                    value = block.get("text", "")
                    if (
                        value.startswith(
                            "<skill>\n<name>github-tracking:track</name>\n"
                        )
                        and f"<path>{TRACK}</path>" in value
                        and skill in value
                    ):
                        return True
            if item.get("type") in ("function_call_output", "custom_tool_call_output"):
                output = item.get("output", "")
                if isinstance(output, list):
                    output = "\n".join(part.get("text", "") for part in output)
                if any(text in output for text in variants):
                    return True
    return not seen_call


def decide(event):
    if event.get("tool_name") != "Bash" or event.get("agent_id"):
        return None
    command = event["tool_input"]["command"]
    command = command.replace("\\\n", " ")
    head = HEAD_END.split(command, maxsplit=1)[0]
    name = event["hook_event_name"]
    if name == "PreToolUse" and ISSUE.search(head):
        if subagent(event.get("transcript_path")) or loaded(
            event.get("transcript_path")
        ):
            return None
        return {
            "hookEventName": name,
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                "Read $github-tracking:track before using gh issue. Run this by itself: "
                f"cat {shlex.quote(str(TRACK))}\n"
                "Then apply its rules and retry the requested command if appropriate."
            ),
        }
    return None


def main():
    try:
        answer = decide(json.load(sys.stdin))
        if answer:
            json.dump({"hookSpecificOutput": answer}, sys.stdout)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # Codex's transcript is optional and its format isn't a stable API.
        return


if __name__ == "__main__":
    main()
