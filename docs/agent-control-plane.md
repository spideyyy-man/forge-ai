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
- The existing `/ws/agent` transport authenticates a paired `Device` token. Its established message contract remains `tool_request` / `tool_response`, heartbeat, workspace approval, and terminal cancellation. A version-1 execution-assignment envelope is now layered onto this transport (`execution_assignment`, `execution_accepted`, `execution_lease_heartbeat`, `execution_lease_status`, `execution_release`); the general device tool protocol still has no negotiated session-wide version or transport-level event acknowledgements/replay cursor. Separately, the user-facing Agent Studio execution-event stream now carries durable per-execution sequence cursors and repairs gaps through the HTTP event ledger.
- `ConnectionManager` keeps device/user sockets, pending tool futures, active-run locks, cancellation events, and approvals in process memory. These are not cross-worker coordination primitives.
- `AgentRun.events` remains a capped 500-entry compatibility snapshot for the current UI. The durable source of history is now `AgentExecution` + `AgentExecutionEvent`: each start creates a new execution generation, events are append-only, sequence allocation uses an atomic database counter update, and `(execution_id, sequence)` plus `(execution_id, message_id)` are unique. Agent Studio hydrates from the paginated ledger, tracks the last applied sequence per tab, and replays after authentication/reconnect or a live sequence gap. Restarting a conversation no longer deletes earlier execution history.
- `AgentTask` is separate from `AgentRun` and `run_agent_workflow`. Its pause/resume routes currently mutate task status only; they do not pause or resume a live execution. Task creation does not itself dispatch work.
- The task API had an authorization gap: task creation accepted another user's conversation/project IDs, and task cancellation called the conversation cancel manager without passing the authenticated user. The API now validates conversation ownership + project association + project ownership, and cancellation supplies `current_user.id`. Regression coverage includes both direct cross-user creation and a malformed legacy task row.
- **Resolved 2026-12-03:** `send_to_device` now raises `ConnectionError` when the device socket is absent or the send fails, removes the failed socket, and lets API call sites return HTTP 503 instead of reporting false success or waiting for a timeout. Regression tests cover missing sockets and send failures.

### Original target protocol design (initial plan)

1. **Runtime identity and enrollment:** link a registered runtime to its transport identity. Reuse the existing one-time Device pairing flow for the Forge-native local agent initially; external adapters need short-lived enrollment codes and per-agent hashed, revocable credentials. Never require a long-lived user JWT inside an agent process.
2. **Versioned envelope:** every message carries `protocol_version`, `message_id`, `agent_id`, `execution_id`, `type`, `occurred_at`, and a validated payload. Capability declarations remain discovery metadata, never authorization.
3. **Durable assignment and leases:** implemented for the native paired Device runtime. Current fields include assigned device, hashed lease token, expiry, attempt, protocol version, assignment message ID, acceptance, and heartbeat. External agent identity and project/task idempotency metadata remain future work.
4. **Append-only event ledger:** durable event tables, atomic sequencing, message-ID deduplication, generation-pinned pagination, live sequence numbers, and Agent Studio reconnect/gap replay are implemented. Device transport-level event acknowledgements and replay cursors remain future work.
5. **Control messages:** assignment, acceptance, lease heartbeat/status, and release are implemented for protocol v1. General task events, acknowledgements, cancellation/resume control, and session-wide negotiation remain future work.
6. **Recovery:** expired leases and stale workflow heartbeats are handled by a bounded background sweep. Abandoned workflows are interrupted, assessed, and manually continued as a new generation after workspace inspection and fresh approval; LangGraph in-memory state is not replayed.
7. **Transport adapters:** the existing Device WebSocket transport now carries native execution leases. External CLI adapters and a common launch/stream/cancel/resume interface remain future work.
8. **Acceptance tests:** cover protocol negotiation, user isolation, duplicate messages, out-of-order events, event replay after disconnect, lease expiry, cancellation races, agent revocation, and a real local runtime E2E.

