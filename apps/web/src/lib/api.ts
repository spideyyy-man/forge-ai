import {
  User,
  Device,
  Workspace,
  Project,
  ProviderAccount,
  ModelEntry,
  Conversation,
  Message,
  AgentTask,
  RunRecord,
  ExecutionEventPage,
  ApprovalPolicyResponse,
  IndexStatus,
  IndexStats,
  SymbolHit,
  WorkspaceListResponse,
  WorkspaceFileReadResponse,
  WorkspaceEditResponse,
  WorkspaceTerminalResponse,
  WorkspaceGitStatusResponse,
  WorkspaceGitDiffResponse,
  WorkspaceCheckpointResponse,
  WorkspaceRollbackResponse,
  DeviceFoldersResponse,
  DeviceFolderCreateResponse,
  TransportReconciliationResponse,
  ProjectHistoryResponse,
  SkillCatalogResponse,
  SkillIntelOverview,
  SkillIntelSkill,
  SkillIntelInspectResponse,
  SkillIntelAgent,
  SkillIntelInstallation,
  SkillIntelInstallPlan,
  SkillIntelSecurityReview,
  SkillIntelUpdateCheck,
  SkillIntelRecommendation,
  SkillIntelEvaluation,
  SkillIntelCollection,
  SkillIntelSearchResult,
  SkillIntelDivergenceSummary,
  SkillTrustStatus,
  UsageLimits,
  UsageSummary,
} from "@/types";

import { API_BASE_URL } from "./backend";
import { asUtc } from "./utc";

class ApiClient {
  private getAuthHeader(): Record<string, string> {
    if (typeof window === "undefined") return {};
    const token = localStorage.getItem("forge_access_token");
    return token ? { Authorization: `Bearer ${token}` } : {};
  }

  private async request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
    const url = `${API_BASE_URL}${endpoint}`;
    const headers: Record<string, string> = {
      ...(options.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...this.getAuthHeader(),
      ...((options.headers as Record<string, string>) || {}),
    };

    const response = await fetch(url, {
      ...options,
      headers,
    });

    if (!response.ok) {
      if (response.status === 401 && !endpoint.startsWith("/auth/login") && !endpoint.startsWith("/auth/register")) {
        if (typeof window !== "undefined") {
          window.dispatchEvent(new Event("forge:auth-expired"));
        }
      }
      let errorMessage = `HTTP Error ${response.status}`;
      try {
        const errorData = await response.json();
        errorMessage = errorData.detail || errorData.message || errorMessage;
      } catch {
        // Fallback to response status text
        errorMessage = response.statusText || errorMessage;
      }
      throw Object.assign(new Error(errorMessage), { status: response.status });
    }

    if (response.status === 204) {
      return {} as T;
    }

    return JSON.parse(await response.text(), asUtc);
  }

  // Auth
  async login(credentials: { email: string; password: string }): Promise<{ access_token: string; token_type: string }> {
    return this.request("/auth/login", {
      method: "POST",
      body: JSON.stringify(credentials),
    });
  }

