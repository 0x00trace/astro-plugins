# Gamecraft

Gamecraft helps you build and test a game in Godot, Unity, Unreal Engine or a browser. It brings OpenGame's playtesting and art direction to native projects. Choose the engine once and check each output separately. The guides work offline. No account, engine installation or always-running service comes with this plugin.

## Try it

Register the marketplace using the [repository instructions](../../README.md), then install the plugin for your host.

```sh
codex plugin add gamecraft@astro-plugins
claude plugin install gamecraft --marketplace 0x00trace/astro-plugins
```

In a new session, try one of these.

- Codex — `$gamecraft:gamecraft My Godot character shakes against a moving platform. Find the layer that jumps and verify the fix in motion.`
- Claude Code — `/gamecraft:gamecraft Review our Unity game's first minute on Linux and WebGL. Keep the results separate. Don't change the project.`

Both entry points load [one guide](references/guide.md). It points to specific checks and examples. A missing editor limits what the agent can verify. It can still inspect the project and propose a test. Python 3.11+ is optional for two standard library helpers. Run these from the plugin directory, substituting real paths.

```sh
python3 scripts/route.py "/path/to/game" --target desktop
python3 scripts/route.py "/path/to/game" --target browser --destination opengame
python3 scripts/frames.py --budget-ms 16.67 < intervals-ms.txt
```

The route helper reports marker candidates, the chosen engine, target, optional destination and paths relative to `references/`. It never launches an editor, starts a server or deploys. Leave off the destination for ordinary web work. For a mixed root use the specific project directory or set `--engine` to `godot`, `unity`, `unreal` or `web`. Supply frame durations in milliseconds, one per line. The summary includes nearest-rank percentiles and a count above budget.

## Maintaining the fork

Adapted from [OpenGame](https://github.com/opengamehq/opengame/tree/14ed82377bfef6ee27352e3a345dca5615ce7322/skills/opengame-all-in-one) 1.0.43, copyright 2026 Vesper Tech, Inc. Gamecraft reworks the instructions and examples, separates execution by engine and adds its own checks. [Apache License 2.0](LICENSE) covers this plugin. The source snapshot is for comparison only. Keep local changes here, outside the CLI-managed OpenGame install.

[Source pins](UPSTREAM.md) identify the original text and helper trees. To update, compare changed topics in a trusted upstream checkout, review the advice and adapt relevant changes in the shared references. Review licensing and notices again. Never update a live skill automatically. Run `python3 -m unittest discover -s plugins/gamecraft/tests` and both marketplace checks from the repository root.

When changing the OpenGame guide, test the approval steps on disposable exports without uploading. Try a build that changes a file each run, then change only an external asset and compare the reported digests. Check preview permissions for a game that is already live.
