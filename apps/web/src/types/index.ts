export interface User {
  id: string;
  email: string;
  username: string;
  is_active: boolean;
  is_verified: boolean;
  created_at: string;
  updated_at?: string | null;
}

export type DeviceType = "WINDOWS" | "MACOS" | "LINUX";
export type DeviceStatus = "PENDING" | "ACTIVE" | "DISCONNECTED" | "REVOKED";

export interface TransportReconciliationItem {
  id: string;
  device_id: string;
  device_name: string;
  message_id: string;
  message_type: string;
  direction: "INBOUND" | "OUTBOUND";
  status: "UNCERTAIN";
  replay_safe: boolean;
  attempts: number;
  last_sent_at?: string | null;
  created_at: string;
}

export interface TransportReconciliationResponse {
  total: number;
  items: TransportReconciliationItem[];
  policy: string;
}

export interface Device {
  id: string;
  user_id: string;
  name: string;
  device_type: DeviceType;
  status: DeviceStatus;
  pairing_code?: string | null;
  last_seen_at?: string | null;
  agent_version?: string | null;
  os_info?: Record<string, any> | null;
  created_at: string;
  updated_at?: string | null;
  // Live: agent currently holds an open WebSocket (overlaid by the API, not stored).
  is_connected?: boolean;
}

export interface RunEvent {
  seq: number;
  type: string; // "tool_call" | "tool_result" | ...
  tool_call_id?: string;
  tool?: string;
  ok?: boolean;
  target?: string;
  skill_ids?: string[];
  sources?: string[];
}

export type RunStatus = "RUNNING" | "COMPLETED" | "CANCELLED" | "FAILED" | null;

export interface ExecutionEventRecord {
  sequence: number;
  message_id: string;
  type: string;
  tool?: string;
  tool_call_id?: string;
  ok?: boolean;
  target?: string;
  checkpoint_id?: string;
  skill_ids?: string[];
  sources?: string[];
  occurred_at?: string | null;
}

export interface ExecutionEventPage {
  conversation_id: string;
  execution_id: string | null;
  execution_status: string | null;
  last_sequence: number;
  events: ExecutionEventRecord[];
  next_after_sequence: number;
  has_more: boolean;
  cursor_reset?: boolean;
}

export interface PendingApprovalRecord {
  approval_id: string;
  conversation_id: string;
  proposal: Record<string, any>;
}

export interface RunRecoveryAssessment {
  execution_id: string;
  execution_status: string;
  resume_safety?: string | null;
  ambiguous_in_flight_tool_call: boolean;
  last_checkpoint_id?: string | null;
  interrupted_at?: string | null;
  workflow_phase?: string | null;
}

export interface RunRecord {
  conversation_id?: string;
  status: RunStatus;
  events: RunEvent[];
  modified_files: string[];
  executed_commands: any[];
  verification_passed?: boolean | null;
  resume_available?: boolean;
  error?: string | null;
  final_text?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  pending_approval?: PendingApprovalRecord | null;
  checkpoint_id?: string | null;
  recovery_assessment?: RunRecoveryAssessment | null;
}

export interface SymbolHit {
  name: string;
  kind: string;
  file_path: string;
  line: number;
  signature?: string;
}

export interface IndexStats {
  files: number;
  symbols: number;
  total_lines: number;
  languages: { language: string; files: number }[];
  symbol_kinds: { kind: string; count: number }[];
}

export interface IndexStatus {
  connected: boolean;
  workspace_path?: string | null;
  stats?: IndexStats | null;
  error?: string;
}

export type ApprovalMode = "auto" | "approve";

export interface ApprovalPolicyResponse {
  modes: Record<string, ApprovalMode>;
  classes: string[];
  defaults: Record<string, ApprovalMode>;
}

export interface Workspace {
  id: string;
  device_id: string;
  user_id: string;
  name: string;
  root_path: string;
  is_active: boolean;
  settings?: Record<string, any> | null;
  created_at: string;
  updated_at?: string | null;
}

export type PrivacyMode = "CLOUD_ASSISTED" | "LOCAL_ONLY" | "CONFIGURABLE";
export type ProjectStatus = "ACTIVE" | "ARCHIVED" | "INDEXING";

export interface SkillCatalogItem {
  skill_id: string;
  name: string;
  description: string;
  version?: string | null;
  license?: string | null;
  source: string;
  trust_status: string;
  sha256: string;
  enabled: boolean;
  globally_enabled?: boolean;
  review_decision?: string | null;
}

