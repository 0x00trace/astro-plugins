# OpenGame as an optional destination

*Adapted from OpenGame router, SDK, CLI, deploy, API and jam. The steps here keep the game independent of hosting.*

Use only for a requested OpenGame integration, check or release. Start with the [browser target](../platforms/browser.md), even if the source is a native engine. Keep Linux, Windows, macOS and device packages outside the web output. If only a native player exists, report the missing browser export. A route selection, a manifest, a clean check or a previous deployment never authorizes an upload.

## Check locally

Inspect the installed CLI's `opengame help --json`, project manifest, build command and output. CLI versions can refresh installed skills and some commands can contact a service. Keep project-managed instructions and credentials separate. Use a disposable copy and isolated configuration for a read-only audit. Inspect the package manager's install and build steps before using `--build`. Avoid setup, upgrades or scaffolding during a check.

```sh
opengame check . --json
opengame dev . --port 0
```

Use an existing staged build. If a reviewed build is needed, `opengame check . --build --json` can run it. Inspect exit code, result, findings, exclusions, file list, bytes and package digest. Compare to the intended folder. Stop on unexpected files such as saves, signing material, debug hooks or private source. Use the loopback URL printed by dev and restart it after rebuilding. Dev may need network access for runtime artifacts. If offline, a local server with matching headers can test the exported files only. Distinguish that result from platform verification.

## Integrate only requested features

Inspect the installed SDK README and types or [SDK reference](https://docs.opengame.io/reference/sdk). Select a single integration path appropriate to the actual runtime contract, such as a bundled import, supplied global or supported engine bridge. Check for host injection before adding another copy. Keep engine calls on supported threads and wait for initialization before signaling ready. Do not invent bridge operations.

Probe advertised capabilities. Boot without the host and with initialization delayed. Test host pause and mute independently from local menu and volume. Exercise focus, pointer-lock release, reload and an unavailable service. Validate the exact parent and origin for messages. Treat profile fields as untrusted display data. Read current identity only when supported. Avoid persisting avatars or credentials. Client-reported scores cannot grant trusted privileges. Use a local stand-in for integration tests and label simulated results.

## Stop at the requested boundary

1. For a preview or publication request, identify account, linked game, title, target digest, permissions, review state and any live release that could be replaced. A deploy may affect a live game or consume a jam entry. Before each deploy or publish, show that scope and obtain the creator's explicit go-ahead for that action. Keep authentication in the official client. Do not request or print secrets.
2. After an authorized deploy, inspect status and findings. Test the returned preview through the host. Record the release ID and resolved build. Report pending review or access limits. Avoid automatic retries of uploads and changes to a listing. If a request times out, reconcile the server state before acting again.
3. For a jam, verify current rules, time zone, deadline, track, eligibility, limits and required fields from the live listing, for example `opengame jams --json` when online. Match the exact release, use the creator's answers and leave attestations to them. Never infer a submission from a request for a preview.
4. For an authorized custom API client, use the current [OpenGame documentation](https://docs.opengame.io/) and its published API schema. Separate creator credentials from game code. Bind the least required scope through the host's secret manager. Redact diagnostics, respect retry hints and limit retries to safe reads. Check prior state before any repeated write.
5. Keep the previous known-good release ID. An approval to publish does not extend to rollback, deletion, withdrawal or a later update. Verify the requested public path and report the final observable state.