The durable ledger supports execution generations, atomic event sequencing, per-execution message-id deduplication, preservation across reruns, user-scoped paginated replay, and lifecycle status persistence. `GET /api/conversations/{conversation_id}/run/events?after_sequence=N&limit=250` returns a page with the execution ID, status, high-water sequence, next cursor, and `has_more`. Supplying `execution_id` pins subsequent pages to one immutable generation, preventing a new run from changing the meaning of an in-flight cursor. A stale cursor against the latest generation is explicitly reset to its first page; a cursor ahead of a specifically pinned generation returns a conflict. Agent Studio applies live events only in sequence, ignores duplicates, fetches missing pages on gaps, and replays all open tabs after WebSocket authentication/reconnect. Browser fault-injection coverage exercises a dropped sequence, replayed gap fill, duplicate/stale live frames, socket disconnect, and a new execution generation. A separate loopback integration test now starts the actual FastAPI application on TCP, authenticates real WebSocket handshakes, abruptly drops the socket, appends events to a file-backed SQLite database while disconnected, reconnects, and recovers the missing sequence range through the authenticated HTTP endpoint. Workflow events are committed to the ledger before live notification, and the resulting sequence is included in the WebSocket frame. Existing run JSON responses retain their capped 500-entry compatibility shape. Resume passes its pre-created execution ID into the background worker, preventing duplicate generations for one resume action. Migration `20261203_03` also repairs the pre-existing production schema gap for `agent_runs` and `approval_policies`.

### Runtime assignment and renewable leases implemented — 2026-12-03

- Migration `20261203_04` adds the assigned device, hashed lease token, expiry, attempt counter, protocol version, assignment message ID, acceptance timestamp, and last heartbeat timestamp to `AgentExecution`.
- `POST /api/executions/{execution_id}/assign` is user-scoped. It requires an owned, active, connected Device and a RUNNING execution. It atomically claims an unleased/expired execution, creates a high-entropy one-time lease token, stores only its SHA-256 hash, and delivers the version-1 assignment envelope over the authenticated device socket.
- Normal workflow starts automatically lease the connected device selected by the existing workflow resolver. The server-side LangGraph remains the execution coordinator; the local agent accepts the lease and remains available as the workspace/tool runtime. The assignment message intentionally does not send the user's prompt or execute arbitrary task payloads.
- The local agent acknowledges assignments and renews leases every 20 seconds. The server validates both the authenticated Device identity and the one-time lease secret before accepting or renewing. Lease durations are bounded to 30–300 seconds.
- Workflow completion clears lease credentials and sends `execution_release`. A disconnected or crashed agent stops renewing; the background sweep clears expired leases. The ConnectionManager socket registry remains process-local; database lease and workflow recovery claims are conditional and safe across competing sweepers.
- Failed assignment delivery releases only the matching assignment, so a delayed failure cannot clear a newer lease. The lease token is never returned by the user-facing REST response.

### Remaining target protocol and recovery design

1. **Runtime identity and enrollment:** link a registered runtime to its transport identity. Reuse the existing one-time Device pairing flow for the Forge-native local agent initially; external adapters need short-lived enrollment codes and per-agent hashed, revocable credentials. Never require a long-lived user JWT inside an agent process.
2. **Versioned envelope:** every message carries `protocol_version`, `message_id`, `agent_id`, `execution_id`, `type`, `occurred_at`, and a validated payload. Capability declarations remain discovery metadata, never authorization.
3. **Durable assignment and leases:** native paired Devices now receive versioned assignments with hashed lease tokens, expiry, attempts, acceptance, and heartbeat. External RegisteredAgent identity and task-level idempotency metadata remain future work.
4. **Control messages:** define explicit `hello`, `heartbeat`, `task.assign`, `task.accepted`, `task.event`, `task.cancel`, `task.resume`, `task.completed`, `task.failed`, and `event.ack` messages with schema/version compatibility tests.
5. **Recovery:** lease expiry and stale workflow heartbeat sweeps are implemented. Side-effecting work is never replayed automatically; manual continuation starts a new generation, inspects the workspace, and requires fresh approval.
6. **Transport adapters:** wrap the current Device WebSocket transport first, then add one external CLI adapter. Keep launch, streaming, cancellation, and resume behind a common adapter interface without bypassing native permissions or Forge approval policy.
7. **Acceptance tests:** cover protocol negotiation, user isolation, duplicate messages, out-of-order events, event replay after disconnect, lease expiry, cancellation races, agent revocation, and a real local runtime E2E.

