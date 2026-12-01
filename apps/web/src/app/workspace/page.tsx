"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { useDeviceStore } from "@/stores/device-store";
import { useUIStore } from "@/stores/ui-store";
import { api } from "@/lib/api";
import {
  WorkspaceEditResponse,
  WorkspaceFileEntry,
  WorkspaceGitStatusResponse,
  WorkspaceTerminalResponse,
} from "@/types";
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Code2,
  Diff,
  FileCode,
  Folder,
  FolderOpen,
  FolderPlus,
  GitBranch,
  History,
  Laptop,
  Loader2,
  Play,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldAlert,
  Square,
  Terminal,
  WifiOff,
  X,
} from "lucide-react";

type PendingCommandApproval = {
  command: string;
  cwd: string;
  timeout: number;
  highRisk: boolean;
  message: string;
};

type TerminalEntry = {
  id: string;
  command: string;
  cwd?: string;
  status: "ok" | "error" | "denied" | "interrupted" | "timeout";
  exitCode?: number;
  stdout?: string;
  stderr?: string;
  error?: string;
  truncated?: boolean;
  durationMs?: number;
};

type SavedCheckpoint = {
  id: string;
  hash: string;
  message: string;
  createdAt: string;
};

type UndoRecord = {
  path: string;
  originalContent: string;
  wasCreated: boolean;
};

function joinChildPath(parentPath: string, childName: string): string {
  if (!parentPath) return childName;
  const sep = parentPath.includes("\\") ? "\\" : "/";
  return `${parentPath.replace(/[\\/]+$/, "")}${sep}${childName}`;
}

function isCoveredByApprovedRoot(path: string, roots: string[]): boolean {
  const win = /^[a-z]:[\\/]/i.test(path) || path.includes("\\");
  const separator = win ? "\\" : "/";
  const normalize = (value: string) => {
    const slashed = win ? value.replace(/\\/g, "/").replace(/\/+$/, "") : value.replace(/\/+$/, "");
    return win ? slashed.toLowerCase() : slashed;
  };
  const target = normalize(path);
  return roots.some((root) => {
    const base = normalize(root);
    return target === base || target.startsWith(`${base}${win ? "/" : separator}`);
  });
}

