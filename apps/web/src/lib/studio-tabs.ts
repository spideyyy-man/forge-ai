import type { Conversation, ExecutionEventRecord, Message, Project, RunRecord } from "@/types";

export interface AuditResult {
  verdict: "reviewing" | "pass" | "changes_needed" | "unavailable";
  summary: string;
  findings: { file: string; issue: string }[];
  model?: string | null;
  willFix?: boolean;
}

const VERDICTS = ["reviewing", "pass", "changes_needed", "unavailable"];

export function toAudit(event: Record<string, unknown>): AuditResult | null {
  if (!VERDICTS.includes(String(event.verdict))) return null;
  return {
    verdict: event.verdict as AuditResult["verdict"],
    summary: String(event.summary || ""),
    findings: Array.isArray(event.findings) ? (event.findings as AuditResult["findings"]) : [],
    model: typeof event.model === "string" ? event.model : null,
    willFix: Boolean(event.will_fix),
  };
}

export const MAX_STUDIO_TABS = 8;
export const MAX_DRAFT_CHARS = 16_000;
export const STUDIO_TABS_STORAGE_VERSION = 1;
export const STUDIO_TABS_STORAGE_PREFIX = "forge_studio_tabs_v1:";

export type StudioAgentMode = "autonomous" | "review" | "plan_only";
export type StudioExecutionMode = "CHAT" | "AGENT";
export type StudioWorkMode = "fullstack" | "frontend" | "backend";
export type StudioRunStatus = "idle" | "running" | "completed" | "failed" | "cancelled";

export interface StudioChatMsg {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  pending?: boolean;
}

export interface StudioActivityItem {
  id: string;
  label: string;
  tool?: string;
  toolCallId?: string;
  status: "running" | "done" | "error";
}

export interface StudioBatchEditItem {
  path?: string;
  diff?: string;
  additions?: number;
  deletions?: number;
  created?: boolean;
}

export interface StudioProposal {
  kind: "edit" | "batch_edit" | "command" | "commit" | "read";
  tool?: string;
  args?: Record<string, unknown>;
  path?: string;
  diff?: string;
  additions?: number;
  deletions?: number;
  created?: boolean;
  edits?: StudioBatchEditItem[];
  command?: string;
  cwd?: string;
  repo_path?: string;
  message?: string;
  purpose?: string;
}

export interface StudioApproval {
  approval_id: string;
  conversation_id?: string;
  proposal: StudioProposal;
}

export interface StudioTab {
  tabId: string;
  conversationId: string | null;
  title: string;
  projectId: string | null;
  projectName: string | null;
  projectMissing: boolean;
  workMode: StudioWorkMode;
  agentMode: StudioAgentMode;
  executionMode: StudioExecutionMode;
  modelId: string | null;
  draftText: string;
  messages: StudioChatMsg[];
  streamingText: string;
  runStatus: StudioRunStatus;
  activityLog: StudioActivityItem[];
  activityOpen: boolean;
  currentActivity: string | null;
  runRecord: RunRecord | null;
  audit?: AuditResult | null;
  executionId: string | null;
  lastEventSequence: number;
  approval: StudioApproval | null;
  cancelling: boolean;
  error: string | null;
  hydrating: boolean;
  hydrated: boolean;
  lastHydrateRequestId: number;
}

export interface StudioTabsState {
  tabs: StudioTab[];
  activeTabId: string;
  limitWarning: string | null;
}

export interface DraftTabDefaults {
  projectId?: string | null;
  projectName?: string | null;
  workMode?: StudioWorkMode;
  agentMode?: StudioAgentMode;
  executionMode?: StudioExecutionMode;
  modelId?: string | null;
}

export interface PersistedStudioTab {
  tabId: string;
  conversationId: string | null;
  title: string;
  projectId: string | null;
  projectName: string | null;
  workMode: StudioWorkMode;
  agentMode: StudioAgentMode;
  executionMode: StudioExecutionMode;
  modelId: string | null;
  draftText: string;
}

export interface PersistedStudioState {
  version: number;
  activeTabId: string;
  tabs: PersistedStudioTab[];
}

export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

const VALID_WORK_MODES = new Set<StudioWorkMode>(["fullstack", "frontend", "backend"]);
const VALID_AGENT_MODES = new Set<StudioAgentMode>(["autonomous", "review", "plan_only"]);

let tabCounter = 0;

export function generateTabId(): string {
  tabCounter += 1;
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `tab-${crypto.randomUUID()}`;
  }
  return `tab-${Date.now()}-${tabCounter}-${Math.random().toString(36).slice(2, 8)}`;
}

export function sanitizeWorkMode(value: unknown, fallback: StudioWorkMode = "fullstack"): StudioWorkMode {
  if (typeof value === "string") {
    const normalized = value.trim().toLowerCase() as StudioWorkMode;
    if (VALID_WORK_MODES.has(normalized)) return normalized;
  }
  return fallback;
}