export interface SkillCatalogResponse {
  skills: SkillCatalogItem[];
  enabled_skill_ids: string[];
  global_enabled_skill_ids?: string[];
  is_site_owner?: boolean;
  activation: string;
  max_active_per_task: number;
}

export interface Project {
  id: string;
  workspace_id: string;
  user_id: string;
  name: string;
  description?: string | null;
  root_path: string;
  detected_languages?: string[] | null;
  detected_frameworks?: string[] | null;
  privacy_mode: PrivacyMode;
  status: ProjectStatus;
  last_indexed_at?: string | null;
  settings?: Record<string, any> | null;
  created_at: string;
  updated_at?: string | null;
}

export interface ProviderAccount {
  id: string;
  user_id: string;
  provider_type: string;
  display_name: string;
  has_api_key: boolean;
  key_hint?: string | null;
  base_url?: string | null;
  is_enabled: boolean;
  is_validated: boolean;
  last_validated_at?: string | null;
  settings?: Record<string, any> | null;
  created_at: string;
  updated_at?: string | null;
}

export interface AvailableModelOption {
  model_id: string;
  litellm_id: string;
  provider: string;
  provider_label: string;
}

export interface ModelEntry {
  id: string;
  provider_id: string;
  model_id_str: string;
  display_name: string;
  context_window?: number | null;
  supports_tools: boolean;
  supports_streaming: boolean;
  supports_structured_output: boolean;
  coding_score?: number | null;
  reasoning_score?: number | null;
  speed_tier?: string | null;
  is_available: boolean;
  cost_per_1k_input?: number | null;
  cost_per_1k_output?: number | null;
}

export interface Conversation {
  id: string;
  user_id: string;
  project_id?: string | null;
  title?: string | null;
  model_id?: string | null;
  agent_type?: string | null;
  work_mode?: "fullstack" | "frontend" | "backend" | null;
  execution_mode?: "CHAT" | "AGENT";
  status: string;
  created_at: string;
  updated_at?: string | null;
}

export interface Message {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system" | "tool";
  content: string;
  model_used?: string | null;
  token_count?: number | null;
  tool_calls?: any[] | null;
  tool_results?: any[] | null;
  created_at: string;
}

export type TaskStatus =
  | "PENDING"
  | "PLANNING"
  | "EXECUTING"
  | "PAUSED"
  | "VERIFYING"
  | "COMPLETED"
  | "FAILED"
  | "CANCELLED";

export type TaskComplexity = "SIMPLE" | "MODERATE" | "COMPLEX" | "CRITICAL";

export interface AgentTask {
  id: string;
  conversation_id: string;
  project_id: string;
  user_id: string;
  description: string;
  status: TaskStatus;
  complexity: TaskComplexity;
  priority: number;
  model_used?: string | null;
  agent_type?: string | null;
  plan?: Record<string, any> | null;
  completed_steps?: any[] | null;
  modified_files?: string[] | null;
  commands_executed?: any[] | null;
  verification_results?: Record<string, any> | null;
  token_usage?: Record<string, any> | null;
  error_info?: Record<string, any> | null;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
  updated_at?: string | null;
}

export interface WSMessage {
  type: string;
  id?: string;
  timestamp?: string;
  correlation_id?: string;
  [key: string]: any;
}

export interface WorkspaceFileEntry {
  name: string;
  type: "file" | "directory" | "unknown";
  size?: number | null;
  modified?: string;
  skipped?: boolean;
  error?: string;
}

export interface WorkspaceListResponse {
  success: boolean;
  path?: string;
  entries?: WorkspaceFileEntry[];
  count?: number;
  error?: string;
}

export interface WorkspaceFileReadResponse {
  success: boolean;
  path?: string;
  content?: string;
  size?: number;
  total_lines?: number;
  encoding?: string;
  error?: string;
}

export interface WorkspaceEditResponse {
  success: boolean;
  path?: string;
  dry_run?: boolean;
  created?: boolean;
  old_content?: string;
  unchanged?: boolean;
  diff?: string;
  additions?: number;
  deletions?: number;
  size?: number;
  error?: string;
}

