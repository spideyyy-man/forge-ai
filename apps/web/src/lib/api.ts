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
  ProjectHistoryResponse,
} from "@/types";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";

class ApiClient {
  private getAuthHeader(): Record<string, string> {
    if (typeof window === "undefined") return {};
    const token = localStorage.getItem("forge_access_token");
    return token ? { Authorization: `Bearer ${token}` } : {};
  }

  private async request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
    const url = `${API_BASE_URL}${endpoint}`;
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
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
      throw new Error(errorMessage);
    }

    if (response.status === 204) {
      return {} as T;
    }

    return response.json();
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

  // Devices
  async getDevices(): Promise<Device[]> {
    return this.request("/devices/");
  }

  async getDevice(id: string): Promise<Device> {
    return this.request(`/devices/${id}`);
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

  // Providers
  async getProviders(): Promise<ProviderAccount[]> {
    return this.request("/providers/");
  }

  async createProvider(data: {
    provider_type: string;
    display_name: string;
    api_key?: string;
    base_url?: string;
  }): Promise<ProviderAccount> {
    return this.request("/providers/", {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  async updateProvider(
    id: string,
    data: { display_name?: string; api_key?: string; base_url?: string; is_enabled?: boolean }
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

  async resumeConversation(conversationId: string): Promise<{ status: string; conversation_id: string }> {
    return this.request(`/conversations/${conversationId}/resume`, { method: "POST" });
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
}

export const api = new ApiClient();