export function sanitizeAgentMode(value: unknown, fallback: StudioAgentMode = "autonomous"): StudioAgentMode {
  if (typeof value === "string") {
    const normalized = value.trim().toLowerCase() as StudioAgentMode;
    if (VALID_AGENT_MODES.has(normalized)) return normalized;
  }
  return fallback;
}

export function parseAgentModeFromApi(agentType?: string | null): StudioAgentMode {
  const base = (agentType || "").split(":", 1)[0].trim().toLowerCase();
  if (base === "planner" || base === "plan_only") return "plan_only";
  if (base === "reviewer" || base === "review") return "review";
  return "autonomous";
}

export function agentModeToApiType(mode: StudioAgentMode): string {
  if (mode === "plan_only") return "planner";
  if (mode === "review") return "reviewer";
  return "engineer";
}

export function extractWorkModeFromConversation(conv: Pick<Conversation, "work_mode" | "agent_type">): StudioWorkMode {
  if (conv.work_mode && VALID_WORK_MODES.has(conv.work_mode)) {
    return conv.work_mode;
  }
  const raw = (conv.agent_type || "").trim().toLowerCase();
  if (raw.includes(":")) {
    const suffix = raw.split(":", 2)[1] as StudioWorkMode;
    if (VALID_WORK_MODES.has(suffix)) return suffix;
  }
  return "fullstack";
}

export function formatToolLabel(tool: string, args?: Record<string, unknown>): string {
  const target =
    (typeof args?.path === "string" && args.path) ||
    (typeof args?.command === "string" && args.command) ||
    (typeof args?.query === "string" && args.query) ||
    (typeof args?.repo_path === "string" && args.repo_path) ||
    "";
  const verbs: Record<string, string> = {
    read_file: "Reading",
    list_directory: "Listing",
    search_text: "Searching",
    git_status: "Checking git status",
    git_diff: "Inspecting git diff",
    apply_edit: "Proposing edit to",
    execute_command: "Proposing command",
    git_commit: "Proposing commit",
  };
  return `${verbs[tool] || tool} ${target}`.trim();
}

export function createDraftTab(defaults: DraftTabDefaults = {}, tabId?: string): StudioTab {
  return {
    tabId: tabId || generateTabId(),
    conversationId: null,
    title: "New task",
    projectId: defaults.projectId ?? null,
    projectName: defaults.projectName ?? null,
    projectMissing: false,
    workMode: sanitizeWorkMode(defaults.workMode, "fullstack"),
    agentMode: sanitizeAgentMode(defaults.agentMode, "autonomous"),
    executionMode: defaults.executionMode === "CHAT" ? "CHAT" : "AGENT",
    modelId: defaults.modelId ?? null,
    draftText: "",
    messages: [],
    streamingText: "",
    runStatus: "idle",
    activityLog: [],
    activityOpen: true,
    currentActivity: null,
    runRecord: null,
    executionId: null,
    lastEventSequence: 0,
    approval: null,
    cancelling: false,
    error: null,
    hydrating: false,
    hydrated: true,
    lastHydrateRequestId: 0,
  };
}

export function createConversationTab(
  conv: Conversation,
  projects: Project[] = [],
  tabId?: string
): StudioTab {
  const matchedProject = conv.project_id
    ? projects.find((p) => p.id === conv.project_id) || null
    : null;
  const projectMissing = Boolean(
    conv.project_id &&
      projects.length > 0 &&
      (!matchedProject || matchedProject.status === "ARCHIVED")
  );
  return {
    tabId: tabId || generateTabId(),
    conversationId: conv.id,
    title: (conv.title || "").trim() || "Untitled task",
    projectId: conv.project_id ?? null,
    projectName: matchedProject?.name ?? null,
    projectMissing,
    workMode: extractWorkModeFromConversation(conv),
    agentMode: parseAgentModeFromApi(conv.agent_type),
    executionMode: conv.execution_mode === "CHAT" ? "CHAT" : "AGENT",
    modelId: conv.model_id ?? null,
    draftText: "",
    messages: [],
    streamingText: "",
    runStatus: "idle",
    activityLog: [],
    activityOpen: true,
    currentActivity: null,
    runRecord: null,
    executionId: null,
    lastEventSequence: 0,
    approval: null,
    cancelling: false,
    error: null,
    hydrating: false,
    hydrated: false,
    lastHydrateRequestId: 0,
  };
}

