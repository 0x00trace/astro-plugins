# Desktop player

Use the operating system, architecture, graphics backend, input devices and distribution channel the user intends. Check the exact editor, platform module, export templates and SDK already available. Inspect project build scripts and pre/post steps before running. Use an empty, dedicated staging location. Keep the last known good build intact.

| Source | Build path | Common release-only break |
| --- | --- | --- |
| Godot | Choose the exact preset from `export_presets.cfg`. Use matching export templates and `godot --headless --path "$PROJECT" --export-release "$PRESET" "$OUT/$PLAYER"` with an existing absolute output directory. | Dynamic loads missed by export filters, case-sensitive paths, missing PCK or native libraries, renderer differs from editor |
| Unity | Check the active Build Profile, scene list, scripting backend and platform module. For a closed project with Unity CLI supporting it, `unity build "$PROJECT" --target StandaloneLinux64 --output "$OUT/Game.x86_64"` is a Linux example. Otherwise use the project build method or Build Profiles. | Stripped reflection-only types or shader variants, missing data folder, wrong quality asset, native plugin architecture |
| Unreal | Inspect platform SDK and game target, default map and cook list. Use Project Launcher or the matching Automation Tool's BuildCookRun help. Confirm build, cook, stage, package and archive logs individually. | Editor-only content, soft references outside cook rules, startup map or config differing from PIE |
| Web source in a desktop shell | Use the existing wrapper, launcher or explicit offline artifact. Verify its local asset scheme, sandbox and packaged runtime. | Paths that only work on a dev server, unsupported protocol, missing dependencies when offline |

For a configured Unreal Linux project with an existing matching toolchain, inspect `"$UAT" BuildCookRun -Help` first. On Linux set `UAT` to `Engine/Build/BatchFiles/RunUAT.sh` inside the engine installation. Adapt the configuration to the request.

```sh
"$UAT" BuildCookRun -project="$UPROJECT" -noP4 -platform=Linux \
  -clientconfig=Development -build -cook -stage -pak -archive -archivedirectory="$OUT"
```

A Development run helps diagnose problems. Repeat with the intended Shipping or release profile before claiming distribution readiness. Never package secrets, test control endpoints, unlicensed assets, editor caches or private logs. Keep required runtime libraries, licenses and dependencies. Preserve executable bits. Avoid signing, installing system components, changing store listings or submitting anything without the user's approval.

## Verify the delivered copy

Launch the actual executable from a clean extraction with the source directory unavailable and a disposable profile. Check path names with spaces and case, first launch, controller and keyboard, alt-tab, resize, borderless or fullscreen changes, audio output, save and resume after relaunch, quit and crash logs. Test supported renderer fallbacks. Compare artifact digest and contents before and after transport. Keep a rollback artifact and note whether older builds can use new saves. For a cross-build, report host compile separately from execution on the target OS.
