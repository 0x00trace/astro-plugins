# Choose a route through Gamecraft

*Adapted from OpenGame all-in-one and router. Engine selection, testing and distribution changed.*

Keep the task small. For a question or review, return an assessment. For implementation, keep the existing architecture and prove the requested change where a player encounters it. For a new game, decide the core action, camera, target hardware and one thing the player can discover. Get a playable loop with an ending and restart before multiplying content.

## Select the game

Read project instructions and the user's latest feedback. Identify the intended root, version, renderer, 2D or 3D workflow, input system and available build profiles. Resolve installed helper paths from these links, never from a similarly named file in the game. Inspect project commands before running them. Use only trusted tools. Preserve other sessions' edits, editor locks, running builds, port ownership, save data and GPU jobs.

Optional shortcut — `python3 "/absolute/path/to/route.py" "/path/to/game" --target desktop` using [route.py](../scripts/route.py). The helper checks just the selected directory. An ambiguous or missing engine stays null. Choose the requested project in a monorepo, inspect evidence manually if Python is absent and use `--engine` to override a heuristic. An HTML page alone is weak evidence. A JavaScript package can be tooling.

| Project evidence | Read one engine guide |
| --- | --- |
| `project.godot` | [Godot](engines/godot.md) |
| `ProjectSettings/ProjectVersion.txt` | [Unity](engines/unity.md) |
| Selected `.uproject` | [Unreal Engine](engines/unreal.md) |
| Browser game source with a JS or Wasm entry point | [Web](engines/web.md) |

Keep the source engine for exports. A Unity browser game still uses the Unity guide. Set the target from the request and project, separately for each build. An `opengame.json` file never selects a host or authorizes an upload. In a new project respect the requested stack. When a choice would strand existing work, confirm the choice first.

## Choose the smallest useful reading

| Need | Guide |
| --- | --- |
| Brief, first playable, quality review, feedback or production | [First minute and production](craft/quality.md) |
| Lag, jitter, hit feedback, camera or replay | [Game feel](craft/feel.md) |
| Boot, loading stalls, frame time, memory or crashes | [Performance and stability](craft/performance.md) |
| Reproduce a claim, capture evidence or judge a build | [Verification and capture](craft/verification.md) |
| Lighting, exposure, composition, surfaces or floating props | [Look and scene audit](craft/look.md) |
| Painted, low-poly, retro 3D, lo-fi, retro PC or cel-shaded art | [Style recipes and shader placement](craft/styles.md) |
| Source, generate, import or validate models, materials and sprites | [Asset pipeline and GameForge](craft/assets.md) |
| Character design, rigs, retargeting, foot sliding, hands or clipping | [Characters](craft/characters.md) |
| Game loop, balance, difficulty, pacing, rewards and endings | [Progression](craft/progression.md) |
| Maps, spawns, collision, movement, physics or navigation | [World and traversal](craft/world.md) |
| Enemy AI, bosses, bots, weapons or held items | [Actors and combat](craft/combat.md) |
| Multiplayer, lobbies, authority and rejoining | [Multiplayer](craft/multiplayer.md) |
| Sound design, music, latency, mix or rhythm games | [Audio and rhythm](craft/audio.md) |
| Menus, HUD, controller, settings, readability or accessibility | [Front end and accessibility](craft/interface.md) |

For a full game, alternate play, fixes and captures. Prioritize a working loop, readable world, satisfying response, reachable content and usable menus. Compare the actual output against the agreed bar. For a focused change, check its nearest regression risk. Report the build, test route, observations, limitations and next thing to try. Keep unverified, failed and passed cases separate.