export interface WorkspaceTerminalResponse {
  success: boolean;
  approval_required?: boolean;
  high_risk?: boolean;
  execution_id?: string;
  cancelled?: boolean;
  command?: string;
  cwd?: string;
  message?: string;
  exit_code?: number;
  stdout?: string;
  stderr?: string;
  truncated?: boolean;
  timed_out?: boolean;
  duration_ms?: number;
  risk_level?: string;
  error?: string;
}

export interface WorkspaceGitStatusResponse {
  success: boolean;
  branch?: string;
  is_dirty?: boolean;
  untracked_files?: string[];
  changed_files?: string[];
  staged_files?: string[];
  error?: string;
}

export interface WorkspaceGitDiffResponse {
  success: boolean;
  diff?: string;
  error?: string;
}

export interface WorkspaceCheckpointResponse {
  success: boolean;
  created?: boolean;
  checkpoint_id?: string;
  hash?: string;
  full_hash?: string;
  message?: string;
  error?: string;
}

export interface WorkspaceRollbackResponse {
  undo_checkpoint_id?: string;
  success: boolean;
  repo_path?: string;
  rolled_back_to?: string;
  removed_files?: string[];
  error?: string;
}

export interface DeviceFolderEntry {
  name: string;
  path: string;
}

export interface DeviceFoldersResponse {
  device_id: string;
  current_path: string | null;
  approved_workspaces: string[];
  folders: DeviceFolderEntry[];
}

export interface DeviceFolderCreateResponse {
  success: boolean;
  path: string;
  children_created: string[];
}

export type WorkstreamStatus = "unconfigured" | "configured" | "validated" | "missing_folder" | "failed";

export interface WorkstreamConfig {
  relative_path: string;
  install_command: string;
  dev_command: string;
  build_command: string;
  test_command: string;
  role_instructions: string;
  status?: WorkstreamStatus;
}

export interface FullStackConfig {
  frontend: WorkstreamConfig;
  backend: WorkstreamConfig;
}

export interface ProjectMemory {
  architecture_decisions: string;
  api_contracts: string;
  data_models: string;
  conventions: string;
  constraints: string;
}

export type IndexingState =
  | "queued"
  | "indexing"
  | "ready"
  | "partial"
  | "offline"
  | "failed"
  | "retrying";

export interface RepositoryMap {
  root_path: string;
  total_source_files: number;
  folders: string[];
  entry_points: string[];
  test_locations: string[];
  languages: { language: string; file_count: number }[];
  frameworks: string[];
  symbol_stats?: IndexStats | null;
  scanned_at?: string;
}

export interface GitCommitEntry {
  hash: string;
  full_hash?: string;
  author?: string;
  date?: string;
  message: string;
}

export interface ForgeCheckpointEntry {
  checkpoint_id: string;
  hash: string;
  full_hash?: string;
  message: string;
  created_at?: string | null;
  branch?: string | null;
}

export interface ProjectHistoryResponse {
  connected: boolean;
  is_git_repo: boolean;
  git_commits: GitCommitEntry[];
  forge_checkpoints: ForgeCheckpointEntry[];
  error?: string | null;
}

// ── Global Skill Intelligence Ecosystem (/api/v1/*) ──────────────────────────

export type SkillTrustStatus = "unreviewed" | "reviewed" | "rejected" | "stale_review" | "blocked";
export type SkillOwnership = "managed" | "adopted" | "unmanaged";
export type SkillSeverity = "clean" | "info" | "low" | "medium" | "high" | "critical";
export type SkillRecommendationOutcome =
  | "recommend"
  | "already_installed"
  | "duplicate"
  | "not_relevant"
  | "incompatible"
  | "review_required"
  | "insufficient_evidence";

export interface SkillIntelInstallationSummary {
  installation_id: string;
  agent_id: string;
  ownership: SkillOwnership;
  installed_sha256?: string | null;
  verified: boolean;
  status: string;
}

export interface SkillIntelSkill {
  skill_id: string;
  name: string;
  description: string;
  category: string;
  latest_version?: string | null;
  latest_sha256?: string | null;
  trust_status: SkillTrustStatus;
  source_type: string;
  source_location: string;
  license: string;
  compatibility: string[];
  required_tools: string[];
  created_at: string;
  updated_at: string;
  installations?: SkillIntelInstallationSummary[];
}

