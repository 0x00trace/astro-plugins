# show-images

Shows the images Claude looks at right in your terminal, so you don't have to go and find them yourself.

When Claude opens an image (with Read, a browser screenshot, or any tool that returns a picture), this plugin draws it in the transcript, under the tool call that loaded it. If Claude Code has folded several calls into one line, such as "read 2 files", the images go under that line.

`/show-images` opens a side pane with the newest four images of the session.

## What it needs

- A terminal that can draw pictures: kitty or Ghostty, or iTerm2 3.5 or later in fullscreen mode. Inside tmux, turn on `allow-passthrough` and `focus-events`. Other terminals show the image's name in its place.
- `ffmpeg` on the `PATH` for JPEG, GIF and WebP images. PNGs need nothing.

## How it works

- Each image is copied as a PNG into `~/.cache/claude-show-images/`, a folder only you can read. ffmpeg converts the other formats. A copy is kept so a later file at the same path doesn't change an earlier picture. With no home folder, nothing is copied or shown.
- The newest 60 rows keep their pictures, and older copies are deleted. Each new session also deletes copies older than a day.
- An image from a script that is still running after its REPL call returned goes under the newest REPL or Poll row. Claude Code doesn't say which call started a script, so with two scripts running at once an image can land under the other one's row.
- The plugin changes nothing that Claude reads. It only adds drawings to the screen.

## Install

```
/plugin install show-images --marketplace 0x00trace/astro-plugins
```
