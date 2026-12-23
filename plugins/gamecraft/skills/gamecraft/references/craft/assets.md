# One asset through the pipeline

*Adapted from OpenGame assets. GameForge and gda are optional tools.*

Use an authorized source, record creator, license, attribution, modification and redistribution terms, and keep editable masters separate from runtime output. Verify provenance before shipping. Keep binary assets binary. Agree on target dimensions, units, pivot, forward axis, texel density, triangle and texture budgets, collision use, camera distance and color treatment before sourcing a batch. For a held prop, check the full silhouette, grip, joints and wear close to the lens.

## Check every model with GameForge

If `gameforge` is installed, run its review on every 3D model you make or change, however simple, before the model goes in a game. It takes any GLB or FBX and exits 1 when the model fails. It writes a `reviews` folder beside the model, so review a copy outside the engine's import folders, or the game can import the pictures. For a list of models, keep `models.toml` outside them too.

```sh
gameforge review crate.glb
```

Open the picture sheet it writes under `reviews/pictures`, fix each real fault and run it again. It also lists what it did not check, such as size when none was given. Check those yourself, then look at the model in the engine at play distance.

## Optional GameForge build example

GameForge's full `forge` launcher can also make models. Use it only when the user or a project script asks for it. Resolve `GF` to that trusted executable. From a fresh staging workspace outside engine imports, these commands build a **static** example. Substitute the actual model recipe, slot and budget only after inspecting them. Each output directory must be new.

```sh
"$GF" model-recipe relic --out art/owl
"$GF" model art/owl/model.toml --budget 4000 --out staging/owl
"$GF" inspect staging/owl/low.glb
"$GF" meshcheck staging/owl/low.glb
"$GF" material verdigris --size 512 --master-size 512 --model staging/owl/low.glb \
  --slot Jade --mapping box --target all --godot --no-studio --out staging/green
```

Inspect `manifest.json` and `runtime/lod0/bindings.json`. The proof is a visible object in the consuming player with known metric bounds, correct channel response, placement and LOD. For Godot, an existing local `gda` workflow can prepare assets instead. Without either tool use the project's importer or a trusted DCC export. Inspect any build script before running. Avoid opening untrusted executable content. Do not authorize downloads, paid jobs or external uploads on the strength of a recipe. Record provider and job ID to check status before any retry.

## Import one, then compare

For GameForge's material output, base color is sRGB, scalar masks are linear and normal maps need the right convention. Treat bindings as authoritative for this export. Other packers may differ.

| Destination | Start with | Inspect in the engine |
| --- | --- | --- |
| Godot | `godot.glb` if present, else `material.glb`. For material overrides keep `material.tres` next to its textures. | Import scale, UV sets, reimport persistence, ORM channels, tangents and inherited scene overrides |
| Unity | Import the mesh through an installed compatible importer. For URP Lit use mask R metallic, G occlusion and A smoothness in the corresponding slots. HDRP Lit uses the Mask Map. | Normal Map import, linear masks with alpha preserved, prefab overrides, correct renderer and platform compression |
| Unreal | Convert metre dimensions to centimetres once. With these bindings use `normal_dx.png` and masks with sRGB off. | A second green flip, RGB occlusion/roughness/metallic assignment, pivot, collision and material slot order |
| Web | Self-contained glTF with the project's loader and supported decoders | ORM, environment reflections, color conversion, actual transferred bytes, decoded memory and visible first use |

Rotate a single key light across a seam and inspect base color, roughness, normals and alpha separately. Check winding, nonmanifold edges, overlapping parts, tangent seams, shadow caster and collision. Test silhouettes near the camera and on both sides of LOD swaps. For sprites check trim offsets, pivots, atlas gutters, filter and mip bleeding while animated. Check the actual package for duplicate textures, missing credits and accidental source files. Scale up only after this route works.
