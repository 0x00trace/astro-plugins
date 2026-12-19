# Multiplayer and lobbies

*Adapted from OpenGame multiplayer. Match the project's existing topology and transport.*

## Define who decides

Sketch the flow for one action from the local input through confirmation and reconciliation. In an authoritative game the client sends intent. The authority validates ownership, phase, resource availability, ranges and rate, advances the world and records each result once. Bound message lengths, queue growth and outdated input. Keep private credentials off clients and out of traces. A forwarding relay must not gain game authority accidentally. For lockstep or rollback, define input ordering, deterministic state, resimulation bounds and how to suppress duplicate audio and rewards.

| Engine | Inspect before changing networking |
| --- | --- |
| Godot | MultiplayerAPI, configured peer, node paths, authority assignment and RPC modes. Check late spawn state and peer cleanup. |
| Unity | Identify the installed stack first. For Netcode for GameObjects inspect NetworkObject ownership, spawn order, replicated variables and RPC permissions. Use separate play instances. |
| Unreal | Check server GameMode, replicated GameState and PlayerState, owning connection for RPCs, relevancy, dormancy and movement correction. Compare listen server, client and separate processes. |
| Web | Identify WebSocket, WebRTC or existing platform service, secure origin, reconnect policy and background throttling. Use separate browser contexts with distinct identities. |

## Play the failure cases

1. Use authorized local or staging endpoints and disposable users. Do not provision services, consume paid relay time, connect production accounts or expose a port publicly without permission. Test invite, duplicate join, full lobby, late join, cancellation and an interrupted load. Keep explicit readiness for map, actor and input. No countdown should strand a slow peer.
2. Log sequence, tick, actor and resulting state on both sides. Inject delay, jitter, loss or duplication in a local harness. Confirm a single resource change and consistent final score. Check interpolation across stops and prediction on local input. Bound extrapolation on missing snapshots and reset after a teleport.
3. Pause or background one client. Respect the design for local menus versus shared simulation. Drop a client during pickup and reconnect. On host loss verify supported migration or a clean end and return. Restore ownership, timers and score consistently. Fresh sessions must not inherit prior peer state.
4. Check spawn fairness, team assignment, bot replacement and visibility across quality tiers. Test voice only with consenting participants. Offer opt-in, mute, levels, device loss handling and visible activity. Keep raw voice out of evidence.
5. Report client count, process separation, roles, transport, network conditions and observed convergence. Local bots cannot establish WAN stability or matchmaking quality. State which real-device and service paths remain untested.
