# Actors, enemies, held items and combat

*Adapted from OpenGame enemies and weapons. Apply only the relevant interactions.*

## Encounters

Define what an actor knows, when it can act and which visible cue lets a player respond. Make a small state chart for patrol, awareness, commitment, recovery, interruption and defeat. Give each actor its own action clock. Count time to first contact, encounters per minute, concurrent attackers, valid hits per opening and recovery time. An idle actor and a running actor trapped against a wall both need a progress check.

- Track remaining route distance and time since meaningful progress. Distinguish deliberate waiting, crowd separation, an unreachable target and a stalled animation. Replan, try a valid link or alternate goal, then use a visible in-world recovery or safe offscreen reset if the design permits. Test perches, closed doors, changing obstacles, narrow stairs and the last remaining actor. Never move an enemy silently into striking distance.
- Give the spawn controller a living cap and a pending count. Keep objective counters synchronized at death, despawn, pooling and reset. Charge navigation work to the frame budget. Vary pose, scale within fair bounds and gait phase across a crowd. Keep attacks clear of the lens and test when actors block each other.
- For a boss, show intent, direction, timing, safe response and a vulnerability cue. Test the weakest intended loadout, multiple missed openings, each phase transition and a simultaneous final hit. Log failure reasons. A stagger or death animation must not continue moving or applying damage unless explicitly designed to.
- For allies and bots, count decisions that support the objective, assists and recoveries. Observe behavior in a full match. Avoid knowledge through walls and reaction times unavailable to a player. Identify bots as bots.

## Interaction and equipment

For a pickup, grab or weapon, give each item a single identity across preview, world, hands, drops and remote views. Measure screen coverage and minimum lens clearance on idle, sprint, aim, crouch, reload and swap at each supported aspect. Test a wall up close, extreme FOV, mirrors and spectator cameras. Check both grips at contact. Keep reticle, actual trajectory and point of impact aligned. If aiming from the camera, separately check the path from the held item to prevent passing through nearby cover.

Use a timeline of press → accepted action → contact → resource change → recovery. Verify single delivery across animation transitions, replay, pause, cancellation and network reconciliation. Confirm a reload adds resources at its intended beat exactly once, then interrupt on either side. Track hit regions in the posed frame, confirm surface feedback and distinguish a miss, blocked hit, ordinary hit and final hit. Cap bright effects, particles and loud transients together.

| Engine | Connect decision to motion and consequence |
| --- | --- |
| Godot | Use a state owner, NavigationAgent, Area signals or shape queries and animation events. Reset signal connections and timers on reuse. |
| Unity | Coordinate NavMeshAgent, Animator, controller or Rigidbody and explicit hit windows. Clear stale targets and subscriptions when pooling. |
| Unreal | Use AIController with Behavior Tree or StateTree, Perception, montage notify windows and authority-side traces. Account for interrupted tasks and montage blends. |
| Web | Advance state in simulation time, query the physics world at the intended tick and consume event IDs once across rendered frames. Clear queued callbacks on restart. |