  async register(data: { email: string; username: string; password: string }): Promise<User> {
    return this.request("/auth/register", {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  async getCurrentUser(): Promise<User> {
    return this.request("/auth/me");
  }

  async getUsage(days = 30): Promise<UsageSummary> {
    return this.request(`/usage?days=${days}`);
  }

  async getUsageLimits(): Promise<UsageLimits> {
    return this.request("/usage/limits");
  }

  // Devices
  async getDevices(): Promise<Device[]> {
    return this.request("/devices/");
  }

  async getDevice(id: string): Promise<Device> {
    return this.request(`/devices/${id}`);
  }

  async getTransportReconciliation(): Promise<TransportReconciliationResponse> {
    return this.request("/devices/transport/reconciliation");
  }

  async resolveTransportMessage(
    deviceId: string,
    messageId: string,
    action: "confirm_processed" | "abandon",
  ): Promise<{ message_id: string; resolution: string; resolved_at: string; resent: false }> {
    return this.request(`/devices/${deviceId}/transport/${encodeURIComponent(messageId)}/resolve`, {
      method: "POST",
      body: JSON.stringify({ action }),
    });
  }

  async getApprovedWorkspaces(deviceId: string): Promise<{ device_id: string; approved_workspaces: string[] }> {
    return this.request(`/devices/${deviceId}/workspace-approvals`);
  }

  async inspectWorkspaceFolder(deviceId: string, path: string): Promise<{
    success: boolean;
    path: string;
    already_approved: boolean;
    approved_workspaces: string[];
  }> {
    return this.request(`/devices/${deviceId}/workspace-approvals`, {
      method: "POST",
      body: JSON.stringify({ action: "inspect", path }),
    });
  }

  async updateWorkspaceApproval(
    deviceId: string,
    data: { action: "approve" | "revoke"; path: string; confirmed: true }
  ): Promise<{ success: boolean; path: string; changed: boolean; approved_workspaces: string[] }> {
    return this.request(`/devices/${deviceId}/workspace-approvals`, {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  async registerDevice(data: { name: string; device_type?: string; os_info?: any }): Promise<Device> {
    return this.request("/devices/register", {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  async pairDevice(data: { pairing_code: string; device_id: string }): Promise<{ device_id: string; auth_token: string; status: string }> {
    return this.request("/devices/pair", {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  async revokeDevice(id: string): Promise<void> {
    return this.request(`/devices/${id}`, {
      method: "DELETE",
    });
  }

  // Workspaces
  async getWorkspaces(): Promise<Workspace[]> {
    return this.request("/workspaces/");
  }

  async createWorkspace(data: { device_id: string; name: string; root_path: string }): Promise<Workspace> {
    return this.request("/workspaces/", {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  async activateWorkspace(id: string): Promise<Workspace> {
    return this.request(`/workspaces/${id}/activate`, { method: "POST" });
  }

  async deleteWorkspace(id: string): Promise<void> {
    return this.request(`/workspaces/${id}`, {
      method: "DELETE",
    });
  }

  // Workspace tools (proxied through backend to connected local agent)
  async listWorkspaceFiles(workspaceId: string, path?: string): Promise<WorkspaceListResponse> {
    const qs = path ? `?path=${encodeURIComponent(path)}` : "";
    return this.request(`/workspaces/${workspaceId}/files${qs}`);
  }

  async readWorkspaceFile(workspaceId: string, path: string): Promise<WorkspaceFileReadResponse> {
    return this.request(`/workspaces/${workspaceId}/file?path=${encodeURIComponent(path)}`);
  }

  async editWorkspaceFile(
    workspaceId: string,
    data: { path: string; content: string; dry_run: boolean; approved?: boolean }
  ): Promise<WorkspaceEditResponse> {
    return this.request(`/workspaces/${workspaceId}/edit`, {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  async revertWorkspaceFile(
    workspaceId: string,
    data: { path: string; original_content?: string | null; was_created?: boolean; approved: boolean }
  ): Promise<{ success: boolean; reverted?: boolean; action?: string; error?: string }> {
    return this.request(`/workspaces/${workspaceId}/revert`, {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  async runWorkspaceCommand(
    workspaceId: string,
    data: { command: string; cwd?: string; timeout?: number; approved?: boolean; execution_id?: string },
    signal?: AbortSignal
  ): Promise<WorkspaceTerminalResponse> {
    return this.request(`/workspaces/${workspaceId}/terminal`, {
      method: "POST",
      body: JSON.stringify(data),
      signal,
    });
  }

  async cancelWorkspaceCommand(
    workspaceId: string,
    executionId: string
  ): Promise<{ success: boolean; execution_id: string; cancel_sent: boolean }> {
    return this.request(`/workspaces/${workspaceId}/terminal/cancel`, {
      method: "POST",
      body: JSON.stringify({ execution_id: executionId }),
    });
  }

  async getWorkspaceGitStatus(workspaceId: string): Promise<WorkspaceGitStatusResponse> {
    return this.request(`/workspaces/${workspaceId}/git/status`);
  }

  async getWorkspaceGitDiff(workspaceId: string, staged = false, file?: string): Promise<WorkspaceGitDiffResponse> {
    const params = new URLSearchParams();
    if (staged) params.set("staged", "true");
    if (file) params.set("file", file);
    const qs = params.toString() ? `?${params.toString()}` : "";
    return this.request(`/workspaces/${workspaceId}/git/diff${qs}`);
  }

  async createWorkspaceCheckpoint(workspaceId: string, message?: string): Promise<WorkspaceCheckpointResponse> {
    return this.request(`/workspaces/${workspaceId}/git/checkpoint`, {
      method: "POST",
      body: JSON.stringify({ message }),
    });
  }

  async rollbackWorkspaceCheckpoint(
    workspaceId: string,
    ref: string,
    approved: boolean
  ): Promise<WorkspaceRollbackResponse> {
    return this.request(`/workspaces/${workspaceId}/git/rollback`, {
      method: "POST",
      body: JSON.stringify({ ref, approved }),
    });
  }

  // Device scoped folder discovery & creation
  async listDeviceFolders(deviceId: string, path?: string): Promise<DeviceFoldersResponse> {
    const qs = path ? `?path=${encodeURIComponent(path)}` : "";
    return this.request(`/devices/${deviceId}/folders${qs}`);
  }

  async createDeviceFolder(
    deviceId: string,
    data: { parent_path: string; folder_name: string; confirmed: boolean; children?: string[] }
  ): Promise<DeviceFolderCreateResponse> {
    return this.request(`/devices/${deviceId}/folders`, {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  // Projects
  async getProjects(): Promise<Project[]> {
    return this.request("/projects/");
  }

  async getProject(id: string): Promise<Project> {
    return this.request(`/projects/${id}`);
  }

  async createProject(data: {
    workspace_id: string;
    name: string;
    description?: string;
    root_path: string;
    privacy_mode?: string;
    settings?: Record<string, any>;
  }): Promise<Project> {
    return this.request("/projects/", {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  async updateProject(
    id: string,
    data: { settings?: Record<string, any>; name?: string; description?: string; privacy_mode?: string }
  ): Promise<Project> {
    return this.request(`/projects/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
  }

  async deleteProject(id: string): Promise<void> {
    return this.request(`/projects/${id}`, { method: "DELETE" });
  }

  async refreshProjectMap(id: string): Promise<Project> {
    return this.request(`/projects/${id}/map`, { method: "POST" });
  }

  async getProjectHistory(id: string): Promise<ProjectHistoryResponse> {
    return this.request(`/projects/${id}/history`);
  }

  // Skills
  async getSkills(projectId?: string): Promise<SkillCatalogResponse> {
    return this.request(projectId ? `/skills/?project_id=${encodeURIComponent(projectId)}` : "/skills/");
  }

  async importSkillFolder(skills: { skill_id: string; files: Record<string, string> }[]): Promise<{ imported: string[]; skipped: { skill_id: string; reason: string }[] }> {
    return this.request("/skills/library", { method: "POST", body: JSON.stringify({ skills }) });
  }

  async updateProjectSkills(projectId: string, enabledSkillIds: string[]): Promise<{ enabled_skill_ids: string[]; activation_mode: string }> {
    return this.request(`/skills/projects/${projectId}`, {
      method: "PUT",
      body: JSON.stringify({ enabled_skill_ids: enabledSkillIds }),
    });
  }

  async updateGlobalSkillPreferences(enabledSkillIds: string[]): Promise<{ enabled_skill_ids: string[] }> {
    return this.request("/skills/preferences", { method: "PUT", body: JSON.stringify({ enabled_skill_ids: enabledSkillIds }) });
  }

  async reviewSkill(skillId: string, decision: "reviewed" | "unreviewed" | "rejected", projectId?: string): Promise<{ skill_id: string; decision: string }> {
    const query = projectId ? `?project_id=${encodeURIComponent(projectId)}` : "";
    return this.request(`/skills/trust/${encodeURIComponent(skillId)}${query}`, { method: "PUT", body: JSON.stringify({ decision }) });
  }

  async importSkillArchive(file: File, replaceExisting = false): Promise<{ skill_id: string; name: string; review_required: boolean; updated?: boolean }> {
    const form = new FormData();
    form.append("file", file);
    return this.request(`/skills/imports?replace_existing=${replaceExisting}`, { method: "POST", body: form });
  }

  // Providers
  async getProviders(): Promise<ProviderAccount[]> {
    return this.request("/providers/");
  }

  async createProvider(data: {
    provider_type: string;
    display_name: string;
    api_key?: string;
    base_url?: string;
    settings?: Record<string, unknown>;
  }): Promise<ProviderAccount> {
    return this.request("/providers/", {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  async updateProvider(
    id: string,
    data: { display_name?: string; api_key?: string; base_url?: string; is_enabled?: boolean; settings?: Record<string, unknown> }
  ): Promise<ProviderAccount> {
    return this.request(`/providers/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
  }

  async testProvider(id: string): Promise<{ success: boolean; latency_ms?: number; models_found?: number; error?: string }> {
    return this.request(`/providers/${id}/test`, {
      method: "POST",
    });
  }

  async deleteProvider(id: string): Promise<void> {
    return this.request(`/providers/${id}`, { method: "DELETE" });
  }

  async getProviderModels(id: string): Promise<ModelEntry[]> {
    return this.request(`/providers/${id}/models`);
  }

  async getAvailableModels(): Promise<{ models: import("@/types").AvailableModelOption[] }> {
    return this.request("/providers/available-models");
  }

  // Conversations & Messages
  async getConversations(): Promise<Conversation[]> {
    return this.request("/conversations/");
  }

  async getConversation(conversationId: string): Promise<Conversation> {
    return this.request(`/conversations/${conversationId}`);
  }

  async createConversation(data: {
    project_id?: string;
    title?: string;
    model_id?: string;
    agent_type?: string;
    work_mode?: "fullstack" | "frontend" | "backend";
    execution_mode?: "CHAT" | "AGENT";
  }): Promise<Conversation> {
    return this.request("/conversations/", {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  async getMessages(conversationId: string): Promise<Message[]> {
    return this.request(`/conversations/${conversationId}/messages`);
  }

  async getConversationRun(conversationId: string): Promise<RunRecord> {
    return this.request(`/conversations/${conversationId}/run`);
  }

  async getConversationRunEvents(
    conversationId: string,
    afterSequence = 0,
    limit = 250,
    executionId?: string | null,
  ): Promise<ExecutionEventPage> {
    const query = new URLSearchParams({
      after_sequence: String(afterSequence),
      limit: String(limit),
    });
    if (executionId) query.set("execution_id", executionId);
    return this.request(`/conversations/${conversationId}/run/events?${query.toString()}`);
  }

  async resumeConversation(
    conversationId: string,
    acknowledgeAmbiguousSideEffect = false,
  ): Promise<{ status: string; conversation_id: string }> {
    return this.request(`/conversations/${conversationId}/resume`, {
      method: "POST",
      body: JSON.stringify({
        acknowledge_ambiguous_side_effect: acknowledgeAmbiguousSideEffect,
        audit: window.localStorage.getItem("forge.audit") !== "off",
      }),
    });
  }

  // Code intelligence
  async getIndexStatus(): Promise<IndexStatus> {
    return this.request(`/intelligence/status`);
  }

  async reindexWorkspace(): Promise<IndexStats & { success: boolean }> {
    return this.request(`/intelligence/index`, { method: "POST" });
  }

  async searchSymbols(q: string): Promise<{ results: SymbolHit[] }> {
    return this.request(`/intelligence/search?q=${encodeURIComponent(q)}`);
  }

  // Settings
  async getApprovalPolicy(): Promise<ApprovalPolicyResponse> {
    return this.request(`/settings/approval-policy`);
  }

  async updateApprovalPolicy(modes: Record<string, string>): Promise<ApprovalPolicyResponse> {
    return this.request(`/settings/approval-policy`, {
      method: "PUT",
      body: JSON.stringify({ modes }),
    });
  }

  async sendMessage(
    conversationId: string,
    data: {
      content: string;
      role?: string;
      work_mode?: "fullstack" | "frontend" | "backend";
      model_override?: string;
      agent_mode?: "autonomous" | "review" | "plan_only";
      execution_mode?: "CHAT" | "AGENT";
      audit?: boolean;
    }
  ): Promise<Message> {
    return this.request(`/conversations/${conversationId}/messages`, {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  // Tasks
  async getTasks(statusFilter?: string): Promise<AgentTask[]> {
    const query = statusFilter ? `?status_filter=${encodeURIComponent(statusFilter)}` : "";
    return this.request(`/tasks/${query}`);
  }

  async getTask(id: string): Promise<AgentTask> {
    return this.request(`/tasks/${id}`);
  }

  async pauseTask(id: string): Promise<AgentTask> {
    return this.request(`/tasks/${id}/pause`, { method: "POST" });
  }

  async resumeTask(id: string): Promise<AgentTask> {
    return this.request(`/tasks/${id}/resume`, { method: "POST" });
  }

  async cancelTask(id: string): Promise<AgentTask> {
    return this.request(`/tasks/${id}/cancel`, { method: "POST" });
  }

  // Health
  async checkHealth(): Promise<{ status: string; service: string; version: string }> {
    return this.request("/health");
  }

  // ── Global Skill Intelligence Ecosystem (/api/v1/*) ───────────────────────

  async getSkillIntelOverview(): Promise<SkillIntelOverview> {
    return this.request("/v1/overview");
  }

  async listSkillIntelSkills(params?: {
    search?: string;
    category?: string;
    trust_status?: string;
    source_type?: string;
    agent_id?: string;
    installed_only?: boolean;
    limit?: number;
  }): Promise<{ total: number; skills: SkillIntelSkill[] }> {
    const q = new URLSearchParams();
    if (params?.search) q.set("search", params.search);
    if (params?.category && params.category !== "all") q.set("category", params.category);
    if (params?.trust_status && params.trust_status !== "all") q.set("trust_status", params.trust_status);
    if (params?.source_type && params.source_type !== "all") q.set("source_type", params.source_type);
    if (params?.agent_id && params.agent_id !== "all") q.set("agent_id", params.agent_id);
    if (params?.installed_only) q.set("installed_only", "true");
    if (params?.limit) q.set("limit", String(params.limit));
    const qs = q.toString();
    return this.request(`/v1/skills${qs ? `?${qs}` : ""}`);
  }

  async inspectSkillIntelSkill(skillId: string): Promise<SkillIntelInspectResponse> {
    return this.request(`/v1/skills/${encodeURIComponent(skillId)}`);
  }

  async discoverSkillIntelLocal(payload?: {
    extra_roots?: string[];
    materialize_vault?: boolean;
    run_security_scan?: boolean;
  }): Promise<{
    agents: Array<{ agent_id: string; display_name: string; detected: boolean; root_path: string; installations_found: number }>;
    extra_roots_scanned: number;
    installations_indexed: number;
    extra_skills_indexed: number;
    duplicates: { duplicated_count: number; divergent_count: number };
    errors: Array<{ source: string; path: string; error: string }>;
  }> {
    return this.request("/v1/discovery/scan", {
      method: "POST",
      body: JSON.stringify(payload || {}),
    });
  }

  async searchSkillIntelDiscovery(payload: {
    query: string;
    sources?: Array<"local" | "skills_sh">;
    use_cache?: boolean;
  }): Promise<{
    query: string;
    total: number;
    results: SkillIntelSearchResult[];
    sources: Record<string, { ok: boolean; count: number; cached?: boolean; error?: string | null }>;
  }> {
    return this.request("/v1/discovery/search", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  async importSkillIntelSource(payload: {
    source_type: "local" | "git";
    source_location: string;
    skill_id?: string;
  }): Promise<Record<string, unknown>> {
    return this.request("/v1/skills/import", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  async importSkillIntelZip(file: File, skillId?: string): Promise<Record<string, unknown>> {
    const form = new FormData();
    form.append("file", file);
    if (skillId && skillId.trim()) {
      form.append("skill_id", skillId.trim());
    }
    return this.request("/v1/skills/import/zip", {
      method: "POST",
      body: form,
    });
  }

  async scanSkillIntelSecurity(payload: {
    skill_id?: string;
    package_path?: string;
  }): Promise<{ review: SkillIntelSecurityReview; report: Record<string, unknown> }> {
    return this.request("/v1/security/scan", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  async listSkillIntelSecurityReports(params?: {
    skill_id?: string;
    severity?: string;
  }): Promise<{ total: number; reports: SkillIntelSecurityReview[] }> {
    const q = new URLSearchParams();
    if (params?.skill_id) q.set("skill_id", params.skill_id);
    if (params?.severity && params.severity !== "all") q.set("severity", params.severity);
    const qs = q.toString();
    return this.request(`/v1/security/reports${qs ? `?${qs}` : ""}`);
  }

  async reviewSkillIntelTrust(payload: {
    skill_id: string;
    version_sha256: string;
    decision: Exclude<SkillTrustStatus, "stale_review">;
    notes?: string;
  }): Promise<{ review: SkillIntelSecurityReview }> {
    return this.request("/v1/security/review", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  async listSkillIntelAgents(): Promise<{ agents: SkillIntelAgent[] }> {
    return this.request("/v1/agents");
  }

  async getSkillIntelDivergence(): Promise<SkillIntelDivergenceSummary> {
    return this.request("/v1/divergence");
  }

  async listSkillIntelInstallations(params?: {
    agent_id?: string;
    skill_id?: string;
    ownership?: string;
  }): Promise<{
    total: number;
    installations: SkillIntelInstallation[];
    duplicates: SkillIntelDivergenceSummary;
  }> {
    const q = new URLSearchParams();
    if (params?.agent_id && params.agent_id !== "all") q.set("agent_id", params.agent_id);
    if (params?.skill_id) q.set("skill_id", params.skill_id);
    if (params?.ownership && params.ownership !== "all") q.set("ownership", params.ownership);
    const qs = q.toString();
    return this.request(`/v1/installations${qs ? `?${qs}` : ""}`);
  }

  async planSkillIntelInstall(payload: {
    skill_id: string;
    agent_ids: string[];
    version_sha256?: string;
    adopt_existing?: boolean;
  }): Promise<{ plans: SkillIntelInstallPlan[] }> {
    return this.request("/v1/installations/plan", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  async applySkillIntelInstall(payload: {
    skill_id: string;
    agent_ids: string[];
    version_sha256?: string;
    adopt_existing?: boolean;
    allow_unreviewed?: boolean;
  }): Promise<{
    plans: SkillIntelInstallPlan[];
    results: Array<{
      agent_id: string;
      skill_id: string;
      status: string;
      action?: string;
      conflict?: string;
      message?: string;
      installation?: SkillIntelInstallation;
    }>;
  }> {
    return this.request("/v1/installations/apply", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  async rollbackSkillIntelInstallation(installationId: string): Promise<{
    ok: boolean;
    message: string;
    installation?: SkillIntelInstallation | null;
  }> {
    return this.request("/v1/installations/rollback", {
      method: "POST",
      body: JSON.stringify({ installation_id: installationId }),
    });
  }

  async verifySkillIntelInstallations(agentId?: string): Promise<{
    total: number;
    results: Array<{
      installation_id: string;
      skill_id: string;
      agent_id: string;
      ownership?: string;
      verified: boolean;
      message: string;
    }>;
  }> {
    const qs = agentId ? `?agent_id=${encodeURIComponent(agentId)}` : "";
    return this.request(`/v1/installations/verify${qs}`, { method: "POST" });
  }

  async syncSkillIntelInstallations(payload: {
    agent_ids?: string[];
    dry_run?: boolean;
    allow_unreviewed?: boolean;
  }): Promise<{
    dry_run: boolean;
    checked_installations: number;
    plans: SkillIntelInstallPlan[];
    applied: Array<Record<string, unknown>>;
  }> {
    return this.request("/v1/installations/sync", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  async checkSkillIntelUpdates(skillIds?: string[]): Promise<{
    checked: number;
    updates_available: number;
    updates: SkillIntelUpdateCheck[];
  }> {
    return this.request("/v1/updates/check", {
      method: "POST",
      body: JSON.stringify({ skill_ids: skillIds || null }),
    });
  }

  async listSkillIntelUpdates(onlyAvailable = false): Promise<{
    total: number;
    updates: SkillIntelUpdateCheck[];
    ecosystem_health: {
      stale_reviews: Array<{ skill_id: string; name: string; trust_status: string; latest_sha256?: string | null }>;
      blocked_or_rejected: Array<{ skill_id: string; name: string; trust_status: string }>;
      unverified_or_drifted_count: number;
      duplicates: { duplicated_count: number; divergent_count: number };
      updates_available: SkillIntelUpdateCheck[];
    };
  }> {
    return this.request(`/v1/updates?only_available=${onlyAvailable ? "true" : "false"}`);
  }

  async generateSkillIntelRecommendations(payload: {
    project_id?: string;
    languages?: string[];
    frameworks?: string[];
    dependencies?: string[];
    task_text?: string;
    target_agent?: string;
    limit?: number;
  }): Promise<{
    project_id?: string | null;
    task_text: string;
    target_agent?: string | null;
    signals: string[];
    recommendations: SkillIntelRecommendation[];
    summary: string;
  }> {
    return this.request("/v1/recommendations", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  async listSkillIntelEvaluationFixtures(): Promise<{
    fixtures: Array<{ fixture_name: string; case_count: number; mode?: string }>;
  }> {
    return this.request("/v1/evaluations/fixtures");
  }

  async runSkillIntelEvaluation(payload: {
    skill_id: string;
    version_sha256?: string;
    alternative_skill_id?: string;
    fixture_name?: string;
    custom_prompts?: string[];
    mode?: "deterministic_static" | "live_ollama";
    model?: string;
  }): Promise<{ evaluation: SkillIntelEvaluation }> {
    return this.request("/v1/evaluations", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  async listSkillIntelEvaluations(skillId?: string): Promise<{
    total: number;
    evaluations: SkillIntelEvaluation[];
  }> {
    const qs = skillId ? `?skill_id=${encodeURIComponent(skillId)}` : "";
    return this.request(`/v1/evaluations${qs}`);
  }

  async listSkillIntelCollections(): Promise<{ collections: SkillIntelCollection[] }> {
    return this.request("/v1/collections");
  }

  async createSkillIntelBackup(label = "web"): Promise<{
    backup_path: string;
    files_archived: number;
    size_bytes: number;
    created_at: string;
  }> {
    return this.request("/v1/backups", {
      method: "POST",
      body: JSON.stringify({ label }),
    });
  }
}

export const api = new ApiClient();
