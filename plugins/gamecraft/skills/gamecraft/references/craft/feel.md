# Game feel

*Adapted from OpenGame game-feel. Timing and input use the project's engine.*

## Find the late or unstable layer

Log an action edge, simulation tick, confirmed result, visible pose and presented frame with clock domains named. Aim at a fixed mark, strafe past a striped wall, stop, then repeat at different display rates and with a deliberate hitch in a test build. Plot camera translation per frame and the actor's screen position. Lock the camera, then freeze animation, then disable secondary motion one at a time. A stable world and vibrating weapon points to attachment or animation. A whole-frame jump points to the camera, timing or presentation. For 2D, inspect fractional pixel snapping after camera transforms.

Latch short presses until consumed once. Clear held state on focus loss, disconnect or context switch. Test press and release between two physics ticks and a hold across pause. Mouse displacement already integrates movement. A stick typically commands a rate and needs elapsed time, a dead zone and a response curve. Test diagonal speed, recenter and immediate reversals. Preserve player control during a turn unless the design deliberately commits it.

## Shape the response

| Event | First visible response | Later response and guard |
| --- | --- | --- |
| Jump | Compress or leave ground at the accepted input | Buffer early presses and allow a measured ledge grace window if appropriate. Consume only once, including on moving platforms. |
| Strike | Contact pose, local sound and material response at confirmed impact | Reserve a short freeze, stronger hit sound or camera impulse for emphasis. Deduplicate repeated colliders and predicted events. |
| Incoming hit | Direction, source and severity without obscuring the exit | Decay indicators, cap nearby effects and respect reduced motion. Test simultaneous hits. |
| Speed | Change cadence, wind or peripheral motion | Ease FOV within user settings, preserve aim, tie bob to distance or grounded footfalls. |
| Replay | Return to the recorded pose and event order | Keep original timing and restore input, camera and audio once, even if skipped. |

Keep presentation offsets separate from collision and authoritative aim. Let recoil recover its own offset while preserving manual aim changes. For a critically damped scalar spring with constant target `t` over one step, update both state variables from their old values. This is useful for recoil return or camera offsets.

```text
d = x - t
c = v + omega * d
e = exp(-omega * dt)
x = t + (d + c * dt) * e
v = (v - c * omega * dt) * e
```

Use seconds and positive angular frequency. Compare one second at 30 and 144 Hz including a long frame. Reset history on discontinuities. For shake, drive bounded noise with the square of a decaying intensity, cap combined effects and disable it independently. Freeze the intended simulation systems during hitstop while continuing rendering, event collection and real-time UI. Drive the freeze deadline from an unfrozen clock. Verify repeated hits, pause during a freeze, slow motion and full-speed return on a clip at normal and quarter speed.
