# show-images

Shows the images Claude looks at right in your terminal, so you don't have to go and find them yourself.

When Claude opens an image (with Read, a browser screenshot, or any tool that returns a picture), this plugin draws it in the transcript, under the tool call that loaded it. If Claude Code has folded several calls into one line, such as "read 2 files", the images go under that line.

`/show-images` opens a side pane with the newest four images of the session.

## What it needs

- A terminal that can draw pictures: kitty or Ghostty, or iTerm2 3.5 or later in fullscreen mode. Inside tmux, turn on `allow-passthrough` and `focus-events`. Other terminals show the image's name in its place.
- `ffmpeg` on the `PATH` for JPEG, GIF and WebP images. PNGs need nothing.

## How it works

- Each image is copied as a PNG into a folder only you can read: `$XDG_RUNTIME_DIR/claude-show-images/`, or `~/.cache/claude-show-images/` where there is no runtime folder. ffmpeg converts the other formats. A copy is kept so a later file at the same path doesn't change an earlier picture.
- The newest 60 rows keep their pictures. Older copies are deleted.
- An image that a script loads in Code Mode is shown under the REPL or Poll call that ran the script.
- The plugin changes nothing that Claude reads. It only adds drawings to the screen.

## Install

```
/plugin install show-images --marketplace 0x00trace/astro-plugins
```
