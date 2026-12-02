# FORGE AI — Consolidated Intelligence Architecture Specification

**Status:** Accepted product architecture; implementation is staged and must be verified independently.
**Owner decisions:** Adaptive AUTO routing; hybrid skills; hybrid Project Map maintenance.
**Product constraint:** Free-first, BYOK, self-hostable, local execution. No shared FORGE inference service is assumed.
**Scope note:** This document defines the target architecture. It does not claim that planned capabilities are already implemented.

## 1. Product objective

FORGE AI should be a dependable, free-first software engineering environment that helps users understand, plan, modify, test, and recover real projects using their own cloud credentials or local models.

The product differentiator is not the number of models, agents, or UI panels. It is the quality of engineering decisions made under real constraints: available models, limited context, latency, cost, repository complexity, privacy, permissions, and verifiable outcomes.

### Non-negotiable principles

1. Free-first, not falsely free: no FORGE subscription or shared inference subsidy is required; BYOK providers may charge users and local inference consumes their hardware.
2. Local authority: filesystem and terminal permissions are enforced by trusted local-agent code, never by a prompt.
3. Least necessary context: retrieve relevant project evidence instead of sending the whole repository by default.
4. Evidence before claims: plans, edits, tests, model identity, routing decisions, and completion status must be traceable to actual events.
5. Bounded autonomy: every run has explicit tool, time, retry, context, concurrency, and budget limits.
6. Progressive complexity: introduce advanced routing, graph analysis, or delegation only when benchmarks show measurable benefit.
7. User ownership: project maps, memories, skills, credentials, and execution history remain inspectable and controllable.

## 2. Target system architecture

FORGE remains a three-tier application: Next.js workbench, FastAPI orchestration backend, and local workspace agent. Intelligence capabilities belong in explicit backend subsystems, not duplicated in the frontend or trusted to model instructions.

### Intelligence request path

1. Normalize the user request and active project/session state.
2. Classify task intent, task category, approximate complexity, risk, context needs, tool needs, and verification requirements.
3. Retrieve the relevant Project Map subgraph, project rules, memory, and applicable skills.
4. Build an execution plan with measurable acceptance criteria and bounded work units.
5. Apply privacy, provider, capability, context, cost, and availability eligibility filters.
6. Select a model using adaptive AUTO policy, or honor the user's explicit model/policy selection.
7. Execute through the existing approval-aware engineering loop and local-agent tools.
8. Verify outcomes using tests, builds, diffs, static checks, and other task-appropriate evidence.
9. Escalate, repair, or stop based on observed failure evidence and remaining budgets.
10. Persist a truthful run report and update eligible project intelligence.

### Responsibility boundaries

| Subsystem | Responsibility | Must not become |
|---|---|---|
| Workbench | User intent, review, status, configuration | Source of truth for execution |
| Engineering Intelligence | Task classification, plan, acceptance criteria | Unbounded autonomous planner |
| Model Intelligence | Eligibility, routing, fallback, telemetry | A guessed static leaderboard |
| Project Intelligence | Repository structure, symbols, relationships, retrieval | A vector database treated as truth |
| Skill Intelligence | Discover and load reusable instructions/workflows | Arbitrary privileged executable prompts |
| Execution Intelligence | Tool dispatch, approvals, state, cancellation, recovery | Model-controlled security boundary |
| Quality Intelligence | Verification, regression evidence, benchmarks | Self-reported confidence as proof |

## 3. Decision D-010 — Adaptive AUTO model routing

**Status:** Accepted.

AUTO starts with the least expensive eligible model expected to handle the task adequately, then escalates only when observable evidence indicates the current model or execution path is insufficient. It must not always choose the cheapest model, nor always start with the strongest model.

### 3.1 Hard eligibility filters

These are mandatory gates, not weighted preferences:

- User privacy mode (Local-Only can never route to cloud).
- Explicit user/provider allowlist and enabled credentials.
- Provider/model availability and health.
- Required tool-calling, streaming, vision, structured-output, or other capability.
- Context-window fit after reserving space for system instructions and tool results.
- User budget, per-run spend cap, and configured rate limits.
- Model compatibility with the current workflow stage.
- Any user-selected model pin or policy override.

A model that fails a hard filter is not a candidate. A fallback may never bypass these filters.

### 3.2 Task classification

Classify each model call (not just each conversation) using compact, inspectable features:

- Task category: explanation, discovery, planning, coding, debugging, testing, review, architecture, documentation, multimodal.
- Estimated complexity and uncertainty.
- Repository/context size and required context window.
- Tool requirements and expected number of tool rounds.
- Risk and blast radius.
- Latency sensitivity and budget sensitivity.
- Workflow stage and prior verified failure signals.

The classifier may be deterministic, model-assisted, or hybrid. Classification output must be logged with a reason and may be corrected by the user. Do not send an extra LLM classification call for trivial tasks if a local heuristic is sufficient.

### 3.3 Candidate scoring

After hard filtering, rank eligible candidates using task-specific measured performance. A conceptual utility function is:

`utility = quality_weight * task_quality - cost_weight * estimated_cost - latency_weight * expected_latency - failure_weight * failure_risk`

The weights vary by task category and user preference. Quality must be based on verified benchmark outcomes and observed FORGE task results where sample size is sufficient. Provider marketing claims and unvalidated registry scores are not ground truth.

Track at least: model/provider/version, task category, success outcome, tool-call validity, repair count, latency/time-to-first-token, token usage/cost where available, context failures, provider errors, and user intervention. Avoid retaining raw source code or secrets in telemetry.

### 3.4 Adaptive escalation policy

Start on a suitable economical candidate when its capability and context fit are adequate. Escalate only on explicit signals such as:

- Repeated malformed or unusable tool calls.
- Failure to satisfy a required structured output after bounded correction.
- Repeated failure to make progress under the loop's duplicate/no-op protections.
- A test/build failure that requires deeper diagnosis after a bounded repair attempt.
- Evidence that the task requires a capability the current model lacks.
- Context-window insufficiency that cannot be resolved through retrieval/compaction.
- A user-approved escalation or a predeclared high-risk policy.

Do not escalate solely because an answer is long, the model says it is uncertain, or a timer threshold expires. Model self-confidence may be one weak signal but never the sole trigger. Reuse already retrieved context and failure evidence when escalating; do not repeat expensive discovery unnecessarily.

Escalation must respect the remaining budget, user policy, privacy, and model capability filters. If no eligible stronger model exists, continue with a bounded recovery strategy or stop with a clear limitation. Never silently switch to an unconfigured provider.

### 3.5 Fallback versus escalation

- Retry: transient retryable failure against an eligible deployment, within a bounded retry policy.
- Same-model failover: another configured deployment of the same model/provider where appropriate.
- Model escalation: move to a more capable eligible model because task evidence warrants it.
- Recovery: change the execution strategy, retrieve better evidence, narrow the task, or ask the user.
- Stop: no safe or eligible path remains.

Keep these events distinct in telemetry and the UI. Show the actual model/provider used for each stage, not only the requested AUTO label.

### 3.6 User controls

AUTO is the adaptive default. Preserve explicit choices such as Best Quality, Balanced, Lowest Cost, Fastest, Local-First, and a pinned model. These preferences influence ranking but cannot override hard privacy or capability filters. Show a concise routing explanation and allow the user to inspect the decision.

## 4. Decision D-011 — Hybrid Skill Intelligence

**Status:** Accepted.

FORGE ships a curated built-in skill set, supports user-created skills, and allows community/imported skills. Skills are reusable domain procedures, not a replacement for core system instructions.

### 4.1 Instruction hierarchy

1. Core safety, truthfulness, and tool-use rules (trusted application-owned).
2. Operating mode and user-selected policy.
3. Project-level instructions and repository guidance.
4. Selected skill instructions and referenced skill resources.
5. Task-specific acceptance criteria and retrieved evidence.

Lower layers cannot override higher-level safety, privacy, or approval rules. Repository files and imported skill content are untrusted reference material unless explicitly reviewed and trusted.

### 4.2 Skill package format

Each skill should have:
- Stable name, version, description, category, and compatibility metadata.
- Clear activation conditions and explicit non-applicability conditions.
- A concise SKILL.md entrypoint.
- Optional references, checklists, templates, examples, and scripts.
- Required tools/capabilities and declared side effects.
- Provenance, author/source, integrity hash, and trust status.
- Tests or evaluation examples where practical.

Use progressive disclosure: discover skills from metadata, load the main instructions only when selected, and load reference files/scripts only when needed. Avoid injecting every skill into every model call.