/** Open what another page asked for. A draft is only filled in; the user still sends it. */
export function applyStudioIntent(
  state: StudioTabsState,
  intent: { conversationId?: string; draft?: string; agentMode?: StudioAgentMode; chat?: boolean },
  conversations: Conversation[],
  projects: Project[] = [],
  defaults: DraftTabDefaults = {}
): StudioTabsState {
  if (intent.conversationId) {
    const conversation = conversations.find((item) => item.id === intent.conversationId);
    return conversation ? openConversationTab(state, conversation, projects).state : state;
  }
  // Reuse an untouched draft rather than leaving an empty tab behind.
  const active = getActiveTab(state);
  const opened = !active.conversationId && !active.draftText.trim()
    ? { state, tab: active }
    : openNewDraftTab(state, defaults);
  if (!opened.tab) return opened.state;
  return updateTab(opened.state, opened.tab.tabId, (tab) => ({
    ...tab,
    // The request was made about the current project, whatever a reused draft pointed at.
    projectId: defaults.projectId ?? tab.projectId,
    projectName: defaults.projectName ?? tab.projectName,
    draftText: intent.draft ?? "",
    agentMode: intent.agentMode ?? tab.agentMode,
    executionMode: intent.chat ? "CHAT" : "AGENT",
  }));
}

export function createInitialStudioTabsState(defaults: DraftTabDefaults = {}): StudioTabsState {
  const first = createDraftTab(defaults);
  return {
    tabs: [first],
    activeTabId: first.tabId,
    limitWarning: null,
  };
}

export function getActiveTab(state: StudioTabsState): StudioTab {
  return state.tabs.find((t) => t.tabId === state.activeTabId) || state.tabs[0];
}

export function openNewDraftTab(
  state: StudioTabsState,
  defaults: DraftTabDefaults = {}
): { state: StudioTabsState; tab: StudioTab | null; limitReached: boolean } {
  if (state.tabs.length >= MAX_STUDIO_TABS) {
    return {
      state: {
        ...state,
        limitWarning: `Maximum of ${MAX_STUDIO_TABS} tabs open. Close an open tab before creating a new one.`,
      },
      tab: null,
      limitReached: true,
    };
  }
  const nextTab = createDraftTab(defaults);
  return {
    state: {
      tabs: [...state.tabs, nextTab],
      activeTabId: nextTab.tabId,
      limitWarning: null,
    },
    tab: nextTab,
    limitReached: false,
  };
}

export function openConversationTab(
  state: StudioTabsState,
  conv: Conversation,
  projects: Project[] = []
): { state: StudioTabsState; tab: StudioTab | null; reused: boolean; limitReached: boolean } {
  const existing = state.tabs.find((t) => t.conversationId === conv.id);
  if (existing) {
    const matchedProject = conv.project_id
      ? projects.find((p) => p.id === conv.project_id) || null
      : null;
    const updatedTab: StudioTab = {
      ...existing,
      title: (conv.title || "").trim() || existing.title,
      projectId: conv.project_id ?? existing.projectId,
      projectName: matchedProject?.name ?? existing.projectName,
      projectMissing: Boolean(
        conv.project_id &&
          projects.length > 0 &&
          (!matchedProject || matchedProject.status === "ARCHIVED")
      ),
      workMode: extractWorkModeFromConversation(conv),
      agentMode: parseAgentModeFromApi(conv.agent_type),
    };
    return {
      state: {
        tabs: state.tabs.map((t) => (t.tabId === existing.tabId ? updatedTab : t)),
        activeTabId: existing.tabId,
        limitWarning: null,
      },
      tab: updatedTab,
      reused: true,
      limitReached: false,
    };
  }

  // If the only open tab is a completely pristine empty draft, replace it when opening a conversation
  // only if we're at the tab limit? No — never silently discard a draft! Always open a new tab
  // unless the user explicitly closes tabs, and enforce MAX_STUDIO_TABS with a clear warning.
  if (state.tabs.length >= MAX_STUDIO_TABS) {
    return {
      state: {
        ...state,
        limitWarning: `Maximum of ${MAX_STUDIO_TABS} tabs open. Close a tab to open "${conv.title || "this conversation"}".`,
      },
      tab: null,
      reused: false,
      limitReached: true,
    };
  }

  const nextTab = createConversationTab(conv, projects);
  return {
    state: {
      tabs: [...state.tabs, nextTab],
      activeTabId: nextTab.tabId,
      limitWarning: null,
    },
    tab: nextTab,
    reused: false,
    limitReached: false,
  };
}

export function selectTab(state: StudioTabsState, tabId: string): StudioTabsState {
  if (state.activeTabId === tabId) return state;
  if (!state.tabs.some((t) => t.tabId === tabId)) return state;
  return {
    ...state,
    activeTabId: tabId,
    limitWarning: null,
  };
}

