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

Before any upload, confirm the service, account, linked game, title, review state and current live release. Keep the previous release ID. Check the installed client's behavior against the current service rules. Keep credentials out of builds and game code. Never request or print secrets.

1. For a preview, verify that the official client receives a token with `deploy` alone via `OPENGAME_TOKEN` from a secret manager. Normal login includes `submit` and can automatically publish an update to a live game after review even without `--publish`. If live status or scope is uncertain, stop before upload. Never fall back to a saved login or add permissions to get a preview.
2. Preserve the approved digest. A default deploy can rebuild the manifest output. Prefer a checked, frozen export with no build command. Use `--no-build` only when the creator confirms the export is already built and its build cannot run here. Never bypass a failed build. If another rebuild could occur, stop before upload.
3. Identify the complete package. Record `data.packaging.treeSha256` from the local check. With external assets this covers only the boot files. For `--external-assets`, `--unity-assets` or automatic asset selection, also record the resolved plan (`data.delivery` and `data.assets`) and combined digest (`data.inputDigest`). A changed data file can leave the boot files identical. If the delivery route cannot be determined in advance, stop.
4. Show the target, plan, digests, possible automatic publication and jam impact. Get the creator's explicit go-ahead for each action. An automatic live update requires approval to publish before deployment. Avoid chained `--publish`. Immediately before upload, repeat the check with the same packaging options on the frozen files. Compare all required digests and the delivery plan, including external files. If anything is missing or changed, stop and obtain fresh approval after review.

After an authorized deploy, record the release ID and resolved build. Check status and findings with the access granted. Test the returned preview through the host. Report pending review or access limits. Reconcile a timed-out request with the server before acting again. For a separately approved publication, select the verified release with `--release` and check the public result. Rollback, withdrawal, deletion and later updates require their own approval.

For a jam, verify current rules, time zone, deadline, track, eligibility, limits and required fields from the live listing, for example `opengame jams --json` when online. Match the exact release, use the creator's answers and leave attestations to them. Never infer a submission from a request for a preview.

For an authorized custom API client, apply the same checks. Use the current [OpenGame documentation](https://docs.opengame.io/) and its published API schema. Bind the least required scope through the host's secret manager. Redact diagnostics, respect retry hints and limit retries to safe reads. Check prior state before any repeated write.
