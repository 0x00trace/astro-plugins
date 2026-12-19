# Maps, collision and navigation

*Adapted from OpenGame maps and world-physics. Use the game’s actual coordinate and collision conventions.*

## Block out the route numerically

Use two scale anchors such as a player capsule and a doorway. Mark playable extents, clearances, lanes, cover heights, sightlines, landmarks, traversal times, safe falls, recovery and spawn zones. For tiles, derive the jump envelope from measured movement and gravity, then play the edge cases. Test the route as simple geometry before detailing it. Compare shortest and alternative paths in seconds. A lit doorway, sightline or recurring landmark can teach navigation without extra markers.

Keep one placement transform for visuals, physics and navigation. Gameplay can use simpler hulls and separate body, hit, interaction and visibility shapes. Document deliberate differences. Test **both** visible obstacles that should block and visible gaps that should permit passage. Include door states, thin rails, slopes, moving platforms and colliders left behind after destruction. Check final exported scenes. A failed import must not silently remove a blocker.

| Engine | Movement and contact | Navigation and diagnosis |
| --- | --- | --- |
| Godot | CharacterBody2D/3D or rigid body, motion tests, layers and masks, floor snap and platform motion | NavigationAgent and region maps, explicit links and debug shapes. Wait for map synchronization before concluding no route. |
| Unity | Match 2D or 3D physics. Use the controller or Rigidbody, correct layer matrix and casts for the body shape. | Check agent radius, baked NavMesh surfaces, links, carve updates and physics debugger. Avoid simultaneous transform writers. |
| Unreal | CharacterMovement capsule, walkable slope, step height, sweeps, channel responses and simple versus complex collision | Match Recast agent settings, Nav Links, projected goals, path following and Visual Logger. |
| Web | Fixed-step simulation with bounded catch-up. Compare scene world matrices to physics transforms after parent scale and axis conversion. | Draw collision and walkable graph overlays. Check path cost and blocked segments against the same boundaries used for motion. |

## Verify a traversal change

1. Sweep the largest supported body through doors, stairs and corridors. Climb stairs without jumping at low and high approach speeds. Try diagonal contact, landing on edges, turns under low ceilings and narrow two-way traffic. Test both sides of the maximum step and minimum gap.
2. For tunneling, compare fastest speed × tick duration to the thinnest blocker. Use swept motion, appropriate CCD or bounded substeps. Recheck after a hitch. Bound overlap correction, confirm support after correction and keep recovery outside solids. Use relative support velocity on platforms, apply it once on takeoff.
3. At each spawn, test floor support, headroom, clearance, initial sightline, path to a goal and exposure to opponents. Test the full lobby as well as one player. Reject invalid samples with a bounded retry and an authored safe fallback. Compare navigation and real traversal at jumps and one-way drops.
4. Budget rays by length and count, stagger distant queries, let settled bodies sleep and retire transient debris without popping in view. Repeat after an art swap. Compare contact poses and traversal times with the baseline.