Do not claim multi-worker safety, durable task dispatch, pause/resume, or external-agent dispatch until the corresponding persistence and failure-injection tests pass.


## Expired lease recovery

`POST /api/executions/{execution_id}/recover` is owner-scoped and clears only an expired lease on a RUNNING execution. The recovery service also exposes a bounded `recover_expired_execution_leases` sweep for a future scheduler. Recovery is a conditional database update, so concurrent sweepers cannot count or clear the same expired lease twice. It records `recovery_count`, `last_recovered_at`, and `last_recovery_reason`; the previous device ID is returned for diagnostics. After recovery, the owner can assign the still-running execution to a connected device again.

**Safety boundary:** lease recovery does not restart or resume the server-side LangGraph workflow, replay tools, or retry side effects. A dead workflow can remain RUNNING until a separate workflow-supervision mechanism can prove that its task is no longer executing and that its checkpoint/tool operations are safe to resume. A FastAPI lifespan worker runs a bounded sweep every 30 seconds (up to 100 expired leases per pass). Multiple API workers may run it safely because each recovery is claimed by a conditional database update; this is not a process-local lock or a distributed scheduler.




## Workflow supervision and interruption recovery

Each active server-side LangGraph worker refreshes `workflow_heartbeat_at` every 15 seconds. Durable activity records also capture the current phase, the latest pre-write Git checkpoint, and the outstanding tool-call ID. The recovery loop marks a workflow `INTERRUPTED` after 90 seconds without a worker heartbeat, updates the UI-facing run to `FAILED` with a recovery explanation, and preserves its last checkpoint and event history.

`GET /api/executions/{execution_id}/recovery-assessment` exposes an owner-scoped, secret-free assessment. If a tool call had no recorded result when the worker disappeared, the execution is flagged `REVIEW_REQUIRED`; a checkpoint alone does not prove that the operation was not partially applied. Otherwise, recovery still requires workspace inspection. The existing manual conversation resume starts a **new** workflow generation, inspects the current repository and saved activity, and requires fresh approval for writes/commands. It does not restore an in-memory LangGraph state or claim exactly-once tool execution.

The workflow heartbeat prevents the stale-run endpoint from offering a duplicate resume while a long-running worker is still alive. No graph state or decrypted provider keys are persisted as checkpoints. Durable LangGraph checkpoint/replay remains intentionally disabled until the state is split into safe-to-persist and secret/runtime-only fields and every side-effecting tool has a durable idempotency contract.


### Execution-generation fencing

Every workflow carries its immutable `execution_id`. Tool-call, tool-result, and checkpoint events are appended against that exact generation. Critical events fail closed: a tool call is not dispatched unless its intent was durably recorded first; if its result cannot be recorded, the outstanding call remains ambiguous for recovery review. Tool dispatch rechecks that the exact execution is still RUNNING. Finalization is also generation-scoped, so a late worker from an interrupted run cannot append events to, or mark failed, a newer run in the same conversation. If Forge cannot create and verify an active durable execution record, it refuses to start agent actions.


### Single-active-generation guard

Migration `20261203_07` adds a partial unique index allowing only one `RUNNING` execution per conversation. Older duplicate active generations are quarantined as `INTERRUPTED` during migration, with ambiguous in-flight operations marked `REVIEW_REQUIRED`. This is the database-level claim that prevents concurrent Resume requests or workers from starting two live generations for the same conversation. SQLite and PostgreSQL receive the matching partial index.

The resume endpoint now explicitly interrupts a stale RUNNING generation before creating its successor and returns HTTP 409 if another worker wins the active-generation claim. Read-only setup transactions are closed before opening the execution-creation session to avoid shared-connection interference in SQLite deployments. The Agent Studio resume banner surfaces whether an in-flight tool operation was ambiguous or a pre-write Git checkpoint needs inspection; ambiguous operations require explicit browser confirmation and a server-validated acknowledgement before starting a fresh run; the acknowledgement is recorded in the new conversation message.


### Terminal-transition and event fencing