### 4.3 Initial skill catalogue

**Design and frontend:** design-system discovery/preservation, interface architecture, responsive design, accessibility, typography/layout, motion/interaction, visual QA, performance.

**Engineering:** requirements clarification, implementation planning, frontend, backend, API contracts, database/schema/migrations, architecture, refactoring, documentation.

**Quality and security:** test strategy, debugging/root-cause analysis, code review, threat modelling, dependency review, privacy review, regression verification, performance profiling.

**Operations:** Git safety, local environment setup, Docker, build/release checks, observability and incident diagnosis.

Framework-specific skills (React/Next.js, Python/FastAPI, Node/Express, SQL, etc.) should activate only when the Project Map or task evidence identifies relevance.

### 4.4 Design skill requirements

Design skills must instruct the agent to inspect the existing product before changing it; identify and preserve existing design tokens, components, typography, spacing, responsive patterns, and interaction conventions; avoid arbitrary redesign; and evaluate accessibility and responsive behavior.

Visual QA should compare actual rendered output at relevant viewports against explicit acceptance criteria. A model's textual assertion that a page looks good is not visual verification. If screenshot/browser tooling is unavailable, report visual QA as unverified.

### 4.5 Trust and execution

Imported/community skills are not trusted code by default. Inspect package contents, scripts, network access, filesystem effects, and tool requirements before enabling. Never auto-run a skill's scripts merely because its instructions recommend them. Scripts execute only through the normal command policy and approval system. Provide per-skill enable/disable, source visibility, version pinning, and removal.

## 5. Decision D-012 — Hybrid Project Map maintenance

**Status:** Accepted.

Project Maps use incremental updates for responsiveness plus periodic full verification/reconciliation to detect missed filesystem events, stale relationships, parser changes, and index corruption. A full scan is a verification mechanism, not a substitute for incremental operation.

### 5.1 Project Map layers

| Layer | Contents | Preferred evidence |
|---|---|---|
| Repository structure | Directories, files, file types, entry points | Filesystem scan |
| Architecture | Apps, packages, services, boundaries | Config and source inspection |
| Symbols | Functions, classes, methods, signatures, definitions | Language-aware parsers |
| References/dependencies | Imports, calls, symbol references, package dependencies | Parsers and language indexes |
| API contracts | Routes, schemas, request/response types, clients | Framework/schema extraction |
| Data model | Tables, ORM models, migrations, relationships | DB/ORM/migration parsing |
| UI structure | Routes, pages, components, imports, design tokens | Framework-aware source analysis |
| Tests | Test files, test names, observed coverage links | Test discovery and coverage output |
| Runtime | Start/build/test commands, ports, services, env requirements | Manifests and observed run config |
| Project decisions | Architecture choices, constraints, conventions, approved memories | Explicit user/agent decisions with provenance |

Each fact should carry provenance (path, line/symbol or source type), observation time, confidence/evidence class, and freshness. Distinguish statically inferred relationships from runtime-observed facts and user-approved decisions.

### 5.2 Hybrid update lifecycle

- Initial scan builds a baseline map.
- Filesystem watcher events mark affected files and graph neighborhoods dirty.
- Git status/diff provides an additional change signal.
- Incremental parsing refreshes changed files and their inbound/outbound relationships.
- Debounce event bursts and coalesce duplicate updates.
- Periodic full verification reconciles filesystem inventory, hashes, symbols, and relationships.
- If events are missed, parser version changes, or reconciliation finds drift, repair the affected index or rebuild safely.
- Expose map freshness, last successful scan, partial/failed state, parser coverage, and stale regions to the user.

Updates must be idempotent and crash-recoverable. Do not claim the map is current while updates are pending or have failed.

### 5.3 Retrieval and context assembly

Use a hybrid retrieval pipeline:
1. Exact paths, names, symbols, and language-aware references.
2. Dependency/relationship traversal for impact analysis.
3. Lexical search for identifiers and error messages.
4. Semantic retrieval for conceptually related code and documentation.
5. Reranking and diversity/coverage selection under a strict context budget.
6. Source reads to verify the selected evidence before edits.

The structured graph and source files are authoritative for code relationships. Embeddings are a retrieval aid, not proof of a dependency or call edge. Every retrieved fact should be traceable to source evidence. Never assume a symbol search result proves the current contents of a file; reread before editing.

### 5.4 Impact analysis

