# Mobile devices

*Adapted from OpenGame mobile for native apps and touch browsers.*

Establish target OS, minimum device, available hardware, memory and thermal budget, orientation, controls and whether this is a native package or a [browser build](browser.md). A narrow browser screenshot tests layout. It cannot prove a phone's touch path, audio policy, memory ceiling or sustained performance.

## Build the intended target

- **Godot** — check the selected Android or iOS preset, templates, renderer, texture compression, signing requirements and export filters. Test pause and resume with actual back navigation and rotation. Inspect mobile renderer fallbacks.
- **Unity** — select Android or iOS Build Profile, verify architecture, scripting backend, target quality settings, stripping and platform-specific texture overrides. Check touch action maps and safe-area recalculation on rotation.
- **Unreal** — check the platform SDK, supported device profile and cooking format. Inspect mobile shader permutations, lighting path, texture budget, touch interface and cooked maps.
- **Browser** — test the supported mobile browsers on real hardware. Check viewport resize with address bar and keyboard, pointer cancellation, per-tab memory, context recovery and audio activation after a user gesture.

Use an authorized test device and the project's existing provisioning process. Match the build to the device. Never replace a user's installed game, erase its saves, change credentials, enroll a device or upload to a store as an incidental test. With no device available, run the layout and logic checks and identify the remaining device matrix.

## Run a device session

1. Boot cold, relaunch warm and time first response. Record actual resolution, render scale, quality, battery or power mode and frame-time tails during a representative long session. Compare early and thermally sustained play. Measure peak resident memory across repeated loads. Include decoded textures, transient targets and audio.
2. Ensure controls avoid notches and system gestures. Track simultaneous fingers by identity. Slide outside the control, cancel touches, open a menu mid-gesture, disconnect a pad and rotate during play. Confirm no movement or firing survives cancellation. Test readable type at the smallest safe area and with large text.
3. Interrupt with lock screen, backgrounding, system audio focus loss, network change and resume. Check restored clocks, muted state, active contacts and saved progress. Test process restart using a disposable profile. A successful auto-relaunch still counts as an interruption.
4. Lower resolution or expensive world effects only when measured. Keep readable UI, competitive visibility and critical feedback. Repeat on the lowest supported hardware and name the devices actually tried.
