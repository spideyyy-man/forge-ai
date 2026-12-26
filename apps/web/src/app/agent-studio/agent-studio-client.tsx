"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { wsClient } from "@/lib/ws";
import { AvailableModelOption, Conversation, ExecutionEventRecord, Message } from "@/types";
import { useDeviceStore } from "@/stores/device-store";
import { useAuthStore } from "@/stores/auth-store";
import { useSystemStore } from "@/stores/system-store";
import { useUIStore } from "@/stores/ui-store";
import { computeReadiness } from "@/lib/setup-status";
import { normalizeProjectSettingsForUI, resolveChildPath } from "@/lib/project-defaults";
import { StudioToolsDrawer } from "@/components/studio/studio-tools-drawer";
import { LivePreview } from "@/components/studio/live-preview";
import { StudioTabStrip } from "@/components/studio/studio-tab-strip";
import { AuditToggle } from "@/components/studio/audit-toggle";
import { AuditCard } from "@/components/studio/audit-card";
import { toolStage } from "@/lib/forge-stages";
import { ForgeRail } from "@/components/studio/forge-rail";
import { FreeLeft } from "@/components/usage/free-left";
import { ModelSwitchNotice } from "@/components/studio/model-switch-notice";
import {
  applyStudioIntent,
  MAX_STUDIO_TABS,
  agentModeToApiType,
  applyHydratedConversation,
  applyExecutionEventPageToTabs,
  applyWsEventToTabs,
  attachConversationToTab,
  closeTab,
  createInitialStudioTabsState,
  getActiveTab,
  loadPersistedStudioTabs,
  openConversationTab,
  openNewDraftTab,
  reconcileTabsWithBackend,
  savePersistedStudioTabs,
  selectTab,
  updateTab,
  updateTabByConversationId,
  type StudioAgentMode,
  type StudioApproval,
  type StudioChatMsg,
  type StudioTabsState,
  type StudioWorkMode,
} from "@/lib/studio-tabs";
import {
  Bot,
  Send,
  Sparkles,
  Eye,
  FolderOpen,
  User2,
  Loader2,
  CornerDownLeft,
  Cpu,
  Check,
  ChevronDown,
  ChevronRight,
  CheckCircle2,
  Circle,
  Plus,
  Square,
  AlertCircle,
  AlertTriangle,
  MessageSquare,
  History,
  X,
  RotateCw,
  FileCode2,
  Terminal,
  ShieldAlert,
  Wrench,
  PanelRight,
  Undo2,
} from "lucide-react";

// Room for the conversation and the preview side by side.
const WIDE = "(min-width: 1200px)";
const watchWide = (notify: () => void) => {
  const query = window.matchMedia(WIDE);
  query.addEventListener("change", notify);
  return () => query.removeEventListener("change", notify);
};

const MODES: readonly { id: StudioAgentMode; label: string; hint: string }[] = [
  { id: "autonomous", label: "Autonomous", hint: "Plan, edit, and verify with your approval policy" },
  { id: "review", label: "Review", hint: "Pause for approval before edits and commands" },
  { id: "plan_only", label: "Plan only", hint: "Inspect the codebase and propose a plan without editing" },
] as const;

const EXAMPLES = [
  "Build a one-page website in index.html about something I like. Ask me what it should be about first.",
  "Explain what this project does and how to run it, in plain words.",
  "Find where errors are swallowed and show the user what went wrong.",
  "Update the README with accurate setup and test commands.",
];

const CHAT_EXAMPLES = [
  "Help me choose a small first coding project.",
  "Explain what Git is and why people use it.",
  "Review the code I paste and suggest improvements.",
  "Explain an error message I paste, and how to fix it.",
];

function formatRelativeDate(iso?: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const diffMs = Date.now() - date.getTime();
  const mins = Math.floor(diffMs / 60000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days}d ago`;
  return date.toLocaleDateString();
}

function renderInline(text: string): React.ReactNode[] {
  const out: React.ReactNode[] = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let k = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const tok = m[0];
    if (tok.startsWith("**")) {
      out.push(
        <strong key={k++} className="font-semibold text-foreground">
          {tok.slice(2, -2)}
        </strong>
      );
    } else {
      out.push(
        <code
          key={k++}
          className="font-mono text-[0.9em] bg-background border border-border px-1.5 py-0.5 rounded text-ember-hot"
        >
          {tok.slice(1, -1)}
        </code>
      );
    }
    last = m.index + tok.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function CodeBlock({ code }: { code: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="my-3 overflow-hidden rounded-md border border-border bg-background">
      <div className="flex justify-end border-b border-border px-2 py-1">
        <button
          type="button"
          onClick={() =>
            void navigator.clipboard?.writeText(code).then(() => {
              setCopied(true);
              setTimeout(() => setCopied(false), 1500);
            })
          }
          className="cursor-pointer rounded px-2 py-0.5 text-xs font-medium text-muted-foreground hover:text-foreground"
        >
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 font-mono text-[13px] leading-6">
        <code>{code}</code>
      </pre>
    </div>
  );
}

function MarkdownLite({ text }: { text: string }) {
  const blocks: React.ReactNode[] = [];
  const lines = text.split("\n");
  let list: React.ReactNode[] = [];
  let listStart = 0; // the first number of a numbered list; 0 for bullets
  let inCode = false;
  let codeLines: string[] = [];

  const flushList = () => {
    if (list.length) {
      blocks.push(
        listStart ? (
          <ol key={`l-${blocks.length}`} start={listStart} className="my-2 list-decimal space-y-1 pl-6">{list}</ol>
        ) : (
          <ul key={`l-${blocks.length}`} className="my-2 list-disc space-y-1 pl-5">{list}</ul>
        )
      );
      list = [];
    }
  };

  lines.forEach((line, i) => {
    if (line.trim().startsWith("```")) {
      flushList();
      if (inCode) {
        blocks.push(
          <CodeBlock key={`code-${i}`} code={codeLines.join("\n")} />
        );
        codeLines = [];
        inCode = false;
      } else {
        inCode = true;
      }
      return;
    }

    if (inCode) {
      codeLines.push(line);
      return;
    }

    const h = line.match(/^(#{1,4})\s+(.*)/);
    const li = line.match(/^\s*(?:[-*]|(\d+)\.)\s+(.*)/);
    if (h) {
      flushList();
      blocks.push(
        <div
          key={i}
          className={`font-semibold text-foreground ${h[1].length <= 2 ? "text-sm mt-3.5" : "text-sm mt-2.5"}`}
        >
          {renderInline(h[2])}
        </div>
      );
    } else if (li) {
      const number = Number(li[1] ?? 0);
      if (list.length && Boolean(number) !== Boolean(listStart)) flushList();
      if (!list.length) listStart = number;
      list.push(<li key={i}>{renderInline(li[2])}</li>);
    } else if (line.trim() === "") {
      flushList();
    } else {
      flushList();
      blocks.push(
        <p key={i} className="my-1.5 leading-6 text-slate-200">
          {renderInline(line)}
        </p>
      );
    }
  });

  if (inCode && codeLines.length > 0) {
    blocks.push(
      <CodeBlock key="code-unclosed" code={codeLines.join("\n")} />
    );
  }
  flushList();

  return <div className="space-y-0.5 text-[15px]">{blocks}</div>;
}

function DiffView({ diff }: { diff: string }) {
  const lines = diff.split("\n");
  return (
    <pre tabIndex={0} aria-label="Proposed diff" className="max-h-[50vh] overflow-auto rounded-md border border-border bg-background py-2 font-mono text-[13px] leading-6">
      {lines.map((ln, i) => {
        let cls = "text-slate-300";
        if (ln.startsWith("+") && !ln.startsWith("+++")) cls = "text-emerald-300 bg-emerald-500/10";
        else if (ln.startsWith("-") && !ln.startsWith("---")) cls = "text-rose-300 bg-rose-500/10";
        else if (ln.startsWith("@@")) cls = "text-cyan-300";
        else if (ln.startsWith("+++") || ln.startsWith("---")) cls = "text-slate-500";
        return (
          <div key={i} className={`${cls} whitespace-pre-wrap break-all px-3`}>
            {ln || " "}
          </div>
        );
      })}
    </pre>
  );
}

