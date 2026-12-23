# Frame time, loading and stability

*Adapted from OpenGame performance, loading and stability. Separate runtime, device and browser costs.*

## Diagnose before optimizing

1. Set the target device, output size, quality preset, refresh, cap, engine, build type and representative route. A 60 Hz frame spans about 16.67 ms. Do not add CPU and GPU times if they overlap. Identify the limiting stage. Capture first launch and repeat launch separately.
2. Mark entry, first action, busy encounter, traversal, return to menu and repeated restarts. Pair profiler traces with an uninstrumented run. Remove capture readbacks, debug overlays and forced clocks from the timing pass. On a busy GPU report contention, never infer an isolated improvement. Interleave baseline and candidate on the same machine.
3. Use the engine profiler for attribution and presentation timestamps for what actually landed on screen. Keep those two series separate. Record sample count, median, p95, p99, worst spike and intervals above budget. Identify the exact scene and event behind outliers. A short sample cannot establish a rare-tail claim.

The optional [frames.py](../../scripts/frames.py) accepts one **positive interval in milliseconds** per line on standard input. Convert timestamps to adjacent differences in time order first. Use `python3 "/absolute/path/to/frames.py" --budget-ms 16.67 < intervals-ms.txt`. It uses nearest ranks and counts intervals strictly above budget. It rejects blank or malformed rows and empty traces. Success means it computed a summary. Judge the budget against the project's acceptance criteria. Plant one long frame and confirm it appears in the maximum even if p99 hides it.

| Observation | Isolate | Recheck |
| --- | --- | --- |
| Frame scales with pixel count | Lower internal resolution alone, then test post, transparencies, lights and shadows separately | UI, thin edges, readability and GPU time |
| Render thread saturated | Count submissions per pass. Instance repeated meshes, reduce material variants and cull by sensible regions | Visibility, shadow passes, CPU and memory on a turn |
| Simulation bound | Inspect path requests, contacts, AI and allocations per tick. Stagger distant updates and reuse buffers where measured | Critical input response, pursuit, pool exhaustion and GC spikes |
| First use hitches | Correlate shader or pipeline compilation, IO, texture uploads and decoding with first spawn | Cold build, first effect, first transition and return visit |
| Memory climbs | Compare steady states after multiple complete cycles, peak resident memory, VRAM, audio and live resources | Confirm resources release, distinguish caches from leaks and check low-memory hardware |

## Boot to recovery

Measure launch to first image, usable menu and controllable spawn. Instrument IO, decompression, initialization, shader preparation and first rendered scene separately. Defer nonessential work, warm what the first interaction draws and stream the next area with bounded concurrency. Show a responsive intermediate state. A full progress indicator promises control. A failed dependency needs a specific recovery path. For a lobby, record actual map readiness before countdown.

For a soak, count complete attempts and failures, including watchdog recovery. Track pool use, last successful step, scene transition and build ID. Keep diagnostics minimal and omit personal data, secrets and save contents. Distinguish a slow advancing load from a deadlock. Bound retries, expose fallback quality and prevent restart loops. Test missing optional content, a disconnected controller, suspend and resume, interrupted writes on disposable profiles and a supported renderer fallback. Cancel old scene callbacks. Verify stale events cannot affect a new session. Never treat an automatic restart as a crash-free run.
