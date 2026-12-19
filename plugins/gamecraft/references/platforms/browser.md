# Browser delivery

*Adapted from OpenGame loading, mobile and deploy for static browser builds from any supported source engine.*

Keep the source workflow and test the final web output. Check the installed version, language support, threads, WebAssembly features and target browser before promising an export. A working native game does not imply an available browser toolchain.

| Source | What to check |
| --- | --- |
| Godot | Confirm the Web preset, matching templates, renderer and scripting language can export together. Test the correct canvas scaling, audio path, focus, persistence and optional thread isolation. |
| Unity | Select the existing Web or WebGL profile with Web Build Support. Match loader, Data, Wasm and framework files to the same build. Confirm shader stripping, memory and compression fallback settings. |
| Unreal | Verify an actual supported Wasm or HTML5 target or the project's chosen integration. If absent, report the missing toolchain. Streaming a native player has different infrastructure and latency and requires a separate decision. |
| Web | Use the locked production build. Verify relative public paths, workers, dynamic imports, service workers and any embedded assets from the final directory. |

## Host and visit

1. Inspect the staged directory. Keep private keys, manifests containing secrets, source dumps, development probes and local saves out. Use the project's preview server on loopback with a free port. Serve the output alone. Check base paths under a subdirectory. If an offline file was promised, test it via its actual file URL with networking disabled.
2. Check responses, including inside the intended embed. Wasm needs the correct MIME type, usually `application/wasm`. Precompressed Brotli and gzip files need corresponding Content-Encoding unless the loader decompresses them itself. Verify no HTML fallback is returned for missing chunks. For shared memory check secure context, cross-origin isolation, worker paths, embedded host permissions and resource headers. Preserve sandbox restrictions.
3. Separate initial image, first accepted action and usable world. Use fresh then warm profiles. Count request waves, compressed bytes, decompression, compile and asset decode. Test stale cache after changing builds, a missing chunk and a stalled load. Use immutable caching for content-addressed payloads with an entry point that can discover updates.
4. Test keyboard focus, pointer lock and release, fullscreen, first gesture audio, mute, tab suspension, loss of graphics context and reload. Verify both a normal tab and hosted frame where relevant. Check pointer coordinates after resize or zoom. For touch browsers add the [mobile checks](mobile.md).
5. Verify the exact release in the real host only when authorized. A local server cannot establish account, cross-origin or live SDK behavior. For other hosting keep the platform integration out of the game.
