# Browser game source

Identify the actual runtime (Canvas, WebGL, WebGPU, Three.js, another framework or custom Wasm), entry point, package manager, lockfile and production output. An engine-generated web export usually needs fixes in the source project or export template. Preserve the user's offline and embedding contracts.

- Keep simulation time separate from requestAnimationFrame presentation. Accumulate bounded fixed updates, interpolate the final pose and reset elapsed time after tab suspension. A pointer delta is already displacement. Apply sensitivity once and preserve key releases on blur or pointer-lock loss.
- Match CSS pixels, canvas backing resolution and input coordinates at each device pixel ratio. Audit the final composited page with HUD. Profile draw calls per pass, shader preparation, texture uploads, garbage collections and long tasks. Distinguish slow frames from throttled background callbacks.
- Inspect existing scripts before executing them. Use the locked build and test commands. Serve only the trusted static build on an unused loopback port when required. Check the exact base path and save a build identifier. Stop only your server. For portable files also test the actual file offline if requested.

Use the project's browser harness, Playwright if installed or a real interactive browser. Capture page errors and failed requests before navigating. Click through the real menu, send input, observe state and compare the rendered result. A synthetic event can bypass user activation checks. Test a fresh profile, a second visit, loss of focus and recovery. Measure hardware-backed and software-rendered runs separately. Do not assume a publishing service, third-party SDK or account.
