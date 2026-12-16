#!/usr/bin/env python3
"""Keeps an orchestrate run's state in .orchestrate/<name>.md, so a later session can resume it.

The .orchestrate folder is at the top of the repository's main checkout. Its own .gitignore
ignores everything in it, so git shows none of its files and no tracked file changes. A state
file is Markdown:

    # Orchestrate run NAME
    A paragraph on what the file is.
    ## Run            - key: value lines: status, repo, branch, max, session, started, format
    ## Issues         a table: Issue | State | PR, in queue order
    ## Agents         a table: Agent | Role | For | Model | Effort | State | Worktree
    ## Pull requests  a table: PR | Issue | Branch | By | State | Verified | Result | Go-ahead |
                      Merged
    ## Journal        - one line per step, oldest first, each starting with the time in UTC

The script rewrites the whole file on each change and keeps the sections and table columns it
doesn't know, so a later version can add some, such as a Limits section of key: value lines,
without an older one dropping them. A file with a newer format number is refused.

Each command prints one short line, or a few for show and resume, since the orchestrator's main
thread reads it at every step. Each command that changes the file adds one journal line.
can-merge exits 1 when the answer is no. check exits 1 when a limit is reached and 3 when only
a new author must wait. Any other problem exits 2.

Runs on Python 3.11 with only the standard library.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import re
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows: one orchestrator writes at a time there.
    fcntl = None

FOLDER = ".orchestrate"
FORMAT = "1"
DEFAULT_MAX = 3

# A run's name becomes a file name, so it can't hold a / or start with a dot.
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
# Agent ids, session ids, models, efforts and branches: one word with no space or |.
WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@/+-]{0,99}")
SHA = re.compile(r"[0-9a-fA-F]{7,64}")
# A commit whose verification counts: whole, so no other commit can share it.
FULL_SHA = re.compile(r"[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?")
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
# No | and no character that ends a line for str.splitlines.
PATH = re.compile(r"[^|\x00-\x1f\x7f-\x9f\u2028\u2029]{1,500}")
TEXT_MAX = 300

ROLES = ("author", "fix", "verifier")
ISSUE_STATES = ("queued", "running", "review", "merged", "needs-user", "dropped")
LIMITS = ("max-hours", "max-tokens", "max-prs")
SETTABLE = ("max", "repo", "branch", "session", *LIMITS)

RUN = "Run"
ISSUES = "Issues"
AGENTS = "Agents"
PRS = "Pull requests"
JOURNAL = "Journal"
COLUMNS = {
    ISSUES: ("Issue", "State", "PR"),
    AGENTS: ("Agent", "Role", "For", "Model", "Effort", "State", "Worktree"),
    PRS: (
        "PR",
        "Issue",
        "Branch",
        "By",
        "State",
        "Verified",
        "Result",
        "Go-ahead",
        "Merged",
    ),
}
ORDER = (RUN, ISSUES, AGENTS, PRS, JOURNAL)

INTRO = (
    "The state of the `/orchestrate:orchestrate` run {name}. The orchestrate plugin's "
    "`scripts/state.py` writes it and adds a journal line for each change, so change it with "
    "the script, not by hand. `/orchestrate:orchestrate resume {name}` continues the run in a "
    "new session."
)


class Fail(Exception):
    """A problem to print as one line, and the exit code to return."""

    def __init__(self, message, code=2):
        super().__init__(message)
        self.code = code


class State:
    """A run's state: its sections in file order, and those this version doesn't know."""

    def __init__(self, name, repo=None):
        self.name = name
        self.repo = repo
        self.order = list(ORDER)
        self.run = {}
        self.columns = {heading: list(columns) for heading, columns in COLUMNS.items()}
        self.rows = {heading: [] for heading in COLUMNS}
        self.journal = []
        self.other = {}

    # Lookups.

    def find(self, heading, column, value):
        return next((r for r in self.rows[heading] if r.get(column) == value), None)

    def issue(self, number):
        row = self.find(ISSUES, "Issue", f"#{number}")
        if row is None:
            raise Fail(f"#{number} isn't one of run {self.name}'s issues")
        return row

    def pr(self, number, open_=False):
        row = self.find(PRS, "PR", f"#{number}")
        if row is None:
            raise Fail(f"PR #{number} isn't in run {self.name}'s file")
        if open_ and row.get("State") != "open":
            raise Fail(f"PR #{number} is {row.get('State') or 'not open'}")
        return row

    def agent(self, agent):
        row = self.find(AGENTS, "Agent", agent)
        if row is None:
            raise Fail(f"agent {agent} isn't in run {self.name}'s file")
        return row

    def running(self):
        return [r for r in self.rows[AGENTS] if r.get("State") == "running"]

    def queue(self):
        return [r["Issue"] for r in self.rows[ISSUES] if r.get("State") == "queued"]

    def max(self):
        try:
            return int(self.run.get("max") or DEFAULT_MAX)
        except ValueError:
            return DEFAULT_MAX

    def issue_of(self, agent_row):
        """The issue an agent works on: the one it's for, or the pull request's issue."""
        target = agent_row.get("For", "")
        if target.startswith("PR "):
            row = self.find(PRS, "PR", target[3:])
            return row.get("Issue") if row else None
        return target

    # Changes.

    def add(self, heading, values):
        row = dict.fromkeys(self.columns[heading], "")
        row.update(values)
        self.rows[heading].append(row)
        return row

    def log(self, line):
        self.journal.append(f"{now()} {line}")
        return line

    def brief(self):
        return f"Running {len(self.running())}/{self.max()}; queue {numbers(self.queue())}."


def now():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ")


def numbers(items, limit=6):
    """'#1 #2 #3 +2', or 'empty'."""
    items = list(items)
    if not items:
        return "empty"
    more = f" +{len(items) - limit}" if len(items) > limit else ""
    return " ".join(items[:limit]) + more


def text(words):
    """Free text on one line: no line breaks or control characters, at most TEXT_MAX long."""
    line = " ".join(
        "".join(c for c in " ".join(words) if c.isprintable() or c.isspace()).split()
    )
    return line if len(line) <= TEXT_MAX else line[: TEXT_MAX - 1] + "…"


def sentence(line):
    return line if line.endswith((".", "?", "!", "…")) else line + "."


def checked(pattern, value, what):
    if not pattern.fullmatch(value):
        raise Fail(f"{what} {value!r} isn't valid")
    return value


def check_name(name):
    if not NAME.fullmatch(name):
        raise Fail(
            f"run name {name!r} isn't valid: use up to 64 letters, digits, '.', '_' or '-', "
            "starting with a letter or digit"
        )
    return name


# The file.


def split_row(line):
    """A table row's cells, or None when the line isn't one. A backslash escapes | and \\."""
    line = line.strip()
    if len(line) < 2 or line[0] != "|" or line[-1] != "|":
        return None
    cells, cell, escaped = [], [], False
    for char in line[1:]:
        if escaped:
            cell.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == "|":
            cells.append("".join(cell).strip())
            cell = []
        else:
            cell.append(char)
    if cell or escaped:
        return None
    return cells


def cell(value):
    if not value:
        return "-"
    return value.replace("\\", "\\\\").replace("|", "\\|")


def parse_table(heading, lines):
    if not lines:
        return list(COLUMNS[heading]), []
    rows = []
    for number, line in lines:
        cells = split_row(line)
        if cells is None:
            raise Fail(f"line {number} isn't a row of the {heading} table")
        rows.append((number, cells))
    header = rows[0][1]
    missing = [c for c in COLUMNS[heading] if c not in header]
    if missing:
        raise Fail(f"the {heading} table has no {', '.join(missing)} column")
    if len(rows) < 2 or not all(re.fullmatch(r":?-{3,}:?", c) for c in rows[1][1]):
        raise Fail(f"the {heading} table has no --- line under its header")
    data = []
    for number, cells in rows[2:]:
        if len(cells) != len(header):
            raise Fail(f"line {number} has {len(cells)} cells, not {len(header)}")
        data.append(
            {c: ("" if v == "-" else v) for c, v in zip(header, cells, strict=True)}
        )
    return header, data


def parse(name, text_, repo=None):
    state = State(name, repo)
    state.order = []
    sections = {}
    heading = None
    for number, line in enumerate(text_.splitlines(), 1):
        if line.startswith("## "):
            heading = line[3:].strip()
            if heading in sections:
                raise Fail(f"line {number} starts a second {heading} section")
            sections[heading] = []
            state.order.append(heading)
        elif heading is not None:
            sections[heading].append((number, line))
    if RUN not in sections:
        raise Fail("it has no Run section")
    for heading, lines in sections.items():
        body = [(number, line) for number, line in lines if line.strip()]
        if heading == RUN:
            for number, line in body:
                match = re.fullmatch(r"- ([^:]+):(.*)", line.strip())
                if not match:
                    raise Fail(f"line {number} isn't '- key: value'")
                state.run[match[1].strip()] = match[2].strip()
        elif heading in COLUMNS:
            state.columns[heading], state.rows[heading] = parse_table(heading, body)
        elif heading == JOURNAL:
            for number, line in body:
                if not line.startswith("- "):
                    raise Fail(f"line {number} isn't a journal line ('- ...')")
                state.journal.append(line[2:].strip())
        else:
            raw = [line for _, line in lines]
            while raw and not raw[-1].strip():
                raw.pop()
            while raw and not raw[0].strip():
                raw.pop(0)
            state.other[heading] = raw
    if state.run.get("format", FORMAT) != FORMAT:
        raise Fail(
            f"it has format {state.run['format']}, and this state.py reads format {FORMAT}: "
            "update the orchestrate plugin"
        )
    for heading in ORDER:
        if heading not in state.order:
            at = (
                state.order.index(JOURNAL)
                if JOURNAL in state.order
                else len(state.order)
            )
            state.order.insert(at, heading)
    return state


def render(state):
    out = [f"# Orchestrate run {state.name}", "", INTRO.format(name=state.name)]
    for heading in state.order:
        out += ["", f"## {heading}", ""]
        if heading == RUN:
            out += [f"- {key}: {value}".rstrip() for key, value in state.run.items()]
        elif heading in COLUMNS:
            columns = state.columns[heading]
            out.append("| " + " | ".join(cell(c) for c in columns) + " |")
            out.append("|" + "|".join(" --- " for _ in columns) + "|")
            for row in state.rows[heading]:
                out.append(
                    "| " + " | ".join(cell(row.get(c, "")) for c in columns) + " |"
                )
        elif heading == JOURNAL:
            out += [f"- {line}" for line in state.journal]
        else:
            out += state.other[heading]
    return "\n".join(out) + "\n"


def git(cwd, *args):
    try:
        return subprocess.run(
            ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=False
        )
    except OSError as e:
        raise Fail(f"can't run git: {e}") from e


def main_checkout(start):
    """The repository's main checkout, which holds .orchestrate whichever worktree runs this."""
    listed = git(start, "worktree", "list", "--porcelain")
    if listed.returncode:
        raise Fail(f"{start} isn't in a git repository")
    first = listed.stdout.split("\n\n", 1)[0].splitlines()
    if first and first[0].startswith("worktree ") and "bare" not in first:
        return Path(first[0][len("worktree ") :])
    top = git(start, "rev-parse", "--show-toplevel")
    if top.returncode or not top.stdout.strip():
        raise Fail(f"{start} isn't in a git working tree")
    return Path(top.stdout.strip())


