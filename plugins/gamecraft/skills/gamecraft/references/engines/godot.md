# Godot

Read `project.godot` for the main scene, features, input map, autoloads, window stretch and renderer overrides. Confirm the installed version with `godot --version` or the project's binary. Match GDScript or the .NET build and assembly workflow. Distinguish Godot 3 from 4 before using these Godot 4 examples.

- Use the scene tree to find who owns the state. Put shared tuning in Resources, per-instance state on nodes. Duplicate mutable resources when instance edits would change every actor. Preserve scene inheritance, external resources and UIDs. Avoid generated `.godot/` contents.
- Read action edges through input events. Move physical bodies in `_physics_process`. For a CharacterBody set velocity in units per second before `move_and_slide()`. Integrate acceleration with delta once. Keep camera and body interpolation consistent and reset interpolation on teleports. A smoothing camera following an interpolated parent can add a second delay.
- Verify the entry scene with autoloads and saved settings before diagnosing an isolated scene. Compare the Remote scene tree, signals, collision shapes and profiler around a bad frame. Separate costly physics, scripts, draw submission and GPU work.

## Run a focused check

Follow project commands first. With a matching `gdh` install, substitute a real test, replay file or scene. Set `PROJECT` to the selected game and `OUT` to a new, empty directory outside the project for each run. Use absolute paths. Inspect a scenario's steps and output paths before replaying it. Confirm its project matches the selected one because `--project` overrides the recorded root. Even a failed scenario can replace earlier reports in the default directory.

```sh
gdh test --project "$PROJECT" res://test/test_player.gd --out "$OUT/tests"
gdh scenario run "$SCENARIO" --project "$PROJECT" --out "$OUT/scenario"
gdh capture --project "$PROJECT" --scene res://levels/arena.tscn --out "$OUT/capture"
```

Otherwise use the existing GUT, gdUnit or project runner. A project with a SceneTree test script can use `godot --headless --path "$PROJECT" --script res://tests/check.gd`. Verify failures propagate to the exit code. For C# build with the project's matching SDK before running. A headless pass covers logic. Shaders, GPU readback, HUD and frame pacing require a rendered run. Launch `godot --path "$PROJECT"` to follow the actual menu. Confirm the same route in the exported game for delivery.

See Godot's [command line guide](https://docs.godotengine.org/en/stable/tutorials/editor/command_line_tutorial.html) for version-specific flags.
