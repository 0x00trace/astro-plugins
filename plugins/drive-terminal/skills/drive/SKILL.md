---
name: drive
description: Run a program in its own kitty window on the user's screen and drive it like a person would - type, press keys, wait for text, read the screen and take screenshots - so the user can watch it happen. Use for anything that needs a real terminal - a TUI or interactive CLI, a prompt or menu, a second Claude Code session to test a plugin, skill or hook, a REPL, a curses app, or a command whose output only shows right in a terminal - and when the user asks to see something run or to drive a terminal. Not for commands that run fine through the shell tool.
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/term.py screen *), Bash(python3 '${CLAUDE_SKILL_DIR}/scripts/term.py' screen *), Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/term.py wait *), Bash(python3 '${CLAUDE_SKILL_DIR}/scripts/term.py' wait *), Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/term.py shot *), Bash(python3 '${CLAUDE_SKILL_DIR}/scripts/term.py' shot *), Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/term.py list *), Bash(python3 '${CLAUDE_SKILL_DIR}/scripts/term.py' list *), Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/term.py close *), Bash(python3 '${CLAUDE_SKILL_DIR}/scripts/term.py' close *), Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/term.py list)
---

# Drive a terminal the user can watch

`term.py` opens a program in a new kitty window on the user's desktop and controls it through that window's own socket. The user sees every key you send, and you read back what they see.

```
python3 ${CLAUDE_SKILL_DIR}/scripts/term.py start NAME [--cwd DIR] [--size 1400x900] -- COMMAND [ARG...]
python3 ${CLAUDE_SKILL_DIR}/scripts/term.py type NAME 'text'          # typed as is, no Enter
python3 ${CLAUDE_SKILL_DIR}/scripts/term.py key NAME enter            # also escape, tab, up, down, ctrl+c, ...
python3 ${CLAUDE_SKILL_DIR}/scripts/term.py wait NAME 'REGEX' [--timeout 120] [--all]   # prints the screen once it matches; --all searches the scrollback too
python3 ${CLAUDE_SKILL_DIR}/scripts/term.py screen NAME [--all]       # the screen now; --all adds the scrollback
python3 ${CLAUDE_SKILL_DIR}/scripts/term.py shot NAME           # a screenshot of the window; prints its path
python3 ${CLAUDE_SKILL_DIR}/scripts/term.py close NAME
python3 ${CLAUDE_SKILL_DIR}/scripts/term.py list
```

## How to drive

1. **Start it** with a short NAME and the program after `--`. Work in a scratch folder unless the task needs a real one. `start`, `type` and `key` ask for permission, since they run or type anything. Reading the screen, waiting, screenshots and closing don't. When the program exits, its window closes, and the next command says the window is gone. Read the screen before a step that may end the program.
2. **Wait for the screen, not the clock.** After each step, `wait` for text the step will put on the screen and that isn't there yet. `wait` returns as soon as the screen matches, so text already on the screen matches at once and tells you nothing. For output that scrolls past quickly, such as a build line followed by test output, add `--all` to search the scrollback too.
3. **Type, then press Enter on its own.** `type` never submits. Send `key NAME enter` after it.
4. **Read the result.** `wait` and `screen` print the text. Read the screen before each next step, as a person would.
5. **Take a screenshot** when what matters is how it looks: colors, layout, images, or proof for a pull request. `shot` brings the window to the front, checks that it got the focus, and captures it with spectacle. It saves each screenshot as a new file in a private folder and prints the path. Open the PNG with Read to see it. If `shot` says it couldn't bring the window to the front, the user is busy in another window: try again later or ask.
6. **Close it** with `close` when you're done, and say what you left open if you leave a window up for the user.

Put several steps in one script when the next one doesn't depend on what you read. Stop and look when it does.

## Driving Claude Code

To test a plugin, skill or hook in a real session:

```
python3 ${CLAUDE_SKILL_DIR}/scripts/term.py start cc --cwd /path/to/scratch -- claude --permission-mode default --plugin-dir /abs/path/to/plugin
```

- Pass `--permission-mode default` so the session asks before it writes. Approve only commands that read.
- A new folder first asks whether you trust it: `key cc down`, then `key cc enter`.
- Right after `start`, wait for the prompt box (its placeholder starts with `Try "`) before you type. It stays on screen later, so in later turns wait for text that turn's reply writes, such as a word you asked for.
- Wait for text the step itself writes, not text the autocomplete menu shows: typing `/plugin:skill` puts the skill's description on screen.
- A slash command opens a menu, and the first Enter only picks from it. Send `key cc escape`, wait a second, then `key cc enter`.
- A question dialog ends with "Enter to select". Move with `key cc down` and pick with `key cc enter`. With several questions, each answer moves on to the next. In a multi-select, Enter ticks the focused option: go down to Submit, press Enter, then Enter again on "Submit answers".
- A permission prompt asks "Do you want to proceed?" or "Do you want to make this edit to FILE?". Enter picks Yes, Escape says no. Read the command first and approve only commands that read.
- Send Escape and Enter as two `key` commands with a pause between them: sent together they arrive as Alt+Enter, which adds a new line instead of submitting.
- A line ending in `· summary` is Claude's thinking, not text it wrote.
- After you change the plugin, send `/reload-plugins`.
- The session's transcript holds what Claude wrote and called: the newest `.jsonl` in `~/.claude/projects/<folder>/`, where `<folder>` is the session's folder path with every character that isn't a letter or digit turned into `-`. `command ls -dt ~/.claude/projects/*/ | head -3` lists the newest.

## Rules

- Drive only windows you started with `term.py`. Never send keys to the user's own terminal or session.
- The window is on the user's screen. Don't type secrets into it, and don't leave it running a server or a long job when you're done.
- If the user types into the window, the screen may not be what you expect: read it and go on from what it shows.
- Needs kitty. Screenshots need KDE's spectacle. Without kitty, say so and offer tmux instead (no pictures, and the user can't watch).
