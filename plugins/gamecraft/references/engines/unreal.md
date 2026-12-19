# Unreal Engine

Select the actual `.uproject`, EngineAssociation and project target from `Source/*.Target.cs` where present. Read project plugins, default maps, GameMode overrides, device profiles and renderer settings. Respect the project's source control and asset locks. Match the running editor to the absolute project path and any live tool port before connecting.

- Keep authored content in Blueprints, components or Data Assets according to local practice. Put authoritative rules on the server, replicated shared state in GameState and local presentation on the owning client. Check possession and mapping contexts on spawn and travel. Compare the camera after movement with the physics pose before adjusting damping.
- With an available `unreal-cli` skill use its discovery and readback steps. Otherwise use the editor and existing commandlets. Inspect Blueprint parents and per-level overrides, compile the affected assets, check references and save only intended packages. Never edit binary .uasset or .umap files as text. Avoid rebuilding loaded modules behind another session.
- Compare Play In Editor (PIE), Standalone and cooked startup maps. A dependency loaded in the editor can disappear during cooking. Separate game, render and GPU time with `stat unit`, then locate spikes in Unreal Insights and check the relevant pass with GPU profiling.

## Focused verification

Choose an existing test from Session Frontend or source. With the appropriate editor command binary and a trusted test name, use a new report location.

```sh
"$EDITOR_CMD" "$UPROJECT" -unattended -nop4 \
  -ExecCmds="Automation RunTests $TEST; Quit" \
  -ReportExportPath="$OUT"
```

Queue Quit inside Automation so the test runner provides the exit status. On Linux UE 5.9 a forced exit on the queue-empty log line can return 1 after a passing test. Check both process status and the named result in a fresh report. Check that a writable derived data cache is available before startup. Crash reporting may upload logs independently of analytics. Use an isolated environment with external networking disabled when testing private projects offline. Reserve NullRHI for compatible logic tests. Run rendered functional checks for materials, input, camera and UI. Test a packaged build before claiming shipping behavior. See Epic's [automation test guide](https://dev.epicgames.com/documentation/en-us/unreal-engine/run-automation-tests-in-unreal-engine).
