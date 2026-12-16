# show-images

Shows the images Claude looks at right in your terminal, so you don't have to go and find them yourself.

When Claude opens an image (with Read, a browser screenshot, or any tool that returns a picture), this plugin draws it in the transcript, under the tool call that loaded it. If Claude Code has folded several calls into one line, such as "read 2 files", the images go under that line.

`/show-images` opens a side pane with the newest four images of the session.

## What it needs

- A terminal that can draw pictures: kitty or Ghostty, or iTerm2 3.5 or later in fullscreen mode. Inside tmux, turn on `allow-passthrough` and `focus-events`. Other terminals show the image's name in its place.
- `ffmpeg` on the `PATH` for JPEG, GIF and WebP images. PNGs need nothing.

## How it works

- Pictures are kept in memory as PNG bytes and drawn from there. Nothing is written to disk.
- ffmpeg converts JPEG, GIF and WebP images to PNG through a pipe (`base64 -d | ffmpeg | base64`), with no file on disk. Without ffmpeg those images are skipped.
- The newest 40 pictures are kept, and fewer when they pass about 4 MB together, the most one session can store. Older rows lose their pictures. A single image over 2 MiB as a PNG is too large to draw and is skipped.
- One drawing holds at most 2 MiB of pictures, so a row with several big screenshots draws the first ones and names the rest.
- An image from a script that is still running after its REPL call returned goes under the newest REPL or Poll row. Claude Code doesn't say which call started a script, so with two scripts running at once an image can land under the other one's row.
- The plugin changes nothing that Claude reads. It only adds drawings to the screen.

## Install

```
/plugin install show-images --marketplace 0x00trace/astro-plugins
```