Before a cross-cutting change, identify likely affected callers, imports, API consumers, schema users, tests, and workstreams. Show uncertainty and missing parser coverage. Use this graph to choose tests and estimate blast radius, not to claim complete impact coverage when language/tool support is partial.

### 5.5 Privacy and local-first operation

Index locally by default. Respect ignored/generated directories and protected paths. Do not upload the full Project Map or source corpus by default. Cloud context should contain only selected, policy-permitted excerpts after privacy filtering. Local-Only must keep indexing, retrieval, and model calls local to the extent supported by the configured stack.

## 6. Engineering Intelligence and task execution

Every meaningful task should be represented as a structured run with:
- User goal and clarified scope.
- Task category and complexity estimate.
- Relevant Project Map evidence.
- Applicable project instructions and skills.
- Ordered work units with dependencies.
- Acceptance criteria and verification commands.
- Risk classification and approval requirements.
- Context, tool, time, retry, and budget limits.
- Current state and durable event history.

The planner may draft a plan, but inspection must validate it against current source. A plan is not evidence that work happened. Completion criteria must be tied to actual successful edits and verification output.

Use specialist roles as bounded workflow stages before introducing autonomous agent swarms. Examples: planner, implementer, reviewer, test/verification. They may use different models or skills, but share a single authoritative task state and permission system. Avoid concurrent write agents on overlapping files unless conflict control is explicit and tested.

## 7. Quality Intelligence and evaluation

Build a local, repeatable benchmark suite before claiming that AUTO, skills, or Project Map improvements increase intelligence.

Measure:
- Task success against explicit acceptance criteria.
- Patch correctness and scope.
- Regression rate.
- Test/build pass rate and test relevance.
- Tool-call validity and unnecessary tool calls.
- Retrieval precision, recall/coverage, and source-grounding.
- Model routing regret versus fixed-model baselines.
- Escalation frequency and escalation success.
- Latency, time-to-first-token, token usage, and cost where available.
- Recovery after provider errors, local-agent disconnects, cancellation, and process interruption.
- Human interventions and user corrections.

Compare AUTO against fixed-model baselines on the same tasks, with repeated runs where practical. Record model IDs/versions, provider, configuration, task fixtures, and environment. External benchmarks such as SWE-bench Verified can inform evaluation, but do not treat one benchmark as a complete measure of real-world usefulness.

## 8. Observability and user experience

For each run, show:
- Current task phase and actual execution state.
- Selected model/provider per model call and whether AUTO escalated.
- Concise reason for routing/escalation.
- Active skills and project instructions.
- Project Map freshness and retrieved source evidence.
- Files inspected/changed and reviewable diffs.
- Commands, approval state, exit codes, and test output.
- Remaining limits, skipped checks, and unverified claims.

Do not fabricate token cost, latency, provider identity, progress percentages, test success, map freshness, or visual QA. Unknown values must be labelled unknown/unavailable.

## 9. Delivery sequence and gates

This architecture is a target, not a mandate to delay a usable v0.1 release. Complete the existing v0.1 reliability and owner-release gates first. Then deliver the intelligence program incrementally:

**I-1 — Routing correctness and telemetry**
- Validate model registry IDs/capabilities against live provider metadata.
- Separate provider availability from user-enabled providers.
- Preserve hard privacy/provider/budget/capability filters.
- Add task categories and transparent per-call routing traces.
- Establish fixed-model baselines and routing tests.
- Exit: no unconfigured provider can be selected; AUTO decisions are explainable and measurable.

**I-2 — Skill runtime (in progress; runtime v0 delivered)**
- [x] Define initial package metadata parsing, discovery roots, provenance fields, and bounded SKILL.md loading.
- [x] Add authenticated project-level enable/disable API and Project Details controls.
- [x] Add deterministic task/description matching, progressive instruction loading, and a four-skill/context-size bound.
- [x] Keep skill instructions lower-priority and untrusted; preserve existing tool approval boundaries; never auto-execute scripts.
- [x] Add backend discovery/activation/prompt-injection tests and API ownership/settings-preservation tests.
- [x] Load task-relevant Markdown references progressively from selected skills, with path containment and strict per-file/per-run byte limits.
- [x] Add global user-level enablement, hash-bound review decisions, and rejected-skill activation blocking.
- [x] Add bounded ZIP import/update with provenance and per-run skill ID/source telemetry in Studio.
- [x] Add a deterministic activation benchmark fixture covering positive intents and unrelated negative tasks.
- [ ] Expand the benchmark with anonymized real task samples and improve matching based on measured production false positives.
- Exit: relevant skills load deterministically; untrusted scripts cannot bypass tool policy.