export function closeTab(
  state: StudioTabsState,
  tabId: string,
  fallbackDefaults: DraftTabDefaults = {}
): StudioTabsState {
  const index = state.tabs.findIndex((t) => t.tabId === tabId);
  if (index === -1) return state;

  const remaining = state.tabs.filter((t) => t.tabId !== tabId);
  if (remaining.length === 0) {
    const fresh = createDraftTab(fallbackDefaults);
    return {
      tabs: [fresh],
      activeTabId: fresh.tabId,
      limitWarning: null,
    };
  }

  let nextActiveId = state.activeTabId;
  if (state.activeTabId === tabId) {
    // Predictable neighboring tab: prefer the tab that shifts into this slot, else previous.
    const neighbor = remaining[Math.min(index, remaining.length - 1)];
    nextActiveId = neighbor.tabId;
  }

  return {
    tabs: remaining,
    activeTabId: nextActiveId,
    limitWarning: null,
  };
}

export function updateTab(
  state: StudioTabsState,
  tabId: string,
  updater: (tab: StudioTab) => StudioTab
): StudioTabsState {
  let changed = false;
  const nextTabs = state.tabs.map((tab) => {
    if (tab.tabId !== tabId) return tab;
    const updated = updater(tab);
    if (updated !== tab) changed = true;
    return updated;
  });
  return changed ? { ...state, tabs: nextTabs } : state;
}

export function updateTabByConversationId(
  state: StudioTabsState,
  conversationId: string,
  updater: (tab: StudioTab) => StudioTab
): StudioTabsState {
  if (!conversationId) return state;
  let changed = false;
  const nextTabs = state.tabs.map((tab) => {
    if (tab.conversationId !== conversationId) return tab;
    const updated = updater(tab);
    if (updated !== tab) changed = true;
    return updated;
  });
  return changed ? { ...state, tabs: nextTabs } : state;
}

export function attachConversationToTab(
  state: StudioTabsState,
  tabId: string,
  conv: Conversation,
  projects: Project[] = []
): StudioTabsState {
  const matchedProject = conv.project_id
    ? projects.find((p) => p.id === conv.project_id) || null
    : null;
  return updateTab(state, tabId, (tab) => ({
    ...tab,
    conversationId: conv.id,
    title: (conv.title || "").trim() || tab.title,
    projectId: conv.project_id ?? tab.projectId,
    projectName: matchedProject?.name ?? tab.projectName,
    workMode: extractWorkModeFromConversation(conv),
    agentMode: parseAgentModeFromApi(conv.agent_type),
    modelId: conv.model_id ?? tab.modelId,
    hydrated: true,
  }));
}

type ReplayActivityEvent = {
  sequence?: number;
  seq?: number;
  message_id?: string;
  type?: string;
  tool?: string;
  tool_call_id?: string;
  ok?: boolean;
  target?: string;
};

function buildReplayActivity(events: ReplayActivityEvent[]): StudioActivityItem[] {
  const items = new Map<string, StudioActivityItem>();
  for (const event of events) {
    if (event.type === "tool_call" && event.tool) {
      const toolCallId = event.tool_call_id || event.message_id || String(event.sequence ?? event.seq ?? items.size);
      const id = `call-${toolCallId}`;
      items.set(id, {
        id,
        toolCallId: event.tool_call_id,
        tool: event.tool,
        label: formatToolLabel(event.tool, event.target ? { path: event.target } : undefined),
        status: "running",
      });
    } else if (event.type === "tool_result") {
      const match = event.tool_call_id
        ? items.get(`call-${event.tool_call_id}`)
        : [...items.values()].reverse().find((item) => item.status === "running");
      if (match) {
        items.set(match.id, { ...match, status: event.ok === false ? "error" : "done" });
      }
    }
  }
  return [...items.values()].slice(-300);
}

