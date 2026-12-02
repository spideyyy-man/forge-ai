# FORGE AI — Product & Technical Decisions

This file records durable decisions and the reasoning behind them. Update it when a decision changes; do not silently rewrite history.

## D-001 — Free-first, BYOK product model

**Status:** Accepted  
**Decision:** FORGE AI should be usable without a FORGE subscription and should initially use user-supplied provider credentials or local inference. No shared FORGE inference API is part of the initial release.  
**Reason:** Keeps the project accessible and avoids operating a costly shared inference service.  
**Trade-off:** Users may still pay their selected cloud provider. Local models depend on user hardware.

## D-002 — Self-hostable architecture with local workspace execution

**Status:** Accepted as product direction; implementation must be verified  
**Decision:** Keep a web UI, orchestration API, and local workspace agent as distinct responsibilities. The local agent performs filesystem and terminal operations on the user's machine.  
**Reason:** Separates user interface/model orchestration from access to local project files.  
**Trade-off:** More setup and operational complexity than a single-process desktop application. The trust boundary between API and local agent must be carefully enforced.

## D-003 — Hybrid cloud/local model routing

**Status:** Accepted  
**Decision:** Support BYOK cloud providers and optional Ollama/local models. Provide a strict Local-Only mode that cannot silently fall back to a cloud provider.  
**Reason:** Gives users a choice between model capability, cost, latency, and privacy.  
**Trade-off:** Provider capabilities differ; routing and fallback must respect explicit user constraints.

## D-004 — Bounded plan–inspect–edit–verify loop

**Status:** Accepted  
**Decision:** The primary agent workflow is plan → inspect → propose/approve → edit → test → bounded repair → report.  
**Reason:** A transparent workflow is easier to trust and debug than unrestricted autonomy.  
**Trade-off:** Requires approval and review UX and may be slower than unrestricted tool execution.

## D-005 — Local agent is the security enforcement point

**Status:** Accepted  
**Decision:** The model does not decide whether an operation is safe. Trusted local-agent code validates paths, protected files, command risk, authorization, and execution limits.  
**Reason:** Model output and repository content are untrusted.  
**Trade-off:** Security rules require ongoing maintenance and adversarial testing.

## D-006 — Git-aware recovery is a core capability

**Status:** Accepted as v0.1 requirement  
**Decision:** Provide inspectable diffs, safe checkpoints, and rollback. Do not automatically commit or push.  
**Reason:** Users need a reliable way to review and recover from agent changes.  
**Trade-off:** Checkpoint design must preserve pre-existing uncommitted work and avoid destructive Git operations.

## D-007 — Keep v0.1 deliberately narrow

**Status:** Accepted  
**Decision:** Prioritize a complete small-project coding workflow over agent swarms, advanced AST graphs, analytics, or broad integrations.  
**Reason:** A working end-to-end product is more valuable than a large list of disconnected capabilities.  
**Trade-off:** Some ambitious features remain explicitly out of scope until the core is reliable.

## D-008 — Open-source license must be explicitly chosen

**Status:** Open / owner decision required  
**Observation:** The product is intended for public Git repository release, but the current README states "Private — All rights reserved" and no root LICENSE file appeared in the inspected root listing.  
**Decision:** Do not infer or select a license automatically. The owner must choose the license and ensure all dependencies/assets are compatible before public release.


## D-009 — JARVIS is an optional local shared-memory and coordination plane

**Status:** Accepted as an optional local integration; live registration must be verified

**Decision:** FORGE AI may connect to the owner's local JARVIS gateway for approved project-scoped memory, metadata-only cross-agent activity, task lifecycle events, and reviewed memory proposals. The integration is disabled when no local credential is available and must never silently contact a public endpoint.

**Reason:** Preserve continuity across the owner's independent AI tools without replacing FORGE's own workflow, local-agent security boundary, or project memory.

**Trade-off:** Requires local JARVIS availability and an agent credential. If JARVIS is offline, FORGE continues without shared context. Proposals remain pending until JARVIS or the owner reviews them.

## D-010 — Adaptive AUTO model routing

**Status:** Accepted
**Decision:** AUTO starts with the least expensive eligible model expected to handle the task adequately and escalates only when observable execution or verification evidence shows that the current path is insufficient. Privacy, provider allowlists, capabilities, context fit, and budget are hard eligibility filters. No fallback may bypass them.
**Reason:** Optimize real task success against cost and latency rather than choosing a static highest-scoring or cheapest model.
**Trade-off:** Requires task classification, telemetry, evaluation baselines, and careful escalation budgets. Self-reported model confidence is not sufficient evidence.

## D-011 — Hybrid Skill Intelligence

**Status:** Accepted
**Decision:** Support curated built-in skills, user-created skills, and community/imported skills. Use progressive disclosure and explicit provenance/trust metadata. Skills cannot override core safety, privacy, approval, or execution policies; imported scripts remain subject to normal tool and command approval.
**Reason:** Combine a reliable default engineering skill set with user customization and an extensible ecosystem.
**Trade-off:** Requires package validation, versioning, trust controls, compatibility checks, and protection against malicious skill instructions or scripts.

## D-012 — Hybrid Project Map maintenance

**Status:** Accepted
**Decision:** Maintain Project Maps incrementally from filesystem/Git change signals and periodically run full verification/reconciliation to detect missed events and stale relationships.
**Reason:** Keep context fresh without repeatedly rebuilding the entire project, while retaining a way to detect index drift.
**Trade-off:** Requires watcher lifecycle management, idempotent indexing, freshness states, reconciliation, and recovery from partial failures.