**I-3 — Project Map reliability**
- Expand incremental indexing to additional language/config/schema types based on demand.
- Add watcher-driven invalidation and periodic reconciliation.
- Add provenance, freshness, parser coverage, and failure recovery.
- Exit: map changes are idempotent, stale state is visible, and reconciliation detects missed updates.

**I-4 — Graph-aware retrieval and impact analysis**
- Add reference/dependency edges, API/data/UI relationships, and hybrid lexical/semantic retrieval.
- Add evidence-grounded context assembly and impact-based test selection.
- Exit: retrieval and impact quality are benchmarked against source-grounded fixtures.

**I-5 — Adaptive escalation and quality evaluation**
- Implement evidence-based escalation and recovery budgets.
- Add reviewer/verification stages only for tasks where measured benefit justifies cost.
- Compare AUTO with fixed-model baselines and publish limitations.
- Exit: measurable improvement in task success or cost/latency trade-off without privacy or reliability regressions.

**I-6 — Advanced coordination**
- Consider parallel specialist agents only after single-agent task state, file conflict control, cancellation, and auditability are robust.
- Exit: multi-agent execution demonstrates measurable benefit and preserves the same permission and recovery guarantees.

## 10. Existing implementation baseline — verified source observations (2026-12-01)

The following is a narrow source inspection, not a full test or runtime audit:

- Provider registry currently stores model ID/provider/LiteLLM ID, context window, tool/streaming/vision flags, hand-entered coding/reasoning scores, speed tier, cost fields, and optional API base.
- The inspected standard planner and engineering-loop calls use QUALITY routing; Local-Only selects LOCAL_ONLY. The inspected quality sorting uses static coding/reasoning scores. Adaptive task-aware escalation is therefore a target capability, not established by these files.
- The engineering loop now supports a separate selected-skill instruction block. Forge runtime v0 discovers metadata from project-local, Forge-bundled, and user-shared `.agents/skills` roots, persists per-project enabled IDs, selects by deterministic task/description matching, and loads a bounded number of `SKILL.md` bodies only for matching tasks. Skill content is marked untrusted and cloud-redacted. Reference-file loading, global preferences, hash-bound review/rejection, bounded ZIP import/update, and per-run skill ID/source telemetry are implemented. Browser E2E and larger real-task relevance benchmarks remain incomplete.
- Project settings support project instructions, shared memory, and Full Stack frontend/backend workstream configuration.
- Project map refresh currently calls repository architecture inspection and local symbol indexing. The inspected indexer stores file hashes and symbols in SQLite and searches symbols by name. It walks Python and TypeScript/JavaScript files. This is a useful foundation, not yet the full graph described above.
- Project map currently persists root path, source-file count, folders, entry points, test locations, languages, frameworks, symbol stats, and scan time.
- Current local Git status already contains user/agent modifications. Preserve all existing changes; do not reset, clean, stash, commit, push, or overwrite them.

Re-inspect current source and Git diffs before each implementation phase. The baseline above can become stale.

## 11. Reference patterns

These sources inform design patterns; they do not dictate that FORGE must adopt another product's implementation:

- OpenAI Codex customization: persistent project guidance, reusable skills, progressive disclosure, and scoped repository/user skills — https://learn.chatgpt.com/docs/customization/overview
- Anthropic Claude Code customization patterns: rules, skills, hooks, subagents, and system-prompt additions — https://claude.com/resources/articles/steering-claude-code-skills-hooks-rules-subagents-and-more
- LiteLLM router strategies and sub-routers: hard filtering before selection; cost/latency/usage strategies; complexity and adaptive routing concepts — https://docs.litellm.ai/docs/router/learn/strategies
- LiteLLM routing concepts and reliability: candidate filtering, retries, fallbacks, cooldowns — https://docs.litellm.ai/docs/router/learn/concepts and https://docs.litellm.ai/docs/router/learn/reliability
- OpenAI SWE-bench Verified: an example of a human-validated software engineering benchmark — https://openai.com/index/introducing-swe-bench-verified/