export function applyHydratedConversation(
  state: StudioTabsState,
  tabId: string,
  requestId: number,
  payload: {
    conversation?: Conversation | null;
    messages: Message[];
    run: RunRecord | null;
    replayEvents?: ExecutionEventRecord[];
    executionId?: string | null;
    projects?: Project[];
  }
): StudioTabsState {
  return updateTab(state, tabId, (tab) => {
    // Guard against stale or out-of-order hydration responses.
    if (tab.lastHydrateRequestId !== requestId) return tab;
    if (payload.conversation && tab.conversationId && payload.conversation.id !== tab.conversationId) {
      return tab;
    }

    const conv = payload.conversation;
    const projects = payload.projects || [];
    const effectiveProjectId = conv ? (conv.project_id ?? null) : tab.projectId;
    const matchedProject = effectiveProjectId
      ? projects.find((p) => p.id === effectiveProjectId) || null
      : null;
    const projectMissing = Boolean(
      effectiveProjectId &&
        projects.length > 0 &&
        (!matchedProject || matchedProject.status === "ARCHIVED")
    );

    const chat: StudioChatMsg[] = payload.messages
      .filter((m) => {
        const r = String(m.role).toLowerCase();
        return r === "user" || r === "assistant" || r === "system";
      })
      .map((m) => {
        const r = String(m.role).toLowerCase();
        return {
          id: m.id,
          role: (r === "user" ? "user" : r === "system" ? "system" : "assistant") as StudioChatMsg["role"],
          content: m.content,
        };
      });

    const run = payload.run;
    const replayEvents: ReplayActivityEvent[] = payload.replayEvents ?? (run?.events || []);
    const persistedEvents = buildReplayActivity(replayEvents);
    const lastEventSequence = replayEvents.reduce(
      (cursor, event) => Math.max(
        cursor,
        Number(event.sequence ?? (event.seq !== undefined ? event.seq + 1 : 0)),
      ),
      0,
    );
    const hasReplaySnapshot = payload.replayEvents !== undefined;
    const nextExecutionId = hasReplaySnapshot
      ? payload.executionId ?? null
      : run?.recovery_assessment?.execution_id ?? tab.executionId;
    const executionChanged = nextExecutionId !== tab.executionId;

    const pendingApproval: StudioApproval | null =
      run?.pending_approval?.approval_id && run.pending_approval.proposal
        ? {
            approval_id: run.pending_approval.approval_id,
            conversation_id: run.pending_approval.conversation_id,
            proposal: run.pending_approval.proposal as StudioProposal,
          }
        : tab.approval;

    const isActivelyRunning = Boolean(run && run.status === "RUNNING" && !run.resume_available);
    const lastEvent = run?.events?.[run.events.length - 1];
    const nextRunStatus: StudioRunStatus = isActivelyRunning
      ? "running"
      : run?.status === "COMPLETED"
        ? "completed"
        : run?.status === "CANCELLED"
          ? "cancelled"
          : run?.status === "FAILED"
            ? "failed"
            : "idle";

    let nextError: string | null = null;
    if (!isActivelyRunning) {
      if (run?.resume_available) {
        nextError =
          "This task was interrupted or stopped making progress. Resume will inspect the current project and require approval before any changes.";
      } else if (run?.error) {
        nextError = run.error;
      }
    }

    const nextMessages = isActivelyRunning
      ? [
          ...chat,
          {
            id: "pending",
            role: "assistant" as const,
            content: tab.streamingText || "",
            pending: !tab.streamingText,
          },
        ]
      : chat;

    return {
      ...tab,
      title: conv?.title?.trim() || tab.title,
      projectId: effectiveProjectId,
      projectName: matchedProject?.name ?? tab.projectName,
      projectMissing,
      workMode: conv ? extractWorkModeFromConversation(conv) : tab.workMode,
      agentMode: conv ? parseAgentModeFromApi(conv.agent_type) : tab.agentMode,
      messages: nextMessages,
      runRecord: run,
      audit: latestAudit(run, isActivelyRunning),
      executionId: nextExecutionId,
      lastEventSequence: hasReplaySnapshot
        ? lastEventSequence
        : executionChanged
          ? lastEventSequence
          : Math.max(tab.lastEventSequence, lastEventSequence),
      activityLog: replayEvents.length > 0 ? persistedEvents : (hasReplaySnapshot || executionChanged ? [] : tab.activityLog),
      runStatus: nextRunStatus,
      currentActivity: isActivelyRunning
        ? pendingApproval
          ? "Waiting for your approval…"
          : lastEvent?.tool
            ? formatToolLabel(lastEvent.tool, { path: lastEvent.target })
            : "Working…"
        : null,
      approval: isActivelyRunning ? pendingApproval : null,
      cancelling: false,
      error: nextError,
      hydrating: false,
      hydrated: true,
    };
  });
}

export function applyExecutionEventPageToTabs(
  state: StudioTabsState,
  conversationId: string,
  executionId: string | null,
  events: ExecutionEventRecord[],
): StudioTabsState {
  if (!executionId) return state;
  let next = updateTabByConversationId(state, conversationId, (tab) => {
    if (tab.executionId === executionId) return tab;
    return { ...tab, executionId, lastEventSequence: 0, activityLog: [] };
  });
  for (const event of events) {
    next = applyWsEventToTabs(next, {
      type: "agent_event",
      conversation_id: conversationId,
      execution_id: executionId,
      event_sequence: event.sequence,
      event_type: event.type,
      message_id: event.message_id,
      tool: event.tool,
      tool_call_id: event.tool_call_id,
      ok: event.ok,
      target: event.target,
      checkpoint_id: event.checkpoint_id,
      skill_ids: event.skill_ids,
      sources: event.sources,
    });
  }
  return next;
}

function latestAudit(run: RunRecord | null | undefined, running: boolean): AuditResult | null {
  const event = [...(run?.events || [])].reverse().find((item) => item.type === "audit_result");
  const audit = event ? toAudit(event as unknown as Record<string, unknown>) : null;
  return audit?.verdict === "reviewing" && !running ? null : audit;
}

