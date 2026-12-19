# Sound, music and rhythm

*Adapted from OpenGame audio and rhythm. Use a rendered mix and a shared audio timeline.*

## Follow one sound all the way out

Trace input or contact → event ID and timestamp → selected clip → source position → bus → output. Record the actual mix and a visible marker together. Compare first action after boot with sustained action and a restart. Check event-to-onset delay, dropped tails, hard cuts and double triggers. A scheduled event and an audible sample are different evidence.

| Engine | Clock and routing |
| --- | --- |
| Godot | Inspect AudioStreamPlayer variants and AudioServer buses and effects. For music timing reconcile playback position with time since last mix and output latency, reject backward samples and reset on seek. |
| Unity | Route AudioSource outputs through the active AudioMixer groups. Schedule precise starts against AudioSettings.dspTime with PlayScheduled. Reconcile pauses and device changes. |
| Unreal | Check Audio Components, attenuation, concurrency, Sound Classes and Submixes. Use Quartz for musically timed events when available. Compare listener and camera transforms. |
| Web | Resume the AudioContext in a real activation handler, check the resulting state, schedule against currentTime and handle visibility changes. Test a fresh profile without synthetic autoplay privileges. |

Prioritize confirmation and critical warnings over ambience and repeated impacts. Set separate music, speech, effects and UI levels. Reserve headroom at the master. Duck before masking occurs, let tails recover and avoid repeated pumping. Limit concurrent voices by relevance and gently release stolen sounds. Vary takes without immediate repeats. Check loop boundaries, repeated menu transitions, sound behind a wall, distance, mono playback and late arrivals after scene unload.

Measure silence, nonfinite samples, clipping, peaks, loudness by family and onset relative to action. Compare enabled, muted and partially reduced buses during the busiest fight. Verify persisted settings after relaunch. Keep an unprocessed sample for comparison. Ask a person to judge intelligibility, comfort and direction when those are the release criteria. Provide captions or visual equivalents for essential cues.

## Rhythm games

Use original or appropriately licensed music with known note or beat data. Establish a common song origin in audio time. For constant tempo, beat `b` occurs at `start + 60 × b / BPM` with beat zero at start. Accumulate segment durations across tempo changes. Convert an input event to that clock once. Define the sign of calibration and test early, exact and late taps. At 120 BPM a quarter note lasts 500 ms. Frame-count scoring will drift at another refresh rate.

- Keep chart data independent of visual travel speed. Define the accepted edges of each timing window. Consume one note per valid press, judge chord simultaneity and hold releases explicitly. Test pause, seek, missed hold, streak break and device reconnect. Check audio and visual offsets separately.
- Give repeated phrases consistent lane patterns. Keep chords playable on available devices and avoid impossible overlap or keyboard ghosting. Simplify density while preserving musical accents. Keep hit windows adjustable independently. Put essential notes ahead of effects and stabilize the lane during power-ups.
- Run each chart through the actual parser and scorer using perfect, silent and boundary input. Verify note counts, attainable score, no double hit and completion. Test two frame rates and a deliberate hitch. Compare charted attacks with the final recorded mix and have a player judge groove.
