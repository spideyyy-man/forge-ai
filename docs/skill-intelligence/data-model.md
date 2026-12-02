# Global Skill Intelligence — Data Model

**Status:** Implemented (SQLite schema v1, repeatable migrations)

## Logical Entities & Tables

| Entity | Table | Primary Key | Key Columns |
|---|---|---|---|
| **Skill** | `skills` | `skill_id` (slug) | `name`, `description`, `category`, `latest_version`, `latest_sha256`, `trust_status`, `source_type`, `source_location`, `license`, `compatibility_json`, `required_tools_json`, `created_at`, `updated_at` |
| **SkillVersion** | `skill_versions` | `version_id` (UUID) | `skill_id`, `declared_version`, `revision`, `sha256` (unique per skill), `source_commit`, `source_id`, `storage_path`, `file_count`, `total_bytes`, `has_scripts`, `license`, `metadata_json`, `created_at` |
| **Source** | `sources` | `source_id` (UUID) | `source_type` (`local`, `git`, `skills_sh`, `forge_zip`, `marketplace`), `name`, `location`, `last_synced_at`, `metadata_json`, `created_at` |
| **SecurityReview** | `security_reviews` | `review_id` (UUID) | `skill_id`, `version_sha256`, `trust_status` (`unreviewed`, `reviewed`, `rejected`, `stale_review`, `blocked`), `severity` (`clean`, `low`, `medium`, `high`, `critical`), `findings_json`, `script_inventory_json`, `report_path`, `reviewer`, `notes`, `created_at` |
| **Agent** | `agents` | `agent_id` | `display_name`, `detected`, `root_path`, `capabilities_json`, `last_checked_at` |
| **Installation** | `installations` | `installation_id` (UUID) | `skill_id`, `agent_id`, `destination_path`, `ownership` (`managed`, `adopted`, `unmanaged`), `installed_version`, `installed_sha256`, `is_symlink`, `backup_path`, `verified`, `status`, `installed_at`, `updated_at` |
| **Collection** | `collections` | `collection_id` (slug) | `name`, `description`, `scope` (`global`, `project`, `agent`), `skill_ids_json`, `metadata_json`, `created_at`, `updated_at` |
| **Recommendation** | `recommendations` | `recommendation_id` (UUID) | `project_id`, `task_text`, `skill_id`, `outcome` (`recommend`, `already_installed`, `duplicate`, `not_relevant`, `incompatible`, `review_required`, `insufficient_evidence`), `score`, `reasons_json`, `created_at` |
| **Evaluation** | `evaluations` | `evaluation_id` (UUID) | `skill_id`, `version_sha256`, `model`, `provider`, `fixture_name`, `status`, `metrics_json`, `limitations_json`, `sample_size`, `created_at`, `completed_at` |
| **EvaluationCase** | `evaluation_cases` | `case_id` (UUID) | `evaluation_id`, `variant` (`baseline`, `with_skill`, `alternative`), `task_prompt`, `success`, `patch_correct`, `regression`, `tool_calls_valid`, `activation_precision`, `activation_recall`, `context_bytes`, `latency_ms`, `token_count`, `human_interventions`, `details_json` |
| **UpdateCheck** | `update_checks` | `check_id` (UUID) | `skill_id`, `installed_sha256`, `latest_sha256`, `installed_version`, `latest_version`, `update_available`, `changed_files_json`, `compatibility_changed`, `review_invalidated`, `checked_at` |
| **OperationLog** | `operation_logs` | `log_id` (UUID) | `operation`, `actor`, `skill_id`, `agent_id`, `status`, `summary`, `details_json`, `created_at` |

## Invariants

1. **Immutability:** `(skill_id, sha256)` is unique in `skill_versions`; modifying a package creates a new version row and immutable directory under `versions/<skill_id>/<sha256[:16]>/`.
2. **Separation of Identity Fields:** `declared_version`, `source_commit`, `sha256`, `installed_version`, and `latest_version` are stored as separate columns; missing values remain `NULL` / `"unknown"` — never fabricated.
3. **Hash-Bound Trust:** A `reviewed` decision applies only when `security_reviews.version_sha256 == skill.latest_sha256`; otherwise effective trust status transitions to `stale_review`.