def folder(repo):
    path = repo / FOLDER
    if path.is_symlink():
        raise Fail(f"{FOLDER} is a symlink, and state.py doesn't follow one")
    return path


def state_path(repo, name):
    path = folder(repo) / f"{check_name(name)}.md"
    if path.is_symlink():
        raise Fail(f"{FOLDER}/{name}.md is a symlink, and state.py doesn't follow one")
    return path


def load(repo, name):
    path = state_path(repo, name)
    try:
        content = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise Fail(f"there's no run {name}: {FOLDER}/{name}.md doesn't exist") from None
    except (OSError, UnicodeError) as e:
        raise Fail(f"can't read {FOLDER}/{name}.md: {e}") from e
    ignored = git(repo, "check-ignore", "-q", "--", f"{FOLDER}/{name}.md")
    if ignored.returncode != 0:
        raise Fail(
            f"git doesn't ignore {FOLDER}/{name}.md, so state.py won't trust it: git tracks it, "
            f"or {FOLDER}/.gitignore is gone"
        )
    try:
        return parse(name, content, repo)
    except Fail as e:
        raise Fail(f"can't read {FOLDER}/{name}.md: {e}") from e


def make_folder(repo):
    """Makes .orchestrate with a .gitignore that ignores everything in it, itself included."""
    path = folder(repo)
    path.mkdir(exist_ok=True)
    folder(repo)
    try:
        with open(path / ".gitignore", "x", encoding="utf-8") as f:
            f.write(
                "# Written by orchestrate's state.py: git ignores the runs' state files.\n*\n"
            )
    except FileExistsError:
        pass
    return path


