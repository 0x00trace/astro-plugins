# Capture and edit

*Adapted from OpenGame trailer-make and montage-make. Start with the approved plan.*

Use [capture checks](../craft/verification.md). Record a short pilot with a visible action and a sharp sound before the batch. Verify frame count, composition, color, focus, HUD, repeated frames and sync. Reserve output space. Use a fresh directory per take and preserve the original recording. Never commit a capture camera, debug controls, forced timescale or altered game balance to a release.

| Engine | Controlled recording | Check |
| --- | --- | --- |
| Godot 4 | Movie Maker with fixed FPS or a project `gdh movie` scenario | Choose a supported writer, project resolution and start scene. Verify audio, physics tick and visible time separately. |
| Unity | Recorder with a timeline or test driver when installed. For an executable use an external recorder or supported runtime capture. | Check capture rate, fixed updates, unscaled timers, animation and audio synchronization. Restore time settings. |
| Unreal | Sequencer and Movie Render Queue with a camera-cut track and warm-up for planned shots. Use a replay or live player capture for gameplay. | Check streaming, exposure settling, temporal samples, motion blur, audio and state reset after cuts. |
| Web | Seeded frame-step loop in a capture build or a real-time capture of the player surface | Acknowledge render completion. Verify worker clocks, UI overlay, audio and first nonblank frame. |

Example short Godot pilot in a new folder. Use the matching project binary and a working display. Confirm the actual frame count, since startup and scene-driven exits can affect it.

```sh
godot --path "$PROJECT" --fixed-fps 30 --write-movie "$OUT/take.avi" --quit-after 60
```

**Trailer.** Start wide enough to orient, guide the eye toward the action and cut on a motivated change. Keep camera acceleration deliberate. Let the action pay off before the title appears. Give the title readable contrast, stable edges and safe margins in each crop. Preserve honest gameplay alongside any staged shots.

**Montage.** Start from the real sequence of events. Place the decisive contact on the intended beat, then slide the in-point to keep the setup. If a slow section needs more samples, record extra real or simulated steps. Do not interpolate a new contact. Ramp picture and sound deliberately. Maintain direction or use a neutral reorienting shot. Vary cuts with musical phrases and leave a long enough hold to read the result.

Edit against a single timeline with named tracks for music, speech, effects and ambience. Align a transient at the start and near the end. If they drift, check sample rates, variable presentation timestamps and capture clocks before slipping individual sounds. Check peaks after summing. Keep a master and generate delivery copies from it. Run [delivery review](review.md) on the encoded file.
