# The first minute and production

*Adapted from OpenGame quality-bar and production for player builds across engines.*

## Agree on something a stranger can test

Write the premise as an action, constraint and consequence. For a rescue game, the player can haul a stranded boat, a tight turn can snap the line and there is a way to recover. A useful greybox includes one decision, a visible result, failure and fast retry. Test the least certain part first. Resolve whether towing is interesting before ordering a fleet of boats.

Take a reference and turn it into a short list of observable qualities. For each, record the intended read, what in the frame or motion establishes it, the conditions and a counterexample. “The beacon pulls the eye before the skyline during a fast turn” can be checked in a short clip. “Cinematic” cannot. Keep the work original and use assets the project has rights to. Reference measurements are starting points, with their camera, scale and hardware attached.

## Review from a cold start

Use the default build, fresh profile and normal input, then repeat with saved settings. Give a new player no coaching for the first 90 seconds when possible. Record where their attention goes, when they infer the goal and whether they voluntarily try again. Without a player, label comprehension as an inference.

| Moment | Look for a failure | Proof of improvement |
| --- | --- | --- |
| Launch | Empty frame, foreign splash, repeated loads, enabled controls that ignore input | Timed path from launch to first acknowledged action |
| Title | Generic buttons over a still, unreadable focus, competing motion and text | World and identity visible, legible at the smallest intended size, playable with the advertised inputs |
| Spawn | No objective, stock mannequin, hidden threat, camera through scenery, floating feet or props | Player can locate self, action and consequence at gameplay distance |
| First action | Slide, delayed sound, mismatch between contact and impact, HUD alone signals damage | Compare event, pose, response and sound on the same timeline |
| First setback | Unexplained death, long walk back, settings lost, dead controller | Cause is legible, recovery and retry work without restarting |
| Second minute | Same solution always wins, no new decision, decorative rewards | A choice changes the following encounter or route |

Pair old and new captures at the same seed, camera, quality and resolution. Compare silhouettes, value groups, motion and UI separately. Record a pass, fail or unknown with evidence per criterion. Keep approved frames as regression references. A prettier cinematic angle cannot settle a gameplay complaint.

## Keep a long build recoverable

- Preserve the user's wording, priority, repeated notes and approved decisions. For each gap name a reproducing action, the owning system, the adjacent risk and the evidence needed to close it. Group duplicates, keep distinct symptoms. Prioritize broken input, crashes, inaccessible goals and lost progress before effects.
- Work in slices that boot. If parallel work is authorized, agree on IDs, events, units, save compatibility and asset paths before splitting. Give a scene, prefab, level or binary asset one writer. Integrate through the actual launch path. Never assume access to a shared editor, port, GPU, account or paid service.
- End each round with a playable revision, list of work still unverified and evidence tied to that revision. Use the project's existing tracking system. When independent review is available, give the reviewer the same route and acceptance evidence without a preferred winner.
- If repeated tuning misses, hide one layer, change the method or draw the intended change over a real frame. Reject a fix that breaks an approved view. Report the one thing to try next and caption known flaws.