def save(repo, state):
    """Writes the file whole through a temporary file, so a crash leaves the old or the new one."""
    path = make_folder(repo)
    target = state_path(repo, state.name)
    fd, temporary = tempfile.mkstemp(dir=path, prefix=f".{state.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(render(state))
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextlib.contextmanager
def locked(repo):
    """Holds .orchestrate/.lock while a command reads and rewrites a file, so two commands that
    run at the same time, such as two starts sent together, don't lose one's change."""
    path = folder(repo)
    if not path.is_dir():
        yield
        return
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path / ".lock", flags, 0o600)
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


# Commands. Each returns the lines to print and the exit code.


def issue_number(value):
    value = value.removeprefix("#")
    if not value.isdigit() or int(value) < 1:
        raise argparse.ArgumentTypeError(
            f"{value!r} isn't an issue or pull request number"
        )
    return int(value)


def unique(items):
    return list(dict.fromkeys(items))


def cmd_init(repo, args):
    state_path(repo, args.name)
    if args.max < 1:
        raise Fail("--max must be 1 or more")
    limits = init_limits(args)
    for value, pattern, what in (
        (args.repo, REPO, "--repo"),
        (args.branch, WORD, "--branch"),
        (args.session, WORD, "--session"),
    ):
        if value:
            checked(pattern, value, what)
    make_folder(repo)
    with locked(repo):
        if state_path(repo, args.name).exists():
            raise Fail(f"run {args.name} exists: resume it, or choose another name")
        ignored = git(repo, "check-ignore", "-q", "--", f"{FOLDER}/{args.name}.md")
        if ignored.returncode != 0:
            raise Fail(
                f"git doesn't ignore {FOLDER}/{args.name}.md, so state.py won't write it: "
                f"check {FOLDER}/.gitignore"
            )
        state = new_state(args)
        save(repo, state)
    lines = [f"Created {FOLDER}/{args.name}.md, which git ignores. {state.brief()}"]
    if limits["max-tokens"]:
        why = token_problem(state, usage_script(args))
        if why:
            lines.append(f"The token limit can't be checked: {why}.")
    return lines, 0


def new_state(args):
    state = State(args.name)
    state.run = {
        "status": "running",
        "repo": args.repo or "",
        "branch": args.branch or "",
        "max": str(args.max),
        "session": args.session or "",
        "started": now(),
        "format": FORMAT,
    }
    limits = init_limits(args)
    state.run.update(limits)
    issues = unique(args.issues)
    for number in issues:
        state.add(ISSUES, {"Issue": f"#{number}", "State": "queued"})
    state.log(
        f"start run {args.name}: issues {numbers([f'#{n}' for n in issues], 20)}, max {args.max}"
        + limits_text(limits)
    )
    return state