Critical event sequence allocation now includes `status = RUNNING` in the same conditional database update. If interruption wins between the initial read and the append, the event is rejected rather than being attached to a stopped generation. Workflow finalization uses the same compare-and-set rule; a late worker cannot overwrite an `INTERRUPTED` execution with `COMPLETED` or `FAILED`. The user-facing resume route requires an explicit acknowledgement whenever an in-flight tool call remains unresolved, and records that acknowledgement in the new resume message.


### Current verification snapshot (2026-12-03)

- API test suite: **165 passed, 2 skipped**.
- Focused assignment/recovery/run-store tests: **21 passed**, plus the final server-side ambiguous-resume acknowledgement test passed independently.
- Alembic migration `20261203_07`: SQLite upgrade/downgrade/re-upgrade passed; current head is `20261203_07`.
- API compileall and `git diff --check`: passed.
- Web TypeScript `tsc --noEmit`: passed. Targeted ESLint on changed web files: zero errors, with existing repository warnings reported.


## Device Protocol v1 Negotiation — 2026-12-09

The native paired-device WebSocket now negotiates a session protocol version during
authentication. Updated local agents offer `protocol_versions: [1]`; the server selects
the highest mutually supported version and returns it in `auth_success`. The current
server supports v1. Clients that omit the offer remain on protocol 0 during migration;
an explicit offer with no supported version is rejected.

For v1 sessions, the local-agent send boundary adds a common envelope:
`protocol_version`, `message_id`, authenticated `device_id`, and `occurred_at`.
The server validates the version, message ID, and device identity against the
authenticated socket before dispatching inbound messages. Server-to-device messages
are stamped with the same envelope by the connection manager. Protocol 0 retains the
existing unversioned message shape.

This negotiation/envelope layer is now backed by durable transport receipts and explicit ACKs (see the next section). Protocol 0 remains unversioned and does not receive these guarantees.

## Durable device transport — 2026-12-09

Migration `20261209_03` adds `device_transport_messages`, keyed uniquely by device, direction, and message ID. Migration `20261209_04` adds explicit human-resolution metadata. The server stores outbound payloads encrypted with the configured application encryption key before attempting a v1 socket write. The local agent stores outbound payloads encrypted in its SQLite transport database using a key derived from its device auth token. Both sides retain stable message IDs across retries and acknowledge `processed`, `duplicate`, or `uncertain` outcomes.

Both directions maintain durable inbox receipts with payload hashes. The server does not retain inbound message bodies; it records the authenticated device, message ID, type, hash, and processing state. The local agent records received message IDs and processing state in a WAL-mode SQLite database under the user's application-data directory. A receiver commits the receipt before dispatch and marks it complete only after its handler returns. Repeated completed messages are not dispatched again. A message ID reused with a different payload is rejected.

Automatic replay is deliberately allowlisted. Heartbeats are ephemeral (not written to the receipt tables) and prompt pending safe-message replay. Execution acceptance, tool responses, workspace approval responses, cancellation acknowledgements, execution assignments/releases, lease-status controls, and ping-style controls are considered safe under their current idempotent handling. A non-replay-safe message that was attempted but not acknowledged becomes `UNCERTAIN` and is never automatically re-executed. This is particularly important for `tool_request`, workspace approval mutations, and lease-renewal messages.

If a process crashes after a receipt is committed as `PROCESSING` but before completion is recorded, a redelivery is classified as `uncertain`; it is not dispatched again. This intentionally prefers preventing duplicate side effects over silently guessing whether an operation ran. Such records require operational reconciliation. ACK frames themselves are not queued, and periodic heartbeats / subsequent traffic prompt pending safe messages to be retried. Acknowledged outbound receipts are pruned after 30 days and processed inbox receipts after 90 days; ambiguous and still-pending records are retained for reconciliation.

This provides durable receipts, duplicate suppression, encrypted pending outboxes, ACKs, conservative reconnect replay, and a user-scoped transport reconciliation screen at `/transport`. The screen lists unresolved `UNCERTAIN` receipts without exposing encrypted payloads. An operator can explicitly confirm that an operation completed or abandon its receipt; both actions are audit-only and never resend, cancel, or reverse the underlying operation. The API scopes every record and resolution to the owning user. It does **not** provide exactly-once side effects, and it does not promise at-least-once completion for non-idempotent operations. Operators must inspect execution/workspace state before deciding how to resolve ambiguity. Protocol 0 clients retain the old best-effort behavior.
