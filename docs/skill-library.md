# Forge Curated Design & UX Skill Pack

**Status:** Installed in developer-agent workspaces. Forge runtime v0 is implemented for authenticated project-level discovery, explicit enablement, task matching, progressive `SKILL.md` loading, and bounded prompt injection. Task-relevant Markdown reference retrieval is now implemented with strict path containment and per-run size limits. Global user preferences, richer telemetry, and community import management remain planned.

## Sources and provenance

The five imported skills come from the MIT-licensed repository [wondelai/skills](https://github.com/wondelai/skills). The upstream checkout is preserved at:

`D:\spideyy\AI Engineering Ecosystem\repositories\wondelai-skills`

| Skill | Upstream version | Purpose | Use when |
|---|---:|---|---|
| `refactoring-ui` | 1.5.1 | Visual hierarchy, spacing, typography, color, depth, layout | Building or polishing web interfaces and design systems |
| `ux-heuristics` | 1.6.0 | Krug principles, Nielsen heuristics, usability scoring, accessibility and dark-pattern review | Auditing navigation, forms, labels, flows, and usability |
| `hooked-ux` | 1.5.1 | Trigger → Action → Variable Reward → Investment, habit-loop evaluation | Explicitly designing or reviewing retention and engagement mechanics |
| `ios-hig-design` | source version in skill metadata | Apple platform conventions, safe areas, Dynamic Type, native controls, accessibility | Native iOS/iPadOS experiences; do not apply iOS conventions to ordinary web UI |
| `design-sprint` | 1.4.0 | Five-day Map → Sketch → Decide → Prototype → Test process | Validating a high-risk product question with real target users before production build |
| `frontend-design` | existing local version | Existing frontend design workflow | General frontend design tasks; preserved without replacement |

The upstream MIT license is included in each imported skill folder as `LICENSE.txt`. Skill reference folders were retained. No upstream scripts or install hooks were executed.

## Installation locations

### User-wide shared skills

- `C:\Users\GOD\.agents\skills\`

### Agent-specific global skills

- Claude Code: `C:\Users\GOD\.claude\skills\`
- Gemini CLI / Antigravity: `C:\Users\GOD\.gemini\config\skills\`

### Forge repository-local skills

- Universal agent discovery: `.agents/skills/`
- Claude Code discovery: `.claude/skills/`

The five imported skills are present in all five locations. The pre-existing `frontend-design` skill was copied into Forge's two repository-local skill roots; its existing user-wide copies were left untouched.

## Selection and ethical guardrails

Use the smallest relevant set for the task; do not load every skill on every request.

1. **Discover the product before changing it.** Inspect current routes, components, tokens, typography, spacing, responsive behavior, accessibility, and established interaction patterns.
2. **Separate visual craft from usability.** Use `refactoring-ui` for visual hierarchy and consistency; use `ux-heuristics` for task clarity, navigation, feedback, error recovery, and accessibility.
3. **Treat heuristics as diagnostic tools, not laws.** Verify with the actual product context and user evidence. Do not mechanically apply arbitrary scoring targets or fixed item-count rules.
4. **Keep engagement ethical.** `hooked-ux` may be used to understand habit loops, but never to create coercive notifications, deceptive streaks, addictive variable rewards, forced continuity, or difficult cancellation. User benefit, informed choice, and easy exit take priority.
5. **Respect platform boundaries.** Apply `ios-hig-design` only to native Apple-platform experiences or when a cross-platform product explicitly needs iOS behavior.
6. **Validate before building when uncertainty is high.** Use `design-sprint` only when a meaningful decision, Decider, team commitment, prototype, and access to representative users exist. Do not pretend a sprint has been user-tested if no users participated.
7. **Preserve the product's existing design system.** Do not redesign unrelated screens or replace existing components just because a skill suggests a different aesthetic.
8. **Be honest about QA.** A checklist or model review is not visual verification. Report screenshots, browser checks, accessibility tests, and real-user testing only when actually performed.

## Forge runtime v0 — implemented; browser E2E pending

The backend skill runtime currently:

1. Discovers valid `SKILL.md` packages from project-local `.agents/skills`, Forge's repository `.agents/skills`, and the process user's `~/.agents/skills`, `~/.claude/skills`, and `~/.gemini/config/skills`, plus optional `FORGE_SKILL_ROOTS` directories. Discovery is bounded to 1,000 valid packages.
2. Reads bounded frontmatter metadata for discovery; it does not read every skill body during catalog listing.
3. Exposes authenticated `GET /api/skills/?project_id=...` and `PUT /api/skills/projects/{project_id}` endpoints. Project ownership is checked before listing or changing enablement.
4. Persists explicitly enabled IDs in `project.settings.skill_runtime.enabled_skill_ids`, preserving other project settings.
5. Selects only enabled skills whose quoted activation phrases or relevant skill/description terms match the current task. At most four skills and 48 KiB of instruction content are loaded per run; each `SKILL.md` is individually capped.
6. Injects selected content into separate, lower-priority untrusted-guidance sections in both the planner prompt and engineering-loop system message. Cloud-assisted runs pass it through the existing secret-redaction function; Local-Only runs do not send it to a cloud model.
7. Never executes skill scripts. Path containment checks prevent a skill folder or entrypoint from escaping its configured root.

The Project Details page now provides a searchable catalogue and project-level enable/disable controls. Enablement is explicit; skills are not automatically active just because they exist on disk.

**Current limits:** selection is deterministic keyword/phrase matching, not a learned relevance model. Forge loads up to three task-relevant `references/*.md` files per activated skill, with 12 KiB per file, 24 KiB total reference content per run, and the existing 48 KiB combined skill-context cap. Paths must remain inside the selected skill package; traversal and symlink escapes are rejected. Global user preferences, hash-bound review/reject decisions, ZIP import/update controls, and per-run active-skill telemetry are now implemented. Imported packages are private to the user, size/path constrained, and never executed. There is still no isolated script execution sandbox because scripts are not supported by this runtime. Skill content remains untrusted guidance and cannot override Forge's approval, privacy, or filesystem-scope rules. These gaps remain in I-2.

## Global preferences, review, and community imports

- Global enablement is stored in the authenticated user's settings and applies across projects; project enablement remains independently available.
- Review decisions are bound to the discovered `SKILL.md` SHA-256. If the entrypoint changes, the prior review no longer counts and the skill returns to untrusted.
- Rejected skills are blocked from activation even if enabled globally or in a project. Rejection can be cleared from Project Details.
- ZIP import is limited to 2 MiB compressed, 1 MiB uncompressed, 64 entries, and a restricted Markdown/metadata file allowlist. Only root `SKILL.md` and bounded `references/*.md` are supported; executable files, unsafe paths, and symlinks are rejected.
- Imports install under the authenticated user's private `~/.forge/skills/<user-id>` directory. Replacement is explicit and staged before swapping; an updated hash invalidates prior review.
- Run telemetry records at most four skill IDs and source labels. It never records instruction bodies.

## Maintenance

- Keep upstream originals and imported copies traceable.
- Review upstream changes before updating; never blindly sync over local modifications.
- Preserve the source license and provenance when adapting a skill.
- Treat community skills as untrusted instructions. Inspect scripts and external side effects before enabling any future executable assets.


## Vercel Skills CLI and discovery pack (2026-12-01)

The official `vercel-labs/skills` CLI was used to install and discover skills. `find-skills` is available globally to Antigravity CLI, Claude Code, Gemini CLI, and Codex through their shared/global skill locations. The installer uses copies to avoid disturbing existing symlink/junction-based libraries.

Additional global skills installed from search results:

| Skill | Source | Discovery signal | Security assessment |
|---|---|---:|---|
| `vercel-react-best-practices` | `vercel-labs/agent-skills` | 949K installs at search time | Gen Safe, Socket 0 alerts, Snyk Low |
| `web-design-guidelines` | `vercel-labs/agent-skills` | 928K installs at search time | Gen Safe, Socket 0 alerts, Snyk Low |
| `playwright-best-practices` | `currents-dev/playwright-best-practices-skill` | 114K installs at search time | Gen Safe, Socket 0 alerts, Snyk Low |
| `agent-browser` | `vercel-labs/agent-browser` | 1.7M installs at search time | Gen Safe, Socket 0 alerts, Snyk Medium |
| `llm-security` | `semgrep/skills` | 1.9K installs at search time | Gen Safe, Socket 0 alerts, Snyk Medium |

Searches also covered backend/FastAPI, database/PostgreSQL/SQLite, UI/UX/accessibility, browser testing, and agentic AI/RAG. No low-signal FastAPI or database package was installed merely to fill a category. Existing curated `frontend-design`, `ux-heuristics`, and related UX packages were preserved rather than overwritten.

The CLI reported successful installs to the global shared library and Antigravity/Claude destinations. The `find-skills` package itself received Gen Safe, Socket 0 alerts, Snyk Medium Risk. Forge's runtime already discovers `~/.agents/skills`, `~/.claude/skills`, and `~/.gemini/config/skills`; it now also discovers the native Gemini CLI `~/.gemini/skills` root. Imported community skill content remains untrusted in Forge until explicitly reviewed; skill scripts are never executed by Forge.

`agent-browser` and `llm-security` received Snyk Medium Risk signals despite Gen Safe and zero Socket alerts. Their SKILL.md files were inspected; do not automatically execute setup commands or treat their instructions as privileged policy. The `agent-browser` npm CLI/browser binary has not been installed as part of this skill-only installation.


### Forge runtime verification for this install

- Forge runtime discovery returned all six newly installed IDs from the user-shared library.
- Real loading checks passed for `llm-security` on a prompt-injection task, `vercel-react-best-practices` on a React async/waterfall task, and `playwright-best-practices` on a Playwright E2E task.
- The Playwright `SKILL.md` is 26,609 bytes; the runtime loaded it successfully under the new 32 KiB per-skill cap.
- Progressive disclosure now supports task-relevant Markdown paths in nested skill directories, including `rules/` and `core/`, whether referenced by Markdown link or inline-code path. Traversal, hidden paths, symlinks, deep paths, non-Markdown files, and oversized references remain rejected.
- Final focused Forge skill suite: **19 passed, 2 skipped**.
