"""Drives a program in its own kitty window, which the user can watch: type, press keys, read
the screen, wait for text and take screenshots.

Usage:
  term.py start NAME [--cwd DIR] [--size WxH] -- COMMAND [ARG...]
  term.py type NAME TEXT          sends TEXT as typed, with no Enter
  term.py key NAME KEY [KEY...]   presses keys: enter, escape, down, tab, ctrl+c, ...
  term.py screen NAME [--all]     prints what the window shows (--all: with its scrollback)
  term.py wait NAME REGEX [--timeout SECONDS]
                                  waits for a new match of REGEX since the last type or key, on
                                  the screen or in the scrollback, then prints the screen
  term.py shot NAME               takes a screenshot of the window and prints its path
  term.py close NAME              closes the window and what runs in it
  term.py list                    names the windows that are open

NAME is 1 to 40 letters, digits, dashes or underscores. Each window listens on its own socket,
so these commands reach only the windows this script started. Runs on Python 3.11 with only the
standard library. Needs kitty, and for screenshots KDE's spectacle. When the program exits, its
window closes.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

NAME = re.compile(r"[A-Za-z0-9_-]{1,40}")
PREFIX = "drive-terminal-"


def fail(message):
    print(f"term.py: {message}", file=sys.stderr)
    sys.exit(2)


def socket_dir(env):
    """The folder of the sockets: the user's runtime folder, else a private folder in the home cache."""
    if env.get("XDG_RUNTIME_DIR"):
        return Path(env["XDG_RUNTIME_DIR"])
    if not env.get("HOME"):
        fail("set XDG_RUNTIME_DIR or HOME: the sockets need a folder only you can use")
    folder = Path(env["HOME"]) / ".cache" / "drive-terminal"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder.chmod(0o700)
    return folder


def socket_path(name, env):
    if not NAME.fullmatch(name):
        fail(
            f"{name!r} isn't a name: use 1 to 40 letters, digits, dashes or underscores"
        )
    return socket_dir(env) / f"{PREFIX}{name}.sock"


def parse_size(text):
    """'1400x900' to (1400, 900)."""
    match = re.fullmatch(r"(\d{3,5})x(\d{3,5})", text)
    if not match:
        fail(
            f"{text!r} isn't a size: give it as WIDTHxHEIGHT in pixels, such as 1400x900"
        )
    return int(match[1]), int(match[2])


def start_argv(name, sock, cwd, size, command):
    """The kitty command that opens the window."""
    width, height = size
    return [
        "kitty",
        "--detach",
        "--title",
        f"drive: {name}",
        # The program can change the title, not the class, so KWin finds the window by its class.
        "--class",
        f"drive-terminal-{name}",
        "--listen-on",
        f"unix:{sock}",
        "-o",
        "allow_remote_control=socket-only",
        "-o",
        "remember_window_size=no",
        "-o",
        f"initial_window_width={width}",
        "-o",
        f"initial_window_height={height}",
        "-o",
        "confirm_os_window_close=0",
        "-o",
        # wait counts matches in the scrollback, so it shouldn't drop lines in a long session.
        "scrollback_lines=100000",
        "--directory",
        str(cwd),
        *command,
    ]


