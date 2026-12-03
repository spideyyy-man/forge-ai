# Agent Control Plane — v1 foundation

Forge's control plane owns agent identity, capability declarations, availability and governance.
An agent adapter remains responsible for its own runtime and native safety controls.

## Adapter identity

Every runtime registers a user-scoped, stable `agent_key`, an `adapter_type`, and an
`adapter_version`. The key is unique per user. Supported adapter identifiers currently
include `forge_native`, `claude_code`, `codex`, `cline`, `opencode`, and `custom`.

## Capability contract

The v1 contract declares:
- tool names exposed by the runtime
- streaming, cancellation and resume support
- workspace access level (`none`, `read`, `read_write`)
- execution modes (`local_process`, `container`, `remote`)

Declarations are discovery metadata, not authorization. Forge must independently apply
project scope, workspace policy, approval requirements and execution isolation before
dispatching any task. An adapter must not gain filesystem or terminal access merely by
claiming a capability.

## Lifecycle

`REGISTERED → AVAILABLE ↔ BUSY`, with `UNAVAILABLE` for a missed/failed runtime and
`DISABLED` as an owner-controlled state. Heartbeats refresh `last_seen_at` and may update
capability/runtime metadata. Disabled registrations cannot heartbeat; only an explicit
owner-authorized enable action returns one to `REGISTERED`.

## API

- `POST /api/agents/` — register
- `GET /api/agents/` — list current user's registrations
- `GET /api/agents/{id}` — retrieve an owned registration
- `POST /api/agents/{id}/heartbeat` — update availability and optional declarations
- `DELETE /api/agents/{id}` — disable registration (soft delete)
- `POST /api/agents/{id}/enable` — explicitly re-enable a disabled registration

All endpoints require the user's bearer token and enforce ownership. Duplicate keys return
409; cross-user lookups return 404.

## Explicit non-goals of v1

This foundation does not spawn Claude Code/Codex/Cline processes, relay their credentials,
or execute tasks through them. It does not bypass native permission prompts or OS sandboxing.
The next adapter milestone is a versioned task/event protocol with launch, stream, cancel,
resume and recovery semantics, followed by one real external-runtime end-to-end test.


## Execution Architecture Audit — 2026-12-03

The registration API is not yet connected to the existing execution transport. The current local workspace agent still authenticates through `Device` pairing and `/ws/agent`; it does not authenticate as a `RegisteredAgent`. Keep these boundaries explicit while integrating the systems.

### Current gaps verified in code

- `RegisteredAgent` records are user-JWT-managed metadata. There is no agent-scoped credential, protocol handshake, or runtime WebSocket endpoint for these records yet.
- The existing `/ws/agent` transport authenticates a paired `Device` token. Its message contract is `tool_request` / `tool_response`, heartbeat, workspace approval, and terminal cancellation; it has no negotiated protocol version, durable execution ID, event sequence, acknowledgement, or replay cursor.
- `ConnectionManager` keeps device/user sockets, pending tool futures, active-run locks, cancellation events, and approvals in process memory. These are not cross-worker coordination primitives.
- `AgentRun.events` is a JSON array capped at 500 entries. Sequence numbers are derived from the current array length, writes are read-modify-write, and `start_run` clears the previous attempt's event stream. This is useful for current UI refresh replay but is not an append-only execution ledger.
- `AgentTask` is separate from `AgentRun` and `run_agent_workflow`. Its pause/resume routes currently mutate task status only; they do not pause or resume a live execution. Task creation does not itself dispatch work.
- The task API had an authorization gap: task creation accepted another user's conversation/project IDs, and task cancellation called the conversation cancel manager without passing the authenticated user. The API now validates conversation ownership + project association + project ownership, and cancellation supplies `current_user.id`. Regression coverage includes both direct cross-user creation and a malformed legacy task row.
- **Resolved 2026-12-03:** `send_to_device` now raises `ConnectionError` when the device socket is absent or the send fails, removes the failed socket, and lets API call sites return HTTP 503 instead of reporting false success or waiting for a timeout. Regression tests cover missing sockets and send failures.

### Target protocol and persistence design (not implemented yet)

1. **Runtime identity and enrollment:** link a registered runtime to its transport identity. Reuse the existing one-time Device pairing flow for the Forge-native local agent initially; external adapters need short-lived enrollment codes and per-agent hashed, revocable credentials. Never require a long-lived user JWT inside an agent process.
2. **Versioned envelope:** every message carries `protocol_version`, `message_id`, `agent_id`, `execution_id`, `type`, `occurred_at`, and a validated payload. Capability declarations remain discovery metadata, never authorization.
3. **Durable assignment:** persist an execution/assignment row with owner, project, task, selected agent, idempotency key, attempt, status, lease owner, and lease expiry before dispatch.
4. **Append-only event ledger:** persist events independently with a unique `(execution_id, sequence)` and unique `message_id`; acknowledge the highest contiguous sequence. Reconnect resumes from the last acknowledged sequence and duplicate deliveries are idempotent.
5. **Control messages:** define explicit `hello`, `heartbeat`, `task.assign`, `task.accepted`, `task.event`, `task.cancel`, `task.resume`, `task.completed`, `task.failed`, and `event.ack` messages with schema/version compatibility tests.
6. **Recovery:** use lease expiry and a recovery worker to mark stale assignments, retry only idempotent control operations, and require workspace inspection + fresh approval before resuming side-effecting work.
7. **Transport adapters:** wrap the current Device WebSocket transport first, then add one external CLI adapter. Keep launch, streaming, cancellation, and resume behind a common adapter interface without bypassing native permissions or Forge approval policy.
8. **Acceptance tests:** cover protocol negotiation, user isolation, duplicate messages, out-of-order events, event replay after disconnect, lease expiry, cancellation races, agent revocation, and a real local runtime E2E.

Do not claim multi-worker safety, durable event replay, pause/resume, or external-agent dispatch until the corresponding persistence and failure-injection tests pass.