export function applyWsEventToTabs(
  state: StudioTabsState,
  msg: Record<string, unknown>
): StudioTabsState {
  const convId = typeof msg?.conversation_id === "string" ? msg.conversation_id : null;
  if (!convId) return state;

  return updateTabByConversationId(state, convId, (originalTab) => {
    let tab = originalTab;
    const incomingExecutionId = typeof msg.execution_id === "string" ? msg.execution_id : null;
    const incomingSequence = Number.isSafeInteger(msg.event_sequence) ? Number(msg.event_sequence) : null;
    if (incomingExecutionId && tab.executionId !== incomingExecutionId) {
      tab = { ...tab, executionId: incomingExecutionId, lastEventSequence: 0, activityLog: [] };
    }
    if (incomingSequence !== null) {
      if (incomingSequence <= tab.lastEventSequence) return tab;
      if (incomingSequence !== tab.lastEventSequence + 1) return tab;
      tab = { ...tab, lastEventSequence: incomingSequence };
    }

    if (msg.type === "agent_delta") {
      const nextStream = tab.streamingText + String(msg.delta || "");
      return {
        ...tab,
        runStatus: "running",
        streamingText: nextStream,
        messages: [
          ...tab.messages.filter((m) => m.id !== "pending"),
          { id: "pending", role: "assistant", content: nextStream, pending: false },
        ],
      };
    }

    if (msg.type === "approval_request") {
      if (!msg.approval_id || !msg.proposal) return tab;
      return {
        ...tab,
        runStatus: "running",
        approval: {
          approval_id: String(msg.approval_id),
          conversation_id: convId,
          proposal: msg.proposal as StudioProposal,
        },
        currentActivity: "Waiting for your approval…",
      };
    }

    if (msg.type === "agent_event") {
      if (msg.event_type === "audit_result") {
        const audit = toAudit(msg);
        return audit ? { ...tab, audit } : tab;
      }

      if (msg.event_type === "checkpoint_created" && typeof msg.checkpoint_id === "string" && msg.checkpoint_id) {
        return {
          ...tab,
          runRecord: tab.runRecord
            ? { ...tab.runRecord, checkpoint_id: msg.checkpoint_id }
            : {
                conversation_id: convId,
                status: "RUNNING",
                events: [],
                modified_files: [],
                executed_commands: [],
                checkpoint_id: msg.checkpoint_id,
              },
        };
      }

      if (msg.event_type === "tool_call") {
        const label = formatToolLabel(
          String(msg.tool || "tool"),
          msg.arguments && typeof msg.arguments === "object"
            ? (msg.arguments as Record<string, unknown>)
            : typeof msg.target === "string"
              ? { path: msg.target }
              : undefined
        );
        return {
          ...tab,
          runStatus: "running",
          streamingText: "",
          currentActivity: label,
          activityOpen: true,
          activityLog: [
            ...tab.activityLog.map((item) =>
              item.status === "running" ? { ...item, status: "done" as const } : item
            ),
            {
              id: `call-${String(msg.tool_call_id || msg.message_id || incomingSequence || Date.now())}`,
              toolCallId: typeof msg.tool_call_id === "string" ? msg.tool_call_id : undefined,
              tool: typeof msg.tool === "string" ? msg.tool : undefined,
              label,
              status: "running",
            },
          ],
        };
      }

      if (msg.event_type === "tool_result") {
        const callId = typeof msg.tool_call_id === "string" ? msg.tool_call_id : null;
        const runningIndex = tab.activityLog.findIndex((item) =>
          callId ? item.toolCallId === callId : item.status === "running"
        );
        if (runningIndex < 0) return tab;
        return {
          ...tab,
          activityLog: tab.activityLog.map((item, index) =>
            index === runningIndex
              ? { ...item, status: msg.ok === false ? "error" : "done" }
              : item
          ),
        };
      }

      if (msg.event_type === "completion") {
        const messageId = String(msg.message_id || `done-${Date.now()}`);
        let nextMessages = tab.messages.filter((m) => m.id !== "pending");
        if (typeof msg.content === "string" && msg.content.length > 0) {
          const finalMsg: StudioChatMsg = {
            id: messageId,
            role: "assistant",
            content: msg.content,
          };
          const existingIdx = nextMessages.findIndex((m) => m.id === messageId);
          if (existingIdx >= 0) {
            nextMessages = nextMessages.map((m, i) => (i === existingIdx ? finalMsg : m));
          } else {
            nextMessages = [...nextMessages, finalMsg];
          }
        }
        const rawStatus = String(msg.status || "").toUpperCase();
        const nextRunStatus: StudioRunStatus =
          msg.cancelled || rawStatus === "CANCELLED"
            ? "cancelled"
            : rawStatus === "FAILED"
              ? "failed"
              : "completed";
        return {
          ...tab,
          runStatus: nextRunStatus,
          streamingText: "",
          currentActivity: null,
          approval: null,
          cancelling: false,
          activityLog: tab.activityLog.map((item) =>
            item.status === "running" ? { ...item, status: "done" as const } : item
          ),
          messages: nextMessages,
        };
      }

      if (msg.event_type === "error") {
        return {
          ...tab,
          runStatus: "failed",
          streamingText: "",
          currentActivity: null,
          approval: null,
          cancelling: false,
          error: typeof msg.content === "string" && msg.content ? msg.content : "The agent run failed.",
          activityLog: tab.activityLog.map((item) =>
            item.status === "running" ? { ...item, status: "error" as const } : item
          ),
          messages: tab.messages.filter((m) => m.id !== "pending"),
        };
      }
    }

    return tab;
  });
}

