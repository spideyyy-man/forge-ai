# Forge AI — Unified Assistant & Intelligence Layer

**Status:** Architecture proposal based on live source inspection (2026-12-05).
**Scope:** Shared context, preset expertise, ordinary chat, agent execution, and request-path performance.
**Implementation status:** Design only; this document does not claim the target architecture is implemented.

## 1. Product direction

Forge should be a model-independent intelligence and execution environment. A connected model supplies language/reasoning capability; Forge supplies the operating context that makes it useful in a chosen domain:

- trusted operating rules and instruction hierarchy;
- user, workspace, project, and conversation context;
- selectable expertise profiles and progressively loaded skills;
- relevant files, memories, and other evidence;
- capability-aware model routing;
- optional tools and bounded execution;
- verification and transparent reporting.

The same intelligence layer must serve ordinary chat and specialist workflows. A normal chat request must not be forced through the coding planner, repository inspection, or tool loop.

## 2. Current architecture — source observations

The following were confirmed by inspecting the current working tree. They are source observations, not a complete runtime or browser audit.

| Area | Existing implementation | Current gap |
|---|---|---|
| Conversation API | Conversations and messages are persisted; user messages dispatch `run_agent_workflow` | Every user message currently enters the engineering graph |
| Execution | LangGraph planner → inspection → coding → verification → repair | No separate first-class plain-chat execution path |
| Project guidance | `project_settings.py` normalizes project instructions, shared memory, and frontend/backend workstreams | Project context is assembled inside the conversation workflow |
| Skills | `skills/runtime.py` discovers, matches, and progressively loads explicitly enabled skills | Skill selection is task-oriented and injected by the engineering workflow |
| Repository context | `agents/context.py` builds bounded lexical/symbol/relationship/impact evidence | Repository retrieval is not a generic context provider |
| Conversation memory | `ConversationContext` stores a versioned summary and coverage cursor | Compaction is wired to the engineering workflow |
| User settings | `User.settings` is JSON and already stores global skill preferences | No typed, versioned user instruction/profile contract |
| Project memory | Project settings hold structured memory; JARVIS bridge is also queried | Multiple memory sources have no single manifest/precedence contract |
| Model access | `ModelRouter` supports streaming, provider filtering, retries, and fallback | Routing is called from workflow-specific code; task profile/capability policy is not a shared request object |
| UI | Agent Studio is the primary conversation surface | Product framing and request lifecycle are agent-first, not general assistant chat |

Important existing pieces to preserve: provider privacy/allowlist checks, approval policy, local-agent filesystem authority, durable execution supervision, source-grounded repository retrieval, secret redaction, and raw-message preservation.

## 3. Target architecture

Separate **intelligence preparation** from **execution mode**.

```text
User message
    |
Conversation / Request Normalizer
    |
Profile + Mode Resolver
    |
Shared Context Engine
    |-- trusted Forge core rules
    |-- selected expertise profile
    |-- user preferences / approved user memory
    |-- workspace context
    |-- project instructions / approved project memory
    |-- conversation summary + recent turns
    |-- selected skills and references
    |-- task-specific evidence (optional)
    |
Context Budgeter + Privacy Filter + Context Manifest
    |
Model Capability / Provider Router
    |
Execution Mode
    |-- Chat: respond, stream, persist
    |-- Agent: plan, tools, approvals, verify, recover
    |-- Research: retrieval/search tools under policy
    |
Response + telemetry + eligible memory proposals
```

The Context Engine must not execute tools, choose a provider, or mutate project memory. The execution mode must not independently rebuild its own competing instruction hierarchy.

### 3.1 Shared context contract

Create a typed internal contract (names illustrative):

- `ContextRequest`: user ID, conversation ID, optional project/workspace ID, mode, profile ID, task text, requested capabilities, privacy mode, selected model, and context budget.
- `ContextBundle`: ordered message blocks plus a manifest of included sources, source versions/hashes, trust level, token/character estimates, truncation decisions, and warnings.
- `ContextSource`: source ID/type/scope, content, provenance, trust class, freshness, priority, and sensitivity classification.

The manifest is for debugging and transparency; do not expose secrets or sensitive source content in telemetry.

### 3.2 Scope and sharing boundaries