def cmd_show(state, args):
    run = state.run
    head = f"run {state.name}: {run.get('status', '?')}, max {state.max()}"
    for key in ("repo", "branch", "session", "started"):
        if run.get(key):
            head += f", {key} {run[key]}"
    lines = [head]
    by_state = {}
    for row in state.rows[ISSUES]:
        by_state.setdefault(row.get("State") or "?", []).append(row["Issue"])
    groups = [f"{s} {numbers(issues)}" for s, issues in by_state.items()]
    lines.append("issues: " + ("; ".join(groups) if groups else "none"))
    running = state.running()
    agents = ", ".join(
        f"{r['Agent']} {r.get('Role')} {r.get('For')} {r.get('Model')} {r.get('Effort')}"
        for r in running
    )
    lines.append(
        f"running {len(running)}/{state.max()}" + (f": {agents}" if agents else "")
    )
    open_prs = [r for r in state.rows[PRS] if r.get("State") == "open"]
    merged = sum(1 for r in state.rows[PRS] if r.get("State") == "merged")
    for row in open_prs:
        verified = (
            f"{row['Result']} at {row['Verified'][:7]}"
            if row.get("Verified")
            else "not verified"
        )
        lines.append(
            f"PR {row['PR']} for {row.get('Issue')} by {row.get('By')}: {verified}, "
            f"go-ahead {row.get('Go-ahead') or 'no'}"
        )
    lines.append(f"merged PRs: {merged}")
    if any(run.get(key) for key in LIMITS):
        lines.append(
            f"limits: {limits_text(run)[2:]}; {hours_used(state):.1f} hours used"
        )
    if state.other:
        lines.append("other sections: " + ", ".join(state.other))
    last = state.journal[-args.journal :] if args.journal > 0 else []
    lines.append(f"journal, last {len(last)} of {len(state.journal)}:")
    lines += [f"- {line}" for line in last]
    return lines, 0


def cmd_list(repo, _args):
    path = folder(repo)
    files = (
        sorted(
            p
            for p in path.glob("*.md")
            if not p.is_symlink() and NAME.fullmatch(p.stem)
        )
        if path.is_dir()
        else []
    )
    if not files:
        return [f"No runs in {FOLDER}."], 0
    lines = []
    for file in files:
        try:
            state = load(repo, file.stem)
        except Fail as e:
            lines.append(f"{file.stem}: {e}")
            continue
        issues = state.rows[ISSUES]
        merged = sum(1 for r in issues if r.get("State") == "merged")
        last = state.journal[-1] if state.journal else ""
        last = last if len(last) <= 100 else last[:99] + "…"
        lines.append(
            f"{state.name}: {state.run.get('status', '?')}, {len(issues)} issues "
            f"({merged} merged), last: {last}"
        )
    return lines, 0


def cmd_take(state, args):
    added = []
    for number in unique(args.issues):
        row = state.find(ISSUES, "Issue", f"#{number}")
        if row is None:
            state.add(ISSUES, {"Issue": f"#{number}", "State": "queued"})
            added.append(f"#{number}")
        elif row.get("State") == "dropped":
            row["State"] = "queued"
            added.append(f"#{number}")
    if not added:
        return [f"Each issue is already in the run. {state.brief()}"], 0
    return [f"{sentence(state.log('take ' + ' '.join(added)))} {state.brief()}"], 0


def cmd_start(state, args):
    agent = checked(WORD, args.agent, "agent")
    checked(WORD, args.model, "--model")
    checked(WORD, args.effort, "--effort")
    if args.worktree:
        checked(PATH, args.worktree, "--worktree")
    if args.role == "author":
        if args.issue is None or args.pr is not None:
            raise Fail("an author takes --issue, not --pr")
        issue = state.issue(args.issue)
        target = f"#{args.issue}"
        if any(
            r.get("Role") == "author" and r.get("For") == target
            for r in state.running()
        ):
            raise Fail(f"#{args.issue} already has a running author")
        if issue.get("State") != "queued":
            raise Fail(
                f"#{args.issue} is {issue.get('State')}: an author starts only on a queued "
                f"issue, so put it back with issue {state.name} {args.issue} queued first"
            )
    else:
        if args.pr is None or args.issue is not None:
            raise Fail(f"a {args.role} takes --pr, not --issue")
        state.pr(args.pr, open_=True)
        issue = None
        target = f"PR #{args.pr}"
    row = state.find(AGENTS, "Agent", agent)
    if (
        row is not None
        and args.role == "verifier"
        and row.get("Role") in ("author", "fix")
    ):
        raise Fail(f"agent {agent} was an {row.get('Role')}, so it can't verify")
    if row is not None and row.get("State") == "running":
        raise Fail(
            f"agent {agent} is already running ({row.get('Role')} {row.get('For')})"
        )
    if len(state.running()) >= state.max():
        raise Fail(
            f"{len(state.running())}/{state.max()} running: record a report with end, pr or "
            "verify first, or raise the limit with set max=N"
        )
    values = {
        "Role": args.role,
        "For": target,
        "Model": args.model,
        "Effort": args.effort,
        "State": "running",
    }
    if args.worktree:
        values["Worktree"] = args.worktree
    again = ""
    if row is None:
        state.add(AGENTS, {"Agent": agent, **values})
    else:
        row.update(values)
        again = ", again"
    if issue is not None:
        issue["State"] = "running"
    line = state.log(
        f"start {args.role} {agent} for {target} ({args.model} {args.effort}){again}"
    )
    return [f"{sentence(line)} {state.brief()}"], 0


def settle(state, agent_row):
    """After an author stops: its issue is set from its PRs (see state_from_prs)."""
    if agent_row.get("Role") != "author":
        return ""
    issue = state.find(ISSUES, "Issue", agent_row.get("For"))
    if issue is None or issue.get("State") != "running":
        return ""
    if any(
        r.get("Role") == "author" and r.get("For") == issue["Issue"]
        for r in state.running()
    ):
        return ""
    issue["State"] = state_from_prs(state, issue)
    return (
        f" {issue['Issue']} is back in the queue." if issue["State"] == "queued" else ""
    )


def cmd_end(state, args):
    row = state.agent(args.agent)
    if row.get("State") != "running":
        raise Fail(
            f"agent {args.agent} isn't running (it's {row.get('State') or 'unknown'})"
        )
    row["State"] = "done"
    note = text(args.note)
    line = state.log(f"end {args.agent}" + (f": {note}" if note else ""))
    return [f"{sentence(line)}{settle(state, row)} {state.brief()}"], 0


