---
name: try-plugin
description: Check a change to one of this repo's plugins in a real Claude Code session - a second session in its own kitty window that the user can watch, with the plugin loaded, driven with keys and read back from its screen, screenshots and transcript. Use when asked to see a plugin working, or when a change can only be checked in a real session. It's optional: not every change needs one.
---

# Try a plugin in a real session

Run a second Claude Code session with the plugin loaded in its own kitty window, using this repo's drive-terminal script, run from the repo root with its full path in every command (shell variables don't carry over between commands), and drive it as `plugins/drive-terminal/skills/drive/SKILL.md` says. The user can watch the window. Never drive the user's own session.

```
python3 plugins/drive-terminal/skills/drive/scripts/term.py start try --cwd <scratch folder> -- claude --permission-mode default --plugin-dir "$PWD/plugins/<name>"
python3 plugins/drive-terminal/skills/drive/scripts/term.py wait try 'trust this folder|Try "'
```

- Make a scratch folder in your scratchpad for the session to work in, unless the change needs this repo. Back up any real file the plugin could write, such as `~/.claude/CLAUDE.md`, so you can check it afterwards.
- `--permission-mode default` makes the session ask before each write. The user's settings default to bypassPermissions, so without it the test session writes real files without asking.
- The drive skill's "Driving Claude Code" section covers the trust prompt, slash-command menus, permission prompts, `/reload-plugins` and where the transcript is.
- The test session follows the user's global CLAUDE.md, so it may run checks of its own after the plugin is done, such as starting a server. Say in the prompt what it shouldn't run, and press `escape` on a command that starts, stops or kills a process.

## Finish

- Take a screenshot of the window showing the change working (`python3 plugins/drive-terminal/skills/drive/scripts/term.py shot try`, which prints the screenshot's path), for the PR or your final message, alongside the passing tests.
- Close the window with `python3 plugins/drive-terminal/skills/drive/scripts/term.py close try`.
- Check that the real files you backed up haven't changed.
