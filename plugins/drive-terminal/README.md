# drive-terminal

Run a program in a dedicated kitty window and watch Codex or Claude Code type, press keys and wait for the result. This works well for terminal menus, interactive CLIs, REPLs and a second session for testing a plugin.

## Install and try it

Register the marketplace for [Codex](../../README.md#install-for-codex) or [Claude Code](../../README.md#install-for-claude-code) once. Use the row for your client.

| Client | Install in a terminal | Try in a new chat |
| --- | --- | --- |
| Codex | `codex plugin add drive-terminal@astro-plugins` | `$drive-terminal:drive Open a Python REPL in kitty, print 6 * 7 and close it.` |
| Claude Code | `claude plugin install drive-terminal@astro-plugins` | `/drive-terminal:drive Open a Python REPL in kitty, print 6 * 7 and close it.` |

## How it works

Both clients use the same [term.py](skills/drive/scripts/term.py). The `start` command opens a kitty window with a private socket in `$XDG_RUNTIME_DIR` or `~/.cache/drive-terminal/`. The other commands use `kitten @` to reach windows the script started.

| Command | What it does |
| --- | --- |
| `start NAME [--cwd DIR] [--size WxH] -- COMMAND` | Opens the window and runs the command in it. The window closes when the command exits. |
| `type NAME TEXT` | Types the text, with no Enter |
| `key NAME KEY...` | Presses keys, such as `enter`, `escape`, `down` or `ctrl+c` |
| `wait NAME REGEX [--timeout S] [--all]` | Waits until the screen matches, then prints it. `--all` searches the scrollback too. |
| `screen NAME [--all]` | Prints the screen, and with `--all` the scrollback too |
| `shot NAME` | Brings the window to the front, checks it got the focus, and takes a screenshot of it as a new file in a private folder. Prints the path. |
| `close NAME` / `list` | Closes a window, or lists the open ones |

## Permissions and screenshots

- **Codex** follows the session's sandbox and approval settings. It checks for a free window name and controls only windows it started for the task. If a graphical session or kitty is unavailable, it can offer a text-only terminal.
- **Claude Code** allows the skill to list windows, read, wait, take screenshots and close them. Starting a program, typing and sending keys follow the session's usual permission rules.

A screenshot brings the target window forward. The script checks focus before capturing it. On KDE, it can use `qdbus6` to ask KWin for focus. Claude Code opens the PNG with Read and Codex uses the available image viewer. Keep secrets out of visible input and screenshots.

## What it needs

- A graphical desktop and [kitty](https://sw.kovidgoyal.net/kitty/) with `kitten`. You can start your chat from any terminal.
- KDE Spectacle for screenshots.
- Python 3.11 or later. The script uses only the standard library.