def cmd_pr(state, args):
    issue = state.issue(args.issue)
    author = state.agent(args.agent)
    if author.get("Role") not in ("author", "fix"):
        raise Fail(
            f"agent {args.agent} is a {author.get('Role')}, not an author or fix"
        )
    if state.issue_of(author) != f"#{args.issue}":
        raise Fail(
            f"agent {args.agent} works on {state.issue_of(author)}, not #{args.issue}"
        )
    if args.branch:
        checked(WORD, args.branch, "--branch")
    existing = state.find(PRS, "PR", f"#{args.pr}")
    if existing is not None:
        if (
            existing.get("Issue") == f"#{args.issue}"
            and existing.get("By") == args.agent
        ):
            return [f"PR #{args.pr} is already recorded. {state.brief()}"], 0
        raise Fail(
            f"PR #{args.pr} is already recorded, for {existing.get('Issue')} by {existing.get('By')}"
        )
    held = [
        r["PR"]
        for r in state.rows[PRS]
        if r.get("Issue") == f"#{args.issue}" and r.get("Go-ahead") != "yes"
    ]
    state.add(
        PRS,
        {
            "PR": f"#{args.pr}",
            "Issue": f"#{args.issue}",
            "Branch": args.branch or "",
            "By": args.agent,
            "State": "open",
            "Go-ahead": "no" if held else "yes",
        },
    )
    issue["PR"] = " ".join(unique([*issue.get("PR", "").split(), f"#{args.pr}"]))
    if author.get("State") == "running":
        author["State"] = "done"
    if issue.get("State") != "merged":
        issue["State"] = "review"
    line = f"PR #{args.pr} for #{args.issue} by {args.agent}"
    if held:
        line += f", go-ahead no as for PR {held[0]}"
    return [f"{sentence(state.log(line))} {state.brief()}"], 0


def tree(repo, commit):
    found = git(repo, "rev-parse", "--verify", "--quiet", f"{commit}^{{tree}}")
    if found.returncode or not found.stdout.strip():
        raise Fail(f"can't find commit {commit[:7]} in {repo}: fetch it first")
    return found.stdout.strip()


def cmd_verify(state, args):
    row = state.pr(args.pr, open_=True)
    sha = checked(FULL_SHA, args.commit, "--commit (a whole commit id)").lower()
    by = ""
    if args.same_tree:
        if args.agent or args.result != "pass":
            raise Fail("--same-tree records a pass with no --agent")
        old = row.get("Verified", "")
        if row.get("Result") != "pass" or not old:
            raise Fail(f"PR #{args.pr} has no passing verification to carry over")
        if tree(state.repo, sha) != tree(state.repo, old):
            raise Fail(
                f"{sha[:7]} has another tree than {old[:7]}, which passed: verify it"
            )
        by = f", same tree as {old[:7]}"
    elif args.agent:
        verifier = state.agent(args.agent)
        if (
            verifier.get("Role") != "verifier"
            or verifier.get("For") != f"PR #{args.pr}"
        ):
            raise Fail(f"agent {args.agent} isn't a verifier of PR #{args.pr}")
        if verifier.get("State") != "running":
            raise Fail(
                f"verifier {args.agent} isn't running: each verifier gives one verdict, so "
                "start a new one for a new commit"
            )
        verifier["State"] = "done"
        by = f" by {args.agent}"
    elif args.result == "pass":
        raise Fail("a pass needs the --agent that verified it, or --same-tree")
    row["Verified"] = sha
    row["Result"] = args.result
    note = text([args.note])
    line = f"verify PR #{args.pr} at {sha[:7]}: {args.result}{by}"
    line += f": {note}" if note else ""
    return [f"{sentence(state.log(line))} {state.brief()}"], 0


def cmd_go_ahead(state, args):
    row = state.pr(args.pr)
    row["Go-ahead"] = args.answer
    note = text(args.note)
    line = state.log(
        f"go-ahead {args.answer} for PR #{args.pr}" + (f": {note}" if note else "")
    )
    return [f"{sentence(line)} {state.brief()}"], 0


def cmd_can_merge(state, args):
    head = checked(FULL_SHA, args.head, "--head (a whole commit id)").lower()
    row = state.find(PRS, "PR", f"#{args.pr}")
    if row is None:
        return [
            f"no: PR #{args.pr} isn't in run {state.name}'s file, so the go-ahead doesn't cover it"
        ], 1
    if state.run.get("status") != "running":
        return [
            f"no: run {state.name} is {state.run.get('status')}: resume it first"
        ], 1
    if row.get("State") != "open":
        return [f"no: PR #{args.pr} is {row.get('State') or 'not open'}"], 1
    if prs_reached(state):
        return [f"no: {prs_reached(state)}"], 1
    if row.get("Go-ahead") != "yes":
        return [f"no: the go-ahead doesn't cover PR #{args.pr}"], 1
    verified = row.get("Verified", "")
    if row.get("Result") != "pass" or not verified:
        found = (
            f"failed at {verified[:7]}"
            if row.get("Result") == "fail"
            else "isn't verified"
        )
        return [f"no: PR #{args.pr} {found}"], 1
    if head != verified:
        message = f"no: PR #{args.pr}'s head {head[:7]} isn't the commit verified, {verified[:7]}"
        return [message + ": verify it again"], 1
    return [
        f"yes: PR #{args.pr} for {row.get('Issue')} by {row.get('By')}, verified at {verified[:7]}"
    ], 0


