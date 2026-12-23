# Unity

Match `ProjectSettings/ProjectVersion.txt`, `Packages/manifest.json` and the package lock. Read the active build profile, startup scenes, Quality and Graphics settings. An installed URP or HDRP package alone does not establish which pipeline the target quality level uses. Check whether the game assembles the scene at runtime.

- Find the prefab or scene that owns the change and any overrides. Preserve serialized field names, GUIDs and .meta pairs. Use the editor for asset operations. Keep generated Library and Temp out of the change. Check play mode reload settings before trusting static state or event subscriptions on a second run.
- Use the project's input path. Capture short edges with callbacks or Update, consume them once during physics, drive Rigidbody motion with the correct fixed step and follow the final pose in LateUpdate or the existing camera rig. Check interpolation and virtual camera damping separately. Avoid reading a button only during FixedUpdate.
- In a profiled development Player, align CPU Timeline, render thread, GPU and GC allocations at one spike. Use Frame Debugger to check repeated passes and overdraw. Measure release timing without deep profiling. Inspect Editor and Player logs separately.

## Tools and fallback

Use `unity-cli` and `unity-pipeline` guidance if available. Confirm the exact project and editor before connecting. Use `unity command` to discover installed commands and specify `--project-path` for the intended project. Check package availability and distinguish an Editor from a development Player. Avoid opening a second editor on a locked project or installing a control package as a side effect of testing.

Without the bridge, use Test Runner or the matching Editor with the installed Test Framework. Choose EditMode for isolated logic and PlayMode for scenes and interactions. Example for a closed project with a fixture named by `$FILTER` and a fresh absolute output folder:

```sh
"$EDITOR" -batchmode -projectPath "$PROJECT" -runTests -testPlatform PlayMode \
  -testFilter "$FILTER" -testResults "$OUT/results.xml" -logFile "$OUT/test.log"
```

Inspect the XML for the intended test and a nonzero executed count. Avoid early quit. Test both initial and repeated scene loads. Verify a built Player separately, including input focus, stripping and quality differences. See the [Test Framework command line](https://docs.unity3d.com/Packages/com.unity.test-framework@1.4/manual/reference-command-line.html) for an example and match the installed version.
