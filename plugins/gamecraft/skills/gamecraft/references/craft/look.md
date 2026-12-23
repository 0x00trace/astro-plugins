# Lighting, color and a scene audit

*Adapted from OpenGame look, lighting and scene-audit. The recipes below cover 2D and 3D pipelines.*

## Establish a repeatable view

Bookmark spawn, a bright exit from a dark room, a moving character against clutter and the worst distant horizon. Record camera pose, vertical or horizontal FOV, aspect ratio, time, weather, quality tier, output transform and UI. For orthographic play, record world height and pixels per unit. Compare at game size and thumbnail size. Mark the first three shapes a player must notice. If their order is wrong, fix framing and values before surface noise.

| Engine | Start here | A frequent source of false conclusions |
| --- | --- | --- |
| Godot | WorldEnvironment, active Camera3D environment and attributes, DirectionalLight3D, reflection probes. For 2D check CanvasModulate, Light2D masks and CanvasLayer order. | Camera override, renderer differences between Forward+, Mobile and Compatibility, viewport scale or a UI layer inside the effect |
| Unity | Actual URP or HDRP asset and Renderer, camera stack, Volume layer mask, probes and lightmaps. For 2D inspect Renderer 2D, sorting layers and lit sprite material. | A Quality override, additive scene Volume or missing baked data in a Player |
| Unreal | Post Process Volume priority and blend, Camera Component overrides, Sky Light, directional source, fog and reflections. Inspect Buffer Visualization. | Editor exposure override, a scalability change or a disabled GI feature on the device |
| Web | Linear working space, texture roles, lights, environment, tone mapper and final output transform. With Three.js inspect both renderer and effect composer. | Two output conversions, incorrect data texture color space or a different canvas backing resolution |

## Trace the light through the frame

1. Lock exposure and white balance. Check the same neutral patch in shadow, indirect light and direct light. Compare median luminance and clipped area in matching crops with HUD excluded. If all scenes drift, inspect the shared pipeline before relighting individual levels. Tone map once before display conversion. Preserve the chosen SDR or HDR output.
2. Disable post effects, then isolate base color, normals, roughness, metallic, direct light, bounce and reflections. Rotate one neutral key over a grey object and a metal one. Black metal may lack an environment. An emissive surface may need an actual light to illuminate nearby faces. Check shadow contact at the feet and grazing angles before raising bias.
3. Establish direction with a motivated key, then add enough indirect light to reveal form. Check faces and hands from the edges of a wide lens. Align a held lamp with its visible source. Budget dynamic lights by screen influence and shadow cost. Cross a light boundary slowly to detect abrupt changes.
4. Match the sky to haze at the far plane. Sweep the horizon, FOV and weather. Watch thin leaves, fences, specular sparkles, card edges and distant repeats in motion. Inspect mipmaps, coverage, normal variance, shadow cascades and temporal history. Break repetition with broad variation before adding detail.
5. Restore effects individually. Check bloom around small highlights, eyes adapting through a doorway, dark rooms lit only by scene sources and menus over changing backgrounds. Bound adaptation speed and range using the design. Do not lose intentional darkness or a critical cue on a lower tier.

## Audit the playable space

Compare final rendered geometry with physics and navigation overlays. In a disposable scene include one floating prop, sunken contact or missing blocker to prove the check. Cast against visible support at several footprint samples. Compare with the transformed mesh bottom and expected penetration tolerance. Use broad bounds to find candidates, then inspect actual surfaces, intentional overhangs and pivot offsets. Test the smallest and largest actors.

Walk all stairs forward and back, approach doorframes diagonally and sweep the camera through each transition. Check ceilings, camera near plane, invisible barriers, duplicate actors, unintended interpenetration and faces that tie after export quantization. Replay while strafing, zooming and crossing LOD boundaries. Record contact, visibility and flicker separately. A single frame cannot clear temporal defects.