def state_from_prs(state, issue):
    """review while a PR is open, merged once one merged and none is open, else queued."""
    prs = [state.find(PRS, "PR", n) for n in issue.get("PR", "").split()]
    states = [p.get("State") for p in prs if p is not None]
    if "open" in states:
        return "review"
    return "merged" if "merged" in states else "queued"


def settle_issue(state, row):
    """After a PR merges or closes: its issue is merged, or back in the queue when every PR
    closed. An issue with a running author, or one in review and waiting for the user or
    dropped, keeps its state, but a merge still marks it merged."""
    issue = state.find(ISSUES, "Issue", row.get("Issue"))
    if issue is None or any(
        r.get("Role") == "author" and r.get("For") == issue["Issue"]
        for r in state.running()
    ):
        return ""
    new = state_from_prs(state, issue)
    if new == "merged" or issue.get("State") == "review":
        issue["State"] = new
    return (
        f" {issue['Issue']} is back in the queue." if issue["State"] == "queued" else ""
    )


def cmd_merged(state, args):
    row = state.pr(args.pr)
    sha = checked(SHA, args.commit, "--commit").lower()
    row["State"] = "merged"
    row["Merged"] = sha
    settle_issue(state, row)
    line = state.log(f"merged PR #{args.pr} as {sha[:7]}")
    return [f"{sentence(line)} {state.brief()}"], 0


def cmd_closed(state, args):
    row = state.pr(args.pr, open_=True)
    row["State"] = "closed"
    back = settle_issue(state, row)
    note = text(args.note)
    line = state.log(f"closed PR #{args.pr}" + (f": {note}" if note else ""))
    return [f"{sentence(line)}{back} {state.brief()}"], 0


def cmd_issue(state, args):
    row = state.issue(args.issue)
    row["State"] = args.state
    note = text(args.note)
    line = state.log(f"#{args.issue} {args.state}" + (f": {note}" if note else ""))
    return [f"{sentence(line)} {state.brief()}"], 0


def cmd_set(state, args):
    changes = []
    for pair in args.pairs:
        key, sep, value = pair.partition("=")
        if not sep or key not in SETTABLE:
            raise Fail(f"{pair!r} isn't KEY=VALUE with a key of {', '.join(SETTABLE)}")
        if key == "max":
            if not value.isdigit() or int(value) < 1:
                raise Fail("max must be 1 or more")
        elif key in LIMITS:
            value = limit_value(key, value)
        else:
            checked(REPO if key == "repo" else WORD, value, key)
        if key == "session":
            remember_session(state)
        state.run[key] = value
        changes.append(f"{key} {value or 'none'}")
    line = state.log("set " + ", ".join(changes))
    return [f"{sentence(line)} {state.brief()}"], 0


def cmd_log(state, args):
    line = text(args.text)
    if not line:
        raise Fail("there's no text to log")
    if line.split(" ", 1)[0].rstrip(":").lower() in ("stop", "resume"):
        raise Fail(
            "a journal line that starts with stop or resume counts as one for --max-hours: "
            "use state.py stop or resume, or say it another way"
        )
    return [f"{sentence(state.log(line))} {state.brief()}"], 0


def cmd_stop(state, args):
    reason = text(args.reason)
    if not reason:
        raise Fail("say why the run stops")
    state.run["status"] = "stopped"
    return [f"{sentence(state.log('stop: ' + reason))} {state.brief()}"], 0


def cmd_resume(state, args):
    if args.session:
        checked(WORD, args.session, "--session")
    lost = state.running()
    lines = []
    for row in lost:
        row["State"] = "lost"
    for row in lost:
        back = settle(state, row)
        where = f", worktree {row['Worktree']}" if row.get("Worktree") else ""
        lines.append(
            f"lost {row['Agent']}: {row.get('Role')} {row.get('For')}{where}.{back}"
        )
    state.run["status"] = "running"
    if args.session:
        remember_session(state)
        state.run["session"] = args.session
    line = "resume" + (f" in session {args.session}" if args.session else "")
    if lost:
        line += ": lost " + " ".join(r["Agent"] for r in lost)
    state.log(line)
    return [f"{sentence(line)} {state.brief()}", *lines], 0


# Run limits. The Run section keeps them as max-hours, max-tokens and max-prs, empty for none,
# and sessions, the ids of the sessions that ran the run before this one, for the token count.
# The hours come from the journal's times, so a file from before run limits needs nothing new.
TIME = "%Y-%m-%dT%H:%MZ"
TOKEN_SUFFIX = {"": 1, "k": 10**3, "m": 10**6, "b": 10**9}


def limit_value(key, value):
    """A limit as the file keeps it: a number above 0, or empty for no limit."""
    value = (value or "").strip()
    if value in ("", "none"):
        return ""
    if key == "max-tokens":
        match = re.fullmatch(r"(\d+)([kKmMbB]?)", value)
        if match and int(match[1]) > 0:
            return str(int(match[1]) * TOKEN_SUFFIX[match[2].lower()])
        raise Fail(
            "max-tokens must be a whole number above 0, such as 50000000 or 50m, or none"
        )
    if key == "max-hours":
        if re.fullmatch(r"\d+(\.\d+)?", value) and float(value) > 0:
            return value
        raise Fail("max-hours must be a number above 0, such as 8 or 1.5, or none")
    if value.isdigit() and int(value) > 0:
        return str(int(value))
    raise Fail(f"{key} must be a whole number above 0, or none")


def init_limits(args):
    return {
        key: limit_value(key, getattr(args, key.replace("-", "_"))) for key in LIMITS
    }