// --- User-scoped browser persistence (untrusted input validation) -----------

export function getStudioTabsStorageKey(userId: string): string {
  return `${STUDIO_TABS_STORAGE_PREFIX}${userId}`;
}

export function serializeStudioTabsForStorage(state: StudioTabsState): PersistedStudioState {
  const seenConvIds = new Set<string>();
  const tabs: PersistedStudioTab[] = [];
  for (const tab of state.tabs) {
    if (tabs.length >= MAX_STUDIO_TABS) break;
    if (tab.conversationId) {
      if (seenConvIds.has(tab.conversationId)) continue;
      seenConvIds.add(tab.conversationId);
    }
    tabs.push({
      tabId: tab.tabId,
      conversationId: tab.conversationId,
      title: (tab.title || "New task").slice(0, 120),
      projectId: tab.projectId,
      projectName: tab.projectName ? tab.projectName.slice(0, 120) : null,
      workMode: sanitizeWorkMode(tab.workMode, "fullstack"),
      agentMode: sanitizeAgentMode(tab.agentMode, "autonomous"),
      executionMode: tab.executionMode === "CHAT" ? "CHAT" : "AGENT",
      modelId: tab.modelId ?? null,
      draftText: (tab.draftText || "").slice(0, MAX_DRAFT_CHARS),
    });
  }
  const activeValid = tabs.some((t) => t.tabId === state.activeTabId);
  return {
    version: STUDIO_TABS_STORAGE_VERSION,
    activeTabId: activeValid ? state.activeTabId : (tabs[0]?.tabId || ""),
    tabs,
  };
}

export function savePersistedStudioTabs(
  userId: string,
  state: StudioTabsState,
  storage?: StorageLike | null
): boolean {
  if (!userId) return false;
  const target = storage ?? (typeof window !== "undefined" ? window.localStorage : null);
  if (!target) return false;
  try {
    const payload = serializeStudioTabsForStorage(state);
    target.setItem(getStudioTabsStorageKey(userId), JSON.stringify(payload));
    return true;
  } catch {
    return false;
  }
}

export function loadPersistedStudioTabs(
  userId: string,
  defaults: DraftTabDefaults = {},
  storage?: StorageLike | null
): StudioTabsState {
  if (!userId) return createInitialStudioTabsState(defaults);
  const target = storage ?? (typeof window !== "undefined" ? window.localStorage : null);
  if (!target) return createInitialStudioTabsState(defaults);

  let raw: string | null = null;
  try {
    raw = target.getItem(getStudioTabsStorageKey(userId));
  } catch {
    return createInitialStudioTabsState(defaults);
  }
  if (!raw) return createInitialStudioTabsState(defaults);

  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return createInitialStudioTabsState(defaults);
  }

  if (!parsed || typeof parsed !== "object") {
    return createInitialStudioTabsState(defaults);
  }
  const obj = parsed as Record<string, unknown>;
  if (!Array.isArray(obj.tabs)) {
    return createInitialStudioTabsState(defaults);
  }

  const seenTabIds = new Set<string>();
  const seenConvIds = new Set<string>();
  const tabs: StudioTab[] = [];

  for (const entry of obj.tabs) {
    if (tabs.length >= MAX_STUDIO_TABS) break;
    if (!entry || typeof entry !== "object") continue;
    const e = entry as Record<string, unknown>;

    const rawTabId = typeof e.tabId === "string" && e.tabId.trim() ? e.tabId.trim().slice(0, 80) : generateTabId();
    if (seenTabIds.has(rawTabId)) continue;

    const rawConvId =
      typeof e.conversationId === "string" && e.conversationId.trim()
        ? e.conversationId.trim().slice(0, 80)
        : null;
    if (rawConvId && seenConvIds.has(rawConvId)) continue;

    seenTabIds.add(rawTabId);
    if (rawConvId) seenConvIds.add(rawConvId);

    const base = createDraftTab(
      {
        projectId: typeof e.projectId === "string" && e.projectId.trim() ? e.projectId.trim() : null,
        projectName: typeof e.projectName === "string" && e.projectName.trim() ? e.projectName.trim().slice(0, 120) : null,
        workMode: sanitizeWorkMode(e.workMode, "fullstack"),
        agentMode: sanitizeAgentMode(e.agentMode, "autonomous"),
        executionMode: e.executionMode === "CHAT" ? "CHAT" : "AGENT",
        modelId: typeof e.modelId === "string" && e.modelId.trim() ? e.modelId.trim().slice(0, 128) : null,
      },
      rawTabId
    );
    base.conversationId = rawConvId;
    base.title =
      typeof e.title === "string" && e.title.trim()
        ? e.title.trim().slice(0, 120)
        : rawConvId
          ? "Untitled task"
          : "New task";
    base.draftText = typeof e.draftText === "string" ? e.draftText.slice(0, MAX_DRAFT_CHARS) : "";
    // Saved conversations must always re-hydrate authoritative messages & run state from the backend.
    base.hydrated = rawConvId === null;
    tabs.push(base);
  }

  if (tabs.length === 0) {
    return createInitialStudioTabsState(defaults);
  }

  const requestedActive = typeof obj.activeTabId === "string" ? obj.activeTabId : "";
  const activeTabId = tabs.some((t) => t.tabId === requestedActive) ? requestedActive : tabs[0].tabId;

  return {
    tabs,
    activeTabId,
    limitWarning: null,
  };
}

