# Verification and capture

*Adapted from OpenGame verification and capture for real player builds.*

## Build a check that can fail

Start from the original report. Specify the player build, device, settings, save state and exact route. Include build ID or artifact digest, time, seed, camera, current input source and output resolution. An editor preview, headless test, exported executable, hosted browser build and real phone each answer different questions.

1. Reproduce through the default entry point. For startup, run with a disposable clean profile, repeat a return visit and cover the reported saved settings without replacing the user's save. Capture the composited frame one second after Play **and** when control becomes available. Keep latency visible.
2. Prove the scenario ran. Example for a movement fix — verify the correct level and grounded spawn, apply normal input, check world displacement against a known distance and confirm the expected on-screen result. Camera shake can move pixels while the character stays stuck.
3. Demonstrate sensitivity. Use a known broken revision, a blocked path or injected bad sample in an isolated fixture. Fail on missing data, zero tests, wrong route, stale output or timeout. A passing assertion on an unrelated scene is a harness failure.
4. Remove debug shortcuts. Repeat under the reported conditions, then check a neighbor such as reverse movement, a different controller or respawn. Sweep similar assets or actions if they share the faulty path. Recheck the delivered artifact for release claims.
5. Separate observed evidence from guesses. Report command, actual test count, failure or pass, artifact and untested paths. Pair a motion claim with a sequence. Signal levels cannot establish sound quality. Mark listening and subjective feel for human QA when unobserved.

## Capture motion without changing the diagnosis

- Use a live run to judge latency and frame pacing. For repeatable comparison, record inputs and random seeds, fix start state and step simulation, animation, particles and camera consistently. A fixed output rate alone cannot make nondeterministic physics or network events reproduce. Compare checkpoints across two runs.
- Godot can use a `gdh` scenario or Movie Maker. Unity can use a PlayMode harness and Recorder when installed. Unreal can use a functional test, replay or Sequencer with Movie Render Queue. Web can use real browser input plus a test-only frame step and render completion signal. An authored cinematic proves composition, never runtime responsiveness.
- Wait for required assets and streaming. Identify takes by build, scenario, frame, camera and HUD state. Confirm capture acknowledgment after render. Check for blank, delayed or duplicate frames and audio drift at a known impact before queuing a batch. Reset temporal history after camera cuts. Compare full-speed and slower views of contact.
- Keep HUD-on player evidence alongside clean footage. Keep cameras, probes and stepping behind development controls and exclude them from public builds. Store fresh outputs outside import and packaging roots. Review captures for private information before sharing.
