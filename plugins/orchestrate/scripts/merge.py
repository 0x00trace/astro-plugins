#!/usr/bin/env python3
"""Merges one of an orchestrate run's pull requests from the main checkout, as the skill's
Merge section says, and prints a short line for each step.

1. Fetches, and waits until GitHub reports the pull request as mergeable (mergeStateStatus
   CLEAN or HAS_HOOKS). It stops at once at DIRTY (conflicts) or BEHIND (the repository wants
   the branch up to date with its base), and at --timeout.
2. Asks state.py can-merge, with the head that GitHub reports, and stops unless it says yes.
3. Posts --note as a review comment, then merges with --match-head-commit, so that GitHub
   refuses a head that moved after can-merge. The method is --method, or else the first of
   squash, merge and rebase that the repository allows.
4. Records the merge with state.py merged, fast-forwards the main checkout when it is on the
   default branch and has no changes, and removes the pull request's worktree, its local
   branch and its remote branch. It keeps the remote branch while another open pull request
   is based on it, and leaves a fork's branch alone.

gh and git run with their error output kept apart from their output, so a notice that gh
prints doesn't break the JSON it prints.

Exit codes: 0 merged, 1 not merged (not mergeable, refused, or not merged by GitHub), 2 an
error, such as a command that failed.

Runs on Python 3.11 with only the standard library.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

STATE = Path(__file__).resolve().parent / "state.py"
READY = ("CLEAN", "HAS_HOOKS")
# Waiting doesn't fix these: the branch needs a rebase first.
STUCK = {
    "DIRTY": "has conflicts with its base",
    "BEHIND": "is behind its base, which the repository doesn't allow",
}
METHODS = ("squash", "merge", "rebase")
ALLOWED = {
    "squash": "squashMergeAllowed",
    "merge": "mergeCommitAllowed",
    "rebase": "rebaseMergeAllowed",
}


def load_state():
    spec = importlib.util.spec_from_file_location("orchestrate_state", STATE)
    module = sys.modules["orchestrate_state"] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


state = load_state()


class Fail(Exception):
    """A problem to print as one line, and the exit code to return."""

    def __init__(self, message, code=2):
        super().__init__(message)
        self.code = code


def run(*cmd, cwd=None):
    try:
        return subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, check=False, timeout=300
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Fail(f"can't run {cmd[0]}: {e}") from e


def must(*cmd, cwd=None):
    done = run(*cmd, cwd=cwd)
    if done.returncode:
        said = (done.stderr or done.stdout).strip().splitlines()
        raise Fail(
            f"{' '.join(cmd[:3])} failed: {said[-1] if said else done.returncode}"
        )
    return done.stdout


def gh_json(*args):
    out = must("gh", *args)
    try:
        return json.loads(out)
    except ValueError as e:
        raise Fail(f"gh {' '.join(args[:2])} didn't print JSON: {out[:80]!r}") from e


def git(checkout, *args):
    return run("git", "-C", str(checkout), *args)


def wait_mergeable(repo, pr, timeout, interval):
    """The pull request's details once GitHub can merge it, or Fail with code 1."""
    start = time.monotonic()
    while True:
        info = gh_json(
            "pr", "view", str(pr), "--repo", repo, "--json",
            "state,mergeStateStatus,headRefOid,headRefName,isCrossRepository",
        )  # fmt: skip
        if info.get("state") != "OPEN":
            raise Fail(f"PR #{pr} is {str(info.get('state')).lower()}", 1)
        status = info.get("mergeStateStatus")
        if status in READY:
            return info
        if status in STUCK:
            raise Fail(f"PR #{pr} {STUCK[status]}: rebase it and verify it again", 1)
        if time.monotonic() - start >= timeout:
            raise Fail(
                f"PR #{pr} is still {status} after {timeout / 60:.0f} minutes", 1
            )
        time.sleep(interval)


def pick_method(repo, method):
    if method:
        return method
    allowed = gh_json("repo", "view", repo, "--json", ",".join(ALLOWED.values()))
    for name in METHODS:
        if allowed.get(ALLOWED[name]):
            return name
    raise Fail(f"{repo} allows no merge method")


def call_state(checkout, *args):
    """state.py's line and exit code."""
    done = run(sys.executable, str(STATE), "-C", str(checkout), *args)
    return (done.stdout or done.stderr).strip(), done.returncode