function ApprovalCard({
  approval,
  onDecide,
}: {
  approval: StudioApproval;
  onDecide: (approved: boolean, note?: string) => void;
}) {
  const [note, setNote] = useState("");
  const [selectedBatchIdx, setSelectedBatchIdx] = useState(0);
  const p = approval.proposal;
  const batchEdits = p.kind === "batch_edit" && Array.isArray(p.edits) ? p.edits : [];
  const activeBatchEdit = batchEdits[Math.min(selectedBatchIdx, Math.max(0, batchEdits.length - 1))];
  const batchTotalAdd = batchEdits.reduce((sum, e) => sum + (e.additions ?? 0), 0);
  const batchTotalDel = batchEdits.reduce((sum, e) => sum + (e.deletions ?? 0), 0);

  const title =
    p.kind === "batch_edit"
      ? `Review ${batchEdits.length} file changes`
      : p.kind === "edit"
        ? `${p.created ? "Create" : "Edit"} ${p.path}`
        : p.kind === "command"
          ? "Run terminal command"
          : p.kind === "read"
            ? "Read from your project"
            : "Commit git changes";

  return (
    <div
      role="region"
      aria-label={`Approval required: ${title}`}
      className="animate-in overflow-hidden rounded-lg border-2 border-ember bg-surface-elevated"
    >
      <div className="flex items-start gap-3 bg-ember px-4 py-3 text-on-ember">
        <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0" />
        <div className="min-w-0 flex-1">
          <p className="text-xs font-medium">Needs your approval</p>
          <p className="break-all text-base font-semibold leading-6">{title}</p>
        </div>
        {(p.kind === "edit" || p.kind === "batch_edit") && (
          <span className="shrink-0 rounded bg-background px-2 py-1 font-mono text-xs">
            <span className="text-success">+{p.kind === "edit" ? (p.additions ?? 0) : batchTotalAdd}</span>{" "}
            <span className="text-danger">−{p.kind === "edit" ? (p.deletions ?? 0) : batchTotalDel}</span>
          </span>
        )}
      </div>

      <div className="space-y-3 p-4">
        <p className="text-sm leading-6 text-slate-200">
          {p.kind === "batch_edit"
            ? "Review all proposed file diffs below before applying them together to your local workspace."
            : p.kind === "edit"
              ? "Review the proposed diff below before applying it to your local workspace."
              : p.kind === "command"
                ? p.purpose === "git_init"
                  ? "This folder has no Git history yet, and Forge needs it to undo changes. This adds a hidden .git folder and changes none of your files."
                  : "Review this command carefully before allowing the local agent to execute it."
                : p.kind === "read"
                  ? "Nothing changes. What is read may be sent to your model provider."
                : "Review the commit message before creating a local git commit."}
        </p>

        {p.kind === "batch_edit" && batchEdits.length > 0 && (
          <div className="space-y-2">
            <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Proposed file diffs">
              {batchEdits.map((ed, idx) => (
                <button
                  key={`${ed.path || idx}-${idx}`}
                  type="button"
                  role="tab"
                  aria-selected={idx === selectedBatchIdx}
                  onClick={() => setSelectedBatchIdx(idx)}
                  className={`inline-flex min-h-9 max-w-full cursor-pointer items-center gap-2 rounded-md border px-2.5 py-1.5 font-mono text-xs transition-colors ${
                    idx === selectedBatchIdx
                      ? "border-ember bg-background text-foreground"
                      : "border-border-strong text-slate-300 hover:text-foreground"
                  }`}
                >
                  <span className="max-w-[180px] truncate">{ed.path || `File ${idx + 1}`}</span>
                  <span className="text-success">+{ed.additions ?? 0}</span>
                  <span className="text-danger">−{ed.deletions ?? 0}</span>
                </button>
              ))}
            </div>
            {activeBatchEdit?.diff && <DiffView diff={activeBatchEdit.diff} />}
          </div>
        )}

        {p.kind === "edit" && p.diff && <DiffView diff={p.diff} />}
        {p.kind === "command" && (
          <pre className="whitespace-pre-wrap break-all rounded-md border border-border bg-background p-3 font-mono text-sm leading-6 text-foreground">
            $ {p.command}
            {p.cwd ? `\n(in ${p.cwd})` : ""}
          </pre>
        )}
        {p.kind === "read" && (
          <pre className="whitespace-pre-wrap break-all rounded-md border border-border bg-background p-3 font-mono text-sm leading-6 text-foreground">
            {p.tool} {Object.values(p.args ?? {}).join(" ")}
          </pre>
        )}
        {p.kind === "commit" && (
          <pre className="whitespace-pre-wrap break-all rounded-md border border-border bg-background p-3 font-mono text-sm leading-6 text-foreground">
            {p.message}
          </pre>
        )}
      </div>

      {p.purpose !== "verification" && p.purpose !== "git_init" && <label className="block px-4 pb-3 text-xs text-slate-400">
        If you reject, say what to do instead (optional)
        <input
          value={note}
          onChange={(event) => setNote(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && note.trim()) onDecide(false, note.trim());
          }}
          maxLength={1000}
          className="mt-1 w-full rounded-md border border-border bg-background px-3 py-2 text-sm text-slate-100 "
        />
      </label>}

      <div className="flex flex-col-reverse gap-2 border-t border-border-strong p-4 sm:flex-row sm:justify-end">
        <Button type="button" variant="outline" size="lg" className="text-sm sm:min-w-32" onClick={() => onDecide(false, note.trim() || undefined)}>
          <X className="h-4 w-4" aria-hidden="true" />
          {p.kind === "batch_edit" ? "Reject all" : "Reject"}
        </Button>
        <Button type="button" variant="primary" size="lg" className="text-sm sm:min-w-48" onClick={() => onDecide(true)}>
          <Check className="h-4 w-4" aria-hidden="true" />
          {p.kind === "batch_edit"
            ? `Approve & apply all (${batchEdits.length} files)`
            : p.kind === "edit"
              ? "Approve & apply"
              : p.kind === "read"
                ? "Allow reading"
                : "Approve & run"}
        </Button>
      </div>
    </div>
  );
}

function syncUrlConversationParam(conversationId: string | null, mode: "push" | "replace" = "replace") {
  if (typeof window === "undefined") return;
  try {
    const url = new URL(window.location.href);
    const current = url.searchParams.get("c");
    if ((conversationId || null) === (current || null)) return;
    if (conversationId) {
      url.searchParams.set("c", conversationId);
    } else {
      url.searchParams.delete("c");
    }
    if (mode === "push") {
      window.history.pushState(null, "", url.toString());
    } else {
      window.history.replaceState(null, "", url.toString());
    }
  } catch {
    /* non-fatal */
  }
}

async function fetchExecutionEventHistory(conversationId: string): Promise<{
  executionId: string | null;
  events: ExecutionEventRecord[];
  lastSequence: number;
}> {
  const events: ExecutionEventRecord[] = [];
  let executionId: string | null = null;
  let cursor = 0;
  for (let pageNumber = 0; pageNumber < 100; pageNumber++) {
    const page = await api.getConversationRunEvents(conversationId, cursor, 250, executionId);
    if (!page.execution_id) break;
    if (!executionId) executionId = page.execution_id;
    if (page.execution_id !== executionId) {
      throw new Error("Execution generation changed during event replay.");
    }
    events.push(...page.events);
    if (!page.has_more || page.next_after_sequence <= cursor) break;
    cursor = page.next_after_sequence;
  }
  return {
    executionId,
    events,
    lastSequence: events.length ? events[events.length - 1].sequence : 0,
  };
}

