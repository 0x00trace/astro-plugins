#!/usr/bin/env python3
"""Set up how a repo merges: auto-merge that waits for CI, and squash-only merges.

board.py merging says what each change would do. These are an admin's settings, so this script
isn't pre-approved as board.py is, and Claude Code asks the user before it runs, in a permission
mode that asks. Stdlib only, so any python3 runs it.
"""

from __future__ import annotations

import argparse
import re
import sys

import board


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--repo", help="OWNER/NAME; the current folder's repo by default"
    )
    parser.add_argument(
        "changes",
        nargs="+",
        metavar="change",
        help="auto-merge: turn on auto-merge and require the checks CI runs on every pull "
        "request on the default branch, with a ruleset repo admins can bypass. squash: allow "
        "only squash merges, with the pull request's title and description as the commit "
        "message",
    )
    args = parser.parse_args(argv)
    for name in args.changes:
        if name not in board.MERGING_CHANGES:
            parser.error(
                f"{name} isn't a change; give {' or '.join(board.MERGING_CHANGES)}"
            )
    said = []
    try:
        if args.repo and not re.fullmatch(r"[^/\s]+/[^/\s]+", args.repo):
            raise board.Fail(f"--repo is OWNER/NAME, not {args.repo}")
        repo = args.repo or board.this_repo()
        theirs = board.not_mine(repo)
        if theirs:
            raise board.Fail(
                f"{theirs}, so merging.py changes no merge settings there. Its maintainers "
                "set them"
            )
        try:
            print(board.merging(repo, args.changes, said))
        except BaseException:
            # The changes made before the stop are on GitHub now.
            if said:
                print("\n".join(said), flush=True)
            raise
    except (board.Fail, OSError) as problem:
        print(f"merging.py: {problem}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
