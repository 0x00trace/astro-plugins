# Review the delivered film

*Adapted from OpenGame trailer-review-and-improve and montage-review-and-improve.*

Open the exact encoded deliverable. Compare intended duration, frames, cadence, dimensions, audio layout, channel count, sample rate, color tags and first and last frames. When FFmpeg is available use a trusted local file with a quoted absolute path. Check decode errors as well as container metadata.

```sh
ffprobe -v error -count_frames -show_entries stream=codec_type,width,height,avg_frame_rate,nb_read_frames,sample_rate,channels,color_space:format=duration -of json "$FILM"
ffmpeg -v error -xerror -i "$FILM" -f null -
```

An audio stream can contain only silence. For a clip expected to have sound, measure the decoded samples as well. On a pilot with two isolated cues, compare the ends of silence with the timestamp of each visual contact. Adjust the threshold and minimum duration to the signal.

```sh
ffmpeg -hide_banner -nostats -i "$FILM" -vn -af 'silencedetect=noise=-40dB:d=0.1' -f null -
```

For example, a marker at 0.433 s and a tone at 0.439 s differ by 6 ms. Repeat near the end. A growing offset suggests drift. A silent take leaves sync unverified.

Inspect each cut at speed and frame by frame through the payoff. Look for a flash, duplicate hold, clipped prop, unwanted cursor, debug HUD, unreadable text, animation discontinuity, change in color range or sound cut off mid-tail. Compare visible contact and the recorded onset. Check a second device or destination preview where available. A waveform cannot certify intelligibility or emotional timing.

| Review | Ask | Fix at the source |
| --- | --- | --- |
| Trailer | Can a new viewer say what they do, what threatens them and why to play after the first few shots? Can they read the title on a small screen? | Replace a generic flyover with a player decision. Stage a clearer antagonist cue. Extend a cramped title hold. |
| Montage | Does the setup establish the difficulty? Is the event visible on its musical accent? Can the viewer follow the direction and result? | Restore lead-in, shift the contact beat, widen framing, remove a duplicate angle or hold through confirmation. |

Log notes by timecode and preserve approved shots. Change one disputed element at a time. Recheck the neighboring cuts, mix and output duration after each change. Label measured checks, viewed frames, human feedback and unverified playback separately. Deliver files locally unless external sharing was specifically authorized.
