# Loop, pacing and progression

*Adapted from OpenGame depth. Use the genre's own unit of play.*

Write the action, resource it consumes, decision it creates and consequence the player can perceive. For a towing game, a short line turns quickly but swings the load into obstacles. A wide route takes time but protects the cargo. Teach this at one forgiving corner before racing against a clock. Put the first goal in reach at spawn. Build one dense location with a complete loop, reward, setback and retry before duplicating it.

## Make a win possible and interesting

- Trace spawn → goal → pressure → recovery → ending → another run. Name the state owner, transitions and a way out of each nonterminal state. Test success, failure, retry, abandoned objectives, empty spawns, an unreachable final enemy and resource starvation. Bound defense timers and make stalled objectives observable.
- Choose a useful metric such as meaningful turns per lap, recoveries per jump, encounters per minute or choices per hand. Mark long dead stretches, unwanted repeats and peaks in a timeline. Count enemies met, including time to reach the player, separately from spawned population.
- Calibrate seeded novice, practiced and expert runs against real behavior. Include hesitation, imperfect timing, missed pickups, exploration and mistakes. Check whether waiting, button mashing or one safe option dominates. Compare win rate, time to first meaningful choice, damage, deaths by cause, unused resources and recovery opportunities across the same seeds. Label simulations as simulations.
- Verify a natural win from the actual start without debug grants. For a long campaign, separate checkpoint coverage from a complete run. A shortcut may establish that the ending renders while leaving progression unproven.
- Compare income before each shop with prices and meaningful alternatives. Track what a losing player dies holding. Set boss durability from observed sustainable damage per second multiplied by desired vulnerable seconds, accounting for downtime once. Recheck different viable builds. For random rewards, document odds, duplicate handling and any guarantee. Test save and resume at the guarantee boundary.
- Keep tunables and save state separate. Godot Resources, Unity ScriptableObjects, Unreal Data Assets or Tables and web data modules can store definitions. Give runs their own mutable state and stable IDs. Test new and existing profiles, reward delivery once after retry and settings returning intact. Work on copies when testing save compatibility.
