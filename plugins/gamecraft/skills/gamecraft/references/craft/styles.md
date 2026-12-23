# Six visual directions

*Adapted from OpenGame brush-stroke-shader-style, retro-3d-stylized, low-poly-realism-style, lo-fi-3d-realism, retro-pc-realism and retro-cel-shaded. Use the art direction the player requested.*

Pick one primary language. Make one representative stretch playable before styling the whole game. Keep motion, readability and UI in the comparison. A post effect should survive a toggle test where the world still reads with the effect disabled.

## Brush strokes and painted shade

Assign a role and value range to the player, threat, route, reward and background. Design the large value groups first. Store brush direction and scale in UVs or local surface coordinates so marks travel with an object. Use a bind-pose attribute or UV for deforming figures. Reserve fine marks for faces and contacts. Quantize diffuse light with colored shadow bands. Keep dry paper grain quiet, halftone inside shadow, lettering and HUD crisp after the paint.

For a screen pass, capture depth, normals and stable anchors before post. Reject history across disocclusions, cuts and resized views. Visualize the anchors alone while orbiting a moving actor. Check for strokes swimming on the surface, sky streaks and bands crawling on skin. On a restricted renderer bake the effect into materials and sprites.

## Bright retro 3D

Compose short connected landmarks with a sunny edge, a colored shadow and a readable landing pad. Spend vertices on the silhouette and make footholds clearer than decoration. Paint low-frequency ramps and seams into small textures. Animate water with distinct flow, depth and foam layers. Ground the player with contact and a readable shadow. Let a visible reward teach the next jump. Carry the palette and lettering through results. If using CRT curvature, test corner text, pointer mapping and an undistorted option.

## Grounded low-poly realism

Use real dimensions, expressive profiles, deliberate joint loops and a different outline for each character. Add age where an object is held, drags or sits in weather. Bake broad pools of light, keep moving figures in the same light family, use haze to separate distances and reserve detail for close inspection. Match locomotion to stride and surface sounds. Check a turn from far to close, a face under dialogue light and hand contact. Reducing polygons alone rarely produces the intended period.

## Late-1990s lo-fi realism

Work backward from final pixel size. Give a room a recognizable use, a dominant exit and layered darkness. Suggest small features with painted contrast instead of subpixel geometry. If requested, quantize projected positions at a chosen internal grid and dither within bounded tonal steps. Keep physics and aim at full precision. Stabilize the horizon and interaction markers. Inspect near-plane clipping, seams between adjacent meshes, camera motion, readability of danger and the cost of each action.

## Early-2000s PC realism

Stage foreground hands and mechanisms against a middle-distance puzzle and a distinct skyline. Combine tiled base materials with local grime, decals, trim and wear. Let grazing sun, reflected water and industrial lighting reveal depth. Use a consistent physical rule to teach a solution. Make a return trip change access or risk. Test a carried object through a narrow opening, riding a moving platform, a control changing state and a quiet audio cue amid machinery.

## Retro cel shading

Separate adjacent shapes by value before drawing outlines. Shape the terminator with edited normals or a ramp. Put expressions in mesh, pose or authored face frames. Reserve silhouette ink for meaningful edges. Compare an expanded backface shell to a depth and normal edge pass. Cull internal edges and avoid outlines thicker than distant limbs. Tie impact drawings to contact and keep UI in the same drawing language. Check expressions, crossings, particles and text during a real challenge.

## Where to implement it

| Engine | Material method | Full-frame method and guard |
| --- | --- | --- |
| Godot 4 | Spatial or canvas_item shader, ramp textures and mesh attributes | Screen-reading shader or supported compositor effect. Verify buffer availability on the selected renderer. Draw UI separately. |
| Unity | Shader Graph or project shader with the active lighting model | URP renderer feature or HDRP custom pass. Request needed inputs, match render graph mode and verify camera stacks and build variants. |
| Unreal | Material functions, painted vertex data and parameter collections | Post-process material at a deliberate blend location. Inspect Custom Depth or Stencil availability and temporal jitter. |
| Web | Material shader, stable UVs and a shared palette | Offscreen target with supported depth or auxiliary attachments. Check device limits, resize, color output and HUD composition. |

Profile at the target resolution. Compare still, pan, fast action, camera cut and reduced-effects mode. Record which renderer and device actually ran. Adapt each method to the installed shader pipeline.
