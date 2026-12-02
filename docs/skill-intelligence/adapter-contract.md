# Agent Adapter Contract

**Status:** Implemented

## Interface

Every agent adapter inherits from `SkillAdapter` (`skill_intelligence.adapters.base`):

```python
class SkillAdapter:
    agent_id: str
    display_name: str

    def detect(self) -> AgentDetection: ...
    def get_capabilities(self) -> AgentCapabilities: ...
    def list_installations(self) -> list[DetectedInstallation]: ...
    def validate_destination(self, path: Path) -> ValidationResult: ...
    def plan_install(self, skill_id: str, version: SkillVersion, force_adopt: bool = False) -> InstallPlan: ...
    def install(self, plan: InstallPlan, backup_dir: Path) -> InstallationResult: ...
    def verify_installation(self, installation: Installation) -> VerificationResult: ...
    def plan_update(self, installation: Installation, version: SkillVersion) -> InstallPlan: ...
    def rollback(self, installation: Installation) -> RollbackResult: ...
```

## Supported Adapters & Observed Windows Conventions

| Adapter | `agent_id` | Default Global Root | Notes |
|---|---|---|---|
| **Claude Code** | `claude` | `~/.claude/skills` | Preserves existing symlinks/junctions; distinguishes managed vs unmanaged copies |
| **Antigravity** | `antigravity` | `~/.gemini/config/skills` | Distinct from native Gemini CLI root |
| **Gemini CLI** | `gemini_cli` | `~/.gemini/skills` | Native Gemini CLI root (independent of Antigravity) |
| **Codex** | `codex` | `~/.codex/skills` | Ignores `.system` internal folder safely |
| **Forge Runtime** | `forge` | `~/.forge/skill-intelligence/library` + `~/.agents/skills` | Shared canonical runtime root compatible with `apps/api/app/skills/runtime.py` |

## Ownership Semantics

- **`managed`**: Created and maintained by Skill Intelligence (contains `.forge-skill-managed.json` ownership marker with `skill_id`, `sha256`, `installed_at`). Safe to update and roll back via managed plans.
- **`adopted`**: Pre-existing copy explicitly adopted into management by the user after hashing and snapshotting a backup.
- **`unmanaged`**: Pre-existing user copy or symlink/junction with no ownership marker. **Never modified or overwritten automatically.** Plans targeting an unmanaged destination report `conflict="unmanaged_exists"` and refuse destructive overwrite.

## Failure Isolation

Each adapter executes independently inside multi-agent operations (`sync`, `verify`, `list_installations`). Exceptions in one adapter are captured in `OperationLog` and per-agent results without aborting sibling adapters.