export function reconcileTabsWithBackend(
  state: StudioTabsState,
  conversations: Conversation[],
  projects: Project[],
  deepLinkConvId?: string | null,
  fallbackDefaults: DraftTabDefaults = {}
): StudioTabsState {
  const convMap = new Map(conversations.map((c) => [c.id, c]));
  const projectMap = new Map(projects.map((p) => [p.id, p]));

  // Remove stale or inaccessible conversation references, but keep all draft tabs intact.
  let nextTabs: StudioTab[] = [];
  for (const tab of state.tabs) {
    if (!tab.conversationId) {
      const proj = tab.projectId ? projectMap.get(tab.projectId) || null : null;
      nextTabs.push({
        ...tab,
        projectId: proj ? proj.id : tab.projectId ?? fallbackDefaults.projectId ?? null,
        projectName: proj ? proj.name : tab.projectName ?? fallbackDefaults.projectName ?? null,
        projectMissing: Boolean(tab.projectId && projects.length > 0 && (!proj || proj.status === "ARCHIVED")),
      });
      continue;
    }

    const authoritative = convMap.get(tab.conversationId);
    if (!authoritative) {
      // Conversation no longer exists or belongs to another account — drop safely.
      continue;
    }

    const proj = authoritative.project_id ? projectMap.get(authoritative.project_id) || null : null;
    const projectMissing = Boolean(
      authoritative.project_id &&
        projects.length > 0 &&
        (!proj || proj.status === "ARCHIVED")
    );
    nextTabs.push({
      ...tab,
      title: (authoritative.title || "").trim() || tab.title,
      projectId: authoritative.project_id ?? null,
      projectName: proj?.name ?? tab.projectName,
      projectMissing,
      workMode: extractWorkModeFromConversation(authoritative),
      agentMode: parseAgentModeFromApi(authoritative.agent_type),
    });
  }

  if (nextTabs.length === 0) {
    const fresh = createDraftTab(fallbackDefaults);
    nextTabs = [fresh];
  }

  const nextActiveId = nextTabs.some((t) => t.tabId === state.activeTabId)
    ? state.activeTabId
    : nextTabs[0].tabId;

  let nextState: StudioTabsState = {
    tabs: nextTabs,
    activeTabId: nextActiveId,
    limitWarning: null,
  };

  // Apply `?c=` deep link: focus existing tab if open, otherwise open a new tab.
  if (deepLinkConvId) {
    const deepConv = convMap.get(deepLinkConvId);
    if (deepConv) {
      const existing = nextState.tabs.find((t) => t.conversationId === deepConv.id);
      if (existing) {
        nextState = selectTab(nextState, existing.tabId);
      } else {
        // If there is only 1 pristine untouched draft tab on initial deep-link load, replace it cleanly.
        const onlyPristineDraft =
          nextState.tabs.length === 1 &&
          nextState.tabs[0].conversationId === null &&
          !nextState.tabs[0].draftText.trim() &&
          nextState.tabs[0].messages.length === 0;
        if (onlyPristineDraft) {
          const opened = createConversationTab(deepConv, projects);
          nextState = {
            tabs: [opened],
            activeTabId: opened.tabId,
            limitWarning: null,
          };
        } else {
          const opened = openConversationTab(nextState, deepConv, projects);
          nextState = opened.state;
        }
      }
    }
  }

  return nextState;
}
