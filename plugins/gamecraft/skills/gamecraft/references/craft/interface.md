# Menus, HUD and accessibility

*Adapted from OpenGame front-end and accessibility. Test navigation through the same player-facing path as gameplay.*

## From the first press to retry

Build the title and results in the game's visual language. Keep a legible, stable foreground above animation. A cheap still or reduced scene can stand in for an expensive background. Show real progress or an indeterminate state until the first action can succeed. Provide a recovery route for missing hardware, failed loads or unavailable services. Test the first press on each newly visible screen and ensure it cannot also trigger the next screen.

Draw a focus graph for title, options, rebinding, confirmation, play, pause, results and retry. Traverse it in both directions using each supported device alone. Set initial focus, trap it in dialogs and restore it to the opener on return. Check scrolling, disabled items, nested cancel, key repeat, pointer drag off a button, touch cancellation, device handoff and disconnect while held. Confirm pause stops intended actors and keeps menu animation and input alive. Ensure a second accessible escape route when the platform reserves a key.

| Engine | Look for |
| --- | --- |
| Godot | Control focus neighbors, containers and anchors, InputMap events, focus on visibility, mouse filters and pause process mode |
| Unity | Active EventSystem and input module or UI Toolkit focus controller, action maps, navigation links, Canvas Scaler or panel scale, safe area and unscaled UI time |
| Unreal | UMG focus and input mode, owning player, Enhanced Input contexts, CommonUI stack if present, DPI curves and safe zones |
| Web | DOM semantics and focus order, key handling scoped to the game, accessible names for canvas controls, browser zoom, pointer capture and iframe focus |

## Fit and comprehension

- Pick a reference viewport and unit system. Try minimum resolution, ultrawide, portrait where supported, large text, long translations, high DPI and safe-area insets. Use real strings and live maximum values. Detect clipped glyphs, overlaps and unreadable contrast against both bright and dark action. Keep critical aim, subtitle and notification regions distinct.
- Express a threat or success with shape, position or wording alongside color. Caption important sounds with speaker or direction when needed. Inspect a muted run and a grayscale view. Keep essential indicators readable at reduced effects. Verify hidden HUD truly hides optional elements and understand the user's preference for captions.
- Offer appropriate sensitivity, invert, dead zones, hold or toggle alternatives, difficulty and timing. Keep camera shake, bob, blur, flashes and rapid cuts adjustable. Implement reduced motion at the source, including menus and repeated actions. Inspect overlapping effects from several actors. Do not claim accessibility compliance from a still or toggle alone.
- Bind settings, labels and persistence to one set of defaults. Rebinding should resolve conflicts explicitly without stranding the player. Reflect changed glyphs everywhere. Test lost focus mid-rebind, cancel and reset, disconnect, return visit and read-only storage on a disposable profile. Communicate a save failure. Keep a working input path through reset.