def limits_text(limits):
    """', max-hours 8, max-prs 1' for the limits that are set."""
    return "".join(f", {key} {limits[key]}" for key in LIMITS if limits.get(key))


def parse_time(value):
    try:
        return datetime.strptime(value, TIME).replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def hours_used(state, until=None):
    """The hours the run has been running, from its journal. Each line counts until the next
    one, except a stop line, and except the gap before a resume line: the run wasn't running
    then, whether a new session took over or claude --resume brought the old one back. While
    the run hasn't stopped, its last line counts until `until`, now by default."""
    hours, last, running = 0.0, None, True
    for line in state.journal:
        stamp, _, what = line.partition(" ")
        at = parse_time(stamp)
        if at is None:
            continue
        word = what.split(" ", 1)[0].rstrip(":")
        if last and running and word != "resume":
            hours += max((at - last).total_seconds(), 0) / 3600
        if word in ("stop", "resume"):
            running = word == "resume"
        last = at
    end = parse_time(until or now())
    if last and running and end and end > last:
        hours += (end - last).total_seconds() / 3600
    return hours


def remember_session(state):
    """Keeps the session that ran the run so far, so the token count still includes it."""
    old = state.run.get("session", "")
    if old:
        state.run["sessions"] = " ".join(
            unique(state.run.get("sessions", "").split() + [old])
        )


def sessions(state):
    run = state.run
    return [
        s
        for s in unique(run.get("sessions", "").split() + [run.get("session", "")])
        if s
    ]


def usage_script(args):
    """long-run's usage.py: --usage, or beside this plugin, or in the plugin cache."""
    if getattr(args, "usage", None):
        return Path(args.usage)
    root = Path(__file__).resolve().parents[1]
    beside = root.parent / "long-run" / "skills" / "usage" / "scripts" / "usage.py"
    if beside.is_file():
        return beside
    cached = sorted(
        root.parents[1].glob("long-run/*/skills/usage/scripts/usage.py"),
        key=lambda p: [int(n) for n in re.findall(r"\d+", p.parents[3].name)],
    )
    return cached[-1] if cached else None


def token_problem(state, script):
    """Why the tokens can't be counted before trying, or empty."""
    if script is None or not script.is_file():
        return "long-run's usage.py isn't installed"
    if not sessions(state):
        return "the run records no session"
    return ""


