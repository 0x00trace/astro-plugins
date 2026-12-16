# show-images

Shows the images Claude looks at right in your terminal, so you don't have to go and find them yourself.

When Claude opens an image (with Read, a browser screenshot, or any tool that returns a picture), this plugin draws it in the transcript, under the tool call that loaded it. If Claude Code has folded several calls into one line, such as "read 2 files", the images go under that line.

`/show-images` opens a side pane with the newest four images of the session.

## What it needs

- A terminal that can draw pictures: kitty or Ghostty, or iTerm2 3.5 or later in fullscreen mode. Inside tmux, turn on `allow-passthrough` and `focus-events`. Other terminals show the image's name in its place.
- `ffmpeg` on the `PATH` for JPEG, GIF and WebP images. PNGs need nothing.

## How it works

- A PNG that Read opens is drawn straight from its file. The terminal reads the file itself.
- Any other image is written to `/tmp/claude-show-images/` as a PNG first, using ffmpeg for other formats.
- An image that a script loads in Code Mode is shown under the REPL or Poll call that ran the script.
- The plugin changes nothing that Claude reads. It only adds drawings to the screen.

## Install

```
/plugin install show-images --marketplace 0x00trace/astro-plugins
```