export interface SkillIntelVersion {
  version_id: string;
  skill_id: string;
  sha256: string;
  revision: number;
  declared_version?: string | null;
  source_commit?: string | null;
  source_id?: string | null;
  storage_path?: string | null;
  file_count: number;
  total_bytes: number;
  has_scripts: boolean;
  license: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface SkillIntelFinding {
  code: string;
  severity: SkillSeverity;
  message: string;
  path?: string | null;
  line?: number | null;
}

export interface SkillIntelSecurityReview {
  review_id: string;
  skill_id: string;
  version_sha256: string;
  trust_status: SkillTrustStatus;
  severity: SkillSeverity;
  findings: SkillIntelFinding[];
  script_inventory: string[];
  dependencies: string[];
  network_references: string[];
  report_path?: string | null;
  reviewer: string;
  notes: string;
  created_at: string;
}

export interface SkillIntelAgent {
  agent_id: string;
  display_name: string;
  detected: boolean;
  root_path: string;
  capabilities: Record<string, unknown>;
  last_checked_at: string;
  installation_counts?: {
    total: number;
    managed: number;
    adopted: number;
    unmanaged: number;
  };
}

export interface SkillIntelInstallation {
  installation_id: string;
  skill_id: string;
  agent_id: string;
  destination_path: string;
  ownership: SkillOwnership;
  installed_version?: string | null;
  installed_sha256?: string | null;
  is_symlink: boolean;
  backup_path?: string | null;
  verified: boolean;
  status: string;
  installed_at: string;
  updated_at: string;
}

export interface SkillIntelInstallPlan {
  skill_id: string;
  version_sha256: string;
  declared_version?: string | null;
  agent_id: string;
  destination_path: string;
  source_storage_path: string;
  ownership: SkillOwnership;
  action: "install" | "update" | "adopt" | "skip" | "blocked";
  conflict?: string | null;
  existing_files: string[];
  backup_required: boolean;
  intended_changes: string[];
  warnings: string[];
}

export interface SkillIntelUpdateCheck {
  check_id: string;
  skill_id: string;
  installed_sha256?: string | null;
  latest_sha256?: string | null;
  installed_version?: string | null;
  latest_version?: string | null;
  update_available: boolean;
  changed_files: string[];
  compatibility_changed: boolean;
  review_invalidated: boolean;
  checked_at: string;
}

export interface SkillIntelRecommendation {
  recommendation_id: string;
  skill_id: string;
  outcome: SkillRecommendationOutcome;
  score: number;
  reasons: string[];
  project_id?: string | null;
  task_text?: string | null;
  created_at: string;
}

export interface SkillIntelEvaluationCase {
  case_id: string;
  evaluation_id: string;
  variant: "baseline" | "with_skill" | "alternative";
  task_prompt: string;
  success: boolean;
  patch_correct: boolean;
  regression: boolean;
  tool_calls_valid: boolean;
  activation_precision: number;
  activation_recall: number;
  context_bytes: number;
  latency_ms: number;
  token_count: number;
  human_interventions: number;
  details: Record<string, unknown>;
}

export interface SkillIntelEvaluationVariantMetrics {
  cases: number;
  task_success_rate: number;
  patch_correctness_rate: number;
  regression_rate: number;
  tool_call_validity_rate: number;
  activation_precision: number;
  activation_recall: number;
  avg_context_bytes: number;
  avg_latency_ms: number;
  avg_token_estimate: number;
  avg_human_interventions: number;
  skill_id?: string;
  missing_observations?: number;
  avg_tokens?: number;
  tokens_measured_by_provider?: boolean;
  cost_usd?: number | null;
  measured?: Record<string, unknown>;
  heuristic_estimates?: Record<string, unknown>;
}

export interface SkillIntelEvaluation {
  evaluation_id: string;
  skill_id: string;
  version_sha256: string;
  model: string;
  provider: string;
  fixture_name: string;
  status: string;
  sample_size: number;
  metrics: {
    evaluation_mode?: "deterministic_static" | "live_ollama" | "live_byok" | string;
    baseline?: SkillIntelEvaluationVariantMetrics;
    with_skill?: SkillIntelEvaluationVariantMetrics;
    alternative?: SkillIntelEvaluationVariantMetrics;
    delta?: {
      task_success_rate: number;
      patch_correctness_rate: number;
      regression_rate: number;
      context_bytes_overhead: number;
      token_estimate_overhead: number;
      latency_ms_delta?: number;
    };
  };
  limitations: string[];
  cases: SkillIntelEvaluationCase[];
  created_at: string;
  completed_at?: string | null;
}

export interface SkillIntelCollection {
  collection_id: string;
  name: string;
  description: string;
  scope: "global" | "project" | "agent";
  skill_ids: string[];
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface SkillIntelOperationLog {
  log_id: string;
  operation: string;
  actor: string;
  status: string;
  summary: string;
  skill_id?: string | null;
  agent_id?: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface SkillIntelCrossRootDivergentItem {
  skill_id: string;
  scope?: string;
  copy_count: number;
  unique_hashes: number;
  divergent: boolean;
  unmanaged_count?: number;
  agent_copy_count?: number;
  source_only_copy_count?: number;
  recommendation: string;
  copies?: Array<{
    copy_id: string;
    source_location: string;
    agent_id?: string | null;
    copy_path: string;
    sha256?: string | null;
    ownership: string;
    is_symlink?: boolean;
  }>;
}

export interface SkillIntelDivergenceSummary {
  duplicated_count: number;
  divergent_count: number;
  divergent: Array<{
    skill_id: string;
    copy_count: number;
    unique_hashes: number;
    divergent: boolean;
    recommendation: string;
    copies: Array<{
      installation_id: string;
      agent_id: string;
      destination_path: string;
      ownership: string;
      installed_sha256?: string | null;
    }>;
  }>;
  logical_skills_count?: number;
  immutable_versions_count?: number;
  multi_version_skills_count?: number;
  agent_installations_count?: number;
  unmanaged_installations_count?: number;
  source_root_copies_count?: number;
  agent_duplicated_count?: number;
  agent_divergent_count?: number;
  cross_root_duplicated_count?: number;
  cross_root_divergent_count?: number;
  cross_root_divergent?: SkillIntelCrossRootDivergentItem[];
}

export interface SkillIntelOverview {
  home: string;
  supported_adapters: string[];
  total_skills: number;
  total_versions: number;
  total_installations: number;
  trust_breakdown: Record<SkillTrustStatus, number>;
  ownership_breakdown: Record<SkillOwnership, number>;
  agents_detected: number;
  agents_total: number;
  agents: Array<{
    agent_id: string;
    display_name: string;
    detected: boolean;
    root_path: string;
  }>;
  duplicated_skills: number;
  divergent_skills: number;
  agent_divergent_skills?: number;
  cross_root_duplicated_skills?: number;
  cross_root_divergent_skills?: number;
  multi_version_skills?: number;
  source_root_copies?: number;
  updates_available: number;
  security_reviews_count: number;
  evaluations_count: number;
  sources_count: number;
  collections_count: number;
  recent_operations: SkillIntelOperationLog[];
}

export interface SkillIntelInspectResponse {
  skill: SkillIntelSkill;
  versions: SkillIntelVersion[];
  security_reviews: SkillIntelSecurityReview[];
  installations: SkillIntelInstallation[];
  evaluations: SkillIntelEvaluation[];
  latest_update_check?: SkillIntelUpdateCheck | null;
  skill_md_preview?: string | null;
}

export interface SkillIntelSearchResult {
  skill_id: string;
  name: string;
  description?: string;
  category?: string;
  source_type: string;
  source_location: string;
  latest_version?: string | null;
  latest_sha256?: string | null;
  trust_status: SkillTrustStatus;
  license?: string;
  installed_locally: boolean;
  installed_agents?: string[];
  package_ref?: string | null;
  repository?: string;
  installs_hint?: string;
}

export interface UsageTotals {
  calls: number;
  failures: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
  unpriced_calls: number;
  estimated_calls: number;
}

/** What a provider says is left of today's free requests; model is null when all free models share one count. */
export interface FreeRequests {
  model: string | null;
  limit: number;
  remaining: number;
  resets_at: string;
}

export interface UsageLimits {
  providers: { id: string; provider: string; name: string; calls_today: number; free_requests: FreeRequests[] }[];
  requests_per_task: number | null;
}

export interface UsageSummary {
  days: number;
  total: UsageTotals;
  providers: (UsageTotals & { provider: string; status: string })[];
  daily: (UsageTotals & { date: string })[];
  tasks: (UsageTotals & { conversation_id: string; title: string })[];
  switches: { at: string; provider: string; model: string; reason: string | null }[];
}