export default function WorkspacePage() {
  const {
    devices,
    workspaces,
    activeDevice,
    activeWorkspace,
    createWorkspace,
    activateWorkspace,
    fetchDevices,
  } = useDeviceStore();
  const { setIsPairingDialogOpen } = useUIStore();

  // Add-folder form state
  const [showAddFolder, setShowAddFolder] = useState(false);
  const [folderName, setFolderName] = useState("");
  const [rootPath, setRootPath] = useState("");
  const [creatingWorkspace, setCreatingWorkspace] = useState(false);
  const [folderError, setFolderError] = useState<string | null>(null);
  const [folderInspection, setFolderInspection] = useState<{ path: string; already_approved: boolean } | null>(null);
  const [folderApprovalConfirmed, setFolderApprovalConfirmed] = useState(false);
  const [approvedRoots, setApprovedRoots] = useState<string[]>([]);
  const [approvalError, setApprovalError] = useState<string | null>(null);
  const [approvalBusy, setApprovalBusy] = useState(false);

  // Mobile/narrow screen panel switcher
  const [mobilePanel, setMobilePanel] = useState<"files" | "editor" | "tools">("files");

  // File tree state
  const [treeByDir, setTreeByDir] = useState<Record<string, WorkspaceFileEntry[]>>({});
  const [expandedDirs, setExpandedDirs] = useState<Record<string, boolean>>({});
  const [loadingDirs, setLoadingDirs] = useState<Record<string, boolean>>({});
  const [treeError, setTreeError] = useState<string | null>(null);

  // Editor & diff review state
  const [openFilePath, setOpenFilePath] = useState<string | null>(null);
  const [originalContent, setOriginalContent] = useState<string>("");
  const [editorContent, setEditorContent] = useState<string>("");
  const [fileMeta, setFileMeta] = useState<{ size?: number; totalLines?: number } | null>(null);
  const [loadingFile, setLoadingFile] = useState(false);
  const [fileError, setFileError] = useState<string | null>(null);
  const [fileStatus, setFileStatus] = useState<{ type: "ok" | "err"; msg: string } | null>(null);

  // Diff preview & undo
  const [diffPreview, setDiffPreview] = useState<WorkspaceEditResponse | null>(null);
  const [previewingDiff, setPreviewingDiff] = useState(false);
  const [applyingEdit, setApplyingEdit] = useState(false);
  const [lastUndo, setLastUndo] = useState<UndoRecord | null>(null);
  const [reverting, setReverting] = useState(false);

  // Utility tabs (Terminal / Git)
  const [toolTab, setToolTab] = useState<"terminal" | "git">("terminal");

  // Terminal state
  const [commandInput, setCommandInput] = useState("");
  const [commandTimeout, setCommandTimeout] = useState(60);
  const [runningCommand, setRunningCommand] = useState(false);
  const [cancellingCommand, setCancellingCommand] = useState(false);
  const [activeExecutionId, setActiveExecutionId] = useState<string | null>(null);
  const [pendingApproval, setPendingApproval] = useState<PendingCommandApproval | null>(null);
  const [terminalHistory, setTerminalHistory] = useState<TerminalEntry[]>([]);
  const abortRef = useRef<AbortController | null>(null);

  // Git state
  const [gitStatus, setGitStatus] = useState<WorkspaceGitStatusResponse | null>(null);
  const [gitDiffText, setGitDiffText] = useState<string>("");
  const [gitDiffStaged, setGitDiffStaged] = useState(false);
  const [loadingGit, setLoadingGit] = useState(false);
  const [gitError, setGitError] = useState<string | null>(null);
  const [checkpoints, setCheckpoints] = useState<SavedCheckpoint[]>([]);
  const [checkpointMsg, setCheckpointMsg] = useState("");
  const [busyGitOp, setBusyGitOp] = useState(false);
  const [gitFeedback, setGitFeedback] = useState<{ type: "ok" | "err"; msg: string } | null>(null);

  // Determine the device bound to the active workspace (or best available device).
  const workspaceDevice = activeWorkspace
    ? devices.find((d) => d.id === activeWorkspace.device_id) || null
    : null;
  const linkedDevice =
    workspaceDevice ||
    (activeDevice && activeDevice.status === "ACTIVE" ? activeDevice : devices.find((d) => d.status === "ACTIVE") || null);
  const isAgentLive = !!linkedDevice?.is_connected;
  const currentWorkspaceApproved = !!activeWorkspace && isCoveredByApprovedRoot(activeWorkspace.root_path, approvedRoots);
  const hasDirtyChanges = openFilePath !== null && editorContent !== originalContent;

  const refreshApprovedRoots = useCallback(async () => {
    if (!linkedDevice?.id || !isAgentLive) {
      setApprovedRoots([]);
      return;
    }
    try {
      const result = await api.getApprovedWorkspaces(linkedDevice.id);
      setApprovedRoots(result.approved_workspaces || []);
    } catch {
      setApprovedRoots([]);
    }
  }, [linkedDevice?.id, isAgentLive]);

  useEffect(() => {
    void refreshApprovedRoots();
  }, [refreshApprovedRoots]);

  // --- Directory loading ---
  const loadDirectory = useCallback(
    async (dirPath: string) => {
      if (!activeWorkspace) return;
      setLoadingDirs((prev) => ({ ...prev, [dirPath]: true }));
      setTreeError(null);
      try {
        const res = await api.listWorkspaceFiles(activeWorkspace.id, dirPath);
        if (!res.success) {
          setTreeError(res.error || "Could not list workspace directory.");
          return;
        }
        setTreeByDir((prev) => ({ ...prev, [dirPath]: res.entries || [] }));
      } catch (err: any) {
        setTreeError(err.message || "Could not list workspace directory.");
      } finally {
        setLoadingDirs((prev) => ({ ...prev, [dirPath]: false }));
      }
    },
    [activeWorkspace]
  );

  // Reload root tree when workspace changes or agent comes online.
  useEffect(() => {
    setTreeByDir({});
    setExpandedDirs({});
    setOpenFilePath(null);
    setOriginalContent("");
    setEditorContent("");
    setDiffPreview(null);
    setLastUndo(null);
    setFileError(null);
    setFileStatus(null);
    setGitStatus(null);
    setGitDiffText("");
    setGitError(null);
    setPendingApproval(null);

    if (activeWorkspace && isAgentLive) {
      setExpandedDirs({ [activeWorkspace.root_path]: true });
      loadDirectory(activeWorkspace.root_path);
    }
  }, [activeWorkspace?.id, activeWorkspace?.root_path, isAgentLive, loadDirectory]);

  const toggleDirectory = async (dirPath: string) => {
    const nextOpen = !expandedDirs[dirPath];
    setExpandedDirs((prev) => ({ ...prev, [dirPath]: nextOpen }));
    if (nextOpen && !treeByDir[dirPath]) {
      await loadDirectory(dirPath);
    }
  };

  // --- File reading ---
  const openFile = async (filePath: string) => {
    if (!activeWorkspace) return;
    if (hasDirtyChanges && !window.confirm("You have unsaved edits. Discard them and open another file?")) {
      return;
    }
    setLoadingFile(true);
    setFileError(null);
    setFileStatus(null);
    setDiffPreview(null);
    setMobilePanel("editor");
    try {
      const res = await api.readWorkspaceFile(activeWorkspace.id, filePath);
      if (!res.success) {
        setFileError(res.error || "Could not read file.");
        return;
      }
      setOpenFilePath(filePath);
      setOriginalContent(res.content ?? "");
      setEditorContent(res.content ?? "");
      setFileMeta({ size: res.size, totalLines: res.total_lines });
    } catch (err: any) {
      setFileError(err.message || "Access denied or file unreadable.");
    } finally {
      setLoadingFile(false);
    }
  };

  // --- Diff preview & approved apply ---
  const handlePreviewDiff = useCallback(async () => {
    if (!activeWorkspace || !openFilePath) return;
    setPreviewingDiff(true);
    setFileError(null);
    setFileStatus(null);
    try {
      const res = await api.editWorkspaceFile(activeWorkspace.id, {
        path: openFilePath,
        content: editorContent,
        dry_run: true,
        approved: false,
      });
      if (!res.success) {
        setFileError(res.error || "Could not compute diff preview.");
        return;
      }
      if (res.unchanged) {
        setFileStatus({ type: "ok", msg: "No changes to save." });
        setDiffPreview(null);
        return;
      }
      setDiffPreview(res);
    } catch (err: any) {
      setFileError(err.message || "Diff preview failed.");
    } finally {
      setPreviewingDiff(false);
    }
  }, [activeWorkspace, openFilePath, editorContent]);

  const handleApplyEdit = async () => {
    if (!activeWorkspace || !openFilePath) return;
    setApplyingEdit(true);
    setFileError(null);
    try {
      const res = await api.editWorkspaceFile(activeWorkspace.id, {
        path: openFilePath,
        content: editorContent,
        dry_run: false,
        approved: true,
      });
      if (!res.success) {
        setFileError(res.error || "Failed to apply edit.");
        return;
      }
      setLastUndo({
        path: openFilePath,
        originalContent: res.old_content ?? originalContent,
        wasCreated: !!res.created,
      });
      setOriginalContent(editorContent);
      setDiffPreview(null);
      setFileStatus({
        type: "ok",
        msg: `Saved (+${res.additions ?? 0} / -${res.deletions ?? 0} lines). Undo buffer captured.`,
      });
    } catch (err: any) {
      setFileError(err.message || "Could not apply edit.");
    } finally {
      setApplyingEdit(false);
    }
  };

  const handleRevertLast = async () => {
    if (!activeWorkspace || !lastUndo) return;
    if (!window.confirm(`Revert ${lastUndo.path} back to its previous contents?`)) return;
    setReverting(true);
    setFileError(null);
    try {
      const res = await api.revertWorkspaceFile(activeWorkspace.id, {
        path: lastUndo.path,
        original_content: lastUndo.originalContent,
        was_created: lastUndo.wasCreated,
        approved: true,
      });
      if (!res.success) {
        setFileError(res.error || "Revert failed.");
        return;
      }
      if (openFilePath === lastUndo.path) {
        setOriginalContent(lastUndo.originalContent);
        setEditorContent(lastUndo.originalContent);
      }
      setLastUndo(null);
      setFileStatus({ type: "ok", msg: "Reverted file to previous contents." });
    } catch (err: any) {
      setFileError(err.message || "Revert failed.");
    } finally {
      setReverting(false);
    }
  };

  // --- Approved terminal execution ---
  const submitTerminalCommand = async (approved: boolean, overrideCmd?: string, overrideTimeout?: number) => {
    if (!activeWorkspace) return;
    const cmd = (overrideCmd ?? commandInput).trim();
    if (!cmd) return;
    const timeout = overrideTimeout ?? commandTimeout;

    const execId =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : `exec-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

    setRunningCommand(true);
    setCancellingCommand(false);
    setActiveExecutionId(execId);
    setPendingApproval(null);
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const res: WorkspaceTerminalResponse = await api.runWorkspaceCommand(
        activeWorkspace.id,
        { command: cmd, timeout, approved, execution_id: execId },
        controller.signal
      );

      if (res.approval_required) {
        setPendingApproval({
          command: res.command || cmd,
          cwd: res.cwd || activeWorkspace.root_path,
          timeout,
          highRisk: !!res.high_risk,
          message: res.message || "Approval required before running this command.",
        });
        return;
      }

      const entry: TerminalEntry = {
        id: execId,
        command: cmd,
        cwd: res.cwd || activeWorkspace.root_path,
        status: res.cancelled
          ? "interrupted"
          : res.timed_out
            ? "timeout"
            : res.success
              ? "ok"
              : res.error?.toLowerCase().includes("blocked")
                ? "denied"
                : "error",
        exitCode: res.exit_code,
        stdout: res.stdout,
        stderr: res.stderr,
        error: res.cancelled ? "Command cancelled on the local agent (process tree terminated)." : res.error,
        truncated: res.truncated,
        durationMs: res.duration_ms,
      };
      setTerminalHistory((prev) => [entry, ...prev].slice(0, 25));
      if (!overrideCmd) setCommandInput("");
    } catch (err: any) {
      const isAbort = err?.name === "AbortError";
      setTerminalHistory((prev) =>
        [
          {
            id: execId,
            command: cmd,
            cwd: activeWorkspace.root_path,
            status: (isAbort ? "interrupted" : "error") as TerminalEntry["status"],
            error: isAbort
              ? "Stop signal was sent, and the browser stopped waiting after the agent did not reply immediately."
              : err.message || "Terminal execution failed.",
          },
          ...prev,
        ].slice(0, 25)
      );
    } finally {
      abortRef.current = null;
      setRunningCommand(false);
      setCancellingCommand(false);
      setActiveExecutionId(null);
    }
  };

  const interruptCommand = async () => {
    if (!activeWorkspace || !activeExecutionId) {
      abortRef.current?.abort();
      return;
    }
    setCancellingCommand(true);
    try {
      // Propagate real cancellation to the API -> local agent process-tree kill.
      await api.cancelWorkspaceCommand(activeWorkspace.id, activeExecutionId);
    } catch {
      // If the cancel request itself cannot reach the API/agent, abort the waiting fetch.
      abortRef.current?.abort();
    }
  };

  // --- Git status, diff, checkpoint, rollback ---
  const loadGit = useCallback(
    async (staged = gitDiffStaged) => {
      if (!activeWorkspace || !isAgentLive) return;
      setLoadingGit(true);
      setGitError(null);
      try {
        const [st, df] = await Promise.all([
          api.getWorkspaceGitStatus(activeWorkspace.id),
          api.getWorkspaceGitDiff(activeWorkspace.id, staged),
        ]);
        if (!st.success) {
          setGitError(st.error || "Not a Git repository or Git unavailable.");
          setGitStatus(null);
          setGitDiffText("");
          return;
        }
        setGitStatus(st);
        setGitDiffText(df.success ? df.diff || "" : "");
      } catch (err: any) {
        setGitError(err.message || "Could not load Git status.");
      } finally {
        setLoadingGit(false);
      }
    },
    [activeWorkspace, isAgentLive, gitDiffStaged]
  );

  useEffect(() => {
    if (toolTab === "git" && activeWorkspace && isAgentLive) {
      loadGit(gitDiffStaged);
    }
  }, [toolTab, activeWorkspace?.id, isAgentLive, gitDiffStaged, loadGit]);

  const handleCreateCheckpoint = async () => {
    if (!activeWorkspace) return;
    setBusyGitOp(true);
    setGitFeedback(null);
    try {
      const res = await api.createWorkspaceCheckpoint(
        activeWorkspace.id,
        checkpointMsg.trim() || "[FORGE AI] Workspace Checkpoint"
      );
      if (!res.success || !res.checkpoint_id) {
        setGitFeedback({ type: "err", msg: res.error || "Checkpoint creation failed." });
        return;
      }
      setCheckpoints((prev) => [
        {
          id: res.checkpoint_id!,
          hash: res.hash || res.checkpoint_id!,
          message: res.message || "Checkpoint",
          createdAt: new Date().toLocaleTimeString(),
        },
        ...prev,
      ]);
      setCheckpointMsg("");
      setGitFeedback({
        type: "ok",
        msg: `Checkpoint ${res.checkpoint_id} saved without altering branch history or staged/untracked work.`,
      });
      await loadGit();
    } catch (err: any) {
      setGitFeedback({ type: "err", msg: err.message || "Could not create checkpoint." });
    } finally {
      setBusyGitOp(false);
    }
  };

  const handleRollbackCheckpoint = async (ckptId: string) => {
    if (!activeWorkspace) return;
    if (
      !window.confirm(
        `Roll back workspace to checkpoint ${ckptId}? Files modified or created after this checkpoint will be restored to their checkpoint state while preserving pre-existing user work captured in the checkpoint.`
      )
    ) {
      return;
    }
    setBusyGitOp(true);
    setGitFeedback(null);
    try {
      const res = await api.rollbackWorkspaceCheckpoint(activeWorkspace.id, ckptId, true);
      if (!res.success) {
        setGitFeedback({ type: "err", msg: res.error || "Rollback failed." });
        return;
      }
      setGitFeedback({
        type: "ok",
        msg: `Rolled back to checkpoint ${ckptId}.`,
      });
      await loadGit();
      await loadDirectory(activeWorkspace.root_path);
      if (openFilePath) {
        await openFile(openFilePath);
      }
    } catch (err: any) {
      setGitFeedback({ type: "err", msg: err.message || "Rollback failed." });
    } finally {
      setBusyGitOp(false);
    }
  };

  // --- Open a new workspace folder ---
  const handleBrowse = async () => {
    setFolderError(null);
    const picker = (window as any).showDirectoryPicker;
    if (!picker) {
      setFolderError("Your browser cannot open a folder picker — type the folder's full path below.");
      return;
    }
    try {
      const handle = await picker();
      if (handle?.name && !folderName) setFolderName(handle.name);
      if (handle?.name) {
        setFolderError(
          `Picked “${handle.name}”. Browsers hide absolute paths for security — paste the full path below (e.g. D:\\code\\${handle.name}).`
        );
      }
    } catch {
      /* user cancelled */
    }
  };

  const inspectFolder = async (path: string) => {
    if (!linkedDevice || !isAgentLive) throw new Error("Connect the local agent before checking a folder.");
    const result = await api.inspectWorkspaceFolder(linkedDevice.id, path.trim());
    setFolderInspection({ path: result.path, already_approved: result.already_approved });
    setApprovedRoots(result.approved_workspaces || []);
    setRootPath(result.path);
    setFolderApprovalConfirmed(result.already_approved);
    return result;
  };

  const handleCheckFolder = async () => {
    setFolderError(null);
    setFolderInspection(null);
    setFolderApprovalConfirmed(false);
    setApprovalBusy(true);
    try {
      const result = await inspectFolder(rootPath);
      setFolderError(null);
      if (result.already_approved) {
        setFolderApprovalConfirmed(true);
      }
    } catch (err: any) {
      setFolderError(err.message || "Could not verify this folder on the local agent.");
    } finally {
      setApprovalBusy(false);
    }
  };

  const handleOpenFolder = async () => {
    if (!linkedDevice || !rootPath.trim()) return;
    if (!folderInspection || folderInspection.path !== rootPath.trim()) {
      setFolderError("Check this folder first so Forge can show the exact path and current access.");
      return;
    }
    if (!folderInspection.already_approved && !folderApprovalConfirmed) {
      setFolderError("Confirm access to this exact folder before opening it.");
      return;
    }
    setCreatingWorkspace(true);
    setFolderError(null);
    try {
      let approvedPath = folderInspection.path;
      if (!folderInspection.already_approved) {
        const result = await api.updateWorkspaceApproval(linkedDevice.id, {
          action: "approve",
          path: approvedPath,
          confirmed: true,
        });
        approvedPath = result.path;
        setApprovedRoots(result.approved_workspaces || []);
        setFolderInspection({ path: approvedPath, already_approved: true });
      }
      const derivedName =
        folderName.trim() || approvedPath.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || "Workspace";
      await createWorkspace({ device_id: linkedDevice.id, name: derivedName, root_path: approvedPath });
      setFolderName("");
      setRootPath("");
      setFolderInspection(null);
      setFolderApprovalConfirmed(false);
      setShowAddFolder(false);
    } catch (err: any) {
      setFolderError(err.message || "Could not approve or open that folder.");
    } finally {
      setCreatingWorkspace(false);
    }
  };

  const handleApproveActiveWorkspace = async () => {
    if (!linkedDevice || !activeWorkspace || !isAgentLive) return;
    setApprovalBusy(true);
    setApprovalError(null);
    try {
      const inspection = await api.inspectWorkspaceFolder(linkedDevice.id, activeWorkspace.root_path);
      setApprovedRoots(inspection.approved_workspaces || []);
      if (inspection.already_approved) return;
      const confirmed = window.confirm(
        `Approve local-agent access to this exact folder and everything inside it?\\n\\n${inspection.path}\\n\\nThe paired agent will store this approval on this device. You can revoke it here later.`
      );
      if (!confirmed) return;
      const result = await api.updateWorkspaceApproval(linkedDevice.id, {
        action: "approve",
        path: inspection.path,
        confirmed: true,
      });
      setApprovedRoots(result.approved_workspaces || []);
      setApprovalError(null);
    } catch (err: any) {
      setApprovalError(err.message || "Could not approve this folder.");
    } finally {
      setApprovalBusy(false);
    }
  };

  const handleRevokeApprovedRoot = async (path: string) => {
    if (!linkedDevice) return;
    const confirmed = window.confirm(
      `Revoke the local agent's access to this exact folder? Projects inside it will stop working until you approve access again.\\n\\n${path}`
    );
    if (!confirmed) return;
    setApprovalBusy(true);
    setApprovalError(null);
    try {
      const result = await api.updateWorkspaceApproval(linkedDevice.id, {
        action: "revoke",
        path,
        confirmed: true,
      });
      setApprovedRoots(result.approved_workspaces || []);
    } catch (err: any) {
      setApprovalError(err.message || "Could not revoke folder access.");
    } finally {
      setApprovalBusy(false);
    }
  };

  // Keyboard shortcut: Ctrl/Cmd+S opens diff preview (never silent write).
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s" && openFilePath && hasDirtyChanges) {
        e.preventDefault();
        handlePreviewDiff();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [openFilePath, hasDirtyChanges, handlePreviewDiff]);

  // Recursive file tree renderer
  const renderTreeNodes = (dirPath: string, depth = 0) => {
    const entries = treeByDir[dirPath] || [];
    if (loadingDirs[dirPath] && entries.length === 0) {
      return (
        <div className="flex items-center gap-2 text-[11px] text-muted-foreground py-2 pl-3">
          <Loader2 className="h-3.5 w-3.5 animate-spin" /> Loading…
        </div>
      );
    }
    if (entries.length === 0) {
      return <p className="text-[11px] text-muted-foreground py-2 pl-3">Empty directory.</p>;
    }

    const sorted = [...entries].sort((a, b) => {
      if (a.type === b.type) return a.name.localeCompare(b.name);
      return a.type === "directory" ? -1 : 1;
    });

    return sorted.map((entry) => {
      const fullPath = joinChildPath(dirPath, entry.name);
      const isDir = entry.type === "directory";
      const isExpanded = !!expandedDirs[fullPath];
      const isSelected = openFilePath === fullPath;

      return (
        <div key={fullPath}>
          <button
            type="button"
            disabled={!!entry.skipped}
            onClick={() => (isDir ? toggleDirectory(fullPath) : openFile(fullPath))}
            aria-expanded={isDir ? isExpanded : undefined}
            aria-current={isSelected ? "true" : undefined}
            style={{ paddingLeft: `${depth * 14 + 8}px` }}
            className={`w-full flex items-center gap-1.5 py-1 pr-2 text-left text-xs rounded-md transition focus:outline-none focus:ring-1 focus:ring-ember/60 ${
              entry.skipped
                ? "text-slate-600 cursor-not-allowed"
                : isSelected
                  ? "bg-ember/15 text-ember font-medium"
                  : "text-slate-300 hover:bg-surface-elevated"
            }`}
            title={entry.skipped ? `${entry.name} (ignored directory)` : fullPath}
          >
            {isDir ? (
              isExpanded ? (
                <ChevronDown className="h-3.5 w-3.5 shrink-0 text-slate-500" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5 shrink-0 text-slate-500" />
              )
            ) : (
              <span className="w-3.5 shrink-0" />
            )}
            {isDir ? (
              isExpanded ? (
                <FolderOpen className="h-3.5 w-3.5 shrink-0 text-amber-400/80" />
              ) : (
                <Folder className="h-3.5 w-3.5 shrink-0 text-amber-400/80" />
              )
            ) : (
              <FileCode className="h-3.5 w-3.5 shrink-0 text-indigo-400" />
            )}
            <span className="truncate">{entry.name}</span>
            {entry.skipped && <span className="text-[10px] text-slate-600 ml-auto">ignored</span>}
          </button>
          {isDir && isExpanded && <div>{renderTreeNodes(fullPath, depth + 1)}</div>}
        </div>
      );
    });
  };

  return (
    <div className="max-w-7xl mx-auto space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-ember/25 bg-ember/5 px-4 py-3 text-xs text-slate-200">
        <span>File browsing, diffs, Git checkpoints, and terminal tools are now integrated inside Agent Studio, and project folders are managed in Projects.</span>
        <div className="flex items-center gap-3 shrink-0">
          <Link href="/projects" className="font-semibold text-slate-200 hover:text-white underline underline-offset-2">
            Projects
          </Link>
          <Link href="/agent-studio" className="font-semibold text-ember-hot hover:underline">
            Open Agent Studio →
          </Link>
        </div>
      </div>
      {/* Header bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-border">
        <div>
          <h1 className="text-xl font-bold text-white tracking-tight flex items-center gap-2">
            <Code2 className="h-5 w-5 text-ember" />
            Code Workspace
          </h1>
          <p className="text-xs text-muted-foreground mt-0.5">
            Browse real files, preview diffs before writing, run approval-gated commands, and create Git checkpoints.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {workspaces.length > 0 && (
            <div className="flex min-w-56 max-w-md flex-col gap-1">
              <label className="flex items-center gap-1.5 text-xs">
                <span className="sr-only">Select active workspace</span>
                <select
                  aria-label="Active project"
                  value={activeWorkspace?.id || ""}
                  onChange={(e) => {
                    const found = workspaces.find((w) => w.id === e.target.value);
                    if (found) activateWorkspace(found);
                  }}
                  className="w-full text-xs bg-surface border border-border rounded-lg px-2.5 py-1.5 text-slate-200 focus:outline-none focus:border-ember/60"
                >
                  {workspaces.map((ws) => (
                    <option key={ws.id} value={ws.id}>
                      {ws.name}
                    </option>
                  ))}
                </select>
              </label>
              {activeWorkspace && (
                <div className="flex items-center gap-1.5 text-[10px] text-muted-foreground">
                  <span className="truncate" title={activeWorkspace.root_path}>{activeWorkspace.root_path}</span>
                  <Badge variant={currentWorkspaceApproved ? "success" : "outline"} className="shrink-0 text-[9px]">
                    {currentWorkspaceApproved ? "Access approved" : isAgentLive ? "Approval needed" : "Agent offline"}
                  </Badge>
                </div>
              )}
            </div>
          )}

          {linkedDevice && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => setShowAddFolder((v) => !v)}
              className="text-xs"
            >
              <FolderPlus className="h-3.5 w-3.5" />
              {showAddFolder ? "Hide folder form" : "Add folder"}
            </Button>
          )}

          <Badge
            variant={isAgentLive ? "success" : "outline"}
            className="text-[11px] gap-1.5"
          >
            <span className={`h-1.5 w-1.5 rounded-full ${isAgentLive ? "bg-emerald-400" : "bg-amber-400"}`} />
            {isAgentLive ? `${linkedDevice?.name} · Live` : linkedDevice ? `${linkedDevice.name} · Offline` : "No agent paired"}
          </Badge>
        </div>
      </div>

      {activeWorkspace && isAgentLive && !currentWorkspaceApproved && (
        <Card className="border-amber-500/30 bg-amber-500/5">
          <CardContent className="py-4 flex flex-wrap items-center justify-between gap-3">
            <div className="min-w-0">
              <h2 className="text-sm font-semibold text-amber-200">This project needs local folder approval</h2>
              <p className="mt-1 break-all font-mono text-[11px] text-slate-300">{activeWorkspace.root_path}</p>
              <p className="mt-1 text-[11px] text-muted-foreground">Forge has a project record, but this device has not granted the agent access to this folder.</p>
              {approvalError && <p role="alert" className="mt-2 text-[11px] text-rose-300">{approvalError}</p>}
            </div>
            <Button size="sm" onClick={handleApproveActiveWorkspace} disabled={approvalBusy}>
              {approvalBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ShieldAlert className="h-3.5 w-3.5" />}
              Review folder access
            </Button>
          </CardContent>
        </Card>
      )}

      {/* Collapsible Add Folder card (or default view when no workspaces exist) */}
      {linkedDevice && (showAddFolder || workspaces.length === 0) && (
        <Card className="border-ember/25">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm flex items-center gap-2">
              <FolderPlus className="h-4 w-4 text-ember" />
              Open an approved workspace folder
            </CardTitle>
            <CardDescription>
              Bound to <span className="text-slate-200 font-medium">{linkedDevice.name}</span>. Check the folder on this device, review the exact path, then approve only that project folder.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="sm:col-span-2">
                <label htmlFor="ws-root-path" className="text-[11px] text-muted-foreground font-medium block mb-1">
                  Folder path
                </label>
                <div className="flex gap-2">
                  <input
                    id="ws-root-path"
                    type="text"
                    value={rootPath}
                    onChange={(e) => setRootPath(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && handleOpenFolder()}
                    placeholder="D:\code\my-project"
                    className="flex-1 text-xs font-mono bg-surface border border-border rounded-lg px-3 py-2 text-slate-200 placeholder:text-muted-foreground focus:outline-none focus:border-ember/60"
                  />
                  <Button variant="outline" size="sm" className="text-xs shrink-0" onClick={handleBrowse}>
                    <FolderOpen className="h-3.5 w-3.5" />
                    Browse
                  </Button>
                </div>
              </div>
              <div>
                <label htmlFor="ws-label" className="text-[11px] text-muted-foreground font-medium block mb-1">
                  Label (optional)
                </label>
                <input
                  id="ws-label"
                  type="text"
                  value={folderName}
                  onChange={(e) => setFolderName(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && handleOpenFolder()}
                  placeholder="Defaults to folder name"
                  className="w-full text-xs bg-surface border border-border rounded-lg px-3 py-2 text-slate-200 placeholder:text-muted-foreground focus:outline-none focus:border-ember/60"
                />
              </div>
            </div>

            {folderInspection && (
              <div className="rounded-lg border border-border bg-surface/70 p-3 space-y-2">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-[11px] font-semibold text-slate-200">Verified folder on {linkedDevice.name}</p>
                    <p className="mt-1 break-all font-mono text-[11px] text-slate-300">{folderInspection.path}</p>
                    <p className="mt-1 text-[10px] text-muted-foreground">
                      {folderInspection.already_approved
                        ? "This exact folder is already covered by an approval on this device."
                        : "The local agent will be able to read and change files and run commands inside this folder. Its approval is stored on this device."}
                    </p>
                  </div>
                  <Badge variant={folderInspection.already_approved ? "success" : "outline"} className="shrink-0 text-[10px]">
                    {folderInspection.already_approved ? "Already approved" : "Not approved"}
                  </Badge>
                </div>
                {!folderInspection.already_approved && (
                  <label className="flex items-start gap-2 text-[11px] text-slate-200">
                    <input
                      type="checkbox"
                      checked={folderApprovalConfirmed}
                      onChange={(e) => setFolderApprovalConfirmed(e.target.checked)}
                      className="mt-0.5 accent-ember"
                    />
                    <span>I approve this exact folder and its contents for the paired local agent.</span>
                  </label>
                )}
              </div>
            )}

            {approvedRoots.length > 0 && (
              <div className="rounded-lg border border-border p-3">
                <p className="mb-2 text-[11px] font-semibold text-slate-200">Approved folders on {linkedDevice.name}</p>
                <ul className="space-y-2">
                  {approvedRoots.map((path) => (
                    <li key={path} className="flex items-center justify-between gap-3 text-[10px]">
                      <span className="min-w-0 break-all font-mono text-slate-300">{path}</span>
                      <Button type="button" variant="ghost" size="sm" className="shrink-0 text-[10px] text-rose-300" onClick={() => handleRevokeApprovedRoot(path)} disabled={approvalBusy}>
                        Revoke
                      </Button>
                    </li>
                  ))}
                </ul>
                {approvalError && <p role="alert" className="mt-2 text-[11px] text-rose-300">{approvalError}</p>}
              </div>
            )}

            {folderError && (
              <div className="flex items-start gap-2 text-[11px] rounded-lg p-2.5 bg-amber-500/10 border border-amber-500/25 text-amber-300">
                <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                <span>{folderError}</span>
              </div>
            )}

            <div className="flex justify-end gap-2">
              {workspaces.length > 0 && (
                <Button variant="ghost" size="sm" onClick={() => setShowAddFolder(false)}>
                  Cancel
                </Button>
              )}
              <Button
                size="sm"
                onClick={handleOpenFolder}
                disabled={
                  creatingWorkspace ||
                  !rootPath.trim() ||
                  !folderInspection ||
                  (!folderInspection.already_approved && !folderApprovalConfirmed)
                }
              >
                {creatingWorkspace ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FolderOpen className="h-3.5 w-3.5" />}
                {folderInspection?.already_approved ? "Open project" : "Approve & open project"}
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {/* State 1: No device paired */}
      {!linkedDevice ? (
        <Card className="border-ember/20">
          <CardContent className="py-10 flex flex-col items-center text-center gap-3">
            <div className="p-3 rounded-xl bg-ember/10 text-ember">
              <Laptop className="h-6 w-6" />
            </div>
            <div className="space-y-1">
              <h2 className="text-sm font-semibold text-slate-200">Connect your machine first</h2>
              <p className="text-xs text-muted-foreground max-w-md">
                File browsing, diff-reviewed editing, and terminal execution run locally on your machine through the
                paired FORGE local agent.
              </p>
            </div>
            <Button size="sm" onClick={() => setIsPairingDialogOpen(true)}>
              <Laptop className="h-4 w-4" />
              Connect Agent
            </Button>
          </CardContent>
        </Card>
      ) : !activeWorkspace ? (
        <Card>
          <CardContent className="py-8 text-center text-xs text-muted-foreground">
            Open a folder above to start browsing and editing files in your workspace.
          </CardContent>
        </Card>
      ) : !isAgentLive ? (
        /* State 2: Workspace exists, but paired local agent is disconnected */
        <Card className="border-amber-500/30 bg-amber-500/5">
          <CardContent className="py-8 flex flex-col items-center text-center gap-3">
            <div className="p-3 rounded-xl bg-amber-500/15 text-amber-300">
              <WifiOff className="h-6 w-6" />
            </div>
            <div className="space-y-1 max-w-md">
              <h2 className="text-sm font-semibold text-slate-100">Local agent is offline</h2>
              <p className="text-xs text-slate-300">
                Workspace <span className="font-mono text-amber-200">{activeWorkspace.root_path}</span> is bound to{" "}
                <span className="font-medium">{linkedDevice.name}</span>, which is currently disconnected.
              </p>
              <p className="text-[11px] text-muted-foreground pt-1">
                Troubleshooting: run <span className="font-mono text-slate-300">python run.py</span> inside{" "}
                <span className="font-mono text-slate-300">services/local-agent</span> on that machine, confirm{" "}
                <span className="font-mono text-slate-300">approved_workspaces</span> includes this path, then refresh.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="outline" onClick={() => fetchDevices()}>
                <RefreshCw className="h-3.5 w-3.5" />
                Check connection
              </Button>
              <Button size="sm" onClick={() => setIsPairingDialogOpen(true)}>
                <Laptop className="h-3.5 w-3.5" />
                Manage devices
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : (
        /* State 3: Live Workspace — File Tree + Editor + Approved Terminal & Git */
        <>
          {/* Mobile panel switcher (hidden on lg+) */}
          <div className="flex lg:hidden gap-1 rounded-lg border border-border bg-surface p-1" role="tablist" aria-label="Workspace panels">
            {(
              [
                { id: "files", label: "Files" },
                { id: "editor", label: openFilePath ? "Editor*" : "Editor" },
                { id: "tools", label: "Terminal & Git" },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                role="tab"
                aria-selected={mobilePanel === tab.id}
                onClick={() => setMobilePanel(tab.id)}
                className={`flex-1 rounded-md py-1.5 text-xs font-medium transition ${
                  mobilePanel === tab.id
                    ? "bg-ember/20 text-ember"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            {/* LEFT: Real File Explorer */}
            <Card
              className={`lg:col-span-3 flex flex-col min-h-[420px] max-h-[72vh] ${
                mobilePanel !== "files" ? "hidden lg:flex" : "flex"
              }`}
            >
              <CardHeader className="pb-2 flex flex-row items-center justify-between gap-2">
                <div className="min-w-0">
                  <CardTitle className="text-xs font-semibold truncate">{activeWorkspace.name}</CardTitle>
                  <CardDescription className="text-[10px] font-mono truncate" title={activeWorkspace.root_path}>
                    {activeWorkspace.root_path}
                  </CardDescription>
                </div>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => loadDirectory(activeWorkspace.root_path)}
                  aria-label="Refresh file tree"
                  title="Refresh file tree"
                  className="h-7 w-7 p-0 shrink-0"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${loadingDirs[activeWorkspace.root_path] ? "animate-spin" : ""}`} />
                </Button>
              </CardHeader>
              <CardContent className="flex-1 overflow-y-auto pt-1 px-2">
                {treeError ? (
                  <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-2.5 text-[11px] text-rose-300 space-y-2">
                    <div className="flex items-start gap-1.5">
                      <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                      <span>{treeError}</span>
                    </div>
                    <Button size="sm" variant="outline" className="w-full h-7 text-[11px]" onClick={() => loadDirectory(activeWorkspace.root_path)}>
                      Retry
                    </Button>
                  </div>
                ) : (
                  <nav aria-label="Workspace files">{renderTreeNodes(activeWorkspace.root_path, 0)}</nav>
                )}
              </CardContent>
            </Card>

            {/* RIGHT (9 cols): Editor + Diff Review + Terminal/Git */}
            <div className="lg:col-span-9 space-y-4">
              {/* Code Editor & Diff Preview */}
              <Card className={mobilePanel !== "editor" ? "hidden lg:block" : "block"}>
                <CardHeader className="pb-2 flex flex-wrap flex-row items-center justify-between gap-2 border-b border-border/60">
                  <div className="min-w-0">
                    <CardTitle className="text-xs font-mono text-slate-200 truncate">
                      {openFilePath || "No file selected"}
                    </CardTitle>
                    <CardDescription className="text-[10px]">
                      {openFilePath
                        ? `${fileMeta?.totalLines ?? 0} lines · ${fileMeta?.size ?? 0} bytes${hasDirtyChanges ? " · Unsaved changes (Ctrl+S to review diff)" : " · Saved"}`
                        : "Select a file from the explorer to inspect or edit it."}
                    </CardDescription>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {lastUndo && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={handleRevertLast}
                        disabled={reverting}
                        className="text-xs h-7"
                      >
                        {reverting ? <Loader2 className="h-3 w-3 animate-spin" /> : <RotateCcw className="h-3 w-3" />}
                        Undo last save
                      </Button>
                    )}
                    {openFilePath && (
                      <Button
                        size="sm"
                        onClick={handlePreviewDiff}
                        disabled={!hasDirtyChanges || previewingDiff}
                        className="text-xs h-7"
                      >
                        {previewingDiff ? <Loader2 className="h-3 w-3 animate-spin" /> : <Diff className="h-3 w-3" />}
                        Review diff &amp; save
                      </Button>
                    )}
                  </div>
                </CardHeader>

                <CardContent className="pt-3 space-y-3">
                  {fileError && (
                    <div
                      role="alert"
                      className="flex items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 p-2.5 text-xs text-rose-300"
                    >
                      <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" />
                      <span>{fileError}</span>
                    </div>
                  )}

                  {fileStatus && (
                    <div
                      className={`flex items-center gap-2 rounded-lg border p-2 text-xs ${
                        fileStatus.type === "ok"
                          ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                          : "border-rose-500/30 bg-rose-500/10 text-rose-300"
                      }`}
                    >
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                      <span>{fileStatus.msg}</span>
                    </div>
                  )}

                  {/* Diff review approval box */}
                  {diffPreview && (
                    <div className="rounded-xl border border-ember/40 bg-[#11111c] p-3 space-y-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2 text-xs font-semibold text-slate-100">
                          <Diff className="h-4 w-4 text-ember" />
                          Review diff before writing
                          <Badge variant="outline" className="text-[10px] text-emerald-400">
                            +{diffPreview.additions ?? 0}
                          </Badge>
                          <Badge variant="outline" className="text-[10px] text-rose-400">
                            -{diffPreview.deletions ?? 0}
                          </Badge>
                        </div>
                        <div className="flex items-center gap-2">
                          <Button size="sm" variant="ghost" className="h-7 text-xs" onClick={() => setDiffPreview(null)}>
                            <X className="h-3 w-3" /> Cancel
                          </Button>
                          <Button size="sm" className="h-7 text-xs" onClick={handleApplyEdit} disabled={applyingEdit}>
                            {applyingEdit ? <Loader2 className="h-3 w-3 animate-spin" /> : <Save className="h-3 w-3" />}
                            Approve &amp; apply edit
                          </Button>
                        </div>
                      </div>
                      <pre className="max-h-56 overflow-auto rounded-lg bg-[#0b0b12] border border-border p-2.5 text-[11px] font-mono leading-relaxed">
                        {(diffPreview.diff || "(No line diff)").split("\n").map((line, i) => (
                          <div
                            key={i}
                            className={
                              line.startsWith("+") && !line.startsWith("+++")
                                ? "text-emerald-300 bg-emerald-500/10"
                                : line.startsWith("-") && !line.startsWith("---")
                                  ? "text-rose-300 bg-rose-500/10"
                                  : line.startsWith("@@")
                                    ? "text-indigo-300"
                                    : "text-slate-400"
                            }
                          >
                            {line || " "}
                          </div>
                        ))}
                      </pre>
                    </div>
                  )}

                  {loadingFile ? (
                    <div className="h-64 flex items-center justify-center gap-2 text-xs text-muted-foreground">
                      <Loader2 className="h-4 w-4 animate-spin" /> Reading file from local agent…
                    </div>
                  ) : !openFilePath ? (
                    <div className="h-64 flex flex-col items-center justify-center text-center gap-2 text-muted-foreground">
                      <FileCode className="h-8 w-8 text-slate-600" />
                      <p className="text-xs text-slate-300 font-medium">Pick any file from the workspace tree</p>
                      <p className="text-[11px] max-w-sm">
                        Protected files (such as <span className="font-mono">.env</span> or private keys) are blocked by
                        the local agent. Edits always show a diff before saving.
                      </p>
                    </div>
                  ) : (
                    <textarea
                      aria-label={`File editor for ${openFilePath}`}
                      value={editorContent}
                      onChange={(e) => {
                        setEditorContent(e.target.value);
                        setDiffPreview(null);
                      }}
                      onKeyDown={(e) => {
                        if (e.key === "Tab") {
                          e.preventDefault();
                          const target = e.currentTarget;
                          const start = target.selectionStart;
                          const end = target.selectionEnd;
                          const updated = `${editorContent.slice(0, start)}  ${editorContent.slice(end)}`;
                          setEditorContent(updated);
                          requestAnimationFrame(() => {
                            target.selectionStart = target.selectionEnd = start + 2;
                          });
                        }
                      }}
                      spellCheck={false}
                      className="w-full h-72 resize-y rounded-lg bg-[#0c0c14] border border-border p-3 font-mono text-xs leading-relaxed text-slate-200 focus:outline-none focus:border-ember/60"
                    />
                  )}
                </CardContent>
              </Card>

              {/* Terminal & Git Safety Panel */}
              <Card className={mobilePanel !== "tools" ? "hidden lg:block" : "block"}>
                <CardHeader className="pb-2 flex flex-wrap flex-row items-center justify-between gap-2 border-b border-border/60">
                  <div className="flex items-center gap-1" role="tablist" aria-label="Workspace tools">
                    <button
                      role="tab"
                      aria-selected={toolTab === "terminal"}
                      onClick={() => setToolTab("terminal")}
                      className={`flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition ${
                        toolTab === "terminal"
                          ? "bg-ember/15 text-ember"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      <Terminal className="h-3.5 w-3.5" />
                      Approved Terminal
                    </button>
                    <button
                      role="tab"
                      aria-selected={toolTab === "git"}
                      onClick={() => setToolTab("git")}
                      className={`flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition ${
                        toolTab === "git"
                          ? "bg-ember/15 text-ember"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      <GitBranch className="h-3.5 w-3.5" />
                      Git &amp; Checkpoints
                    </button>
                  </div>
                  <Link href="/agent-studio" className="text-[11px] text-indigo-400 hover:text-indigo-300 flex items-center gap-1">
                    Agent Studio <ArrowRight className="h-3 w-3" />
                  </Link>
                </CardHeader>

                <CardContent className="pt-3 space-y-3">
                  {toolTab === "terminal" ? (
                    <>
                      <form
                        onSubmit={(e) => {
                          e.preventDefault();
                          submitTerminalCommand(false);
                        }}
                        className="flex flex-wrap gap-2"
                      >
                        <input
                          aria-label="Terminal command"
                          type="text"
                          value={commandInput}
                          onChange={(e) => setCommandInput(e.target.value)}
                          placeholder="Enter a command (e.g. git status, pytest -q)…"
                          disabled={runningCommand}
                          className="flex-1 min-w-[200px] text-xs font-mono bg-[#0c0c14] border border-border rounded-lg px-3 py-2 text-slate-200 placeholder:text-muted-foreground focus:outline-none focus:border-ember/60"
                        />
                        <select
                          aria-label="Command timeout"
                          value={commandTimeout}
                          onChange={(e) => setCommandTimeout(Number(e.target.value))}
                          className="text-xs bg-surface border border-border rounded-lg px-2 py-2 text-slate-300"
                        >
                          <option value={30}>30s timeout</option>
                          <option value={60}>60s timeout</option>
                          <option value={120}>120s timeout</option>
                        </select>
                        {runningCommand ? (
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            disabled={cancellingCommand}
                            onClick={interruptCommand}
                            className="text-xs text-rose-300 border-rose-500/40"
                          >
                            {cancellingCommand ? (
                              <Loader2 className="h-3 w-3 animate-spin" />
                            ) : (
                              <Square className="h-3 w-3" />
                            )}
                            {cancellingCommand ? "Stopping…" : "Stop"}
                          </Button>
                        ) : (
                          <Button type="submit" size="sm" disabled={!commandInput.trim()} className="text-xs">
                            <Play className="h-3 w-3" /> Run
                          </Button>
                        )}
                      </form>

                      <p className="text-[10px] text-muted-foreground font-mono">
                        cwd locked to: {activeWorkspace.root_path} · Output bounded by local agent · Approval policy enforced
                      </p>

                      {/* Explicit Command Approval Gate */}
                      {pendingApproval && (
                        <div
                          role="alert"
                          className={`rounded-xl border p-3 space-y-2.5 ${
                            pendingApproval.highRisk
                              ? "border-rose-500/40 bg-rose-500/10"
                              : "border-amber-500/40 bg-amber-500/10"
                          }`}
                        >
                          <div className="flex items-start gap-2">
                            <AlertTriangle
                              className={`h-4 w-4 shrink-0 mt-0.5 ${
                                pendingApproval.highRisk ? "text-rose-400" : "text-amber-300"
                              }`}
                            />
                            <div className="space-y-1 text-xs">
                              <div className="font-semibold text-slate-100">
                                {pendingApproval.highRisk ? "High-risk command approval required" : "Approve command execution"}
                              </div>
                              <p className="text-[11px] text-slate-300">{pendingApproval.message}</p>
                              <div className="font-mono text-[11px] bg-[#0c0c14] rounded px-2 py-1 text-slate-100">
                                $ {pendingApproval.command}
                              </div>
                            </div>
                          </div>
                          <div className="flex items-center gap-2 justify-end">
                            <Button
                              size="sm"
                              variant="ghost"
                              className="h-7 text-xs"
                              onClick={() => {
                                setTerminalHistory((prev) => [
                                  {
                                    id: `${Date.now()}`,
                                    command: pendingApproval.command,
                                    cwd: pendingApproval.cwd,
                                    status: "denied",
                                    error: "Rejected by user before execution.",
                                  },
                                  ...prev,
                                ]);
                                setPendingApproval(null);
                              }}
                            >
                              Reject
                            </Button>
                            <Button
                              size="sm"
                              className="h-7 text-xs"
                              onClick={() =>
                                submitTerminalCommand(true, pendingApproval.command, pendingApproval.timeout)
                              }
                            >
                              Approve &amp; execute
                            </Button>
                          </div>
                        </div>
                      )}

                      {/* Real terminal execution log */}
                      {terminalHistory.length === 0 ? (
                        <p className="text-xs text-muted-foreground py-4 text-center">
                          No commands run yet. Commands run in the approved workspace root only after policy/approval checks.
                        </p>
                      ) : (
                        <div className="space-y-2 max-h-64 overflow-y-auto">
                          {terminalHistory.map((item) => (
                            <div key={item.id} className="rounded-lg border border-border bg-[#0c0c14] p-2.5 space-y-1.5">
                              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                                <span className="font-mono text-slate-200">$ {item.command}</span>
                                <div className="flex items-center gap-1.5">
                                  {item.truncated && (
                                    <Badge variant="outline" className="text-[10px] text-amber-300">
                                      Truncated
                                    </Badge>
                                  )}
                                  {item.durationMs !== undefined && (
                                    <span className="text-[10px] text-slate-500">{Math.round(item.durationMs)}ms</span>
                                  )}
                                  <Badge
                                    variant={item.status === "ok" ? "success" : "outline"}
                                    className={`text-[10px] ${
                                      item.status === "denied" || item.status === "timeout" || item.status === "error"
                                        ? "text-rose-300 border-rose-500/30"
                                        : item.status === "interrupted"
                                          ? "text-amber-300 border-amber-500/30"
                                          : ""
                                    }`}
                                  >
                                    {item.status === "ok"
                                      ? `exit ${item.exitCode ?? 0}`
                                      : item.status === "timeout"
                                        ? "timed out"
                                        : item.status === "interrupted"
                                          ? "interrupted"
                                          : item.status === "denied"
                                            ? "denied"
                                            : `exit ${item.exitCode ?? "err"}`}
                                  </Badge>
                                </div>
                              </div>
                              {item.error && <p className="text-[11px] text-rose-300">{item.error}</p>}
                              {item.stdout && (
                                <pre className="text-[11px] font-mono text-slate-300 whitespace-pre-wrap break-words max-h-36 overflow-auto">
                                  {item.stdout}
                                </pre>
                              )}
                              {item.stderr && (
                                <pre className="text-[11px] font-mono text-rose-300/90 whitespace-pre-wrap break-words max-h-28 overflow-auto">
                                  {item.stderr}
                                </pre>
                              )}
                            </div>
                          ))}
                        </div>
                      )}
                    </>
                  ) : (
                    /* Git & Non-Destructive Checkpoints Tab */
                    <div className="space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2 text-xs">
                          <Badge variant="outline" className="font-mono text-[11px]">
                            <GitBranch className="h-3 w-3 mr-1" />
                            {gitStatus?.branch || "—"}
                          </Badge>
                          {gitStatus && (
                            <span className="text-[11px] text-muted-foreground">
                              {gitStatus.staged_files?.length ?? 0} staged · {gitStatus.changed_files?.length ?? 0} modified ·{" "}
                              {gitStatus.untracked_files?.length ?? 0} untracked
                            </span>
                          )}
                        </div>
                        <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => loadGit()} disabled={loadingGit}>
                          <RefreshCw className={`h-3 w-3 ${loadingGit ? "animate-spin" : ""}`} /> Refresh Git
                        </Button>
                      </div>

                      {gitError && (
                        <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-2.5 text-xs text-amber-300">
                          {gitError}
                        </div>
                      )}

                      {gitFeedback && (
                        <div
                          className={`rounded-lg border p-2 text-xs ${
                            gitFeedback.type === "ok"
                              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                              : "border-rose-500/30 bg-rose-500/10 text-rose-300"
                          }`}
                        >
                          {gitFeedback.msg}
                        </div>
                      )}

                      {/* Create non-destructive checkpoint */}
                      <div className="flex flex-wrap gap-2">
                        <input
                          aria-label="Checkpoint label"
                          type="text"
                          value={checkpointMsg}
                          onChange={(e) => setCheckpointMsg(e.target.value)}
                          placeholder="Checkpoint note (preserves staged, unstaged & untracked work)"
                          className="flex-1 min-w-[200px] text-xs bg-[#0c0c14] border border-border rounded-lg px-3 py-1.5 text-slate-200 placeholder:text-muted-foreground focus:outline-none focus:border-ember/60"
                        />
                        <Button size="sm" onClick={handleCreateCheckpoint} disabled={busyGitOp || !!gitError} className="text-xs">
                          {busyGitOp ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <History className="h-3.5 w-3.5" />}
                          Create checkpoint
                        </Button>
                      </div>

                      {checkpoints.length > 0 && (
                        <div className="space-y-1.5">
                          <p className="text-[11px] font-medium text-slate-300">Session checkpoints</p>
                          {checkpoints.map((cp) => (
                            <div
                              key={cp.id}
                              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-[#0c0c14] px-2.5 py-1.5 text-xs"
                            >
                              <div className="min-w-0">
                                <span className="font-mono text-ember">{cp.id}</span>{" "}
                                <span className="text-slate-300">{cp.message}</span>
                                <span className="text-[10px] text-slate-500 ml-2">{cp.createdAt}</span>
                              </div>
                              <Button
                                size="sm"
                                variant="outline"
                                className="h-7 text-[11px]"
                                disabled={busyGitOp}
                                onClick={() => handleRollbackCheckpoint(cp.id)}
                              >
                                <RotateCcw className="h-3 w-3" /> Rollback
                              </Button>
                            </div>
                          ))}
                        </div>
                      )}

                      {/* Live Git diff viewer */}
                      {gitStatus && (
                        <div className="space-y-1.5">
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => setGitDiffStaged(false)}
                              className={`text-[11px] px-2 py-0.5 rounded ${
                                !gitDiffStaged ? "bg-ember/20 text-ember" : "text-slate-400 hover:text-slate-200"
                              }`}
                            >
                              Unstaged diff
                            </button>
                            <button
                              type="button"
                              onClick={() => setGitDiffStaged(true)}
                              className={`text-[11px] px-2 py-0.5 rounded ${
                                gitDiffStaged ? "bg-ember/20 text-ember" : "text-slate-400 hover:text-slate-200"
                              }`}
                            >
                              Staged diff
                            </button>
                          </div>
                          {gitDiffText ? (
                            <pre className="max-h-48 overflow-auto rounded-lg bg-[#0c0c14] border border-border p-2.5 text-[11px] font-mono text-slate-300">
                              {gitDiffText}
                            </pre>
                          ) : (
                            <p className="text-[11px] text-muted-foreground py-2">
                              No {gitDiffStaged ? "staged" : "unstaged"} diff in this repository.
                            </p>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                </CardContent>
              </Card>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
