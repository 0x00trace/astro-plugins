"""Register trio's MCP server with each harness that is installed, and check that it is there."""

import os
import shutil
import subprocess
from pathlib import Path

from . import jobs

# The longest one tool call may block in each harness. Measured on 2026-12-04: Claude Code
# 2.1.337 and Codex 0.174.0 each held a call for 310 s, and Antigravity 1.5.24 stops one at 180 s.
# Codex stops a call at tool_timeout_sec (60 s by default), which install sets to CODEX_TIMEOUT.
MAX_WAIT = {"claude": 300, "codex": 300, "agy": 150}
CODEX_TIMEOUT = 600


def _link() -> Path:
    return (
        Path(os.environ.get("TRIO_BIN_DIR") or os.path.expanduser("~/.local/bin"))
        / "trio"
    )


def _sh(*argv: str) -> tuple[int, str]:
    try:
        run = subprocess.run(
            argv, capture_output=True, text=True, timeout=60, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)
    return run.returncode, (run.stdout + run.stderr).strip()


def _codex_config() -> Path:
    return (
        Path(os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex"))
        / "config.toml"
    )


def set_codex_timeout(path: Path, seconds: int) -> bool:
    """Give [mcp_servers.trio] a tool_timeout_sec, so one wait can outlast Codex's 60 s default."""
    path = Path(os.path.realpath(path))  # a linked config stays a link
    try:
        lines = path.read_bytes().decode("utf-8").splitlines(keepends=True)
    except (OSError, ValueError):
        return False
    start = next(
        (n for n, line in enumerate(lines) if line.strip() == "[mcp_servers.trio]"),
        None,
    )
    if start is None:
        return False
    if not lines[start].endswith("\n"):
        lines[start] += "\n"
    setting = f"tool_timeout_sec = {seconds}\n"
    end = start + 1
    while end < len(lines) and not lines[end].lstrip().startswith("["):
        if lines[end].split("=")[0].strip() == "tool_timeout_sec":
            lines[end] = setting
            break
        end += 1
    else:
        lines.insert(start + 1, setting)
    # Write a copy and swap it in: a write that fails part-way must not cost the user's config.
    tmp = path.with_name(path.name + ".trio-tmp")
    try:
        fd = os.open(
            tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, path.stat().st_mode & 0o777
        )
        with os.fdopen(fd, "wb") as f:
            f.write("".join(lines).encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return False
    return True


def _server(harness: str, command: str) -> list[str]:
    return [command, "mcp", "--as", harness, "--max-wait", str(MAX_WAIT[harness])]


def _add(harness: str, command: str) -> tuple[int, str]:
    server = _server(harness, command)
    if harness == "claude":
        _sh("claude", "mcp", "remove", "-s", "user", "trio")
        return _sh("claude", "mcp", "add", "-s", "user", "trio", "--", *server)
    if harness == "codex":
        _sh("codex", "mcp", "remove", "trio")
        code, out = _sh("codex", "mcp", "add", "trio", "--", *server)
        if code == 0 and not set_codex_timeout(_codex_config(), CODEX_TIMEOUT):
            return 1, f"added, but could not set tool_timeout_sec in {_codex_config()}"
        return code, out
    _sh("agy", "mcp", "remove", "trio")
    return _sh("agy", "mcp", "add", "trio", "--", *server)


def _remove(harness: str) -> tuple[int, str]:
    if harness == "claude":
        return _sh("claude", "mcp", "remove", "-s", "user", "trio")
    return _sh(harness, "mcp", "remove", "trio")


def _has(harness: str) -> bool:
    if harness == "agy":
        code, out = _sh("agy", "mcp", "list")
        return code == 0 and any(
            line.split()[:1] == ["trio"] for line in out.splitlines()
        )
    return _sh(harness, "mcp", "get", "trio")[0] == 0


def install() -> int:
    link = _link()
    if link.exists() and not link.is_symlink():
        print(f"trio: {link} exists and is not a link: move it away first")
        return 1
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink():
        link.unlink()
    link.symlink_to(jobs.ENTRY)
    print(f"linked {link} -> {jobs.ENTRY}")
    failed = 0
    for harness in MAX_WAIT:
        if shutil.which(harness) is None:
            print(f"{harness}: not installed, skipped")
            continue
        code, out = _add(harness, str(link))
        failed += code != 0
        print(f"{harness}: " + ("registered" if code == 0 else f"FAILED: {out}"))
    print("Sessions that are already open get the trio tools after a restart.")
    return 1 if failed else 0


def uninstall() -> int:
    for harness in MAX_WAIT:
        if shutil.which(harness) is None:
            continue
        code, out = _remove(harness)
        print(f"{harness}: " + ("removed" if code == 0 else f"not removed: {out}"))
    link = _link()
    if link.is_symlink():
        link.unlink()
        print(f"removed {link}")
    return 0


def doctor() -> int:
    link = _link()
    ok = link.is_symlink() and os.path.realpath(link) == os.path.realpath(jobs.ENTRY)
    print(
        f"{link}: "
        + ("ok" if ok else f"missing or not this copy ({jobs.ENTRY}): run trio install")
    )
    bad = not ok
    for harness in MAX_WAIT:
        if shutil.which(harness) is None:
            print(f"{harness}: not installed")
            continue
        has = _has(harness)
        bad = bad or not has
        print(
            f"{harness}: installed, trio "
            + ("registered" if has else "NOT registered: run trio install")
        )
    return 1 if bad else 0