| Scope | Shared across | Examples | Isolation rule |
|---|---|---|---|
| Forge core | All users and requests | Safety, truthfulness, tool rules | Application-owned, immutable at runtime |
| Profile | Requests selecting that profile | Software engineer, tutor, analyst | Versioned; cannot override core policy |
| User | One user, across their conversations | Response preferences, explicitly approved facts | Never visible to another user |
| Workspace | Conversations using the workspace | Workspace conventions and active root | Only after ownership validation |
| Project | Conversations attached to that project | Architecture decisions, API contracts, constraints | Project ownership and privacy enforced |
| Conversation | One conversation | Summary, recent messages, pinned facts | Never automatically shared with sibling conversations |
| Task/runtime | One execution generation | Current plan, tool outputs, approvals, test results | Never reused as durable memory without review |

Sharing is explicit. Project memory can be shared among that project's conversations; conversation summaries cannot. User preferences may apply globally to that user's conversations. A project switch must not leak the previous project's context.

### 3.3 Instruction precedence and trust

1. Forge-owned safety, privacy, and execution-security rules.
2. User-selected operating mode and explicit policy.
3. Selected, versioned expertise profile.
4. User preferences and approved user memory.
5. Project/workspace instructions and approved project memory.
6. Selected skill instructions (reviewed or untrusted status retained).
7. Conversation/task context and retrieved evidence.

This is a precedence order, not a rule to concatenate everything blindly. Retrieved files, conversation text, tool output, imported skills, and web content remain data/reference unless a trusted application policy explicitly promotes them. Lower layers cannot grant tools, bypass approval, change privacy mode, or override higher layers.

### 3.4 Expertise profiles

A profile is a reusable operating configuration, not model fine-tuning. Initial built-ins:

- General Assistant
- Software Engineer
- Research Analyst
- Data Scientist
- Security Engineer
- Business Strategist
- Tutor / Learning Coach

Each profile should define: stable ID and version, purpose, system guidance, preferred response behaviour, relevant skill IDs, context-source policy, required model capabilities, available tool groups, risk/approval defaults, and evaluation fixtures.

Built-ins are maintained by Forge. User-created profiles are scoped to their owner. Project-level profile selection may override the user's default for that project, but never safety/privacy/approval rules. Profiles should be data-driven and inspectable; do not hardcode a different prompt pipeline for every profile.

### 3.5 Execution modes

- **Chat:** ordinary multi-turn assistant. No repository planner, workspace inspection, or write tools by default. It may use attachments and explicitly enabled read-only integrations. It still uses shared context, model routing, streaming, persistence, and conversation compaction.
- **Agent:** existing bounded engineering graph. Uses the same context bundle, then invokes planning, tool dispatch, approvals, verification, and recovery.
- **Research:** a future mode for source gathering and synthesis. It uses the shared context and a constrained research tool policy, not the coding tool loop.

Mode must be explicit and persisted per conversation/request. Do not overload `agent_type` or infer autonomy from a profile name.

## 4. Performance architecture

Optimize measurable latency and quality, not merely reduce prompt length.

1. **Parallel context retrieval:** fetch independent user, project, conversation, and profile sources concurrently after authorization and scope resolution.
2. **Cache stable layers:** cache profile metadata/instructions, project settings snapshots, skill catalog metadata, and repository index metadata using version/hash-based invalidation. Never cache secrets or conversation-private content in a cross-user cache.
3. **Incremental context:** reuse conversation summaries and only process messages beyond the summary cursor; preserve recent turns verbatim.
4. **Progressive retrieval:** load skill metadata first, skill bodies only when selected, references only when relevant, and repository excerpts only for tasks that need repository evidence.
5. **Token-aware budgeting:** budget by actual model context window; reserve output and tool-result capacity; allocate by source priority; record what was omitted.
6. **Avoid redundant discovery:** reuse eligible model metadata within a short, invalidatable cache while rechecking user credentials, privacy, and provider allowlists for each request.
7. **Stable prompt prefix:** put stable Forge/profile instructions before dynamic project and conversation content to improve provider prompt caching where supported.
8. **Streaming:** start streaming as soon as context and routing are ready; do not wait for optional memory writes or post-response compaction.
9. **Measure:** time-to-first-token, context-build duration by source, model latency, tokens, cache hit rate, retrieval cost, tool latency, and total request duration.