def fast_forward(checkout, branch):
    if git(checkout, "fetch", "-q", "origin").returncode:
        return "main checkout not fast-forwarded: git fetch failed"
    on = git(checkout, "symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    if on != branch:
        return f"main checkout not fast-forwarded: it is on {on or 'a detached HEAD'}"
    # Untracked files, such as authors' worktrees in a repo that doesn't ignore them, can't stop
    # a fast-forward unless it would write over one, and then merge --ff-only refuses.
    if git(checkout, "status", "--porcelain", "--untracked-files=no").stdout.strip():
        return "main checkout not fast-forwarded: it has changes"
    done = git(checkout, "merge", "-q", "--ff-only", f"origin/{branch}")
    if done.returncode:
        return (
            "main checkout not fast-forwarded: " + done.stderr.strip().splitlines()[-1]
        )
    at = git(checkout, "rev-parse", "--short", "HEAD").stdout.strip()
    return f"main checkout at {at}"


def worktrees(checkout):
    """(path, branch) of each worktree, branch as refs/heads/NAME or None."""
    listed = git(checkout, "worktree", "list", "--porcelain").stdout
    found = []
    for block in listed.strip().split("\n\n"):
        lines = block.splitlines()
        path = next((x[9:] for x in lines if x.startswith("worktree ")), None)
        ref = next((x[7:] for x in lines if x.startswith("branch ")), None)
        if path:
            found.append((Path(path), ref))
    return found


def clean_up(checkout, repo, info):
    name = info.get("headRefName") or ""
    if info.get("isCrossRepository") or not name:
        return ["left the branch alone: it is a fork's"]
    lines = []
    for path, ref in worktrees(checkout):
        if ref == f"refs/heads/{name}" and path.resolve() != checkout.resolve():
            done = git(checkout, "worktree", "remove", str(path))
            if done.returncode:
                lines.append(
                    f"left worktree {path}: {done.stderr.strip().splitlines()[-1]}"
                )
            else:
                lines.append(f"removed worktree {path}")
    if (
        git(checkout, "rev-parse", "-q", "--verify", f"refs/heads/{name}").returncode
        == 0
    ):
        done = git(checkout, "branch", "-D", name)
        lines.append(
            f"deleted branch {name}"
            if done.returncode == 0
            else f"left branch {name}: {done.stderr.strip().splitlines()[-1]}"
        )
    try:
        based = gh_json(
            "pr", "list", "--repo", repo, "--base", name, "--state", "open",
            "--json", "number",
        )  # fmt: skip
    except Fail:
        lines.append(f"kept the remote branch {name}: gh pr list failed")
        return lines
    if based:
        numbers = ", ".join(f"#{p.get('number')}" for p in based)
        lines.append(f"kept the remote branch {name}: {numbers} is based on it")
    elif (
        git(checkout, "ls-remote", "--exit-code", "--heads", "origin", name).returncode
        == 0
    ):
        done = git(checkout, "push", "-q", "origin", "--delete", name)
        lines.append(
            f"deleted the remote branch {name}"
            if done.returncode == 0
            else f"left the remote branch {name}: {done.stderr.strip().splitlines()[-1]}"
        )
    return lines


def merge(args):
    checkout = state.main_checkout(Path(args.directory))
    run_ = state.load(checkout, args.name)
    repo, branch = run_.run.get("repo"), run_.run.get("branch")
    if not repo or not branch:
        raise Fail(
            f"run {args.name}'s file names no repo or no branch: set them with state.py set"
        )
    if git(checkout, "fetch", "-q", "origin").returncode:
        raise Fail("git fetch origin failed in the main checkout")
    info = wait_mergeable(repo, args.pr, args.timeout, args.interval)
    head = info.get("headRefOid", "")
    said, code = call_state(
        checkout, "can-merge", args.name, str(args.pr), "--head", head
    )
    print(said)
    if code:
        raise Fail("not merged: state.py can-merge said no", 1 if code == 1 else 2)
    method = pick_method(repo, args.method)
    must(
        "gh",
        "pr",
        "review",
        str(args.pr),
        "--repo",
        repo,
        "--comment",
        "--body",
        args.note,
    )
    done = run(
        "gh", "pr", "merge", str(args.pr), "--repo", repo, f"--{method}",
        "--match-head-commit", head,
    )  # fmt: skip
    if done.returncode:
        said = (done.stderr or done.stdout).strip().splitlines()
        raise Fail(f"gh pr merge failed: {said[-1] if said else done.returncode}", 1)
    left = (
        f"record it with state.py merged {args.name} {args.pr} --commit <merge commit> once "
        "gh pr view shows it"
    )
    try:
        merged = gh_json(
            "pr", "view", str(args.pr), "--repo", repo, "--json", "state,mergeCommit"
        )
    except Fail as e:
        raise Fail(f"gh pr merge merged PR #{args.pr}, but {e}: {left}") from e
    commit = (merged.get("mergeCommit") or {}).get("oid")
    if merged.get("state") != "MERGED" or not commit:
        raise Fail(
            f"GitHub hasn't merged PR #{args.pr} yet: record it with state.py merged once it has",
            1,
        )
    said, code = call_state(
        checkout, "merged", args.name, str(args.pr), "--commit", commit
    )
    print(said)
    if code:
        raise Fail(
            f"gh pr merge merged PR #{args.pr}, but state.py merged failed: {left}"
        )
    print(fast_forward(checkout, branch))
    for line in clean_up(checkout, repo, info):
        print(line)
    return 0


def parser():
    p = argparse.ArgumentParser(
        prog="merge.py", description="Merge one of an orchestrate run's pull requests."
    )
    p.add_argument(
        "-C", dest="directory", default=".", help="run as if started in DIRECTORY"
    )
    p.add_argument("name", help="the run's name")
    p.add_argument("pr", type=int, help="the pull request")
    p.add_argument(
        "--note",
        required=True,
        help="the review comment: what was checked, and the results",
    )
    p.add_argument("--method", choices=METHODS, help="the repository's merge method")
    p.add_argument(
        "--timeout",
        type=float,
        default=540,
        help="seconds to wait for GitHub (default 540, under a shell call's 10 minutes)",
    )
    p.add_argument("--interval", type=float, default=10, help=argparse.SUPPRESS)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return merge(args)
    except (Fail, state.Fail) as e:
        print(f"merge.py: {e}", file=sys.stderr)
        return e.code
    except OSError as e:
        print(f"merge.py: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
