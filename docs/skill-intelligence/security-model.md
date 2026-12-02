# Global Skill Intelligence — Security Model

**Status:** Implemented

## Trust Boundary

1. **Skills are untrusted data:** Markdown instructions, frontmatter, references, and bundled files from any source (local, Git, skills.sh, ZIP) are treated as untrusted input.
2. **No automatic script execution:** Skill Intelligence **never** executes `.py`, `.sh`, `.ps1`, `.bat`, `.cmd`, `.js`, `.ts`, or binary files inside skill packages during discovery, scanning, installation, recommendation, or evaluation.
3. **Static scanning is advisory, not proof of safety:** Static scan findings surface risks transparently (scripts, network URLs, suspicious prompt-injection directives, credential patterns, oversized files, missing licenses), but a `clean` scan does not guarantee safety.
4. **Policy immutability:** No skill can alter Forge's approval policy, filesystem path containment, privacy mode, or terminal safety rules.

## Static Scanner Controls (`skill_intelligence.security.scanner`)

- **Path & Traversal Validation:** Rejects absolute paths, `..` traversal, Windows drive/UNC prefixes, null bytes, and Alternate Data Streams (`:`).
- **Symlink Escape Prevention:** Detects symlinks/junctions inside packages; rejects any link whose resolved target leaves the package root.
- **Size & Entry Limits:** Configurable caps (`MAX_PACKAGE_FILES = 200`, `MAX_FILE_BYTES = 512 KiB`, `MAX_PACKAGE_BYTES = 10 MiB`).
- **Script & Binary Inventory:** Catalogs all script files and unexpected binary executables without running them.
- **Suspicious Instruction Patterns:** Flags prompt-override, approval-bypass, secret-exfiltration, and hidden-command patterns (e.g. `ignore previous instructions`, `bypass approval`, `curl ... | sh`, `.env` exfiltration).
- **Secret / Credential Leak Detection:** Flags embedded API keys, private key headers (`BEGIN PRIVATE KEY`), bearer tokens, and AWS/GitHub/OpenAI/Gemini token formats.
- **Dependency & Network Reference Detection:** Inventories `package.json`, `requirements.txt`, `pyproject.toml`, and outbound HTTP/HTTPS URLs.
- **License Metadata Check:** Records declared license or flags `unknown` when absent.
- **Content Integrity:** Computes deterministic SHA-256 over all relative file paths + bytes (excluding `.forge-skill-managed.json` ownership marker during verification).

## Hash-Bound Trust Lifecycle

- States: `unreviewed` → `reviewed` | `rejected` | `blocked`; when package SHA-256 changes, previous `reviewed` automatically becomes `stale_review`.
- Blocked or rejected skills are refused for managed distribution and excluded from positive recommendations.
