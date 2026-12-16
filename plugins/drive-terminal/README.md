# drive-terminal

Lets Claude run a program in its own kitty window on your screen and drive it the way a person would. Claude types, presses keys, waits for text, reads the screen and takes screenshots. You watch it happen live.

Use it for anything that needs a real terminal: TUIs, interactive CLIs, menus and prompts, REPLs, and a second Claude Code session to test a plugin, skill or hook.

## How it works

The `drive` skill gives Claude `term.py`, a small Python script. `term.py start` opens a kitty window that listens on a socket of its own, in `$XDG_RUNTIME_DIR`, or in `~/.cache/drive-terminal/` (private to you) where that isn't set. The other commands reach only windows the script started, through kitty's remote control (`kitten @`):

| Command | What it does |
| --- | --- |
| `start NAME [--cwd DIR] [--size WxH] -- COMMAND` | Opens the window and runs the command in it. The window closes when the command exits. |
| `type NAME TEXT` | Types the text, with no Enter |
| `key NAME KEY...` | Presses keys, such as `enter`, `escape`, `down` or `ctrl+c` |
| `wait NAME REGEX [--timeout S]` | Waits for a new match since the last `type` or `key` (or since `start`), on the screen or in the scrollback, then prints the screen |
| `screen NAME [--all]` | Prints the screen, and with `--all` the scrollback too |
| `shot NAME` | Brings the window to the front, checks it got the focus, and takes a screenshot of it as a new file in a private folder. Prints the path. |
| `close NAME` / `list` | Closes a window, or lists the open ones |

Claude reads screenshots with its Read tool, so it sees colors, layout and images, not just text.

The skill lets Claude read the screen, wait, take screenshots and close windows without asking. `start`, `type` and `key` ask first, since they run or type anything.

On KDE, when focus stealing prevention keeps the window in the back, `shot` asks KWin to bring it forward (needs `qdbus6`).

## What it needs

- [kitty](https://sw.kovidgoyal.net/kitty/). Your own terminal can be any terminal.
- KDE's `spectacle` for screenshots.
- Python 3.11 or later. The script uses only the standard library.

## Install

```
/plugin install drive-terminal --marketplace 0x00trace/astro-plugins
```
