"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { wsClient } from "@/lib/ws";
import { Conversation, Message, RunRecord } from "@/types";
import { useDeviceStore } from "@/stores/device-store";
import { useAuthStore } from "@/stores/auth-store";
import { useUIStore } from "@/stores/ui-store";
import {
  Bot,
  Blocks,
  Send,
  Sparkles,
  FolderOpen,
  User2,
  Loader2,
  CornerDownLeft,
  Cpu,
  ChevronDown,
  ChevronRight,
  Check,
  CheckCircle2,
  Circle,
  Plus,
  Square,
  Laptop,
  AlertCircle,
  MessageSquare,
  History,
  X,
  RotateCw,
  FileCode2,
  Terminal,
  ShieldAlert,
  Wrench,
} from "lucide-react";

type ChatMsg = {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  pending?: boolean;
};

type ActivityItem = {
  id: string;
  label: string;
  tool?: string;
  status: "running" | "done" | "error";
};

type Proposal = {
  kind: "edit" | "command" | "commit";
  path?: string;
  diff?: string;
  additions?: number;
  deletions?: number;
  created?: boolean;
  command?: string;
  cwd?: string;
  repo_path?: string;
  message?: string;
};

type Approval = {
  approval_id: string;
  proposal: Proposal;
};

const MODES = [
  { id: "autonomous", label: "Autonomous", hint: "Plan, edit, and verify with your approval policy" },
  { id: "review", label: "Review", hint: "Pause for approval before edits and commands" },
  { id: "plan_only", label: "Plan only", hint: "Inspect the codebase and propose a plan without editing" },
] as const;

const EXAMPLES = [
  "Inspect this repository and summarize the architecture and entry points.",
  "Add input validation to the main form and write focused tests for it.",
  "Find where API errors are swallowed and surface clear error states.",
  "Update the README with accurate local setup and test commands.",
];