export default function AgentStudioPage() {
  const {
    devices,
    activeDevice,
    activeWorkspace,
    workspaces,
    projects,
    activeProject,
    providers,
    hasLoadedDevices,
    hasLoadedWorkspaces,
    hasLoadedProviders,
    devicesError,
    workspacesError,
    providersError,
    refreshAll,
  } = useDeviceStore();
  const backendStatus = useSystemStore((s) => s.backendStatus);
  const user = useAuthStore((s) => s.user);
  const { setIsPairingDialogOpen } = useUIStore();

  // History list & panel visibility
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [loadingConversations, setLoadingConversations] = useState(true);
  const [conversationsLoaded, setConversationsLoaded] = useState(false);
  const [conversationsError, setConversationsError] = useState<string | null>(null);
  const [mobileSessionsOpen, setMobileSessionsOpen] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const wide = useSyncExternalStore(watchWide, () => window.matchMedia(WIDE).matches, () => false);
  const [availableModels, setAvailableModels] = useState<AvailableModelOption[]>([]);
  const [confirmRevertTabId, setConfirmRevertTabId] = useState<string | null>(null);
  const [revertingTabId, setRevertingTabId] = useState<string | null>(null);
  // What the last revert did, and in which tab; gone as soon as that tab starts another run.
  const [revert, setRevert] = useState<{ tabId: string; text: string; undoId?: string } | null>(null);
  const sendSeqRef = useRef(new Map<string, number>()); // a poller stops once its tab sends again

  // Per-tab isolated state
  const [tabsState, setTabsState] = useState<StudioTabsState>(() => createInitialStudioTabsState());
  const tabsStateRef = useRef<StudioTabsState>(tabsState);
  useEffect(() => {
    tabsStateRef.current = tabsState;
  }, [tabsState]);

  const loadedUserIdRef = useRef<string | null>(null);
  const reconciledUserIdRef = useRef<string | null>(null);
  const hydrateSeqRef = useRef<number>(0);

  const scrollRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const activeTab = getActiveTab(tabsState);
  const sending = activeTab.runStatus === "running";

  const readiness = computeReadiness({
    backendStatus,
    devices,
    activeDevice,
    devicesError,
    hasLoadedDevices,
    providers,
    providersError,
    hasLoadedProviders,
    workspaces,
    activeWorkspace,
    projects,
    activeProject,
    workspacesError,
    hasLoadedWorkspaces,
  });

  // Shared device/model readiness (global per account/device)
  const agentConnected = readiness.device.ready;
  const storesLoaded = hasLoadedDevices && hasLoadedWorkspaces && hasLoadedProviders;
  const storeError = devicesError || workspacesError || providersError;

  // Per-tab project context resolution (never silently redirect a deleted/archived project)
  const tabProject = useMemo(() => {
    if (activeTab.projectId) {
      return projects.find((p) => p.id === activeTab.projectId) || null;
    }
    if (!activeTab.conversationId) {
      return activeProject || null;
    }
    return null;
  }, [activeTab.projectId, activeTab.conversationId, projects, activeProject]);

  const tabProjectMissing = Boolean(
    activeTab.projectMissing ||
      (activeTab.projectId &&
        hasLoadedWorkspaces &&
        (!tabProject || tabProject.status === "ARCHIVED"))
  );

  const normalizedProject = normalizeProjectSettingsForUI(tabProject?.settings);
  const isFullStackProject = normalizedProject.is_fullstack;
  const tabProjectName =
    tabProject?.name ||
    activeTab.projectName ||
    (!activeTab.conversationId ? activeWorkspace?.name || null : null);
  const tabRootPath =
    tabProject?.root_path || (!activeTab.conversationId ? activeWorkspace?.root_path || "" : "");
  const tabWorkstreamPath = (() => {
    if (!isFullStackProject || activeTab.workMode === "fullstack" || !tabRootPath) return tabRootPath;
    const rel = normalizedProject.fullstack[activeTab.workMode]?.relative_path || activeTab.workMode;
    return resolveChildPath(tabRootPath, rel);
  })();
  const tabWorkspaceId =
    tabProject?.workspace_id || (!activeTab.conversationId ? activeWorkspace?.id || null : null);

  // Chat needs only a model; the agent also needs a device and a project.
  const isChat = activeTab.executionMode === "CHAT";
  const missingItems = isChat ? readiness.missingItems.filter((item) => item.id === "model") : readiness.missingItems;
  const previewDocked = previewOpen && wide;
  const openPreview = () => {
    setToolsOpen(false);
    setPreviewOpen(true);
  };
  const fileChanges =
    activeTab.activityLog.filter((item) => item.tool && item.status === "done" && toolStage(item.tool) === "Edit").length * 2 +
    (activeTab.runStatus === "running" ? 0 : 1);
  const changedPage = activeTab.runRecord?.modified_files?.find((path) => /\.html?$/i.test(path));

  const canSubmitTask =
    storesLoaded &&
    readiness.model.ready &&
    !storeError &&
    !tabProjectMissing &&
    (activeTab.executionMode === "CHAT" ||
      (readiness.device.ready && Boolean(tabProject || (!activeTab.conversationId && readiness.project.ready))));

  const getDefaultDraftContext = useCallback(() => {
    const current = getActiveTab(tabsStateRef.current);
    const currentProj = current.projectId
      ? projects.find((p) => p.id === current.projectId && p.status !== "ARCHIVED") || null
      : null;
    const fallbackProj = currentProj || activeProject || projects.find((p) => p.status !== "ARCHIVED") || null;
    return {
      projectId: fallbackProj?.id ?? null,
      projectName: fallbackProj?.name ?? null,
      workMode: "fullstack" as StudioWorkMode,
      agentMode: "autonomous" as StudioAgentMode,
    };
  }, [projects, activeProject]);

  // 1. Load user-scoped persisted tabs whenever the signed-in user changes (and reset on logout).
  useEffect(() => {
    if (!user?.id) {
      loadedUserIdRef.current = null;
      reconciledUserIdRef.current = null;
      setConversations([]);
      setConversationsLoaded(false);
      setTabsState(createInitialStudioTabsState());
      return;
    }
    if (loadedUserIdRef.current === user.id) return;
    loadedUserIdRef.current = user.id;
    reconciledUserIdRef.current = null;
    const restored = loadPersistedStudioTabs(user.id, {
      projectId: activeProject?.id ?? null,
      projectName: activeProject?.name ?? null,
    });
    setTabsState(restored);
  }, [user?.id, activeProject?.id, activeProject?.name]);

  // 2. Persist tab layout & drafts scoped to the authenticated user (never messages/tokens/secrets).
  useEffect(() => {
    if (!user?.id || loadedUserIdRef.current !== user.id) return;
    savePersistedStudioTabs(user.id, tabsState);
  }, [user?.id, tabsState]);

  // 3. Load saved conversations list from API.
  const loadConversations = useCallback(async () => {
    setLoadingConversations(true);
    setConversationsError(null);
    try {
      const list = await api.getConversations();
      setConversations(list);
      setConversationsLoaded(true);
    } catch (err: unknown) {
      setConversationsError(err instanceof Error ? err.message : "Could not load past sessions.");
    } finally {
      setLoadingConversations(false);
    }
  }, []);

  useEffect(() => {
    if (!user?.id) return;
    void loadConversations();
  }, [user?.id, loadConversations]);

  // Discover available models across the user's configured providers for the per-tab selector.
  useEffect(() => {
    if (!user?.id || !hasLoadedProviders) {
      setAvailableModels([]);
      return;
    }
    let cancelled = false;
    api
      .getAvailableModels()
      .then((res) => {
        if (!cancelled) setAvailableModels(res.models || []);
      })
      .catch(() => {
        if (!cancelled) setAvailableModels([]);
      });
    return () => {
      cancelled = true;
    };
  }, [user?.id, hasLoadedProviders, providers.length]);

  // 4. Hydrate a specific tab from authoritative backend endpoints (guarded against stale/closed tabs).
  const hydrateTab = useCallback(
    async (tabId: string, conversationId: string) => {
      const requestId = ++hydrateSeqRef.current;
      setTabsState((prev) =>
        updateTab(prev, tabId, (tab) => {
          if (tab.conversationId !== conversationId) return tab;
          return {
            ...tab,
            hydrating: true,
            error: null,
            lastHydrateRequestId: requestId,
          };
        })
      );

      try {
        const [conv, msgs, runSnapshot] = await Promise.all([
          api.getConversation(conversationId).catch(() => null),
          api.getMessages(conversationId),
          api.getConversationRun(conversationId).catch(() => null),
        ]);
        let run = runSnapshot;
        let replay: {
          executionId: string | null;
          events: ExecutionEventRecord[];
          lastSequence: number;
        } = {
          executionId: run?.recovery_assessment?.execution_id ?? null,
          events: [],
          lastSequence: 0,
        };
        let replayLoaded = false;
        try {
          replay = await fetchExecutionEventHistory(conversationId);
          replayLoaded = true;
          if (
            replay.executionId &&
            run?.recovery_assessment?.execution_id &&
            replay.executionId !== run.recovery_assessment.execution_id
          ) {
            run = await api.getConversationRun(conversationId).catch(() => run);
          }
        } catch {
          // The run snapshot remains a safe fallback if event paging is temporarily unavailable.
        }

        setTabsState((prev) =>
          applyHydratedConversation(prev, tabId, requestId, {
            conversation: conv,
            messages: msgs,
            run,
            replayEvents: replayLoaded ? replay.events : undefined,
            executionId: replayLoaded ? replay.executionId : undefined,
            projects,
          })
        );
      } catch (err: unknown) {
        const errMsg = err instanceof Error ? err.message : "Could not load conversation history.";
        setTabsState((prev) =>
          updateTab(prev, tabId, (tab) => {
            if (tab.lastHydrateRequestId !== requestId) return tab;
            return {
              ...tab,
              hydrating: false,
              hydrated: true,
              runStatus: "idle",
              error: errMsg,
            };
          })
        );
      }
    },
    [projects]
  );

  // 5. Reconcile restored tabs with authoritative backend conversations, projects, and `?c=` deep link.
  useEffect(() => {
    if (!user?.id || !conversationsLoaded || !hasLoadedWorkspaces) return;
    if (reconciledUserIdRef.current === user.id) return;
    reconciledUserIdRef.current = user.id;

    let deepLinkConvId: string | null = null;
    try {
      deepLinkConvId = new URL(window.location.href).searchParams.get("c");
    } catch {
      deepLinkConvId = null;
    }

    const fallbackDefaults = {
      projectId: activeProject?.id ?? projects[0]?.id ?? null,
      projectName: activeProject?.name ?? projects[0]?.name ?? null,
    };

    setTabsState((prev) =>
      reconcileTabsWithBackend(prev, conversations, projects, deepLinkConvId, fallbackDefaults)
    );
  }, [user?.id, conversationsLoaded, hasLoadedWorkspaces, conversations, projects, activeProject]);

  // Another page (home, Ctrl+K) asked for a task to be opened or started.
  const studioIntent = useUIStore((s) => s.studioIntent);
  useEffect(() => {
    if (!studioIntent || !user?.id || reconciledUserIdRef.current !== user.id) return;
    const { tabs } = tabsStateRef.current;
    const active = getActiveTab(tabsStateRef.current);
    // With no room for another tab, keep what was asked until the user closes one.
    if (!studioIntent.conversationId && tabs.length >= MAX_STUDIO_TABS && (active.conversationId || active.draftText.trim())) {
      setTabsState((prev) => ({ ...prev, limitWarning: "Close a tab to open the task you just asked for." }));
      return;
    }
    useUIStore.getState().setStudioIntent(null);
    const defaults = {
      projectId: activeProject?.id ?? projects[0]?.id ?? null,
      projectName: activeProject?.name ?? projects[0]?.name ?? null,
    };
    setTabsState((prev) => applyStudioIntent(prev, studioIntent, conversations, projects, defaults));
  }, [studioIntent, user?.id, conversations, projects, activeProject, conversationsLoaded, tabsState.tabs.length]);

  // Keep draft tabs without a project attached to the default activeProject once projects load.
  useEffect(() => {
    if (!activeProject) return;
    setTabsState((prev) => {
      let changed = false;
      const nextTabs = prev.tabs.map((tab) => {
        if (!tab.conversationId && !tab.projectId) {
          changed = true;
          return { ...tab, projectId: activeProject.id, projectName: activeProject.name };
        }
        return tab;
      });
      return changed ? { ...prev, tabs: nextTabs } : prev;
    });
  }, [activeProject]);

  // 6. Auto-hydrate the active conversation tab whenever it hasn't been hydrated yet.
  useEffect(() => {
    if (!user?.id) return;
    if (activeTab.conversationId && !activeTab.hydrated && !activeTab.hydrating) {
      void hydrateTab(activeTab.tabId, activeTab.conversationId);
    }
  }, [user?.id, activeTab.tabId, activeTab.conversationId, activeTab.hydrated, activeTab.hydrating, hydrateTab]);

  // 7. Keep browser `?c=` URL synchronized with active tab & support browser Back/Forward.
  useEffect(() => {
    if (!user?.id || reconciledUserIdRef.current !== user.id) return;
    syncUrlConversationParam(activeTab.conversationId, "replace");
  }, [user?.id, activeTab.tabId, activeTab.conversationId]);

  useEffect(() => {
    if (!user?.id) return;
    const onPopState = () => {
      try {
        const paramConvId = new URL(window.location.href).searchParams.get("c");
        if (!paramConvId) {
          const draft = tabsStateRef.current.tabs.find((t) => !t.conversationId);
          if (draft) setTabsState((prev) => selectTab(prev, draft.tabId));
          return;
        }
        const existingTab = tabsStateRef.current.tabs.find((t) => t.conversationId === paramConvId);
        if (existingTab) {
          setTabsState((prev) => selectTab(prev, existingTab.tabId));
          return;
        }
        const conv = conversations.find((c) => c.id === paramConvId);
        if (conv) {
          setTabsState((prev) => openConversationTab(prev, conv, projects).state);
        }
      } catch {
        /* non-fatal */
      }
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [user?.id, conversations, projects]);

  // 8. Live WebSocket events carry durable sequence numbers; replay repairs gaps and reconnects.
  useEffect(() => {
    if (!user?.id) return;
    wsClient.connect(user.id);

    const replayConversation = async (
      conversationId: string,
      afterSequence: number,
      previousExecutionId: string | null,
    ) => {
      try {
        let page = await api.getConversationRunEvents(conversationId, afterSequence, 250);
        const executionId = page.execution_id;
        if (!executionId) return;

        let cursor = afterSequence;
        if (page.cursor_reset || (previousExecutionId && previousExecutionId !== executionId)) {
          cursor = 0;
          page = await api.getConversationRunEvents(conversationId, 0, 250, executionId);
        }

        const events: ExecutionEventRecord[] = [...page.events];
        cursor = page.next_after_sequence;
        for (let pageNumber = 0; page.has_more && pageNumber < 100; pageNumber++) {
          const nextPage = await api.getConversationRunEvents(conversationId, cursor, 250, executionId);
          if (nextPage.execution_id !== executionId) break;
          events.push(...nextPage.events);
          if (!nextPage.has_more || nextPage.next_after_sequence <= cursor) break;
          cursor = nextPage.next_after_sequence;
        }
        setTabsState((prev) =>
          applyExecutionEventPageToTabs(prev, conversationId, executionId, events)
        );
      } catch (err) {
        console.warn("[Forge] Could not replay execution events:", err);
      }
    };

    const replayOpenTabs = () => {
      const openTabs = tabsStateRef.current.tabs.filter(
        (tab) => tab.conversationId && tab.hydrated,
      );
      for (const tab of openTabs) {
        if (!tab.conversationId) continue;
        void replayConversation(tab.conversationId, tab.lastEventSequence, tab.executionId);
      }
    };

    const unsubConnection = wsClient.subscribeConnection(replayOpenTabs);
    const unsub = wsClient.subscribe((msg: Record<string, unknown>) => {
      const convId = typeof msg?.conversation_id === "string" ? msg.conversation_id : null;
      if (!convId) return;

      if (
        msg.type === "agent_event" &&
        typeof msg.execution_id === "string" &&
        Number.isSafeInteger(msg.event_sequence)
      ) {
        const tab = tabsStateRef.current.tabs.find((item) => item.conversationId === convId);
        if (tab) {
          const sameExecution = tab.executionId === msg.execution_id;
          const expectedSequence = sameExecution ? tab.lastEventSequence + 1 : 1;
          if (Number(msg.event_sequence) > expectedSequence) {
            void replayConversation(convId, tab.lastEventSequence, tab.executionId);
          }
        }
      }

      setTabsState((prev) => applyWsEventToTabs(prev, msg));

      if (msg.type === "agent_event" && msg.event_type === "completion") {
        api
          .getConversationRun(convId)
          .then((run) => {
            setTabsState((prev) =>
              updateTabByConversationId(prev, convId, (tab) => ({ ...tab, runRecord: run }))
            );
          })
          .catch(() => {});
        void loadConversations();
      }
    });
    return () => {
      unsub();
      unsubConnection();
    };
  }, [user?.id, loadConversations]);

  // Global keyboard shortcuts for multi-tab management (Alt+T new tab, Alt+W close tab).
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
        if (e.key.toLowerCase() === "t") {
          e.preventDefault();
          const res = openNewDraftTab(tabsStateRef.current, getDefaultDraftContext());
          setTabsState(res.state);
          if (res.tab) {
            syncUrlConversationParam(null, "push");
            requestAnimationFrame(() => textareaRef.current?.focus());
          }
        } else if (e.key.toLowerCase() === "w") {
          e.preventDefault();
          const current = getActiveTab(tabsStateRef.current);
          const next = closeTab(tabsStateRef.current, current.tabId, getDefaultDraftContext());
          setTabsState(next);
          syncUrlConversationParam(getActiveTab(next).conversationId, "replace");
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [getDefaultDraftContext]);

  useEffect(() => {
    if (!mobileSessionsOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileSessionsOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileSessionsOpen]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [activeTab.tabId, activeTab.messages.length, activeTab.approval?.approval_id, activeTab.activityLog.length]);

  // --- Tab actions ---
  const handleSelectTab = (tabId: string) => {
    const target = tabsStateRef.current.tabs.find((t) => t.tabId === tabId);
    setTabsState((prev) => selectTab(prev, tabId));
    if (target) {
      syncUrlConversationParam(target.conversationId, "push");
    }
  };

  const handleNewTab = () => {
    const res = openNewDraftTab(tabsStateRef.current, getDefaultDraftContext());
    setTabsState(res.state);
    setMobileSessionsOpen(false);
    if (res.tab) {
      syncUrlConversationParam(null, "push");
      requestAnimationFrame(() => textareaRef.current?.focus());
    }
  };

  const handleCloseTab = (tabId: string) => {
    const next = closeTab(tabsStateRef.current, tabId, getDefaultDraftContext());
    setTabsState(next);
    syncUrlConversationParam(getActiveTab(next).conversationId, "replace");
  };

  const handleOpenHistoryConversation = (conv: Conversation) => {
    setMobileSessionsOpen(false);
    const res = openConversationTab(tabsStateRef.current, conv, projects);
    setTabsState(res.state);
    if (res.tab) {
      syncUrlConversationParam(conv.id, "push");
      if (!res.tab.hydrated && !res.tab.hydrating) {
        void hydrateTab(res.tab.tabId, conv.id);
      }
    }
  };

  const decideApproval = (tabId: string, conversationId: string | null, approvalId: string, approved: boolean, note?: string) => {
    wsClient.send({
      type: "approval_decision",
      approval_id: approvalId,
      conversation_id: conversationId || undefined,
      approved,
      note,
    });
    setTabsState((prev) =>
      updateTab(prev, tabId, (tab) => ({
        ...tab,
        approval: tab.approval?.approval_id === approvalId ? null : tab.approval,
        currentActivity: approved ? "Applying approved change…" : "Change rejected — adapting plan…",
      }))
    );
  };

  const handleResume = async (tabId: string, conversationId: string | null) => {
    if (!conversationId) return;
    const snapshot = tabsStateRef.current.tabs.find((t) => t.tabId === tabId);
    if (!snapshot || snapshot.runStatus === "running") return;
    const acknowledgeAmbiguousSideEffect = Boolean(
      snapshot.runRecord?.recovery_assessment?.ambiguous_in_flight_tool_call
    );
    if (acknowledgeAmbiguousSideEffect) {
      const confirmed = window.confirm(
        "A tool operation was still in progress when Forge lost its workflow heartbeat. Before resuming, inspect the current workspace and verify whether that command or edit completed or is still running. Forge cannot guarantee exactly-once execution. Have you completed that inspection and want to continue with a fresh, approval-gated run?"
      );
      if (!confirmed) return;
    }

    setTabsState((prev) =>
      updateTab(prev, tabId, (tab) => ({
        ...tab,
        error: null,
        runStatus: "running",
        currentActivity: "Inspecting saved work before resuming…",
      }))
    );

    try {
      setRevert((current) => (current?.tabId === tabId ? null : current));
      await api.resumeConversation(conversationId, acknowledgeAmbiguousSideEffect);
      await hydrateTab(tabId, conversationId);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Could not resume this task.";
      setTabsState((prev) =>
        updateTab(prev, tabId, (tab) => ({
          ...tab,
          runStatus: "failed",
          currentActivity: null,
          error: msg,
        }))
      );
    }
  };

  const handleCancel = (tabId: string, conversationId: string | null) => {
    if (!conversationId) return;
    wsClient.send({ type: "cancel", conversation_id: conversationId });
    setTabsState((prev) =>
      updateTab(prev, tabId, (tab) => ({
        ...tab,
        cancelling: true,
        approval: null,
        currentActivity: "Stopping at next safe boundary…",
      }))
    );
  };

  // Fallback poller bound strictly to (targetTabId, targetConvId) — never touches other tabs or closed tabs.
  const waitForReply = async (targetTabId: string, targetConvId: string, baseline: number): Promise<boolean> => {
    const sendSeq = sendSeqRef.current.get(targetTabId);
    // Poll every 1.5s for the first 2 minutes, then every 5s for up to 10 more minutes
    // so slow local CPU models stay visibly running (with Stop available) instead of desyncing.
    for (let i = 0; i < 200; i++) {
      const delayMs = i < 80 ? 1500 : 5000;
      await new Promise((r) => setTimeout(r, delayMs));
      const currentTab = tabsStateRef.current.tabs.find((t) => t.tabId === targetTabId);
      // Tab was closed or already transitioned off running via WebSocket completion/error.
      if (!currentTab || currentTab.conversationId !== targetConvId) return true;
      if (currentTab.runStatus !== "running") return true;
      if (sendSeqRef.current.get(targetTabId) !== sendSeq) return true;

      if (i === 80) {
        setTabsState((prev) =>
          updateTab(prev, targetTabId, (tab) => {
            if (tab.conversationId !== targetConvId || tab.runStatus !== "running" || tab.approval) return tab;
            return {
              ...tab,
              currentActivity: "Still running in the background (you can switch tabs or press Stop)…",
            };
          })
        );
      }

      try {
        const [msgs, run] = await Promise.all([
          api.getMessages(targetConvId),
          i % 4 === 0 || i >= 80 ? api.getConversationRun(targetConvId).catch(() => null) : Promise.resolve(null),
        ]);
        const replies = msgs.filter((m: Message) => {
          const r = String(m.role).toLowerCase();
          return r === "assistant" || r === "system";
        });
        if (sendSeqRef.current.get(targetTabId) !== sendSeq) return true;
        if (replies.length > baseline) {
          const latest = replies[replies.length - 1];
          const finalRun = run ?? (await api.getConversationRun(targetConvId).catch(() => null));
          setTabsState((prev) =>
            updateTab(prev, targetTabId, (tab) => {
              if (tab.conversationId !== targetConvId) return tab;
              const nextMessage: StudioChatMsg = {
                id: latest.id,
                role: String(latest.role).toLowerCase() === "system" ? "system" : "assistant",
                content: latest.content,
              };
              const existingIdx = tab.messages.findIndex((item) => item.id === latest.id);
              const nextMessages =
                existingIdx >= 0
                  ? tab.messages.map((item, idx) => (idx === existingIdx ? nextMessage : item))
                  : [...tab.messages.filter((item) => item.id !== "pending"), nextMessage];
              return {
                ...tab,
                messages: nextMessages,
                runRecord: finalRun ?? tab.runRecord,
                runStatus: finalRun?.status === "CANCELLED" ? "cancelled" : finalRun?.status === "FAILED" ? "failed" : "completed",
                streamingText: "",
                currentActivity: null,
                approval: null,
                cancelling: false,
                activityLog: tab.activityLog.map((item) =>
                  item.status === "running" ? { ...item, status: "done" as const } : item
                ),
              };
            })
          );
          return true;
        }
        // Surface any live pending approval discovered via run polling if WS missed it
        if (run?.pending_approval?.approval_id && run.pending_approval.proposal) {
          setTabsState((prev) =>
            updateTab(prev, targetTabId, (tab) => {
              if (tab.conversationId !== targetConvId || tab.approval) return tab;
              return {
                ...tab,
                approval: {
                  approval_id: run.pending_approval!.approval_id,
                  conversation_id: run.pending_approval!.conversation_id,
                  proposal: run.pending_approval!.proposal as StudioApproval["proposal"],
                },
                currentActivity: "Waiting for your approval…",
              };
            })
          );
        }
        // If backend run became stale or terminal without a new message, stop polling cleanly
        if (run && (run.resume_available || (run.status && run.status !== "RUNNING"))) {
          setTabsState((prev) =>
            updateTab(prev, targetTabId, (tab) => {
              if (tab.conversationId !== targetConvId) return tab;
              return {
                ...tab,
                runRecord: run,
                runStatus: run.status === "CANCELLED" ? "cancelled" : run.status === "FAILED" ? "failed" : "idle",
                currentActivity: null,
                cancelling: false,
                error: run.resume_available
                  ? "This task was interrupted or stopped making progress. Resume will inspect the current project and require approval before any changes."
                  : run.error || tab.error,
                messages: tab.messages.filter((m) => m.id !== "pending"),
              };
            })
          );
          return true;
        }
      } catch {
        /* keep polling */
      }
    }
    return false;
  };

  const handleSend = async (preset?: { text: string; agentMode: StudioAgentMode }) => {
    const targetTab = getActiveTab(tabsStateRef.current);
    const targetTabId = targetTab.tabId;
    const text = preset?.text ?? targetTab.draftText.trim();
    if (!text || targetTab.runStatus === "running" || !canSubmitTask) return;

    const boundProjectId = targetTab.projectId || activeProject?.id || undefined;
    const boundProject = boundProjectId ? projects.find((p) => p.id === boundProjectId) || null : null;
    const boundIsFullStack = boundProject
      ? normalizeProjectSettingsForUI(boundProject.settings).is_fullstack
      : false;
    const boundWorkMode: StudioWorkMode | undefined = boundIsFullStack ? targetTab.workMode : undefined;
    const boundAgentMode = preset?.agentMode ?? targetTab.agentMode;
    const boundModelId = targetTab.modelId || undefined;

    sendSeqRef.current.set(targetTabId, (sendSeqRef.current.get(targetTabId) ?? 0) + 1);
    setRevert((current) => (current?.tabId === targetTabId ? null : current));
    const userMsg: StudioChatMsg = { id: `u-${Date.now()}`, role: "user", content: text };

    setTabsState((prev) =>
      updateTab(prev, targetTabId, (tab) => ({
        ...tab,
        error: null,
        runStatus: "running",
        agentMode: boundAgentMode,
        draftText: preset ? tab.draftText : "",
        streamingText: "",
        activityLog: [],
        audit: null,
        activityOpen: true,
        currentActivity: "Planning task…",
        approval: null,
        cancelling: false,
        messages: [...tab.messages, userMsg, { id: "pending", role: "assistant", content: "", pending: true }],
      }))
    );

    try {
      let convId = targetTab.conversationId;
      if (!convId) {
        const shortTitle = text.slice(0, 64) || "Studio task";
        const conv = await api.createConversation({
          project_id: boundProjectId,
          title: shortTitle,
          model_id: boundModelId,
          agent_type: agentModeToApiType(boundAgentMode),
          work_mode: boundWorkMode,
          execution_mode: targetTab.executionMode,
        });
        convId = conv.id;
        setConversations((prev) => [conv, ...prev.filter((c) => c.id !== conv.id)]);
        // Attach authoritative API conversation (including server title) strictly to targetTabId.
        setTabsState((prev) => attachConversationToTab(prev, targetTabId, conv, projects));
        if (tabsStateRef.current.activeTabId === targetTabId) {
          syncUrlConversationParam(conv.id, "replace");
        }
      }

      const existing = await api.getMessages(convId).catch(() => [] as Message[]);
      const baseline = existing.filter((m: Message) => {
        const r = String(m.role).toLowerCase();
        return r === "assistant" || r === "system";
      }).length;

      await api.sendMessage(convId, {
        content: text,
        role: "user",
        work_mode: boundWorkMode,
        model_override: boundModelId,
        agent_mode: boundAgentMode,
        execution_mode: targetTab.executionMode,
        audit: window.localStorage.getItem("forge.audit") !== "off",
      });

      const got = await waitForReply(targetTabId, convId, baseline);
      if (!got) {
        const latestRun = await api.getConversationRun(convId).catch(() => null);
        const stillRunning = Boolean(latestRun && latestRun.status === "RUNNING" && !latestRun.resume_available);
        setTabsState((prev) =>
          updateTab(prev, targetTabId, (tab) => {
            if (tab.conversationId !== convId || tab.runStatus !== "running") return tab;
            if (stillRunning) {
              return {
                ...tab,
                runRecord: latestRun ?? tab.runRecord,
                currentActivity: "Still running in the background — live updates will appear here or press Stop.",
              };
            }
            return {
              ...tab,
              runRecord: latestRun ?? tab.runRecord,
              runStatus: "idle",
              currentActivity: null,
              cancelling: false,
              messages: [
                ...tab.messages.filter((m) => m.id !== "pending"),
                {
                  id: `t-${Date.now()}`,
                  role: "system",
                  content:
                    "This task is still running in the background. Live updates will appear here when it completes, or refresh the session to check status.",
                },
              ],
            };
          })
        );
      }
    } catch (err: unknown) {
      const errMsg =
        err instanceof Error
          ? err.message
          : "Could not start the task. Verify the backend, local agent, and model provider are ready.";
      setTabsState((prev) =>
        updateTab(prev, targetTabId, (tab) => ({
          ...tab,
          runStatus: "failed",
          streamingText: "",
          currentActivity: null,
          cancelling: false,
          messages: tab.messages.filter((m) => m.id !== "pending"),
          error: errMsg,
        }))
      );
    } finally {
      if (tabsStateRef.current.activeTabId === targetTabId) {
        textareaRef.current?.focus();
      }
    }
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void handleSend();
    }
  };

  // Map open tabs by conversationId for History badges
  const openTabByConvId = useMemo(() => {
    const map = new Map<string, (typeof tabsState.tabs)[number]>();
    for (const t of tabsState.tabs) {
      if (t.conversationId) map.set(t.conversationId, t);
    }
    return map;
  }, [tabsState.tabs]);

  const activeProjects = useMemo(
    () => projects.filter((p) => p.status !== "ARCHIVED"),
    [projects]
  );

  const renderSessionsList = () => (
    <div className="flex h-full flex-col">
      <div className="p-3 border-b border-border/80 flex items-center justify-between gap-2">
        <h2 className="px-1 text-sm font-bold">Your tasks</h2>
        {mobileSessionsOpen && (
          <button
            type="button"
            onClick={() => setMobileSessionsOpen(false)}
            aria-label="Close sessions list"
            className="lg:hidden p-1.5 rounded-md text-slate-400 hover:text-foreground hover:bg-surface-elevated"
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-2 space-y-1">
        {loadingConversations ? (
          <div className="flex items-center gap-2 px-2.5 py-4 text-xs text-slate-400">
            <Loader2 className="h-3.5 w-3.5 animate-spin motion-reduce:animate-none" />
            Loading sessions…
          </div>
        ) : conversationsError ? (
          <div className="rounded-lg border border-rose-500/25 bg-rose-500/10 p-2.5 text-xs text-rose-200 space-y-2">
            <p>{conversationsError}</p>
            <button
              type="button"
              onClick={() => void loadConversations()}
              className="inline-flex items-center gap-1 font-medium text-rose-100 underline underline-offset-2"
            >
              <RotateCw className="h-3 w-3" /> Retry
            </button>
          </div>
        ) : conversations.length === 0 ? (
          <p className="px-2.5 py-6 text-xs text-slate-500 text-center">
            No tasks yet. What you start appears here.
          </p>
        ) : (
          conversations.map((c) => {
            const isActiveConv = c.id === activeTab.conversationId;
            const openTab = openTabByConvId.get(c.id);
            const isRunning = openTab?.runStatus === "running";
            const needsApproval = Boolean(openTab?.approval);
            return (
              <button
                key={c.id}
                type="button"
                onClick={() => handleOpenHistoryConversation(c)}
                className={`w-full text-left rounded-lg px-2.5 py-2 transition cursor-pointer  ${
                  isActiveConv
                    ? "bg-surface-elevated text-foreground border border-border-strong"
                    : "text-slate-400 hover:text-slate-200 hover:bg-surface-elevated/60 border border-transparent"
                }`}
              >
                <div className="flex items-center gap-2">
                  {needsApproval ? (
                    <ShieldAlert className="h-3.5 w-3.5 shrink-0 text-ember-hot" aria-label="Approval required" />
                  ) : isRunning ? (
                    <Loader2 className="h-3.5 w-3.5 shrink-0 text-iris-bright animate-spin motion-reduce:animate-none" aria-label="Running" />
                  ) : (
                    <MessageSquare className={`h-3.5 w-3.5 shrink-0 ${isActiveConv ? "text-ember-hot" : "text-slate-500"}`} />
                  )}
                  <span className="text-xs font-medium truncate flex-1">{c.title || "Untitled task"}</span>
                  {openTab && !isActiveConv && (
                    <span className="h-1.5 w-1.5 rounded-full bg-ember/70 shrink-0" title="Open in a tab" />
                  )}
                </div>
                {c.updated_at && (
                  <p className="mt-0.5 pl-5.5 text-[11px] text-slate-500">{formatRelativeDate(c.updated_at)}</p>
                )}
              </button>
            );
          })
        )}
      </div>
    </div>
  );

  return (
    <div className="flex h-full min-h-0 w-full overflow-hidden">
      {/* Desktop Sessions Rail */}
      <aside
        aria-label="Task sessions"
        className={`${previewDocked ? "hidden" : "hidden lg:flex"} w-60 shrink-0 flex-col border-r border-border bg-background`}
      >
        {renderSessionsList()}
      </aside>

      {/* Mobile Sessions Drawer */}
      {mobileSessionsOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden" role="dialog" aria-modal="true" aria-label="Task sessions">
          <div
            aria-hidden="true"
            data-testid="mobile-sessions-backdrop"
            className="fixed inset-0 bg-[#06281f]/60 backdrop-blur-xs"
            onClick={() => setMobileSessionsOpen(false)}
          />
          <div className="relative z-10 h-full w-72 max-w-[85vw] border-r border-border bg-[var(--color-background)]">
            {renderSessionsList()}
          </div>
        </div>
      )}

      {/* Main Agent Workspace */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Multi-Tab Strip — integrated directly below app shell and above workspace toolbar */}
        <StudioTabStrip
          tabs={tabsState.tabs}
          activeTabId={tabsState.activeTabId}
          projects={projects}
          limitWarning={tabsState.limitWarning}
          onSelectTab={handleSelectTab}
          onCloseTab={handleCloseTab}
          onNewTab={handleNewTab}
          onDismissLimitWarning={() =>
            setTabsState((prev) => (prev.limitWarning ? { ...prev, limitWarning: null } : prev))
          }
        />

        {/* Compact Workspace & Mode Control Bar (bound to the active tab) */}
        <div
          id="studio-tabpanel"
          role="tabpanel"
          aria-labelledby={`studio-tab-${activeTab.tabId}`}
          className="flex min-h-0 flex-1 flex-col overflow-hidden"
        >
          <div className="shrink-0 border-b border-border bg-surface/50 px-4 py-2.5 sm:px-6 flex flex-wrap items-center justify-between gap-2.5">
            <div className="flex flex-wrap items-center gap-2 min-w-0">
              <button
                type="button"
                onClick={() => setMobileSessionsOpen(true)}
                aria-label="Open task history"
                className="lg:hidden inline-flex items-center gap-1.5 h-8 rounded-lg border border-border bg-surface-elevated px-2.5 text-xs font-medium text-slate-200 hover:border-border-strong"
              >
                <History className="h-3.5 w-3.5 text-slate-400" />
                <span>History</span>
              </button>

              {/* Per-tab project context */}
              <div className="flex items-center gap-1.5 min-w-0">
                {!activeTab.conversationId && activeProjects.length > 1 ? (
                  <div className="relative inline-flex items-center">
                    <FolderOpen
                      className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-ember-hot"
                      aria-hidden="true"
                    />
                    <select
                      aria-label="Select project for this draft tab"
                      value={tabProject?.id || ""}
                      onChange={(e) => {
                        const nextProj = activeProjects.find((p) => p.id === e.target.value) || null;
                        setTabsState((prev) =>
                          updateTab(prev, activeTab.tabId, (tab) => ({
                            ...tab,
                            projectId: nextProj?.id ?? null,
                            projectName: nextProj?.name ?? null,
                            projectMissing: false,
                            workMode: "fullstack",
                          }))
                        );
                      }}
                      className="h-8 rounded-lg border border-border-strong bg-surface-elevated pl-8 pr-7 text-xs font-medium text-slate-100 hover:border-ember/40  max-w-[220px] sm:max-w-[260px] truncate cursor-pointer"
                    >
                      {activeProjects.map((p) => (
                        <option key={p.id} value={p.id} className="bg-[var(--color-background)] text-slate-100">
                          {p.name}
                        </option>
                      ))}
                    </select>
                  </div>
                ) : (
                  <Link
                    href="/projects"
                    className={`inline-flex items-center gap-2 h-8 rounded-lg border px-2.5 text-xs font-medium transition max-w-[220px] sm:max-w-[280px]  ${
                      tabProjectMissing
                        ? "border-rose-500/35 bg-rose-500/10 text-rose-200"
                        : tabProjectName
                          ? "border-border-strong bg-surface-elevated text-slate-100 hover:border-ember/40"
                          : isChat
                            ? "border-border text-slate-400 hover:text-foreground"
                            : "border-amber-500/35 bg-amber-500/10 text-amber-200 hover:bg-amber-500/15"
                    }`}
                    title={tabRootPath || "Choose a project"}
                  >
                    <FolderOpen
                      className={`h-3.5 w-3.5 shrink-0 ${
                        tabProjectMissing
                          ? "text-rose-400"
                          : tabProjectName
                            ? "text-ember-hot"
                            : isChat ? "" : "text-amber-300"
                      }`}
                    />
                    <span className="truncate">
                      {tabProjectMissing
                        ? `${tabProjectName || "Project"} (unavailable)`
                        : tabProjectName || "Choose a project"}
                    </span>
                  </Link>
                )}

                {tabProject && (
                  <Link
                    href={`/projects/${tabProject.id}`}
                    className="hidden xl:inline-flex items-center h-8 rounded-lg border border-border px-2 text-xs text-slate-400 hover:text-foreground hover:border-border-strong transition"
                    title="Open project details, repository map, memory, and Full Stack settings"
                  >
                    Details
                  </Link>
                )}
              </div>

              {/* Persisted per-conversation execution mode. */}
              <div role="group" aria-label="Execution mode" className="inline-flex items-center rounded-lg border border-border bg-background/70 p-0.5">
                {(["CHAT", "AGENT"] as const).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    aria-pressed={activeTab.executionMode === mode}
                    onClick={() => setTabsState((prev) =>
                      updateTab(prev, activeTab.tabId, (tab) => ({ ...tab, executionMode: mode }))
                    )}
                    className={"min-h-8 px-3 py-1 rounded-md text-xs font-semibold transition cursor-pointer " +
                      (activeTab.executionMode === mode ? "bg-surface-elevated text-foreground" : "text-slate-400 hover:text-slate-200")}
                    title={mode === "CHAT" ? "Normal assistant conversation; no repository tools or file changes" : "Engineering agent with planning, tools, approvals and verification"}
                  >
                    {mode === "CHAT" ? "Chat" : "Agent"}
                  </button>
                ))}
              </div>

              {/* Per-tab Full Stack work mode selector */}
              {activeTab.executionMode === "AGENT" && isFullStackProject && (
                <div
                  role="group"
                  aria-label="Project work mode"
                  className="inline-flex items-center rounded-lg border border-border bg-background/70 p-0.5"
                >
                  {(
                    [
                      ["fullstack", "Full Stack"],
                      ["frontend", "Frontend"],
                      ["backend", "Backend"],
                    ] as const
                  ).map(([id, label]) => (
                    <button
                      key={id}
                      type="button"
                      aria-pressed={activeTab.workMode === id}
                      onClick={() =>
                        setTabsState((prev) =>
                          updateTab(prev, activeTab.tabId, (tab) => ({ ...tab, workMode: id }))
                        )
                      }
                      className={`min-h-8 px-2 py-1 rounded-md text-xs font-medium transition cursor-pointer ${
                        activeTab.workMode === id
                          ? "bg-surface-elevated text-foreground"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {/* Integrated Files / Git / Terminal Tools Panel Toggle */}
              {activeTab.executionMode === "AGENT" && <button
                type="button"
                onClick={() => {
                  setPreviewOpen(false);
                  setToolsOpen((v) => !v);
                }}
                aria-pressed={toolsOpen}
                aria-label="Toggle files, Git, and terminal panel"
                className={`inline-flex items-center gap-1.5 h-8 rounded-lg border px-2.5 text-xs font-medium transition cursor-pointer  ${
                  toolsOpen
                    ? "border-primary bg-primary text-on-primary"
                    : "border-border bg-surface-elevated text-slate-200 hover:border-border-strong"
                }`}
              >
                <PanelRight className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Tools</span>
              </button>}

              {activeTab.executionMode === "AGENT" && agentConnected && tabWorkspaceId && (
                <button
                  type="button"
                  onClick={() => (previewOpen ? setPreviewOpen(false) : openPreview())}
                  aria-pressed={previewOpen}
                  aria-label="Preview"
                  className={`inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium transition ${
                    previewOpen ? "border-primary bg-primary text-on-primary" : "border-border bg-surface-elevated text-slate-200 hover:border-border-strong"
                  }`}
                >
                  <Eye aria-hidden className="h-3.5 w-3.5" /> <span className="hidden sm:inline">Preview</span>
                </button>
              )}
            </div>
          </div>

          {/* Scrollable Workspace Content */}
          <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto px-4 py-5 sm:px-6">
            <div className="mx-auto w-full max-w-3xl space-y-5">
              {/* Store / API Load Error Banner */}
              {storeError && (
                <div
                  role="alert"
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200"
                >
                  <div className="flex items-start gap-2.5">
                    <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-rose-400" />
                    <div>
                      <p className="font-medium text-rose-100">Could not load workspace state</p>
                      <p className="text-xs text-rose-200/80 mt-0.5">{storeError}</p>
                    </div>
                  </div>
                  <Button type="button" size="sm" variant="outline" onClick={() => void refreshAll()}>
                    <RotateCw className="h-3.5 w-3.5" /> Retry
                  </Button>
                </div>
              )}

              {/* Missing / Archived Project Warning for Saved Conversation */}
              {tabProjectMissing && (
                <div
                  role="alert"
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-500/35 bg-amber-500/10 px-4 py-3 text-xs text-amber-100"
                >
                  <div className="flex items-start gap-2.5">
                    <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-amber-300" />
                    <div>
                      <p className="font-semibold text-amber-100">Project unavailable for this conversation</p>
                      <p className="text-amber-200/85 mt-0.5">
                        The project linked to this tab was deleted or archived. To protect your other projects, Forge
                        will not redirect this conversation automatically. Open a new tab to continue in an active project.
                      </p>
                    </div>
                  </div>
                  <Button type="button" size="sm" variant="secondary" onClick={handleNewTab}>
                    <Plus className="h-3.5 w-3.5" /> New tab
                  </Button>
                </div>
              )}

              {activeTab.executionMode === "AGENT" && (activeTab.messages.length > 0 || sending) && <ForgeRail key={activeTab.tabId} tab={activeTab} />}
              <ModelSwitchNotice conversationId={activeTab.conversationId} />

              {/* Contextual Prerequisite Setup Card */}
              {storesLoaded && missingItems.length > 0 && (
                <section
                  aria-label="Workspace setup checklist"
                  className="rounded-lg border border-border-strong bg-surface p-4 sm:p-5 space-y-4"
                >
                  <div className="space-y-1">
                    <h2 className="text-base font-semibold text-foreground">
                      {isChat ? "Add a model to start chatting" : "Finish setup to let the agent build"}
                    </h2>
                    <p className="text-sm text-slate-400">
                      {isChat
                        ? "Several providers offer free keys. It takes about a minute."
                        : "The agent needs a model to think with, your computer to work on, and a project folder."}
                    </p>
                  </div>

                  <ol className="space-y-2.5">
                    {(isChat ? (["model"] as const) : (["model", "device", "project"] as const)).map((id, index) => {
                      const step = readiness[id];
                      const missing = readiness.missingItems.find((item) => item.id === id);
                      return (
                        <li
                          key={id}
                          className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3.5 ${
                            step.ready ? "border-emerald-500/25 bg-emerald-500/[0.04]" : "border-border bg-background/50"
                          }`}
                        >
                          <div className="flex items-start gap-3 min-w-0">
                            {step.ready ? (
                              <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0 mt-0.5" />
                            ) : (
                              <Circle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
                            )}
                            <div className="min-w-0">
                              <p className="text-sm font-medium text-slate-100">
                                {isChat ? "" : `${index + 1}. `}
                                {{ model: step.ready ? "Model" : "Add a free model", device: "Connect your computer", project: "Choose a project" }[id]}
                              </p>
                              <p className="text-xs text-slate-400 mt-0.5 break-words">{step.detail}</p>
                            </div>
                          </div>
                          {missing && (id === "device" ? (
                            <Button type="button" size="sm" variant="secondary" onClick={() => setIsPairingDialogOpen(true)}>
                              {missing.actionLabel}
                            </Button>
                          ) : (
                            <Link
                              href={missing.href || "/"}
                              className="inline-flex h-8 items-center rounded-md border border-border-strong px-3 text-xs font-medium text-slate-100 hover:bg-surface-elevated"
                            >
                              {missing.actionLabel}
                            </Link>
                          ))}
                        </li>
                      );
                    })}
                  </ol>
                  {!isChat && readiness.model.ready && !activeTab.conversationId && (
                    <p className="text-sm text-slate-400">
                      Only have a question?{" "}
                      <button
                        type="button"
                        onClick={() =>
                          setTabsState((prev) => updateTab(prev, activeTab.tabId, (tab) => ({ ...tab, executionMode: "CHAT" })))
                        }
                        className="cursor-pointer font-medium text-primary underline underline-offset-4"
                      >
                        Chat now
                      </button>
                      , no setup needed.
                    </p>
                  )}
                </section>
              )}

              {/* Hydrating state for a saved conversation tab */}
              {activeTab.hydrating && activeTab.messages.length === 0 && (
                <div className="flex items-center justify-center gap-2 py-12 text-sm text-slate-400">
                  <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none text-iris-bright" />
                  <span>Loading conversation…</span>
                </div>
              )}

              {/* Empty State when ready and no messages yet */}
              {!activeTab.hydrating && activeTab.messages.length === 0 && storesLoaded && missingItems.length === 0 && !tabProjectMissing && (
                <div className="space-y-6 py-10">
                  <div className="space-y-2">
                    <h1 className="text-3xl font-bold">
                      {isChat ? "Ask me anything" : `What should we build in ${tabProjectName}?`}
                    </h1>
                    <p className="max-w-lg text-base text-muted-foreground">
                      {isChat
                        ? "Chat answers questions. It cannot see or change your files."
                        : "Describe what you want in your own words. You see every change and command before it happens, and you can undo a run."}
                    </p>
                  </div>

                  <div className="grid gap-2.5 sm:grid-cols-2 text-left">
                    {(isChat ? CHAT_EXAMPLES : EXAMPLES).map((ex) => (
                      <button
                        key={ex}
                        type="button"
                        onClick={() => {
                          setTabsState((prev) =>
                            updateTab(prev, activeTab.tabId, (tab) => ({ ...tab, draftText: ex }))
                          );
                          textareaRef.current?.focus();
                        }}
                        className="rounded-lg border border-border p-3.5 text-left text-sm leading-6 text-slate-300 transition-colors cursor-pointer hover:border-border-strong hover:bg-surface"
                      >
                        {ex}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {/* Conversation Messages */}
              {activeTab.messages.length > 0 && (
                <div className="space-y-6">
                  {activeTab.messages.map((m) =>
                    m.role === "system" ? (
                      <div
                        key={m.id}
                        className="rounded-xl border border-amber-500/25 bg-amber-500/10 px-4 py-2.5 text-xs leading-5 text-amber-200"
                      >
                        {m.content}
                      </div>
                    ) : (
                      <div key={m.id} className={`flex ${m.role === "user" ? "justify-end" : ""}`}>
                        <div
                          className={
                            m.role === "user"
                              ? "max-w-[85%] rounded-lg rounded-br-none bg-primary px-4 py-2.5 text-[15px] leading-6 text-on-primary"
                              : "w-full min-w-0 max-w-[70ch] text-slate-200"
                          }
                        >
                          {m.pending ? (
                            <span className="flex items-center gap-2 text-sm text-slate-300">
                              <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none text-iris-bright" />
                              <span>{activeTab.currentActivity || "Working on your request…"}</span>
                            </span>
                          ) : m.role === "assistant" ? (
                            <MarkdownLite text={m.content} />
                          ) : (
                            <p className="whitespace-pre-wrap break-words">{m.content}</p>
                          )}
                        </div>
                      </div>
                    )
                  )}
                </div>
              )}

              {/* Visible Task Activity & Modified Files Summary */}
              {(activeTab.activityLog.length > 0 ||
                activeTab.runRecord?.resume_available ||
                (activeTab.runRecord?.modified_files && activeTab.runRecord.modified_files.length > 0) ||
                (activeTab.runRecord?.executed_commands && activeTab.runRecord.executed_commands.length > 0) ||
                activeTab.runRecord?.events?.some((event) => event.type === "skills_activated")) && (
                <section
                  aria-label="Task activity"
                  className="rounded-xl border border-border bg-surface/75 overflow-hidden"
                >
                  <button
                    type="button"
                    onClick={() =>
                      setTabsState((prev) =>
                        updateTab(prev, activeTab.tabId, (tab) => ({ ...tab, activityOpen: !tab.activityOpen }))
                      )
                    }
                    aria-expanded={activeTab.activityOpen}
                    className="w-full flex items-center justify-between px-4 py-2.5 text-xs font-medium text-slate-300 hover:bg-surface-elevated/60 transition cursor-pointer"
                  >
                    <span className="flex items-center gap-2">
                      <Wrench className="h-3.5 w-3.5 text-ember-hot" />
                      <span>
                        Task activity ({activeTab.activityLog.length} step{activeTab.activityLog.length === 1 ? "" : "s"})
                      </span>
                      {sending && <Loader2 className="h-3 w-3 animate-spin motion-reduce:animate-none text-iris-bright" />}
                    </span>
                    {activeTab.activityOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                  </button>

                  {activeTab.activityOpen && (
                    <div className="border-t border-border/70 px-4 py-3 space-y-3">
                      {activeTab.runRecord?.resume_available && (
                        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-500/25 bg-amber-500/5 px-3 py-2.5">
                          <p className="text-xs leading-5 text-amber-100">
                            {activeTab.runRecord.recovery_assessment?.ambiguous_in_flight_tool_call
                              ? "A tool operation may have partially completed. Inspect the workspace and check for commands still running before resuming. Forge will start a fresh run and require approval before changes."
                              : activeTab.runRecord.recovery_assessment?.resume_safety === "CHECKPOINT_INSPECTION_REQUIRED"
                                ? "A pre-write Git checkpoint was recorded. Inspect the current files and Git diff against that checkpoint before resuming. New writes and commands require approval."
                                : "This run stopped unexpectedly. Forge will inspect the current files and saved activity, then ask again before edits or commands."}
                          </p>
                          <Button
                            type="button"
                            size="sm"
                            onClick={() => void handleResume(activeTab.tabId, activeTab.conversationId)}
                            disabled={sending || tabProjectMissing}
                          >
                            <RotateCw className="h-3.5 w-3.5" /> Resume task
                          </Button>
                        </div>
                      )}
                      {activeTab.runRecord?.events?.some((event) => event.type === "skills_activated" && event.skill_ids?.length) && (
                        <div className="rounded-lg border border-iris/25 bg-iris/[0.05] p-3 space-y-2">
                          <p className="text-xs font-semibold text-iris-bright">Skills used by Forge</p>
                          <div className="flex flex-wrap gap-1.5">
                            {activeTab.runRecord.events.filter((event) => event.type === "skills_activated").flatMap((event) => (event.skill_ids || []).map((skillId, index) => ({ skillId, source: event.sources?.[index] || "unknown" }))).map(({ skillId, source }) => (
                              <span key={`${skillId}-${source}`} className="rounded-md border border-iris/25 bg-background/60 px-2 py-1 text-[11px] font-mono text-slate-200">{skillId}<span className="ml-1.5 text-[10px] text-slate-500">{source}</span></span>
                            ))}
                          </div>
                          <p className="text-[10px] text-slate-500">Only activated skill IDs and source metadata are recorded; skill instructions are never stored in run telemetry.</p>
                        </div>
                      )}
                      {activeTab.activityLog.length > 0 && (
                        <ol className="space-y-1.5">
                          {activeTab.activityLog.map((item) => (
                            <li key={item.id} className="flex items-center gap-2 text-xs text-slate-300">
                              {item.status === "running" ? (
                                <Loader2 className="h-3.5 w-3.5 animate-spin motion-reduce:animate-none text-iris-bright shrink-0" />
                              ) : item.status === "error" ? (
                                <AlertCircle className="h-3.5 w-3.5 text-rose-400 shrink-0" />
                              ) : (
                                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
                              )}
                              <span className="font-mono truncate">{item.label}</span>
                            </li>
                          ))}
                        </ol>
                      )}

                      {activeTab.runRecord?.modified_files && activeTab.runRecord.modified_files.length > 0 && (
                        <div className="pt-2 border-t border-border/60 space-y-2">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <p className="text-xs font-medium text-slate-400 flex items-center gap-1.5">
                              <FileCode2 className="h-3.5 w-3.5 text-emerald-400" /> Modified files
                            </p>
                            {activeTab.runRecord.checkpoint_id && tabWorkspaceId && !sending && (
                              <div className="flex items-center gap-1.5">
                                {confirmRevertTabId === activeTab.tabId ? (
                                  <>
                                    <span className="text-[11px] text-slate-300">
                                      Also removes anything you changed since. You can undo this.
                                    </span>
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="danger"
                                      disabled={revertingTabId === activeTab.tabId}
                                      onClick={async () => {
                                        const cpId = activeTab.runRecord?.checkpoint_id;
                                        if (!cpId || !tabWorkspaceId) return;
                                        setRevertingTabId(activeTab.tabId);
                                        setRevert(null);
                                        try {
                                          const res = await api.rollbackWorkspaceCheckpoint(tabWorkspaceId, cpId, true);
                                          if (res.success) {
                                            setRevert({ tabId: activeTab.tabId, text: "Folder restored to how it was before this run.", undoId: res.undo_checkpoint_id });
                                            setConfirmRevertTabId(null);
                                          } else {
                                            setTabsState((prev) =>
                                              updateTab(prev, activeTab.tabId, (t) => ({
                                                ...t,
                                                error: res.error || "Could not revert changes.",
                                              }))
                                            );
                                          }
                                        } catch (err: unknown) {
                                          setTabsState((prev) =>
                                            updateTab(prev, activeTab.tabId, (t) => ({
                                              ...t,
                                              error: err instanceof Error ? err.message : "Could not revert changes.",
                                            }))
                                          );
                                        } finally {
                                          setRevertingTabId(null);
                                        }
                                      }}
                                    >
                                      {revertingTabId === activeTab.tabId ? (
                                        <Loader2 className="h-3 w-3 animate-spin motion-reduce:animate-none" />
                                      ) : (
                                        <Undo2 className="h-3 w-3" />
                                      )}
                                      Confirm revert
                                    </Button>
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="outline"
                                      onClick={() => setConfirmRevertTabId(null)}
                                    >
                                      Cancel
                                    </Button>
                                  </>
                                ) : (
                                  <button
                                    type="button"
                                    onClick={() => setConfirmRevertTabId(activeTab.tabId)}
                                    className="inline-flex items-center gap-1 rounded-md border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 text-[11px] font-medium text-rose-200 hover:bg-rose-500/20 transition cursor-pointer"
                                    title={`Revert edits from this run to checkpoint ${activeTab.runRecord.checkpoint_id}`}
                                  >
                                    <Undo2 className="h-3 w-3" />
                                    Revert changes
                                  </button>
                                )}
                              </div>
                            )}
                          </div>
                          {revert?.tabId === activeTab.tabId && (
                            <p className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1.5 text-xs text-emerald-200">
                              {revert.text}
                              {revert.undoId && tabWorkspaceId && !sending && (
                                <button
                                  type="button"
                                  disabled={revertingTabId === activeTab.tabId}
                                  className="ml-2 cursor-pointer font-semibold underline underline-offset-2 disabled:opacity-50"
                                  onClick={async () => {
                                    const { tabId, undoId } = revert;
                                    setRevertingTabId(tabId);
                                    const res = await api
                                      .rollbackWorkspaceCheckpoint(tabWorkspaceId, undoId!, true)
                                      .catch(() => null);
                                    setRevertingTabId(null);
                                    setRevert(res?.success
                                      ? { tabId, text: "Revert undone." }
                                      : { tabId, undoId, text: "Could not undo the revert. Nothing further was changed." });
                                  }}
                                >
                                  Undo the revert
                                </button>
                              )}
                            </p>
                          )}
                          <div className="flex flex-wrap gap-1.5">
                            {activeTab.runRecord.modified_files.map((f) => (
                              <Link
                                key={f}
                                href="/workspace"
                                className="rounded-md border border-border bg-background px-2 py-0.5 text-xs font-mono text-slate-200 hover:border-ember/40"
                              >
                                {f}
                              </Link>
                            ))}
                          </div>
                        </div>
                      )}

                      {activeTab.runRecord?.executed_commands && activeTab.runRecord.executed_commands.length > 0 && (
                        <div className="pt-2 border-t border-border/60 space-y-1">
                          <p className="text-xs font-medium text-slate-400 flex items-center gap-1.5">
                            <Terminal className="h-3.5 w-3.5 text-iris-bright" /> Commands run (
                            {activeTab.runRecord.executed_commands.length})
                          </p>
                        </div>
                      )}
                    </div>
                  )}
                </section>
              )}

              {/* Per-tab Approval Card */}
              {activeTab.audit && <AuditCard audit={activeTab.audit} />}

              {changedPage && activeTab.runStatus === "completed" && tabWorkspaceId && agentConnected && (
                <div className="forge-plate flex flex-wrap items-center justify-between gap-3 rounded-xl p-4">
                  <p className="text-sm text-slate-300">This run changed a web page. See how it looks and try it out.</p>
                  <Button type="button" size="sm" onClick={openPreview}>
                    <Eye aria-hidden className="h-3.5 w-3.5" /> Open preview
                  </Button>
                </div>
              )}

              {activeTab.executionMode === "AGENT" && activeTab.agentMode === "plan_only" &&
                activeTab.runStatus === "completed" && (
                <div className="forge-plate flex flex-wrap items-center justify-between gap-3 rounded-xl p-4">
                  <p className="text-sm text-slate-300">
                    Happy with the plan? Building switches to Review mode, so each change waits for you.
                    Type a reply instead to revise it.
                  </p>
                  <Button
                    type="button"
                    size="sm"
                    disabled={!canSubmitTask}
                    onClick={() => void handleSend({ text: "Implement the plan above.", agentMode: "review" })}
                  >
                    Build this plan
                  </Button>
                </div>
              )}

              {activeTab.approval && (
                <ApprovalCard
                  approval={activeTab.approval}
                  key={activeTab.approval.approval_id}
                  onDecide={(ok, note) =>
                    decideApproval(
                      activeTab.tabId,
                      activeTab.conversationId,
                      activeTab.approval!.approval_id,
                      ok,
                      note
                    )
                  }
                />
              )}
            </div>
          </div>

          {/* Sticky Task Composer (bound to active tab's draftText and run status) */}
          <div className="shrink-0 border-t border-border bg-surface px-3 py-3 sm:px-6">
            <div className="mx-auto w-full max-w-3xl space-y-2">
              {activeTab.error && (
                <div
                  role="alert"
                  className="flex items-start justify-between gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200"
                >
                  <div className="flex items-start gap-2">
                    <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-rose-400" />
                    <span>{activeTab.error}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      setTabsState((prev) =>
                        updateTab(prev, activeTab.tabId, (tab) => ({ ...tab, error: null }))
                      )
                    }
                    aria-label="Dismiss error"
                    className="text-rose-300 hover:text-foreground shrink-0"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}

              {storesLoaded && !canSubmitTask && !storeError && !tabProjectMissing && activeTab.messages.length > 0 && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-500/25 bg-amber-500/[0.07] px-3 py-2 text-xs text-amber-200">
                  <span>
                    Required before sending:{" "}
                    {missingItems.map((p) => p.label.toLowerCase()).join(", ")}.
                  </span>
                  <div className="flex flex-wrap items-center gap-3">
                    {missingItems.map((item) =>
                      item.id === "device" ? (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => setIsPairingDialogOpen(true)}
                          className="font-semibold text-amber-100 underline underline-offset-2 cursor-pointer"
                        >
                          {item.actionLabel}
                        </button>
                      ) : (
                        <Link
                          key={item.id}
                          href={item.href || "/"}
                          className="font-semibold text-amber-100 underline underline-offset-2"
                        >
                          {item.actionLabel}
                        </Link>
                      )
                    )}
                  </div>
                </div>
              )}

              <div
                className={`flex items-end gap-2 rounded-lg border bg-surface p-2 transition ${
                  canSubmitTask
                    ? "border-border-strong focus-within:border-primary focus-within:ring-2 focus-within:ring-primary/20"
                    : "border-border opacity-75"
                }`}
              >
                <textarea
                  ref={textareaRef}
                  value={activeTab.draftText}
                  onChange={(e) => {
                    const value = e.target.value;
                    setTabsState((prev) =>
                      updateTab(prev, activeTab.tabId, (tab) => ({ ...tab, draftText: value }))
                    );
                  }}
                  onKeyDown={onKeyDown}
                  disabled={tabProjectMissing}
                  aria-label={isChat ? "Write a message" : "Describe a coding task"}
                  placeholder={
                    tabProjectMissing
                      ? "This conversation's project is unavailable. Open a new tab with an active project…"
                      : !canSubmitTask
                        ? "You can write now and send it once the setup above is done…"
                        : isChat
                          ? "Ask a question…"
                          : `Describe a task for ${tabProjectName}…`
                  }
                  rows={2}
                  className="flex-1 bg-transparent text-base sm:text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none resize-none px-2 py-1.5 max-h-40 disabled:cursor-not-allowed"
                />
                {sending ? (
                  <Button
                    type="button"
                    size="md"
                    variant="danger"
                    className="shrink-0 h-10 px-4"
                    onClick={() => handleCancel(activeTab.tabId, activeTab.conversationId)}
                    disabled={activeTab.cancelling || !activeTab.conversationId}
                    aria-label="Stop the running task"
                  >
                    {activeTab.cancelling ? (
                      <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />
                    ) : (
                      <Square className="h-4 w-4" />
                    )}
                    <span className="hidden sm:inline">{activeTab.cancelling ? "Stopping…" : "Stop"}</span>
                  </Button>
                ) : (
                  <Button
                    type="button"
                    size="md"
                    className="shrink-0 h-10 px-4"
                    onClick={() => void handleSend()}
                    disabled={!canSubmitTask || !activeTab.draftText.trim()}
                    aria-label="Send task to the agent"
                  >
                    <Send className="h-4 w-4" />
                    <span className="hidden sm:inline">Send</span>
                  </Button>
                )}
              </div>

              {/* What applies to the next message sits beside it. */}
              <div className="flex flex-wrap items-center gap-2">
              {/* Per-tab Model Selector */}
              {availableModels.length > 0 && (
                <div className="relative inline-flex items-center">
                  <Cpu
                    className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-slate-400"
                    aria-hidden="true"
                  />
                  <select
                    aria-label="Model for this tab"
                    value={activeTab.modelId || ""}
                    onChange={(e) => {
                      const val = e.target.value || null;
                      setTabsState((prev) =>
                        updateTab(prev, activeTab.tabId, (tab) => ({ ...tab, modelId: val }))
                      );
                    }}
                    className="h-8 rounded-lg border border-border bg-background/70 pl-8 pr-6 text-xs font-medium text-slate-200 hover:border-border-strong  max-w-[180px] sm:max-w-[210px] truncate cursor-pointer"
                    title="Select a preferred model for this tab (Auto uses the router default)"
                  >
                    <option value="" className="bg-[var(--color-background)] text-slate-100">
                      Auto model
                    </option>
                    {availableModels.map((m) => (
                      <option key={m.litellm_id} value={m.litellm_id} className="bg-[var(--color-background)] text-slate-100">
                        {m.model_id} · {m.provider_label}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              {/* Per-tab Agent Mode Segmented Control */}
              {activeTab.executionMode === "AGENT" && <div
                role="group"
                aria-label="Agent execution mode"
                className="inline-flex items-center rounded-lg border border-border bg-background/70 p-0.5"
              >
                {MODES.map((m) => {
                  const selected = activeTab.agentMode === m.id;
                  return (
                    <button
                      key={m.id}
                      type="button"
                      aria-pressed={selected}
                      onClick={() =>
                        setTabsState((prev) =>
                          updateTab(prev, activeTab.tabId, (tab) => ({ ...tab, agentMode: m.id }))
                        )
                      }
                      title={m.hint}
                      className={`min-h-8 px-2.5 py-1 rounded-md text-xs font-medium transition cursor-pointer  ${
                        selected
                          ? "bg-surface-elevated text-foreground shadow-xs"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {m.label}
                    </button>
                  );
                })}
              </div>}

              {activeTab.executionMode === "AGENT" && <AuditToggle />}
                <FreeLeft className="ml-auto text-xs text-muted-foreground" />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500 px-1">
                <span className="hidden sm:inline-flex items-center gap-1.5">
                  <CornerDownLeft className="h-3 w-3" />
                  <span>Enter to send · Shift+Enter for a new line</span>
                </span>
                {tabWorkstreamPath && (
                  <span className="font-mono truncate max-w-full sm:max-w-[300px]" title={tabWorkstreamPath}>
                    {isFullStackProject && activeTab.workMode !== "fullstack" ? `${activeTab.workMode}: ` : ""}
                    {tabWorkstreamPath}
                  </span>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>

      {previewOpen && tabWorkspaceId && (
        <LivePreview
          workspaceId={tabWorkspaceId}
          rootPath={tabRootPath}
          startAt={changedPage && !/^([A-Za-z]:|[\\/])/.test(changedPage) ? changedPage.replace(/\\/g, "/") : undefined}
          onClose={() => setPreviewOpen(false)}
          docked={wide}
          changes={fileChanges}
          onAsk={(request) => {
            if (!wide) setPreviewOpen(false);
            setTabsState((prev) =>
              updateTab(prev, activeTab.tabId, (tab) => ({
                ...tab,
                draftText: `${tab.draftText.trim() ? `${tab.draftText.trim()}\n\n` : ""}${request}`,
              }))
            );
            textareaRef.current?.focus();
          }}
        />
      )}

      {/* Desktop docked Tools Panel (Files, Git, Terminal) — scoped to active tab's project & workstream */}
      {toolsOpen && (
        <div className="hidden xl:flex h-full shrink-0">
          <StudioToolsDrawer
            open={toolsOpen}
            onClose={() => setToolsOpen(false)}
            workspaceId={tabWorkspaceId}
            rootPath={tabRootPath}
            activeWorkstreamPath={tabWorkstreamPath}
            agentConnected={agentConnected}
          />
        </div>
      )}

      {/* Tablet / Mobile slide-over Tools Drawer */}
      {toolsOpen && (
        <div className="fixed inset-0 z-40 flex justify-end xl:hidden" role="dialog" aria-modal="true" aria-label="Project tools">
          <div
            aria-hidden="true"
            className="fixed inset-0 bg-[#06281f]/60 backdrop-blur-xs"
            onClick={() => setToolsOpen(false)}
          />
          <div className="relative z-10 h-full w-full max-w-md">
            <StudioToolsDrawer
              open={toolsOpen}
              onClose={() => setToolsOpen(false)}
              workspaceId={tabWorkspaceId}
              rootPath={tabRootPath}
              activeWorkstreamPath={tabWorkstreamPath}
              agentConnected={agentConnected}
            />
          </div>
        </div>
      )}
    </div>
  );
}