def remote(sock, *args, stdin=None):
    """Runs a kitten @ command against one window's socket."""
    return subprocess.run(
        ["kitten", "@", "--to", f"unix:{sock}", *args],
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


def screen_text(sock, everything=False):
    ran = remote(sock, "get-text", *(["--extent", "all"] if everything else []))
    if ran.returncode != 0:
        fail(
            "the window is gone: its program exited or it was closed. Start it again to go on"
        )
    return ran.stdout


def count(pattern, text):
    return len(re.findall(pattern, text))


def wait_for_new(
    read,
    pattern,
    timeout,
    baseline=None,
    sleep=time.sleep,
    clock=time.monotonic,
    every=0.5,
):
    """Waits for a match that wasn't there at the baseline: more matches on the screen, or in the
    scrollback, which catches text that scrolled off between two reads.

    read returns (screen, everything). baseline is such a pair from before the last input; absent,
    the first read. Returns (matched, the last screen).
    """
    regex = re.compile(pattern)
    screen, everything = baseline if baseline is not None else read()
    on_screen, in_all = count(regex, screen), count(regex, everything)
    deadline = clock() + timeout
    while True:
        screen, everything = read()
        now_screen, now_all = count(regex, screen), count(regex, everything)
        # A program that clears the screen or scrollback drops old matches: count from what's left.
        on_screen, in_all = min(on_screen, now_screen), min(in_all, now_all)
        if now_screen > on_screen or now_all > in_all:
            return True, screen
        if clock() >= deadline:
            return False, screen
        sleep(every)


def shot_path(name, env, clock=time.time):
    """A new file for a screenshot, in the private socket folder: shot never writes anywhere else."""
    folder = socket_dir(env) / "drive-terminal-shots"
    folder.mkdir(mode=0o700, exist_ok=True)
    folder.chmod(0o700)
    return folder / f"{name}-{int(clock() * 1000)}.png"


def take_shot(out, focus, capture, wait=5.0):
    """Brings the window to the front and captures it to out; fails rather than save another window
    or report an old file."""
    if not focus():
        fail(
            "couldn't bring the window to the front, so a screenshot would show another window"
        )
    out.unlink(missing_ok=True)
    capture(shot_argv(out, {}))
    deadline = time.monotonic() + wait
    while True:
        if out.exists() and out.stat().st_size > 0:
            return out
        if time.monotonic() >= deadline:
            fail(f"the screenshot didn't appear at {out}")
        time.sleep(0.25)


def kwin_raise_script(window_class):
    """A KWin script that makes the window of this class the active one."""
    return (
        "for (const w of workspace.windowList()) {\n"
        f"  if (w.resourceClass === {json.dumps(window_class)}) {{ workspace.activeWindow = w; }}\n"
        "}\n"
    )


def kwin_raise(title):
    """Asks KDE's window manager to bring the window forward; kitty's own request can be refused by
    KDE's focus stealing prevention."""
    if not shutil.which("qdbus6"):
        return
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as script:
        script.write(kwin_raise_script(title))
    name = f"drive-terminal-raise-{os.getpid()}"
    try:
        loaded = subprocess.run(
            [
                "qdbus6",
                "org.kde.KWin",
                "/Scripting",
                "org.kde.kwin.Scripting.loadScript",
                script.name,
                name,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if loaded.returncode == 0 and loaded.stdout.strip().lstrip("-").isdigit():
            subprocess.run(
                [
                    "qdbus6",
                    "org.kde.KWin",
                    f"/Scripting/Script{loaded.stdout.strip()}",
                    "org.kde.kwin.Script.run",
                ],
                capture_output=True,
                check=False,
            )
            time.sleep(0.3)
    finally:
        subprocess.run(
            [
                "qdbus6",
                "org.kde.KWin",
                "/Scripting",
                "org.kde.kwin.Scripting.unloadScript",
                name,
            ],
            capture_output=True,
            check=False,
        )
        Path(script.name).unlink(missing_ok=True)


def has_focus(sock):
    ran = remote(sock, "ls")
    if ran.returncode != 0:
        return False
    try:
        return any(window.get("is_focused") for window in json.loads(ran.stdout))
    except ValueError:
        return False


def is_focused(sock, name):
    """Brings the window to the front and says whether the desktop gave it the focus."""
    remote(sock, "focus-window")
    time.sleep(0.5)
    if has_focus(sock):
        return True
    kwin_raise(f"drive-terminal-{name}")
    return has_focus(sock)


def snapshot(sock):
    """The screen and the scrollback before an input, so wait looks only for what the input brings."""
    path = sock.with_suffix(".before")
    path.write_text(json.dumps([screen_text(sock), screen_text(sock, everything=True)]))


def shot_argv(out, env, which=shutil.which):
    """The command that captures the active window, which focus-window has just made this one."""
    if which("spectacle"):
        return [
            "spectacle",
            "--background",
            "--nonotify",
            "--activewindow",
            "--output",
            str(out),
        ]
    fail("found no screenshot tool: install spectacle (KDE) to take screenshots")
    return []


def start(args, env):
    name, rest = args[0], args[1:]
    if "--" not in rest:
        fail("give the command after --, such as: term.py start demo -- claude")
    cut = rest.index("--")
    options, command = rest[:cut], rest[cut + 1 :]
    if not command:
        fail("give the command after --")
    cwd, size = Path.cwd(), (1400, 900)
    while options:
        flag = options.pop(0)
        if flag == "--cwd" and options:
            cwd = Path(options.pop(0)).expanduser().resolve()
        elif flag == "--size" and options:
            size = parse_size(options.pop(0))
        else:
            fail(f"don't know {flag!r}")
    if not cwd.is_dir():
        fail(f"{cwd} isn't a folder: make it first, or fix the path")
    sock = socket_path(name, env)
    if sock.exists():
        if remote(sock, "ls").returncode == 0:
            fail(
                f"a window named {name} is open already: close it first, or pick another name"
            )
        sock.unlink()
    if not shutil.which("kitty"):
        fail("kitty isn't on the PATH: install it to drive a terminal")
    subprocess.run(start_argv(name, sock, cwd, size, command), check=True)
    for _ in range(40):
        if sock.exists() and remote(sock, "ls").returncode == 0:
            # The first wait looks for anything the program prints from its start.
            sock.with_suffix(".before").write_text(json.dumps(["", ""]))
            print(f"{name}: open in {cwd}, running {' '.join(command)}")
            return
        time.sleep(0.25)
    fail(f"the window {name} didn't start listening within 10 seconds")


def main(argv, env):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    verb, args = argv[0], argv[1:]
    if verb == "list":
        for sock in sorted(socket_dir(env).glob(f"{PREFIX}*.sock")):
            name = sock.name[len(PREFIX) : -len(".sock")]
            state = "open" if remote(sock, "ls").returncode == 0 else "gone"
            print(f"{name}\t{state}")
        return
    if not args:
        fail(f"{verb} needs a window name")
    if verb == "start":
        start(args, env)
        return
    sock = socket_path(args[0], env)
    if not sock.exists():
        fail(
            f"no window named {args[0]}: it wasn't started, or its program exited and the window closed"
        )
    if verb == "type":
        if len(args) != 2:
            fail("give the text as one argument: term.py type NAME 'some text'")
        snapshot(sock)
        ran = remote(sock, "send-text", "--stdin", stdin=args[1])
    elif verb == "key":
        if len(args) < 2:
            fail("name at least one key, such as enter")
        snapshot(sock)
        ran = remote(sock, "send-key", *args[1:])
    elif verb == "screen":
        print(screen_text(sock, everything="--all" in args[1:]), end="")
        return
    elif verb == "wait":
        if len(args) < 2:
            fail("give the text to wait for, as a regular expression")
        timeout = 120.0
        if len(args) == 4 and args[2] == "--timeout":
            timeout = float(args[3])
        before = sock.with_suffix(".before")
        baseline = tuple(json.loads(before.read_text())) if before.exists() else None
        matched, text = wait_for_new(
            lambda: (screen_text(sock), screen_text(sock, everything=True)),
            args[1],
            timeout,
            baseline,
        )
        print(text, end="")
        if not matched:
            print(
                f"\nterm.py: {args[1]!r} didn't show up in {timeout:g} seconds",
                file=sys.stderr,
            )
            sys.exit(1)
        return
    elif verb == "shot":
        out = shot_path(args[0], env)
        print(
            take_shot(
                out,
                lambda: is_focused(sock, args[0]),
                lambda argv: subprocess.run(argv, check=True),
            )
        )
        return
    elif verb == "close":
        ran = remote(sock, "close-window")
        sock.unlink(missing_ok=True)
        sock.with_suffix(".before").unlink(missing_ok=True)
    else:
        fail(f"don't know {verb!r}: run term.py --help")
    if ran.returncode != 0:
        fail(ran.stderr.strip() or f"{verb} failed")


if __name__ == "__main__":
    main(sys.argv[1:], os.environ)