function toolLabel(tool: string, args: Record<string, unknown> | undefined): string {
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
        <strong key={k++} className="font-semibold text-white">
          {tok.slice(2, -2)}
        </strong>
      );
    } else {
      out.push(
        <code
          key={k++}
          className="font-mono text-[0.9em] bg-black/45 border border-white/10 px-1.5 py-0.5 rounded text-ember-hot"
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

function MarkdownLite({ text }: { text: string }) {
  const blocks: React.ReactNode[] = [];
  const lines = text.split("\n");
  let list: React.ReactNode[] = [];
  let inCode = false;
  let codeLines: string[] = [];

  const flushList = () => {
    if (list.length) {
      blocks.push(
        <ul key={`l-${blocks.length}`} className="list-disc pl-5 space-y-1 my-2 text-slate-200">
          {list}
        </ul>
      );
      list = [];
    }
  };

  lines.forEach((line, i) => {
    if (line.trim().startsWith("```")) {
      flushList();
      if (inCode) {
        blocks.push(
          <pre
            key={`code-${i}`}
            className="my-2.5 overflow-x-auto rounded-lg border border-border bg-black/50 p-3 font-mono text-xs leading-5 text-slate-200"
          >
            <code>{codeLines.join("\n")}</code>
          </pre>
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
    const li = line.match(/^\s*(?:[-*]|\d+\.)\s+(.*)/);
    if (h) {
      flushList();
      blocks.push(
        <div
          key={i}
          className={`font-semibold text-white ${h[1].length <= 2 ? "text-sm mt-3.5" : "text-sm mt-2.5"}`}
        >
          {renderInline(h[2])}
        </div>
      );
    } else if (li) {
      list.push(<li key={i}>{renderInline(li[1])}</li>);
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
      <pre
        key="code-unclosed"
        className="my-2.5 overflow-x-auto rounded-lg border border-border bg-black/50 p-3 font-mono text-xs leading-5 text-slate-200"
      >
        <code>{codeLines.join("\n")}</code>
      </pre>
    );
  }
  flushList();

  return <div className="space-y-0.5 text-sm">{blocks}</div>;
}

function DiffView({ diff }: { diff: string }) {
  const lines = diff.split("\n");
  return (
    <pre className="text-xs font-mono leading-5 max-h-72 overflow-auto rounded-lg bg-black/55 border border-border p-3">
      {lines.map((ln, i) => {
        let cls = "text-slate-400";
        if (ln.startsWith("+") && !ln.startsWith("+++")) cls = "text-emerald-300 bg-emerald-500/10";
        else if (ln.startsWith("-") && !ln.startsWith("---")) cls = "text-rose-300 bg-rose-500/10";
        else if (ln.startsWith("@@")) cls = "text-cyan-300";
        else if (ln.startsWith("+++") || ln.startsWith("---")) cls = "text-slate-500";
        return (
          <div key={i} className={`${cls} whitespace-pre-wrap break-all px-1`}>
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
  approval: Approval;
  onDecide: (approved: boolean) => void;
}) {
  const p = approval.proposal;
  const title =
    p.kind === "edit"
      ? `${p.created ? "Create" : "Edit"} ${p.path}`
      : p.kind === "command"
        ? "Run terminal command"
        : "Commit git changes";

  return (
    <div
      role="region"
      aria-label={`Approval required: ${title}`}
      className="animate-in rounded-xl border border-ember/40 bg-ember/[0.06] p-4 space-y-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <ShieldAlert className="h-4 w-4 text-ember-hot shrink-0" />
          <span className="text-sm font-semibold text-white truncate" title={title}>
            {title}
          </span>
        </div>
        {p.kind === "edit" && (
          <span className="text-xs font-mono shrink-0">
            <span className="text-emerald-300">+{p.additions ?? 0}</span>{" "}
            <span className="text-rose-300">−{p.deletions ?? 0}</span>
          </span>
        )}
      </div>

      <p className="text-xs text-slate-300">
        {p.kind === "edit"
          ? "Review the proposed diff below before applying it to your local workspace."
          : p.kind === "command"
            ? "Review this command carefully before allowing the local agent to execute it."
            : "Review the commit message before creating a local git commit."}
      </p>

      {p.kind === "edit" && p.diff && <DiffView diff={p.diff} />}
      {p.kind === "command" && (
        <pre className="text-xs font-mono rounded-lg bg-black/55 border border-border p-3 text-amber-200 whitespace-pre-wrap break-all">
          $ {p.command}
          {p.cwd ? `\n(in ${p.cwd})` : ""}
        </pre>
      )}
      {p.kind === "commit" && (
        <pre className="text-xs font-mono rounded-lg bg-black/55 border border-border p-3 text-slate-200 whitespace-pre-wrap break-all">
          {p.message}
        </pre>
      )}

      <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
        <Button type="button" variant="outline" size="sm" onClick={() => onDecide(false)}>
          Reject
        </Button>
        <Button type="button" variant="primary" size="sm" onClick={() => onDecide(true)}>
          {p.kind === "edit" ? "Approve & apply" : "Approve & run"}
        </Button>
      </div>
    </div>
  );
}

export default function AgentStudioPage() {
  const {
    devices,
    activeDevice,
    activeWorkspace,
    workspaces,
    projects,
    providers,
    hasLoadedDevices,
    hasLoadedWorkspaces,
    hasLoadedProviders,
    devicesError,
    workspacesError,
    providersError,
    activateWorkspace,
    createWorkspace,
    refreshAll,
  } = useDeviceStore();
  const user = useAuthStore((s) => s.user);
  const { setIsPairingDialogOpen, addToast } = useUIStore();

  // Conversations & session state
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [loadingConversations, setLoadingConversations] = useState(true);
  const [conversationsError, setConversationsError] = useState<string | null>(null);
  const [mobileSessionsOpen, setMobileSessionsOpen] = useState(false);

  // Active conversation & run state
  const [convId, setConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [activityLog, setActivityLog] = useState<ActivityItem[]>([]);
  const [activityOpen, setActivityOpen] = useState(true);
  const [runRecord, setRunRecord] = useState<RunRecord | null>(null);
  const [approval, setApproval] = useState<Approval | null>(null);
  const [currentActivity, setCurrentActivity] = useState<string | null>(null);
  const [mode, setMode] = useState<(typeof MODES)[number]["id"]>("autonomous");
  const [prompt, setPrompt] = useState("");
  const [sending, setSending] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fullStackProjectId, setFullStackProjectId] = useState<string | null>(null);
  const fullStackProject = projects.find((project) => project.id === fullStackProjectId);

  useEffect(() => {
    const timeout = window.setTimeout(() => {
      setFullStackProjectId(window.localStorage.getItem("forge.fullstack.projectId"));
    }, 0);
    return () => window.clearTimeout(timeout);
  }, []);

  // Workspace switcher & inline folder creation
  const [folderMenuOpen, setFolderMenuOpen] = useState(false);
  const [showAddFolder, setShowAddFolder] = useState(false);
  const [newFolderName, setNewFolderName] = useState("");
  const [newFolderPath, setNewFolderPath] = useState("");
  const [addingFolder, setAddingFolder] = useState(false);
  const [addFolderError, setAddFolderError] = useState<string | null>(null);

  const scrollRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const convRef = useRef<string | null>(null);
  const streamRef = useRef<string>("");

  // Live readiness checks from verified store state
  const agentConnected = !!activeDevice?.is_connected;
  const hasPairedOfflineDevice = !agentConnected && devices.some((d) => d.status === "ACTIVE");
  const enabledProviders = providers.filter((p) => p.is_enabled);
  const hasModelProvider = enabledProviders.length > 0;
  const hasWorkspace = !!activeWorkspace;
  const storesLoaded = hasLoadedDevices && hasLoadedWorkspaces && hasLoadedProviders;
  const storeError = devicesError || workspacesError || providersError;

  const missingPrereqs: { id: "agent" | "workspace" | "model"; label: string }[] = [];
  if (!agentConnected) missingPrereqs.push({ id: "agent", label: "connect your local agent" });
  if (!hasWorkspace) missingPrereqs.push({ id: "workspace", label: "select a project folder" });
  if (!hasModelProvider) missingPrereqs.push({ id: "model", label: "configure a model provider" });

  const canSubmitTask = storesLoaded && missingPrereqs.length === 0 && !storeError;

  const loadConversations = useCallback(async () => {
    setLoadingConversations(true);
    setConversationsError(null);
    try {
      const list = await api.getConversations();
      setConversations(list);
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

  const hydrateConversation = useCallback(async (id: string) => {
    convRef.current = id;
    setConvId(id);
    setError(null);
    setApproval(null);
    setCancelling(false);
    setCurrentActivity(null);
    streamRef.current = "";

    try {
      const url = new URL(window.location.href);
      url.searchParams.set("c", id);
      window.history.replaceState(null, "", url.toString());
    } catch {
      /* non-fatal */
    }

    try {
      const [msgs, run] = await Promise.all([
        api.getMessages(id),
        api.getConversationRun(id).catch(() => null),
      ]);

      const chat: ChatMsg[] = msgs
        .filter((m) => {
          const r = String(m.role).toLowerCase();
          return r === "user" || r === "assistant" || r === "system";
        })
        .map((m) => {
          const r = String(m.role).toLowerCase();
          return {
            id: m.id,
            role: (r === "user" ? "user" : r === "system" ? "system" : "assistant") as ChatMsg["role"],
            content: m.content,
          };
        });

      setRunRecord(run);

      const persistedEvents: ActivityItem[] = (run?.events || [])
        .filter((ev) => ev.tool)
        .map((ev, idx) => ({
          id: `persisted-${ev.seq ?? idx}`,
          tool: ev.tool,
          label: toolLabel(ev.tool || "tool", ev.target ? { path: ev.target } : undefined),
          status: ev.ok === false ? "error" : "done",
        }));
      setActivityLog(persistedEvents);

      if (run && run.status === "RUNNING" && !run.resume_available) {
        const last = run.events?.[run.events.length - 1];
        setCurrentActivity(last?.tool ? toolLabel(last.tool, { path: last.target }) : "Working…");
        setMessages([...chat, { id: "pending", role: "assistant", content: "", pending: true }]);
        setSending(true);
      } else {
        setMessages(chat);
        setSending(false);
        if (run?.resume_available) setError("This task was interrupted or stopped making progress. Resume will inspect the current project and require approval before any changes.");
        else if (run?.error) setError(run.error);
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not load conversation history.");
      setSending(false);
    }
  }, []);

  // Restore session from `?c=` query parameter on initial load.
  useEffect(() => {
    if (!user?.id) return;
    const url = new URL(window.location.href);
    const existing = url.searchParams.get("c");
    if (existing && !convId) {
      void hydrateConversation(existing);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id]);

  // Live WebSocket stream for deltas, tool activity, approvals, completions, and errors.
  useEffect(() => {
    if (!user?.id) return;
    wsClient.connect(user.id);
    const unsub = wsClient.subscribe((msg: Record<string, any>) => {
      const forThisConv = msg?.conversation_id && msg.conversation_id === convRef.current;
      if (!forThisConv) return;

      if (msg.type === "agent_delta") {
        streamRef.current += msg.delta || "";
        const text = streamRef.current;
        setMessages((prev) => [
          ...prev.filter((m) => m.id !== "pending"),
          { id: "pending", role: "assistant", content: text, pending: false },
        ]);
      } else if (msg.type === "approval_request") {
        setApproval({ approval_id: msg.approval_id, proposal: msg.proposal });
        setCurrentActivity("Waiting for your approval…");
      } else if (msg.type === "agent_event") {
        if (msg.event_type === "tool_call") {
          const label = toolLabel(msg.tool, msg.arguments);
          setCurrentActivity(label);
          setActivityOpen(true);
          setActivityLog((prev) => [
            ...prev.map((item) => (item.status === "running" ? { ...item, status: "done" as const } : item)),
            { id: `ev-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`, tool: msg.tool, label, status: "running" },
          ]);
        } else if (msg.event_type === "completion") {
          setCurrentActivity(null);
          setApproval(null);
          setCancelling(false);
          setSending(false);
          setActivityLog((prev) => prev.map((item) => (item.status === "running" ? { ...item, status: "done" as const } : item)));
          if (msg.content) {
            const messageId = String(msg.message_id || `done-${Date.now()}`);
            setMessages((prev) => {
              const nextMessage: ChatMsg = { id: messageId, role: "assistant", content: msg.content };
              const existingIndex = prev.findIndex((item) => item.id === messageId);
              if (existingIndex >= 0) {
                return prev.map((item, index) => index === existingIndex ? nextMessage : item);
              }
              return [...prev.filter((item) => item.id !== "pending"), nextMessage];
            });
          }
          if (convRef.current) {
            api.getConversationRun(convRef.current).then(setRunRecord).catch(() => {});
          }
        } else if (msg.event_type === "error") {
          setCurrentActivity(null);
          setApproval(null);
          setCancelling(false);
          setSending(false);
          setActivityLog((prev) => prev.map((item) => (item.status === "running" ? { ...item, status: "error" as const } : item)));
          setError(msg.content || "The agent run failed.");
          setMessages((prev) => prev.filter((m) => m.id !== "pending"));
        }
      }
    });
    return () => {
      unsub();
    };
  }, [user?.id]);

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
  }, [messages, approval, activityLog.length]);

  const startNewSession = () => {
    if (sending) return;
    convRef.current = null;
    streamRef.current = "";
    setConvId(null);
    setMessages([]);
    setActivityLog([]);
    setRunRecord(null);
    setApproval(null);
    setCurrentActivity(null);
    setError(null);
    setMobileSessionsOpen(false);
    try {
      const url = new URL(window.location.href);
      url.searchParams.delete("c");
      window.history.replaceState(null, "", url.toString());
    } catch {
      /* non-fatal */
    }
    textareaRef.current?.focus();
  };

  const decideApproval = (approvalId: string, approved: boolean) => {
    wsClient.send({ type: "approval_decision", approval_id: approvalId, approved });
    setApproval((cur) => (cur?.approval_id === approvalId ? null : cur));
    setCurrentActivity(approved ? "Applying approved change…" : "Change rejected — adapting plan…");
  };

  const handleResume = async () => {
    const id = convRef.current;
    if (!id || sending) return;
    setError(null);
    setSending(true);
    setCurrentActivity("Inspecting saved work before resuming…");
    try {
      await api.resumeConversation(id);
      await hydrateConversation(id);
    } catch (err: unknown) {
      setSending(false);
      setCurrentActivity(null);
      setError(err instanceof Error ? err.message : "Could not resume this task.");
    }
  };

  const handleCancel = () => {
    const id = convRef.current;
    if (!id) return;
    wsClient.send({ type: "cancel", conversation_id: id });
    setCancelling(true);
    setApproval(null);
    setCurrentActivity("Stopping at next safe boundary…");
  };

  const ensureConversation = async (firstPrompt: string): Promise<string> => {
    if (convId) return convId;
    const shortTitle = firstPrompt.trim().slice(0, 64) || "Agent Studio task";
    const projectId = window.localStorage.getItem("forge.fullstack.projectId") || undefined;
    const conv = await api.createConversation({
      project_id: projectId,
      title: shortTitle,
      agent_type: mode === "plan_only" ? "planner" : mode === "review" ? "reviewer" : "engineer",
    });
    setConvId(conv.id);
    setConversations((prev) => [conv, ...prev.filter((c) => c.id !== conv.id)]);
    try {
      const url = new URL(window.location.href);
      url.searchParams.set("c", conv.id);
      window.history.replaceState(null, "", url.toString());
    } catch {
      /* non-fatal */
    }
    return conv.id;
  };

  const waitForReply = async (id: string, baseline: number) => {
    for (let i = 0; i < 80; i++) {
      await new Promise((r) => setTimeout(r, 1500));
      if (convRef.current !== id) return true;
      try {
        const msgs = await api.getMessages(id);
        const replies = msgs.filter((m: Message) => {
          const r = String(m.role).toLowerCase();
          return r === "assistant" || r === "system";
        });
        if (replies.length > baseline) {
          const latest = replies[replies.length - 1];
          setMessages((prev) => {
            const nextMessage: ChatMsg = {
              id: latest.id,
              role: String(latest.role).toLowerCase() === "system" ? "system" : "assistant",
              content: latest.content,
            };
            const existingIndex = prev.findIndex((item) => item.id === latest.id);
            if (existingIndex >= 0) {
              return prev.map((item, index) => index === existingIndex ? nextMessage : item);
            }
            return [...prev.filter((item) => item.id !== "pending"), nextMessage];
          });
          api.getConversationRun(id).then(setRunRecord).catch(() => {});
          return true;
        }
      } catch {
        /* keep polling */
      }
    }
    return false;
  };

  const handleSend = async () => {
    const text = prompt.trim();
    if (!text || sending || !canSubmitTask) return;

    setError(null);
    setSending(true);
    setPrompt("");
    setActivityLog([]);
    setActivityOpen(true);
    setCurrentActivity("Planning task…");

    const userMsg: ChatMsg = { id: `u-${Date.now()}`, role: "user", content: text };
    streamRef.current = "";
    setMessages((prev) => [...prev, userMsg, { id: "pending", role: "assistant", content: "", pending: true }]);

    try {
      const id = await ensureConversation(text);
      convRef.current = id;
      const existing = await api.getMessages(id).catch(() => [] as Message[]);
      const baseline = existing.filter((m: Message) => {
        const r = String(m.role).toLowerCase();
        return r === "assistant" || r === "system";
      }).length;
      await api.sendMessage(id, { content: text, role: "user" });
      const got = await waitForReply(id, baseline);
      if (!got) {
        setMessages((prev) => [
          ...prev.filter((m) => m.id !== "pending"),
          {
            id: `t-${Date.now()}`,
            role: "system",
            content:
              "This task is still running in the background. Live updates will appear here when it completes, or refresh the session to check status.",
          },
        ]);
      }
    } catch (err: unknown) {
      setMessages((prev) => prev.filter((m) => m.id !== "pending"));
      setError(
        err instanceof Error
          ? err.message
          : "Could not start the task. Verify the backend, local agent, and model provider are ready."
      );
    } finally {
      setSending(false);
      setCurrentActivity(null);
      setCancelling(false);
      textareaRef.current?.focus();
    }
  };

  const handleAddFolder = async (e: React.FormEvent) => {
    e.preventDefault();
    setAddFolderError(null);
    const trimmedPath = newFolderPath.trim();
    if (!trimmedPath) {
      setAddFolderError("Enter the full local folder path on your paired machine.");
      return;
    }
    const targetDevice = activeDevice || devices.find((d) => d.status !== "REVOKED");
    if (!targetDevice) {
      setAddFolderError("Connect a local agent first so FORGE knows which machine owns this folder.");
      return;
    }
    const derivedName =
      newFolderName.trim() ||
      trimmedPath.replace(/[\\/]+$/, "").split(/[\\/]/).pop() ||
      "Project";
    setAddingFolder(true);
    try {
      const ws = await createWorkspace({
        device_id: targetDevice.id,
        name: derivedName,
        root_path: trimmedPath,
      });
      addToast("success", `Active workspace set to "${ws.name}".`);
      setNewFolderName("");
      setNewFolderPath("");
      setShowAddFolder(false);
      setFolderMenuOpen(false);
    } catch (err: unknown) {
      setAddFolderError(err instanceof Error ? err.message : "Could not add workspace folder.");
    } finally {
      setAddingFolder(false);
    }
  };

  const handleSelectWorkspace = async (ws: (typeof workspaces)[number]) => {
    setFolderMenuOpen(false);
    try {
      await activateWorkspace(ws);
      addToast("info", `Switched workspace to "${ws.name}".`);
    } catch (err: unknown) {
      addToast("error", err instanceof Error ? err.message : "Could not switch workspace.");
    }
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void handleSend();
    }
  };

  const renderSessionsList = () => (
    <div className="flex h-full flex-col">
      <div className="p-3 border-b border-border/80 flex items-center justify-between gap-2">
        <Button
          type="button"
          variant="secondary"
          size="sm"
          onClick={startNewSession}
          disabled={sending}
          className="flex-1 justify-start"
        >
          <Plus className="h-3.5 w-3.5 text-ember-hot" />
          New task
        </Button>
        {mobileSessionsOpen && (
          <button
            type="button"
            onClick={() => setMobileSessionsOpen(false)}
            aria-label="Close sessions list"
            className="lg:hidden p-1.5 rounded-md text-slate-400 hover:text-white hover:bg-surface-elevated"
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-2 space-y-1">
        {loadingConversations ? (
          <div className="flex items-center gap-2 px-2.5 py-4 text-xs text-slate-400">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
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
            No previous tasks yet. Start a task to build your history.
          </p>
        ) : (
          conversations.map((c) => {
            const active = c.id === convId;
            return (
              <button
                key={c.id}
                type="button"
                onClick={() => {
                  setMobileSessionsOpen(false);
                  void hydrateConversation(c.id);
                }}
                className={`w-full text-left rounded-lg px-2.5 py-2 transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60 ${
                  active
                    ? "bg-surface-elevated text-white border border-border-strong"
                    : "text-slate-400 hover:text-slate-200 hover:bg-surface-elevated/60 border border-transparent"
                }`}
              >
                <div className="flex items-center gap-2">
                  <MessageSquare className={`h-3.5 w-3.5 shrink-0 ${active ? "text-ember-hot" : "text-slate-500"}`} />
                  <span className="text-xs font-medium truncate flex-1">{c.title || "Untitled task"}</span>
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
        className="hidden lg:flex w-60 shrink-0 flex-col border-r border-border bg-[#0b0b12]/75"
      >
        {renderSessionsList()}
      </aside>

      {/* Mobile Sessions Drawer */}
      {mobileSessionsOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden" role="dialog" aria-modal="true" aria-label="Task sessions">
          <div
            aria-hidden="true"
            data-testid="mobile-sessions-backdrop"
            className="fixed inset-0 bg-black/70 backdrop-blur-xs"
            onClick={() => setMobileSessionsOpen(false)}
          />
          <div className="relative z-10 h-full w-72 max-w-[85vw] border-r border-border bg-[#0c0c13]">
            {renderSessionsList()}
          </div>
        </div>
      )}

      {/* Main Agent Workspace */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Compact Workspace & Mode Control Bar */}
        <div className="shrink-0 border-b border-border bg-surface/50 px-4 py-2.5 sm:px-6 flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={() => setMobileSessionsOpen(true)}
              aria-label="Open task history"
              className="lg:hidden inline-flex items-center gap-1.5 h-8 rounded-lg border border-border bg-surface-elevated px-2.5 text-xs font-medium text-slate-200 hover:border-border-strong"
            >
              <History className="h-3.5 w-3.5 text-slate-400" />
              <span>History</span>
            </button>

            {/* Workspace selector */}
            <div className="relative">
              <button
                type="button"
                onClick={() => setFolderMenuOpen((v) => !v)}
                aria-expanded={folderMenuOpen}
                aria-haspopup="menu"
                className={`inline-flex items-center gap-2 h-8 rounded-lg border px-2.5 text-xs font-medium transition cursor-pointer max-w-[240px] sm:max-w-[300px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60 ${
                  activeWorkspace
                    ? "border-border-strong bg-surface-elevated text-slate-100 hover:border-ember/40"
                    : "border-amber-500/35 bg-amber-500/10 text-amber-200 hover:bg-amber-500/15"
                }`}
              >
                <FolderOpen className={`h-3.5 w-3.5 shrink-0 ${activeWorkspace ? "text-ember-hot" : "text-amber-300"}`} />
                <span className="truncate">{activeWorkspace ? activeWorkspace.name : "Select project folder"}</span>
                <ChevronDown className="h-3.5 w-3.5 shrink-0 opacity-70" />
              </button>

              {folderMenuOpen && (
                <>
                  <div className="fixed inset-0 z-20" onClick={() => setFolderMenuOpen(false)} />
                  <div className="absolute left-0 mt-1.5 z-30 w-80 max-w-[calc(100vw-2rem)] rounded-xl border border-border-strong bg-surface-elevated shadow-2xl p-2 space-y-1.5">
                    <div className="flex items-center justify-between px-2 py-1">
                      <span className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                        Project folder
                      </span>
                      <Link
                        href="/workspace"
                        className="text-xs text-iris-bright hover:underline"
                        onClick={() => setFolderMenuOpen(false)}
                      >
                        Browse files
                      </Link>
                    </div>

                    {workspaces.length === 0 ? (
                      <p className="px-2 py-2 text-xs text-slate-400">
                        No folders registered yet. Add a local folder below.
                      </p>
                    ) : (
                      <div className="max-h-48 overflow-y-auto space-y-1">
                        {workspaces.map((ws) => {
                          const isCurrent = activeWorkspace?.id === ws.id;
                          return (
                            <button
                              key={ws.id}
                              type="button"
                              onClick={() => void handleSelectWorkspace(ws)}
                              className={`w-full text-left rounded-lg px-2.5 py-2 transition cursor-pointer ${
                                isCurrent ? "bg-ember/12 border border-ember/25" : "hover:bg-surface border border-transparent"
                              }`}
                            >
                              <div className="flex items-center gap-2">
                                <FolderOpen
                                  className={`h-3.5 w-3.5 shrink-0 ${isCurrent ? "text-ember-hot" : "text-slate-400"}`}
                                />
                                <span className="text-xs font-medium text-slate-100 truncate flex-1">{ws.name}</span>
                                {isCurrent && <Check className="h-3.5 w-3.5 text-ember-hot shrink-0" />}
                              </div>
                              <p className="text-[11px] font-mono text-slate-400 truncate pl-5.5 mt-0.5">
                                {ws.root_path}
                              </p>
                            </button>
                          );
                        })}
                      </div>
                    )}

                    <div className="border-t border-border pt-1.5">
                      {!showAddFolder ? (
                        <button
                          type="button"
                          onClick={() => {
                            setShowAddFolder(true);
                            setAddFolderError(null);
                          }}
                          className="flex items-center gap-2 w-full rounded-lg px-2.5 py-2 text-xs font-medium text-ember-hot hover:bg-surface transition cursor-pointer"
                        >
                          <Plus className="h-3.5 w-3.5" />
                          Add project folder…
                        </button>
                      ) : (
                        <form onSubmit={handleAddFolder} className="space-y-2 p-1.5">
                          <input
                            type="text"
                            value={newFolderPath}
                            onChange={(e) => setNewFolderPath(e.target.value)}
                            placeholder="D:\projects\my-app"
                            aria-label="Local folder path"
                            className="w-full rounded-lg border border-border bg-black/35 px-2.5 py-1.5 text-xs font-mono text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-ember/60"
                          />
                          <input
                            type="text"
                            value={newFolderName}
                            onChange={(e) => setNewFolderName(e.target.value)}
                            placeholder="Label (optional)"
                            aria-label="Workspace label"
                            className="w-full rounded-lg border border-border bg-black/35 px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-ember/60"
                          />
                          {addFolderError && <p className="text-xs text-rose-300">{addFolderError}</p>}
                          <div className="flex items-center justify-end gap-1.5">
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              onClick={() => {
                                setShowAddFolder(false);
                                setAddFolderError(null);
                              }}
                            >
                              Cancel
                            </Button>
                            <Button type="submit" size="sm" disabled={addingFolder}>
                              {addingFolder ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : "Add folder"}
                            </Button>
                          </div>
                        </form>
                      )}
                    </div>
                  </div>
                </>
              )}
            </div>
          </div>

          <Link
            href="/full-stack"
            title={fullStackProject ? `Using ${fullStackProject.name}` : "Choose a Full Stack project"}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-border bg-surface-elevated px-2.5 text-xs text-slate-300 hover:border-ember/40 hover:text-white"
          >
            <Blocks className="h-3.5 w-3.5 text-ember-hot" />
            <span className="max-w-32 truncate">{fullStackProject ? fullStackProject.name : "Full Stack project"}</span>
          </Link>

          {/* Mode Segmented Control */}
          <div
            role="group"
            aria-label="Agent execution mode"
            className="inline-flex items-center rounded-lg border border-border bg-background/70 p-0.5"
          >
            {MODES.map((m) => {
              const selected = mode === m.id;
              return (
                <button
                  key={m.id}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => setMode(m.id)}
                  title={m.hint}
                  className={`px-2.5 py-1 rounded-md text-xs font-medium transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60 ${
                    selected
                      ? "bg-surface-elevated text-white shadow-xs"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {m.label}
                </button>
              );
            })}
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

            {/* Contextual Prerequisite Setup Card — shown whenever a required step is missing */}
            {storesLoaded && missingPrereqs.length > 0 && (
              <section
                aria-label="Workspace setup checklist"
                className="rounded-2xl border border-border-strong bg-surface/90 p-5 space-y-4"
              >
                <div className="space-y-1">
                  <h2 className="text-base font-semibold text-white">Finish setup to run coding tasks</h2>
                  <p className="text-sm text-slate-400">
                    Complete the remaining {missingPrereqs.length === 1 ? "step" : `${missingPrereqs.length} steps`}{" "}
                    so FORGE AI can inspect your files, propose diffs, and run tests safely.
                  </p>
                </div>

                <div className="space-y-2.5">
                  {/* Step 1: Local Agent */}
                  <div
                    className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3.5 ${
                      agentConnected
                        ? "border-emerald-500/25 bg-emerald-500/[0.04]"
                        : "border-border bg-background/50"
                    }`}
                  >
                    <div className="flex items-start gap-3 min-w-0">
                      {agentConnected ? (
                        <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0 mt-0.5" />
                      ) : (
                        <Circle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
                      )}
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-slate-100">1. Connect your local agent</p>
                        <p className="text-xs text-slate-400 mt-0.5">
                          {agentConnected
                            ? `Connected to ${activeDevice?.name}.`
                            : hasPairedOfflineDevice
                              ? `"${activeDevice?.name}" is paired but not running. Start the local agent on your machine.`
                              : "Pair your machine so FORGE AI can read files and run commands inside approved folders."}
                        </p>
                      </div>
                    </div>
                    {!agentConnected && (
                      <Button type="button" size="sm" variant="primary" onClick={() => setIsPairingDialogOpen(true)}>
                        <Laptop className="h-3.5 w-3.5" />
                        {hasPairedOfflineDevice ? "Reconnect agent" : "Connect agent"}
                      </Button>
                    )}
                  </div>

                  {/* Step 2: Project Folder */}
                  <div
                    className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3.5 ${
                      hasWorkspace
                        ? "border-emerald-500/25 bg-emerald-500/[0.04]"
                        : "border-border bg-background/50"
                    }`}
                  >
                    <div className="flex items-start gap-3 min-w-0">
                      {hasWorkspace ? (
                        <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0 mt-0.5" />
                      ) : (
                        <Circle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
                      )}
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-slate-100">2. Choose a project folder</p>
                        <p className="text-xs text-slate-400 mt-0.5 truncate">
                          {hasWorkspace
                            ? `${activeWorkspace?.name} (${activeWorkspace?.root_path})`
                            : "Select the local repository folder the agent is allowed to inspect and edit."}
                        </p>
                      </div>
                    </div>
                    {!hasWorkspace && (
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        onClick={() => {
                          setFolderMenuOpen(true);
                          setShowAddFolder(true);
                        }}
                      >
                        <FolderOpen className="h-3.5 w-3.5" />
                        Choose folder
                      </Button>
                    )}
                  </div>

                  {/* Step 3: Model Provider */}
                  <div
                    className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3.5 ${
                      hasModelProvider
                        ? "border-emerald-500/25 bg-emerald-500/[0.04]"
                        : "border-border bg-background/50"
                    }`}
                  >
                    <div className="flex items-start gap-3 min-w-0">
                      {hasModelProvider ? (
                        <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0 mt-0.5" />
                      ) : (
                        <Circle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
                      )}
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-slate-100">3. Configure a model provider</p>
                        <p className="text-xs text-slate-400 mt-0.5">
                          {hasModelProvider
                            ? `${enabledProviders.map((p) => p.display_name).join(", ")} enabled.`
                            : "Add your own API key (encrypted server-side) or connect local Ollama."}
                        </p>
                      </div>
                    </div>
                    {!hasModelProvider && (
                      <Link href="/models">
                        <Button type="button" size="sm" variant="secondary">
                          <Cpu className="h-3.5 w-3.5" />
                          Configure model
                        </Button>
                      </Link>
                    )}
                  </div>
                </div>
              </section>
            )}

            {/* Empty State when ready and no messages yet */}
            {messages.length === 0 && storesLoaded && missingPrereqs.length === 0 && (
              <div className="py-10 text-center space-y-6">
                <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-ember/12 border border-ember/25 text-ember-hot">
                  <Sparkles className="h-6 w-6" />
                </div>
                <div className="space-y-2">
                  <h1 className="font-display text-2xl font-semibold text-white">
                    What should we build in {activeWorkspace?.name}?
                  </h1>
                  <p className="text-sm text-slate-400 max-w-lg mx-auto">
                    Describe a bug, feature, or refactor. FORGE AI inspects relevant files, proposes reviewable diffs, and runs checks with your approval.
                  </p>
                </div>

                <div className="grid gap-2.5 sm:grid-cols-2 text-left">
                  {EXAMPLES.map((ex) => (
                    <button
                      key={ex}
                      type="button"
                      onClick={() => {
                        setPrompt(ex);
                        textareaRef.current?.focus();
                      }}
                      className="rounded-xl border border-border bg-surface/70 hover:border-ember/40 hover:bg-surface-elevated p-3.5 text-xs leading-5 text-slate-300 transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60"
                    >
                      {ex}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* Conversation Messages */}
            {messages.length > 0 && (
              <div className="space-y-4">
                {messages.map((m) =>
                  m.role === "system" ? (
                    <div
                      key={m.id}
                      className="rounded-xl border border-amber-500/25 bg-amber-500/10 px-4 py-2.5 text-xs leading-5 text-amber-200"
                    >
                      {m.content}
                    </div>
                  ) : (
                    <div key={m.id} className={`flex gap-3 ${m.role === "user" ? "flex-row-reverse" : ""}`}>
                      <div
                        className={`h-8 w-8 shrink-0 rounded-lg flex items-center justify-center ${
                          m.role === "user"
                            ? "bg-iris/15 text-iris-bright border border-iris/25"
                            : "bg-ember/15 text-ember-hot border border-ember/25"
                        }`}
                      >
                        {m.role === "user" ? <User2 className="h-4 w-4" /> : <Bot className="h-4 w-4" />}
                      </div>
                      <div
                        className={`rounded-2xl px-4 py-3 max-w-[85%] ${
                          m.role === "user"
                            ? "bg-iris/12 border border-iris/25 text-slate-100 text-sm leading-6"
                            : "bg-surface border border-border text-slate-200"
                        }`}
                      >
                        {m.pending ? (
                          <span className="flex items-center gap-2 text-sm text-slate-300">
                            <Loader2 className="h-4 w-4 animate-spin text-ember-hot" />
                            <span>{currentActivity || "Working on your request…"}</span>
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
            {(activityLog.length > 0 ||
              runRecord?.resume_available ||
              (runRecord?.modified_files && runRecord.modified_files.length > 0) ||
              (runRecord?.executed_commands && runRecord.executed_commands.length > 0)) && (
              <section
                aria-label="Task activity"
                className="rounded-xl border border-border bg-surface/75 overflow-hidden"
              >
                <button
                  type="button"
                  onClick={() => setActivityOpen((v) => !v)}
                  aria-expanded={activityOpen}
                  className="w-full flex items-center justify-between px-4 py-2.5 text-xs font-medium text-slate-300 hover:bg-surface-elevated/60 transition cursor-pointer"
                >
                  <span className="flex items-center gap-2">
                    <Wrench className="h-3.5 w-3.5 text-ember-hot" />
                    <span>
                      Task activity ({activityLog.length} step{activityLog.length === 1 ? "" : "s"})
                    </span>
                    {sending && <Loader2 className="h-3 w-3 animate-spin text-ember-hot" />}
                  </span>
                  {activityOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                </button>

                {activityOpen && (
                  <div className="border-t border-border/70 px-4 py-3 space-y-3">
                    {runRecord?.resume_available && (
                      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-500/25 bg-amber-500/5 px-3 py-2.5">
                        <p className="text-xs leading-5 text-amber-100">This run needs a safe resume. Forge will inspect the current files and ask again before edits or commands.</p>
                        <Button type="button" size="sm" onClick={() => void handleResume()} disabled={sending}>
                          <RotateCw className="h-3.5 w-3.5" /> Resume task
                        </Button>
                      </div>
                    )}
                    {activityLog.length > 0 && (
                      <ol className="space-y-1.5">
                        {activityLog.map((item) => (
                          <li key={item.id} className="flex items-center gap-2 text-xs text-slate-300">
                            {item.status === "running" ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin text-ember-hot shrink-0" />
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

                    {runRecord?.modified_files && runRecord.modified_files.length > 0 && (
                      <div className="pt-2 border-t border-border/60 space-y-1.5">
                        <p className="text-[11px] font-medium uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                          <FileCode2 className="h-3.5 w-3.5 text-emerald-400" /> Modified files
                        </p>
                        <div className="flex flex-wrap gap-1.5">
                          {runRecord.modified_files.map((f) => (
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

                    {runRecord?.executed_commands && runRecord.executed_commands.length > 0 && (
                      <div className="pt-2 border-t border-border/60 space-y-1">
                        <p className="text-[11px] font-medium uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                          <Terminal className="h-3.5 w-3.5 text-iris-bright" /> Commands run (
                          {runRecord.executed_commands.length})
                        </p>
                      </div>
                    )}
                  </div>
                )}
              </section>
            )}

            {/* Approval Card */}
            {approval && (
              <ApprovalCard approval={approval} onDecide={(ok) => decideApproval(approval.approval_id, ok)} />
            )}
          </div>
        </div>

        {/* Sticky Task Composer */}
        <div className="shrink-0 border-t border-border bg-surface/85 backdrop-blur-md px-4 py-3 sm:px-6">
          <div className="mx-auto w-full max-w-3xl space-y-2">
            {error && (
              <div
                role="alert"
                className="flex items-start justify-between gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200"
              >
                <div className="flex items-start gap-2">
                  <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-rose-400" />
                  <span>{error}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setError(null)}
                  aria-label="Dismiss error"
                  className="text-rose-300 hover:text-white shrink-0"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            {storesLoaded && !canSubmitTask && !storeError && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-500/25 bg-amber-500/[0.07] px-3 py-2 text-xs text-amber-200">
                <span>
                  Before sending a task, {missingPrereqs.map((p) => p.label).join(", ")}.
                </span>
                {missingPrereqs[0]?.id === "agent" ? (
                  <button
                    type="button"
                    onClick={() => setIsPairingDialogOpen(true)}
                    className="font-semibold text-amber-100 underline underline-offset-2 cursor-pointer"
                  >
                    Connect agent
                  </button>
                ) : missingPrereqs[0]?.id === "workspace" ? (
                  <button
                    type="button"
                    onClick={() => {
                      setFolderMenuOpen(true);
                      setShowAddFolder(true);
                    }}
                    className="font-semibold text-amber-100 underline underline-offset-2 cursor-pointer"
                  >
                    Choose folder
                  </button>
                ) : (
                  <Link href="/models" className="font-semibold text-amber-100 underline underline-offset-2">
                    Configure model
                  </Link>
                )}
              </div>
            )}

            <div
              className={`flex items-end gap-2 rounded-xl border bg-background/80 p-2 transition ${
                canSubmitTask
                  ? "border-border-strong focus-within:border-ember/60 focus-within:ring-2 focus-within:ring-ember/15"
                  : "border-border opacity-75"
              }`}
            >
              <textarea
                ref={textareaRef}
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                onKeyDown={onKeyDown}
                disabled={!canSubmitTask || sending}
                aria-label="Describe a coding task"
                placeholder={
                  canSubmitTask
                    ? `Describe a task for ${activeWorkspace?.name}…`
                    : "Complete the setup steps above to send a coding task…"
                }
                rows={2}
                className="flex-1 bg-transparent text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none resize-none px-2 py-1.5 max-h-40 disabled:cursor-not-allowed"
              />
              {sending ? (
                <Button
                  type="button"
                  size="md"
                  variant="danger"
                  className="shrink-0 h-10 px-4"
                  onClick={handleCancel}
                  disabled={cancelling}
                  aria-label="Stop the running task"
                >
                  {cancelling ? <Loader2 className="h-4 w-4 animate-spin" /> : <Square className="h-4 w-4" />}
                  <span className="hidden sm:inline">{cancelling ? "Stopping…" : "Stop"}</span>
                </Button>
              ) : (
                <Button
                  type="button"
                  size="md"
                  className="shrink-0 h-10 px-4"
                  onClick={() => void handleSend()}
                  disabled={!canSubmitTask || !prompt.trim()}
                  aria-label="Send task to the agent"
                >
                  <Send className="h-4 w-4" />
                  <span className="hidden sm:inline">Send</span>
                </Button>
              )}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500 px-1">
              <span className="inline-flex items-center gap-1.5">
                <CornerDownLeft className="h-3 w-3" />
                <span>Enter to send · Shift+Enter for a new line</span>
              </span>
              {activeWorkspace && (
                <span className="font-mono truncate max-w-[260px]" title={activeWorkspace.root_path}>
                  {activeWorkspace.root_path}
                </span>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
