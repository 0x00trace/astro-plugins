"""Checks that a GitHub Actions workflow's gate job, CI passed, needs every other job in it.

The default branch requires only the check CI passed. Its job fails when a job in its needs failed
or was cancelled, so a job left out of needs can fail while a pull request merges anyway. The gate
pull request /github-tracking:init offers copies this file to .github/scripts/ in the repo, and the
CI passed job runs it on its own workflow, so it fails whichever job is left out, even the one
that runs the tests. Every key under jobs counts as a job, written on one line or with an anchor
too, but for one that runs after the gate, by needing it or a job that does.

Usage: python3 .github/scripts/check_ci_gate.py [WORKFLOW]

WORKFLOW is the workflow file the gate job is in, .github/workflows/ci.yml by default.

Prints one line for each problem and exits 1 if there is any. Reads the YAML GitHub's workflows
use with only the standard library, as Python 3.11 has no YAML parser: block mappings, and needs
as a flow list, a block list or one job.
"""

import re
import sys
from pathlib import Path

GATE = "CI passed"
WORKFLOW = Path(__file__).resolve().parents[1] / "workflows" / "ci.yml"


def lines_of(text):
    """Each line that holds YAML, as (indent, text), with comments and blank lines left out."""
    out = []
    for line in text.splitlines():
        line = re.sub(r"(^|\s)#.*$", "", line).rstrip()
        if line.strip():
            out.append((len(line) - len(line.lstrip(" ")), line.strip()))
    return out


def unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


def jobs_of(text):
    """Each job's id with its lines, in order."""
    lines = lines_of(text)
    start = next((i for i, (d, s) in enumerate(lines) if d == 0 and s == "jobs:"), None)
    if start is None:
        return {}
    jobs, depth = {}, None
    for indent, line in lines[start + 1 :]:
        if indent == 0:
            break
        depth = indent if depth is None else depth
        key = re.fullmatch(r"([^\s:]+):(?:\s.*)?", line) if indent == depth else None
        if key:
            current = jobs.setdefault(unquote(key.group(1)), [])
        elif indent > depth:
            current.append((indent, line))
    return jobs


def field(body, name):
    """A key of a job, as its value on the line and the lines under it."""
    depth = min((d for d, _ in body), default=0)
    for i, (indent, line) in enumerate(body):
        if indent == depth and line.split(":", 1)[0].strip() == name and ":" in line:
            under = []
            for deeper, more in body[i + 1 :]:
                if deeper <= depth and not (deeper == depth and more.startswith("- ")):
                    break
                under.append(more)
            return line.split(":", 1)[1].strip(), under
    return None, []


def needs_of(body):
    value, under = field(body, "needs")
    if value is None:
        return set()
    if value.startswith("["):
        # A flow list can go on over the lines under it, up to its ].
        for line in under if "]" not in value else []:
            value += " " + line
            if "]" in line:
                break
        return {unquote(n) for n in value.strip().strip("[]").split(",") if n.strip()}
    if value:
        return {unquote(value)}
    return {unquote(line[2:]) for line in under if line.startswith("- ")}


def problems(text):
    jobs = jobs_of(text)
    gates = [
        j for j, body in jobs.items() if unquote(field(body, "name")[0] or "") == GATE
    ]
    if not gates:
        return [f"No job is named {GATE}, the check the default branch requires."]
    gate = gates[0]
    # A job that needs the gate, itself or through others, runs after it, such as a deploy, so the
    # gate can't need it: GitHub rejects a workflow whose needs go round in a circle.
    after, grew = {gate}, True
    while grew:
        grew = False
        for job, body in jobs.items():
            if job not in after and needs_of(body) & after:
                after.add(job)
                grew = True
    missing = sorted(set(jobs) - after - needs_of(jobs[gate]))
    if not missing:
        return []
    them = len(missing) > 1
    return [
        f"The {GATE} job ({gate}) doesn't need {', '.join(missing)}. Add "
        + ("them" if them else "it")
        + " to its needs, or a pull request can merge while "
        + ("they fail." if them else "it fails.")
    ]


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    path = Path(argv[0]) if argv else WORKFLOW
    found = problems(path.read_text(encoding="utf-8"))
    for problem in found:
        print(f"{path.name}: {problem}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
