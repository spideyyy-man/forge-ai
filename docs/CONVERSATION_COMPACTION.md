# Conversation Memory and Semantic Compaction

## Purpose

Forge now carries useful context between separate user turns in the same conversation. Previously, each engineering run was seeded primarily with the newest prompt, so older decisions and constraints could disappear from the model's working context.

## Runtime behaviour

- Every new run loads the conversation's prior messages and injects the saved summary plus a bounded recent history excerpt.
- The selected model's advertised context window drives the history budget. If routing can fall back across several models, Forge budgets for the smallest advertised candidate window; an unknown model uses a conservative 32K window.
- The history budget reserves capacity for the current task, repository context, system instructions, and output. The history allocation is capped at 20% of the model window and 7,000 tokens.
- The verbatim recent tail scales with model size: 4 messages for windows up to 16K, 6 for windows up to 32K, and 8 for larger windows. Oversized turns are excerpted with explicit truncation markers.
- After the final response event is delivered, the workflow performs background compaction for the next turn.
- Forge compacts older messages when at least 4 newly uncovered messages are available and either the message-count trigger (14) or a context-scaled token threshold is reached.
- The summarisation request merges the previous summary with only the newly uncovered older messages.
- The summary has six sections: active goal, constraints, decisions, completed work, open items, and important references.
- Compaction uses the configured provider routing and honours LOCAL_ONLY. In LOCAL_ONLY mode, only discovered Ollama candidates are eligible.
- If no model is available or the response is invalid, Forge keeps the previous summary and supplies a bounded excerpt of older history. The next run can retry compaction.
- Historical messages are treated as untrusted reference data. The current user request takes precedence.

## Durability and safety

- Original messages are never deleted, edited, or replaced.
- A single conversation_contexts row stores the current versioned summary, the last covered message ID, count of covered messages, and a source hash.
- Incremental compaction prevents repeatedly summarising already-covered history.
- Credentials are redacted before historical messages are sent to a summarisation provider or re-injected into the agent prompt.
- The summarisation call has no tools and cannot execute actions.
- Invalid summaries are rejected; the covered-message cursor advances only after a validated summary is committed.
- This is prompt-context compaction, not message archival or database retention. The full transcript remains available through the existing messages API.

## Task-aware repository retrieval

- The initial repository context is ranked against the current task instead of dumping a generic snapshot.
- Forge inventories a bounded number of workspace files, then scores source/configuration/documentation files using task-term matches in paths and file contents.
- Relevant excerpts include workspace-relative paths and line numbers. README and project manifests receive a small baseline priority.
- Dependency/build output, VCS metadata, caches, hidden directories, oversized files, and files outside the resolved workspace are excluded.
- The retrieval scan is bounded by file-count and byte limits. The final evidence pack has a model-specific token budget that reserves room for the task, project instructions/memory/skills, conversation history, system instructions, and model output.
- This evidence pack is not an exhaustive code view. The agent must use its read_file/search_text tools to inspect authoritative full files before editing.
- Planner and coding stages receive the same ranked evidence pack; the coding stage can request more source on demand.

## Context budget policy

| Setting | Policy |
|---|---:|
| Default window when no model metadata exists | 128,000 tokens |
| Unknown model among routing candidates | 32,000-token conservative assumption |
| Recent verbatim tail | 4 / 6 / 8 messages by model window |
| History allocation | Up to 20% of window, capped at 7,000 tokens |
| Output + system reserve | At least 1,024 tokens or 18% of window |
| Minimum newly uncovered messages | 4 |
| Message-count trigger | 14 prior messages |
| Estimated-token trigger | 10% of model window, bounded to 1,200–10,000 tokens |
| Summary transcript input cap | 32,000 characters, further reduced by budget |

The estimate is tokenizer-independent and intentionally conservative. Provider metadata is not a guarantee that every request will fit; the budget protects space for non-history prompt content and output.

## Migration

Apply the new Alembic revision 20261204_01 after 20261203_07 to create the conversation_contexts table.

## Verification boundary

Automated tests cover incremental compaction, persistence, immutable raw messages, invalid-summary handling, current-prompt de-duplication, task-ranked retrieval, token-budget enforcement, and dependency/sensitive-file exclusions. Live summarisation against each configured provider remains a deployment smoke-test item.

### Symbol-aware repository evidence

For Python, repository retrieval parses source with the standard-library AST and
surfaces task-matching classes, functions, async functions, and imports with
line ranges. For JavaScript and TypeScript, bounded declaration/import patterns
identify exported or locally declared classes, functions, arrow-function
bindings, types, and imports. Symbol matches boost the containing file's rank
and are included alongside the existing lexical excerpts.

This is deterministic and dependency-free: Python uses ast; JavaScript and
TypeScript use conservative declaration patterns rather than a full compiler
parser. Unsupported languages retain lexical retrieval. Symbol excerpts are
bounded and are evidence pointers, not proof of complete control flow; agents
must inspect full files and call sites with workspace tools before editing.

### Cross-file symbol relationships

The retrieval pack also builds bounded, best-effort links between relevant
definitions and other scanned source files. It resolves Python imports against
the scanned workspace and relative JavaScript/TypeScript imports against common
source extensions and index files. When a relevant definition is found, it
reports matching import statements and cross-file call sites with source line
references.

This is a navigation aid, not a compiler-grade dependency graph. Dynamic imports,
package aliases, complex Python namespace/package resolution, re-exports,
reflection, generated code, and ambiguous same-name symbols may be missed or
produce approximate links. Agents must verify each edge in the authoritative
source before changing code. Relationship scanning uses the same bounded file
inventory and the final context pack remains subject to its token budget.

### Change-impact evidence

Task-aware repository context now adds a bounded change-impact estimate for
task-matching definitions. It identifies direct importers, call sites, outgoing
imports/dependencies, and test files that statically import or call the target.
The report includes paths and line numbers so the agent can inspect those files
before editing and choose targeted regression tests.

This is not a guarantee that all affected code or tests have been found. Dynamic
dispatch, aliases, dependency injection, reflection, generated code, framework
wiring, and indirect behavior can escape static detection. A missing test link
does not mean a change is safe; agents must search for additional tests and run
the relevant suites before declaring a change complete.

### Risk-weighted change impact

Each task-matching target now receives a deterministic heuristic risk label and
an estimated blast radius. Auth/security, API boundaries, data/schema, execution
runtime, provider routing, and shared contracts receive a criticality boost.
Direct production callers, importers, and outgoing dependency fan-out increase
the score; directly linked tests are reported as validation coverage, not as a
risk discount. Critical/high targets include a review-before-edit instruction.

The report surfaces the number of linked files, direct production callsites,
importers, validation gaps, and priority test files. When no direct tests are
found, Forge is told to locate or add focused unit and integration tests rather
than infer safety. The score is a ranking heuristic, not a probability or a
complete blast-radius calculation; static analysis can miss dynamic dispatch,
aliases, dependency injection, framework wiring, and indirect effects.
