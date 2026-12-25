# sent-files

Makes the files Claude sends you hard to miss in the terminal.

When Claude sends you a video, a sound, a picture or any other file, Claude Code shows it as one plain line, such as `› [file] sunset.mp4 (1.5MB)`, which is easy to scroll past. This plugin puts that line in a bright bordered card. A bar across the top says what came in:

- One file: its kind and name, such as `VIDEO: sunset.mp4`.
- Several files: how many of each kind, such as `AUDIO · IMAGE ×2`. Each file has its own line below the bar.

The kinds are VIDEO, AUDIO, IMAGE, PDF, and FILE for everything else.

There is nothing to set up or run. The card uses your theme's accent color.

## What it needs

A session where Claude can send files. In a terminal that means one with [Remote Control](https://code.claude.com/docs/en/remote-control) on, or one started from the desktop app.

## How it works

- Claude Code still draws its own line inside the card, with the caption, the link to the file, its size and a preview of a picture where your terminal can show one.
- When a send fails, for example because the file doesn't exist, you see Claude Code's usual error and no card.
- When only the upload to the Claude app fails, the file still gets a card, as it's on your computer and the link works.
- If you resume a session without Remote Control, Claude Code no longer draws its own lines for files sent earlier. The card then shows only the bar.
- The card is drawn in the terminal only. The desktop and mobile apps show files their own way.
- It changes only what you see. Claude reads and sends the same as before.

## Install

```
/plugin install sent-files --marketplace 0x00trace/astro-plugins
```
