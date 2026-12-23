# Characters that hold up in motion

*Adapted from OpenGame characters for rigged, sprite and first-person characters.*

Establish a sheet with scale anchors, profile, joints, key poses, contacts, material roles and a gameplay-distance silhouette. Try two extremes of body size before committing to a common rig. A generated static A-pose may still need topology work, skin weights, twist bones, facial poses and retargeting. Compare neutral pose and extreme flexion for loss of volume, tearing, inverted faces, shoulder collapse, hand size and clothing intersections. Keep character identity and customization consistent across preview, gameplay and respawn.

## Choose the owner of motion

Use one source of displacement for each move. In-place locomotion follows measured velocity. Root motion needs a collision and replication policy. Measure distance per stride, align clips by planted foot and blend on normalized speed and phase. During stance, track foot position relative to the supporting surface, including a moving platform. A large slide needs stride correction before IK. Blend IK for final contact, release before lift-off and cap reach. Check turns, slopes, stops, transitions, interrupted attacks and the frame after a teleport.

| Engine | Rig and animation check |
| --- | --- |
| Godot | Inspect Skeleton3D rest pose and bone map, AnimationTree transitions, root motion track and BoneAttachment3D transforms. Preserve import settings through reimport. |
| Unity | Check Avatar mapping or Generic rig hierarchy, Animator root motion, layers, masks, transitions and animation culling. Inspect the prefab and runtime instance. |
| Unreal | Compare source and retarget poses, IK Rig chains, Animation Blueprint state, montage slots, notifies and socket offsets. Check network corrections against root motion. |
| Web | Inspect exported skin joints, inverse bind matrices, animation clip names and mixer weights. Avoid updating the same skeleton twice or disposing shared geometry. |

For sprite sheets, keep a shared ground anchor across trimmed frames. Preview every transition with actual atlas filtering and the game clock. Count frames where the contact point slips or the body pops when facing changes.

## Check the cameras that ship

Inspect at rest and under load from first person, spectator, reflection, shadow and replay where present. Keep a grip transform on the prop, match both hands to actual handles and test every prop class through swapping and reloading. Look down, press against a wall and turn while crouching. Verify the body never exposes empty interiors, the near camera avoids clipping and remote players see a complete figure. Keep cosmetic choices separate from competitive hit regions. A missing clip must have an intentional fallback rather than a bind pose.