No cache may bypass current ownership, provider enablement, privacy mode, skill rejection, or approval policy.

## 5. Delivery plan

### Phase 0 — Architecture and compatibility (this document)
- Confirm current sources and preserve the in-progress working tree.
- Define the shared context contract, trust hierarchy, scopes, and mode boundaries.
- Identify migration and backwards-compatibility requirements.

### Phase 1 — Context Engine v1
- Add typed context request/bundle/source contracts.
- Move context assembly out of `conversations.py` into a dedicated service.
- Add provider adapters for Forge core, profile, user settings, project settings/memory, conversation summary/recent turns, skills, and optional repository evidence.
- Keep the existing engineering graph behaviour unchanged by feeding it the resulting bundle.
- Add manifest, source precedence, privacy, scope-isolation, budget, and caching tests.

### Phase 2 — Plain Chat mode
- Add an explicit persisted conversation mode and migration.
- Implement a chat execution path using the same Context Engine and ModelRouter, with streaming and durable message persistence.
- Do not expose coding tools in Chat mode by default.
- Add chat-specific cancellation, failure, retry, and reconnect tests.
- Add a first-class Chat UI while preserving Agent Studio for agentic work.

### Phase 3 — Profiles
- Add a built-in profile registry and user/project selection.
- Add profile management and preview UI.
- Load profile guidance through the same Context Engine.
- Add profile isolation and prompt-injection precedence tests.

### Phase 4 — Performance
- Instrument baseline request latency.
- Add bounded/versioned caches and parallel source loading.
- Optimize based on measured bottlenecks; keep cache invalidation and privacy tests.
- Benchmark cold and warm requests with identical fixtures.

### Phase 5 — Evaluation and expansion
- Compare the same model with no profile, General Assistant, and specialist profiles.
- Measure task success, factual/source grounding, tool correctness, latency, token usage, and user correction rate.
- Add research and additional specialist modes only after the shared path is stable.

## 6. First implementation boundary

The first code phase should introduce the Context Engine without changing the user-visible execution behaviour. It should initially be a refactor with parity tests: same engineering request, same eligible sources, same privacy filtering, same skills, same repository evidence, same conversation summary, and same model/provider constraints.

Do not combine the first context refactor with a UI redesign, database-wide memory migration, vector database rollout, autonomous profile generation, or agent swarm work. Those would multiply risk before the common foundation is proven.

## 7. Context Engine v1 implementation checkpoint (2026-12-05)

The first backend refactor is now present in source:

- `apps/api/app/agents/context_engine.py` defines typed `ContextSource` and `ContextBundle` contracts.
- `prepare_agent_context` composes the existing project instructions/memory, reviewed skill runtime, bounded repository evidence, and bounded conversation summary/recent turns.
- The context manifest records source ID, scope, trust class, availability, character count, and optional non-sensitive identifiers; it deliberately does not contain source content.
- `conversations.py` delegates context preparation to the service and continues populating the legacy LangGraph state fields to preserve the existing planner/coder behaviour.
- Post-response compaction is exposed as a deferred callback so it remains after the final response rather than blocking first-token latency.
- The service does not grant tools, change approval policy, choose providers, or bypass Local-Only restrictions.

**Still incomplete:** Forge core rules and user preference/profile instructions are not yet first-class Context Engine sources; Chat and Research execution modes do not exist; no versioned context cache or latency instrumentation has been added. Project/user/conversation scope isolation still needs dedicated authorization tests beyond the existing project ownership and skill tests. Treat this as Context Engine v1 foundation, not the full target architecture.

## 8. Acceptance gates

- Chat and Agent receive the same trusted core/profile/user/project context when their scope and settings match.
- Chat does not invoke the engineering graph or receive write-capable tools by default.
- Project A context cannot appear in Project B or an unscoped conversation.
- User A context cannot appear in User B requests.
- Conversation-private memory never leaks into another conversation.
- Imported/retrieved content cannot override Forge rules or grant tool permissions.
- Local-Only never sends context to cloud providers, including optional retrieval/compaction.
- The context manifest identifies included, omitted, stale, and unavailable sources.
- Cold/warm latency and token usage are measured; performance claims require benchmark evidence.
- Existing engineering workflow regression tests remain green.
