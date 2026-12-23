# Unreal Engine

Select the actual `.uproject`, EngineAssociation and project target from `Source/*.Target.cs` where present. Read project plugins, default maps, GameMode overrides, device profiles and renderer settings. Respect the project's source control and asset locks. Match the running editor to the absolute project path and any live tool port before connecting.

Epic's guides say how to do a job in Unreal. Use this one, and the craft guides, to judge the result.

## Start with the live editor and Epic's guides

- **The live editor.** With an available `unreal-mcp` skill, load it and follow its discovery steps. Unreal 5.9 starts its MCP server with the editor at `http://127.0.0.1:8000/mcp`, even in a project that never turned it on. Each editor needs its own port, so start a second one with `-ModelContextProtocolPort=<n>`. Check which project answers before changing anything. The server has no login and can run Python, so never open the port to the network. Not every edit can be undone: check source control first, save only the packages you mean to change and commit only your own work.
- **Epic's guides inside the editor.** With `call_tool`, run `ListSkills` on `ToolsetRegistry.AgentSkillToolset`, pick by description, then pass the chosen paths to `GetSkills` as `skillPaths`. An empty 5.9 project lists 88, covering outdoor lighting, materials, Blueprints, UMG, Niagara, MetaSounds, Sequencer, Movie Render Queue and PCG. Read the one for the job before building. Use `SceneCaptureDiagnosticsSkill` before trusting a picture.
- **Epic's guides on disk.** `Engine/Extras/AgentTools/Skills` in the engine folder has `unreal-headless-run`, `unreal-log-triage`, `unreal-build-diagnosis` and `unreal-trim`. Claude Code doesn't list them, so read each `SKILL.md` directly. Their commands are written for Windows. On Linux use `Engine/Binaries/Linux/UnrealEditor-Cmd` and `Engine/Build/BatchFiles/Linux/Build.sh`.
- **Without a live editor.** Use the project's commandlets and headless editor scripts. Never edit binary .uasset or .umap files as text.

## Change and compare

- Keep authored content in Blueprints, components or Data Assets according to local practice. Put authoritative rules on the server, replicated shared state in GameState and local presentation on the owning client. Check possession and mapping contexts on spawn and travel. Compare the camera after movement with the physics pose before adjusting damping.
- Inspect Blueprint parents and per-level overrides, compile the affected assets, check references and save only intended packages. Stop Play before changing assets. Avoid rebuilding loaded modules behind another session.
- Compare Play In Editor (PIE), Standalone and cooked startup maps. A dependency loaded in the editor can disappear during cooking. Separate game, render and GPU time with `stat unit`, then locate spikes in Unreal Insights and check the relevant pass with GPU profiling.

## Rendering traps

These look like art problems. Rule them out before changing the art.

| What you see | Likely cause | What to do |
| --- | --- | --- |
| An imported mesh looks coarse, or its glass is missing | Nanite turned itself on. It replaces LOD0 with a coarse fallback and can't draw translucent slots. | Turn Nanite off for meshes with glass or hand-made LODs |
| Light around a small, bright lamp flickers | Lumen finds a tiny emissive patch only in some frames | Hide the patch from Lumen and add a real light there that doesn't bounce |
| The old view smears into the new one after a teleport | The jump was shorter than `r.CameraCutTranslationThreshold`, so the temporal history was kept | Mark the frame as a camera cut |
| Sun leaks in where two thin sheets meet | The shadows aren't fine enough at the seam | Add a shadow caster further out |
| Rough shadows and dither in a `HighResShot` | It draws only a few frames | Judge the game's own frames or a Movie Render Queue render |
| A few frames a second while you work in another window | The editor slows down in the background | Turn off "Use Less CPU when in Background" before measuring |

## Linux and headless traps

- Live Coding is Windows only, whatever the `unreal-mcp` skill says about compiling. Close the editor, build with `Build.sh` and reopen it.
- Unreal passes on gamepads but not flight sticks. Read a stick through the copy of SDL that Unreal already has running. A second copy sees nothing.
- The `pythonscript` commandlet has no renderer or editor subsystems. For a script that needs either, start the editor with `-ExecutePythonScript=<file> -RenderOffscreen -unattended -nosplash -nopause`. Without `-unattended` it can wait forever on a dialog nobody sees.
- With `-RenderOffscreen`, a viewport left on realtime can use up all memory within seconds of starting. Turn it off at startup: pass `-ExecCmds="py <file>"` with a script that calls `editor_set_viewport_realtime(False)` on `LevelEditorSubsystem` for the first few hundred ticks. Turn realtime on only for the picture.
- A new editor can refuse calls because it is "running a slow task". Wait and retry. If nothing answers, look for `unable to bind` in its log: an editor restarted seconds after another on the same port runs on without its MCP server. Start it on another port.
- `new_level()` fails quietly when the asset already exists, and the script then edits whatever map is open. Check the open world's path before building or saving.
- A `PostProcessVolume` is a kind of `Brush`. A script that clears a level but skips every `Brush` leaves old volumes behind, and they can override the new settings.

## Focused verification

Choose an existing test from Session Frontend or source. With the appropriate editor command binary and a trusted test name, use a new report location.

```sh
"$EDITOR_CMD" "$UPROJECT" -unattended -nop4 \
  -ExecCmds="Automation RunTests $TEST; Quit" \
  -ReportExportPath="$OUT"
```

Keep `; Quit` inside Automation so the test runner provides the exit status. On Linux UE 5.9, `-TestExit` without it returned 1 after a passing test. A name that matches no test returned 255 and wrote no report. Check both process status and the named result in a fresh report. Check that a writable derived data cache is available before startup. Crash reporting may upload logs independently of analytics. Use an isolated environment with external networking disabled when testing private projects offline. Reserve NullRHI for compatible logic tests. Run rendered functional checks for materials, input, camera and UI. Test a packaged build before claiming shipping behavior. See Epic's [automation test guide](https://dev.epicgames.com/documentation/en-us/unreal-engine/run-automation-tests-in-unreal-engine).