def tokens_used(state, script):
    """(tokens, missed): the tokens of every session usage.py could read, subagents
    included, or None when it read none, and why each other session was left out."""
    why = token_problem(state, script)
    if why:
        return None, [why]
    total, missed = None, []
    for session in sessions(state):
        try:
            done = subprocess.run(
                [sys.executable, str(script), "--totals", "--session", session],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as e:
            missed.append(f"usage.py failed for session {session}: {e}")
            continue
        found = re.findall(r"^(?:input|output) (\d+)$", done.stdout, re.MULTILINE)
        if done.returncode != 0 or not found:
            why = (done.stderr or done.stdout).strip().splitlines()
            missed.append(
                f"usage.py failed for session {session}: {why[-1] if why else 'no totals'}"
            )
            continue
        total = (total or 0) + sum(map(int, found))
    return total, missed


def merged_count(state):
    return sum(1 for r in state.rows[PRS] if r.get("State") == "merged")


def prs_reached(state):
    limit = state.run.get("max-prs")
    merged = merged_count(state)
    if limit and merged >= int(limit):
        return f"limit reached: {merged} merged pull request{'s' * (merged != 1)}, max-prs {limit}"
    return ""


def hours_reached(state):
    limit = state.run.get("max-hours")
    used = hours_used(state)
    if limit and used >= float(limit):
        return f"limit reached: {used:.1f} hours, max-hours {limit}"
    return ""


def cmd_check(state, args):
    """0: start the subagent. 1: a limit is reached, so start nothing and stop the run.
    3: an author would open more pull requests than max-prs, so start no author now."""
    run = state.run
    if run.get("status") == "stopped":
        return [
            "stopped: the run is stopped, so start nothing; run state.py resume first"
        ], 1
    reached = prs_reached(state) or hours_reached(state)
    done = []
    if run.get("max-hours"):
        done.append(f"{hours_used(state):.1f} of {run['max-hours']} hours")
    notes = []
    if not reached and run.get("max-tokens"):
        tokens, missed = tokens_used(state, usage_script(args))
        if missed:
            what = (
                "can't check the token limit"
                if tokens is None
                else "the token count leaves out"
            )
            notes.append(f"{what}: {'; '.join(missed)}")
        if tokens is not None and tokens >= int(run["max-tokens"]):
            reached = f"limit reached: {tokens} tokens, max-tokens {run['max-tokens']}"
        elif tokens is not None:
            done.append(f"{tokens} of {run['max-tokens']} tokens")
        else:
            done.append("tokens can't be checked")
    if reached:
        return [reached, *notes], 1
    limit = run.get("max-prs")
    if limit:
        merged = merged_count(state)
        coming = unique(
            [r.get("Issue") for r in state.rows[PRS] if r.get("State") == "open"]
            + [r.get("For") for r in state.running() if r.get("Role") == "author"]
        )
        if args.role == "author" and merged + len(coming) >= int(limit):
            line = (
                f"not now: {merged} merged and {len(coming)} open or being written "
                f"make max-prs {limit}, so start no author until one ends without a merge"
            )
            return [line], 3
        done.append(f"{merged} of {limit} pull requests merged")
    head = "yes: " + (", ".join(done) if done else "no limits set")
    return [head, *notes], 0


CHANGES = {
    "take": cmd_take,
    "start": cmd_start,
    "end": cmd_end,
    "pr": cmd_pr,
    "verify": cmd_verify,
    "go-ahead": cmd_go_ahead,
    "merged": cmd_merged,
    "closed": cmd_closed,
    "issue": cmd_issue,
    "set": cmd_set,
    "log": cmd_log,
    "stop": cmd_stop,
    "resume": cmd_resume,
}
READS = {"show": cmd_show, "can-merge": cmd_can_merge, "check": cmd_check}


def add_limits(c):
    c.add_argument("--max-hours", help="stop after this many hours, over every session")
    c.add_argument("--max-tokens", help="stop after this many tokens, such as 50m")
    c.add_argument("--max-prs", help="stop after this many merged pull requests")
    c.add_argument("--usage", help="long-run's usage.py, when it isn't found by itself")


def parser():
    p = argparse.ArgumentParser(
        prog="state.py",
        description="Keep an orchestrate run's state in .orchestrate/NAME.md in the main checkout.",
    )
    p.add_argument(
        "-C", dest="directory", default=".", help="run as if started in DIRECTORY"
    )
    sub = p.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def command(name, help_):
        c = sub.add_parser(name, help=help_)
        c.add_argument("name", help="the run's name")
        return c

    c = command("init", "create the run's file")
    c.add_argument("issues", nargs="*", type=issue_number, help="issues to queue")
    c.add_argument("--repo", help="OWNER/REPO")
    c.add_argument("--branch", help="the default branch")
    c.add_argument("--max", type=int, default=DEFAULT_MAX, help="subagents at a time")
    c.add_argument("--session", help="the session that runs it")
    add_limits(c)

    c = command("show", "print the run in a few lines")
    c.add_argument("--journal", type=int, default=5, help="journal lines to print")

    sub.add_parser("list", help="list the runs")

    c = command("take", "add issues to the end of the queue")
    c.add_argument("issues", nargs="+", type=issue_number)

    c = command("start", "record a subagent that started")
    c.add_argument("agent", help="its id or name")
    c.add_argument("--role", required=True, choices=ROLES)
    c.add_argument("--issue", type=issue_number, help="an author's issue")
    c.add_argument("--pr", type=issue_number, help="a fix's or verifier's pull request")
    c.add_argument("--model", required=True)
    c.add_argument("--effort", required=True)
    c.add_argument("--worktree")

    c = command(
        "end", "record a subagent that stopped without a pull request or verification"
    )
    c.add_argument("agent")
    c.add_argument("note", nargs="*")

    c = command("pr", "record a pull request that one of the run's authors opened")
    c.add_argument("pr", type=issue_number)
    c.add_argument("--issue", type=issue_number, required=True)
    c.add_argument("--agent", required=True, help="the author or fix that opened it")
    c.add_argument("--branch")

    c = command("verify", "record a verification")
    c.add_argument("pr", type=issue_number)
    c.add_argument(
        "--commit", required=True, help="the whole commit id the verifier checked"
    )
    c.add_argument("--result", required=True, choices=("pass", "fail"))
    c.add_argument("--agent", help="the verifier; a pass needs it, or --same-tree")
    c.add_argument(
        "--same-tree",
        action="store_true",
        help="carry the pass over to a commit with the tree of the commit that passed",
    )
    c.add_argument("--note", default="", help="what failed, or what was checked")

    c = command("go-ahead", "say whether the merge go-ahead covers a pull request")
    c.add_argument("pr", type=issue_number)
    c.add_argument("answer", choices=("yes", "no"))
    c.add_argument("note", nargs="*")

    c = command(
        "can-merge", "exit 0 only for the run's own pull request, verified at its head"
    )
    c.add_argument("pr", type=issue_number)
    c.add_argument(
        "--head", required=True, help="the pull request's whole head commit id now"
    )

    c = command(
        "check",
        "before starting a subagent: exit 0 to start it, 1 when a limit is reached, "
        "3 when an author would pass max-prs",
    )
    c.add_argument("--role", required=True, choices=ROLES)
    c.add_argument("--usage", help="long-run's usage.py, when it isn't found by itself")

    c = command("merged", "record a merge")
    c.add_argument("pr", type=issue_number)
    c.add_argument("--commit", required=True, help="the merge commit")

    c = command("closed", "record a pull request closed without a merge")
    c.add_argument("pr", type=issue_number)
    c.add_argument("note", nargs="*")

    c = command("issue", "set an issue's state")
    c.add_argument("issue", type=issue_number)
    c.add_argument("state", choices=ISSUE_STATES)
    c.add_argument("note", nargs="*")

    c = command("set", "change the run's settings")
    c.add_argument("pairs", nargs="+", metavar="KEY=VALUE", help=", ".join(SETTABLE))

    c = command("log", "add a line to the journal")
    c.add_argument("text", nargs="+")

    c = command("stop", "record that the run stopped, and why")
    c.add_argument("reason", nargs="+")

    c = command("resume", "continue the run in a new session")
    c.add_argument("--session", help="the session that resumes it")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        repo = main_checkout(Path(args.directory))
        if args.command == "init":
            lines, code = cmd_init(repo, args)
        elif args.command == "list":
            lines, code = cmd_list(repo, args)
        elif args.command in READS:
            lines, code = READS[args.command](load(repo, args.name), args)
        else:
            with locked(repo):
                state = load(repo, args.name)
                lines, code = CHANGES[args.command](state, args)
                save(repo, state)
    except Fail as e:
        print(f"state.py: {e}", file=sys.stderr)
        return e.code
    except OSError as e:
        print(f"state.py: {e}", file=sys.stderr)
        return 2
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main())
