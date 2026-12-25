"use client";

import React, { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import {
  WorkspaceEditResponse,
  WorkspaceFileEntry,
  WorkspaceGitStatusResponse,
  WorkspaceTerminalResponse,
} from "@/types";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  X,
  FolderOpen,
  FileCode2,
  GitBranch,
  Terminal,
  Loader2,
  RefreshCw,
  ArrowUp,
  Save,
  RotateCcw,
  Play,
  Square,
  ShieldAlert,
  AlertCircle,
  CheckCircle2,
} from "lucide-react";

interface StudioToolsDrawerProps {
  open: boolean;
  onClose: () => void;
  workspaceId: string | null;
  rootPath: string;
  activeWorkstreamPath?: string;
  agentConnected: boolean;
}

type ToolTab = "files" | "git" | "terminal";

function joinChild(parent: string, name: string): string {
  const sep = parent.includes("\\") || /^[A-Za-z]:/.test(parent) ? "\\" : "/";
  return `${parent.replace(/[\\/]+$/, "")}${sep}${name}`;
}

function parentDir(path: string, root: string): string {
  const norm = (p: string) => p.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();
  if (norm(path) === norm(root)) return root;
  const sep = path.includes("\\") ? "\\" : "/";
  const parts = path.replace(/[\\/]+$/, "").split(/[\\/]/);
  parts.pop();
  const next = parts.join(sep);
  return next.length >= root.replace(/[\\/]+$/, "").length ? next : root;
}

export function StudioToolsDrawer({
  open,
  onClose,
  workspaceId,
  rootPath,
  activeWorkstreamPath,
  agentConnected,
}: StudioToolsDrawerProps) {
  const [tab, setTab] = useState<ToolTab>("files");

  // Files & Editor state
  const [currentDir, setCurrentDir] = useState(rootPath);
  const [entries, setEntries] = useState<WorkspaceFileEntry[]>([]);
  const [loadingFiles, setLoadingFiles] = useState(false);
  const [filesError, setFilesError] = useState<string | null>(null);
  const [openPath, setOpenPath] = useState<string | null>(null);
  const [originalContent, setOriginalContent] = useState("");
  const [draftContent, setDraftContent] = useState("");
  const [diffPreview, setDiffPreview] = useState<WorkspaceEditResponse | null>(null);
  const [savingEdit, setSavingEdit] = useState(false);
  const [fileFeedback, setFileFeedback] = useState<string | null>(null);

  // Git state
  const [gitStatus, setGitStatus] = useState<WorkspaceGitStatusResponse | null>(null);
  const [gitDiff, setGitDiff] = useState<string>("");
  const [loadingGit, setLoadingGit] = useState(false);
  const [gitError, setGitError] = useState<string | null>(null);
  const [checkpointMsg, setCheckpointMsg] = useState("");
  const [checkpoints, setCheckpoints] = useState<Array<{ id: string; hash: string; message: string }>>([]);
  const [busyGit, setBusyGit] = useState(false);

  // Terminal state
  const [cmdInput, setCmdInput] = useState("");
  const [runningCmd, setRunningCmd] = useState(false);
  const [activeExecId, setActiveExecId] = useState<string | null>(null);
  const [pendingCmdApproval, setPendingCmdApproval] = useState<{
    command: string;
    cwd: string;
    message: string;
    highRisk: boolean;
  } | null>(null);
  const [terminalLogs, setTerminalLogs] = useState<
    Array<{ id: string; command: string; cwd: string; res: WorkspaceTerminalResponse }>
  >([]);

  const effectiveCwd = activeWorkstreamPath || rootPath;

  useEffect(() => {
    setCurrentDir(activeWorkstreamPath || rootPath);
    setOpenPath(null);
    setDiffPreview(null);
  }, [rootPath, activeWorkstreamPath]);

  const loadFiles = useCallback(
    async (dirPath: string) => {
      if (!workspaceId || !agentConnected) return;
      setLoadingFiles(true);
      setFilesError(null);
      try {
        const res = await api.listWorkspaceFiles(workspaceId, dirPath);
        if (!res.success) {
          setFilesError(res.error || "Could not list directory.");
          setEntries([]);
        } else {
          setCurrentDir(dirPath);
          setEntries(
            [...(res.entries || [])].sort((a, b) =>
              a.type === b.type ? a.name.localeCompare(b.name) : a.type === "directory" ? -1 : 1
            )
          );
        }
      } catch (err: unknown) {
        setFilesError(err instanceof Error ? err.message : "Could not list directory.");
      } finally {
        setLoadingFiles(false);
      }
    },
    [workspaceId, agentConnected]
  );

  const loadGit = useCallback(async () => {
    if (!workspaceId || !agentConnected) return;
    setLoadingGit(true);
    setGitError(null);
    try {
      const [st, df] = await Promise.all([
        api.getWorkspaceGitStatus(workspaceId),
        api.getWorkspaceGitDiff(workspaceId, false).catch(() => ({ success: false, diff: "" })),
      ]);
      if (!st.success) {
        setGitError(st.error || "This folder is not a Git repository yet.");
        setGitStatus(null);
      } else {
        setGitStatus(st);
        setGitDiff(df.diff || "");
      }
    } catch (err: unknown) {
      setGitError(err instanceof Error ? err.message : "Could not load Git status.");
    } finally {
      setLoadingGit(false);
    }
  }, [workspaceId, agentConnected]);

  useEffect(() => {
    if (!open || !workspaceId || !agentConnected) return;
    if (tab === "files") void loadFiles(currentDir);
    if (tab === "git") void loadGit();
  }, [open, tab, workspaceId, agentConnected, currentDir, loadFiles, loadGit]);

  if (!open) return null;

  const openFile = async (filePath: string) => {
    if (!workspaceId) return;
    setFilesError(null);
    setDiffPreview(null);
    setFileFeedback(null);
    try {
      const res = await api.readWorkspaceFile(workspaceId, filePath);
      if (!res.success) {
        setFilesError(res.error || "Could not read file.");
        return;
      }
      setOpenPath(filePath);
      setOriginalContent(res.content ?? "");
      setDraftContent(res.content ?? "");
    } catch (err: unknown) {
      setFilesError(err instanceof Error ? err.message : "Could not read file.");
    }
  };

  const previewDiff = async () => {
    if (!workspaceId || !openPath) return;
    setSavingEdit(true);
    setFilesError(null);
    try {
      const res = await api.editWorkspaceFile(workspaceId, {
        path: openPath,
        content: draftContent,
        dry_run: true,
      });
      if (!res.success) {
        setFilesError(res.error || "Could not generate diff.");
      } else {
        setDiffPreview(res);
      }
    } catch (err: unknown) {
      setFilesError(err instanceof Error ? err.message : "Could not generate diff.");
    } finally {
      setSavingEdit(false);
    }
  };

  const applyEdit = async () => {
    if (!workspaceId || !openPath) return;
    setSavingEdit(true);
    setFilesError(null);
    try {
      const res = await api.editWorkspaceFile(workspaceId, {
        path: openPath,
        content: draftContent,
        dry_run: false,
        approved: true,
      });
      if (!res.success) {
        setFilesError(res.error || "Could not apply edit.");
      } else {
        setOriginalContent(draftContent);
        setDiffPreview(null);
        setFileFeedback("Changes saved.");
      }
    } catch (err: unknown) {
      setFilesError(err instanceof Error ? err.message : "Could not apply edit.");
    } finally {
      setSavingEdit(false);
    }
  };

  const createCheckpoint = async () => {
    if (!workspaceId) return;
    setBusyGit(true);
    setGitError(null);
    try {
      const res = await api.createWorkspaceCheckpoint(
        workspaceId,
        checkpointMsg.trim() || "Forge Studio checkpoint"
      );
      if (!res.success || !res.checkpoint_id) {
        setGitError(res.error || "Could not create checkpoint.");
      } else {
        setCheckpoints((prev) => [
          { id: res.checkpoint_id!, hash: res.hash || res.checkpoint_id!, message: res.message || "Checkpoint" },
          ...prev,
        ]);
        setCheckpointMsg("");
      }
    } catch (err: unknown) {
      setGitError(err instanceof Error ? err.message : "Could not create checkpoint.");
    } finally {
      setBusyGit(false);
    }
  };

  const rollbackCheckpoint = async (ref: string) => {
    if (!workspaceId) return;
    if (!window.confirm(`Roll back workspace files to Forge checkpoint ${ref}? Pre-existing user work is preserved.`)) {
      return;
    }
    setBusyGit(true);
    setGitError(null);
    try {
      const res = await api.rollbackWorkspaceCheckpoint(workspaceId, ref, true);
      if (!res.success) {
        setGitError(res.error || "Rollback failed.");
      } else {
        await loadGit();
      }
    } catch (err: unknown) {
      setGitError(err instanceof Error ? err.message : "Rollback failed.");
    } finally {
      setBusyGit(false);
    }
  };

  const runCommand = async (command: string, approved = false) => {
    if (!workspaceId || !command.trim()) return;
    const execId = `studio-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    setRunningCmd(true);
    setActiveExecId(execId);
    setPendingCmdApproval(null);
    try {
      const res = await api.runWorkspaceCommand(workspaceId, {
        command: command.trim(),
        cwd: effectiveCwd,
        approved,
        execution_id: execId,
      });
      if (res.approval_required) {
        setPendingCmdApproval({
          command: command.trim(),
          cwd: effectiveCwd,
          message: res.message || "Approval required before running this command.",
          highRisk: Boolean(res.high_risk),
        });
      } else {
        setTerminalLogs((prev) => [{ id: execId, command: command.trim(), cwd: effectiveCwd, res }, ...prev]);
        setCmdInput("");
      }
    } catch (err: unknown) {
      setTerminalLogs((prev) => [
        {
          id: execId,
          command: command.trim(),
          cwd: effectiveCwd,
          res: { success: false, error: err instanceof Error ? err.message : "Command failed." },
        },
        ...prev,
      ]);
    } finally {
      setRunningCmd(false);
      setActiveExecId(null);
    }
  };

  const stopCommand = async () => {
    if (!workspaceId || !activeExecId) return;
    try {
      await api.cancelWorkspaceCommand(workspaceId, activeExecId);
    } catch {
      /* best effort */
    }
  };

  return (
    <aside
      aria-label="Project tools"
      className="flex h-full w-full xl:w-[420px] shrink-0 flex-col border-l border-border bg-[var(--color-background)]"
    >
      {/* Drawer Header */}
      <div className="flex items-center justify-between gap-2 border-b border-border px-3.5 py-2.5">
        <div role="tablist" aria-label="Studio tool tabs" className="inline-flex items-center gap-1">
          {(
            [
              ["files", "Files", FileCode2],
              ["git", "Git", GitBranch],
              ["terminal", "Terminal", Terminal],
            ] as const
          ).map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={tab === id}
              onClick={() => setTab(id)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition cursor-pointer ${
                tab === id
                  ? "bg-surface-elevated text-foreground border border-border-strong"
                  : "text-slate-400 hover:text-slate-200 border border-transparent"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {label}
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close tools panel"
          className="p-1.5 rounded-md text-slate-400 hover:text-foreground hover:bg-surface-elevated transition cursor-pointer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Body */}
      <div className="min-h-0 flex-1 overflow-y-auto p-3.5 space-y-3">
        {!agentConnected || !workspaceId ? (
          <div className="rounded-lg border border-border bg-surface/60 p-4 text-xs text-slate-400">
            Connect your local device and select a project to browse files, inspect Git checkpoints, or run commands.
          </div>
        ) : tab === "files" ? (
          <>
            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="font-mono text-slate-400 truncate" title={currentDir}>
                {currentDir}
              </span>
              <div className="flex items-center gap-1 shrink-0">
                <button
                  type="button"
                  onClick={() => void loadFiles(parentDir(currentDir, rootPath))}
                  aria-label="Up one folder"
                  className="p-1 rounded text-slate-400 hover:text-foreground hover:bg-surface-elevated"
                >
                  <ArrowUp className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => void loadFiles(currentDir)}
                  aria-label="Refresh files"
                  className="p-1 rounded text-slate-400 hover:text-foreground hover:bg-surface-elevated"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>

            {filesError && (
              <div role="alert" className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
                {filesError}
              </div>
            )}

            {loadingFiles ? (
              <div className="flex items-center gap-2 py-6 text-xs text-slate-400 justify-center">
                <Loader2 className="h-4 w-4 animate-spin" /> Loading files…
              </div>
            ) : entries.length === 0 ? (
              <p className="text-xs text-slate-500 py-4 text-center">This folder has no files yet.</p>
            ) : (
              <div className="max-h-48 overflow-y-auto rounded-lg border border-border bg-background/50 divide-y divide-border/50">
                {entries.map((entry) => {
                  const full = joinChild(currentDir, entry.name);
                  const isDir = entry.type === "directory";
                  return (
                    <button
                      key={full}
                      type="button"
                      onClick={() => (isDir ? void loadFiles(full) : void openFile(full))}
                      className={`w-full flex items-center gap-2 px-2.5 py-1.5 text-left text-xs transition cursor-pointer ${
                        openPath === full ? "bg-ember/15 text-foreground" : "text-slate-300 hover:bg-surface-elevated"
                      }`}
                    >
                      {isDir ? (
                        <FolderOpen className="h-3.5 w-3.5 text-amber-400 shrink-0" />
                      ) : (
                        <FileCode2 className="h-3.5 w-3.5 text-iris-bright shrink-0" />
                      )}
                      <span className="truncate">{entry.name}</span>
                    </button>
                  );
                })}
              </div>
            )}

            {openPath && (
              <div className="space-y-2 pt-2 border-t border-border">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-mono text-slate-200 truncate" title={openPath}>
                    {openPath.split(/[\\/]/).pop()}
                  </span>
                  <div className="flex items-center gap-1.5">
                    {draftContent !== originalContent && (
                      <Button type="button" size="sm" variant="primary" disabled={savingEdit} onClick={() => void previewDiff()}>
                        <Save className="h-3.5 w-3.5" /> Preview diff
                      </Button>
                    )}
                  </div>
                </div>
                <textarea
                  value={draftContent}
                  onChange={(e) => {
                    setDraftContent(e.target.value);
                    setFileFeedback(null);
                  }}
                  rows={10}
                  aria-label="File editor"
                  className="w-full rounded-lg border border-border bg-background p-2.5 font-mono text-xs text-slate-100 focus:outline-none focus:border-ember/60"
                />
                {fileFeedback && (
                  <p className="text-xs text-emerald-400 flex items-center gap-1">
                    <CheckCircle2 className="h-3.5 w-3.5" /> {fileFeedback}
                  </p>
                )}
                {diffPreview && (
                  <div className="rounded-lg border-2 border-ember bg-surface-elevated p-3 space-y-2">
                    <p className="text-xs font-semibold text-foreground">Review diff before saving</p>
                    <pre className="max-h-40 overflow-auto rounded bg-background p-2 text-[11px] font-mono text-slate-200 whitespace-pre-wrap">
                      {diffPreview.diff || "No changes."}
                    </pre>
                    <div className="flex justify-end gap-2">
                      <Button type="button" size="sm" variant="ghost" onClick={() => setDiffPreview(null)}>
                        Cancel
                      </Button>
                      <Button type="button" size="sm" variant="primary" disabled={savingEdit} onClick={() => void applyEdit()}>
                        Approve &amp; apply
                      </Button>
                    </div>
                  </div>
                )}
              </div>
            )}
          </>
        ) : tab === "git" ? (
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-200">
                {gitStatus ? `Branch: ${gitStatus.branch || "main"}` : "Git & Forge Checkpoints"}
              </span>
              <Button type="button" size="sm" variant="ghost" disabled={loadingGit} onClick={() => void loadGit()}>
                {loadingGit ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
              </Button>
            </div>

            {gitError ? (
              <div className="rounded-lg border border-border bg-background/50 p-3 text-xs text-slate-400">
                {gitError}
              </div>
            ) : (
              <>
                {gitStatus && (
                  <div className="rounded-lg border border-border bg-background/50 p-3 text-xs space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="text-slate-400">Working tree</span>
                      <Badge variant={gitStatus.is_dirty ? "warning" : "success"} className="text-[10px]">
                        {gitStatus.is_dirty ? "Modified" : "Clean"}
                      </Badge>
                    </div>
                    <p className="text-slate-400">
                      Changed: {gitStatus.changed_files?.length || 0} · Staged: {gitStatus.staged_files?.length || 0} · Untracked: {gitStatus.untracked_files?.length || 0}
                    </p>
                  </div>
                )}

                <div className="flex gap-2">
                  <input
                    type="text"
                    value={checkpointMsg}
                    onChange={(e) => setCheckpointMsg(e.target.value)}
                    placeholder="Checkpoint note (optional)"
                    className="flex-1 rounded-lg border border-border bg-background/70 px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-ember/60"
                  />
                  <Button type="button" size="sm" variant="secondary" disabled={busyGit} onClick={() => void createCheckpoint()}>
                    Checkpoint
                  </Button>
                </div>

                {checkpoints.length > 0 && (
                  <div className="space-y-1.5">
                    <p className="text-xs font-medium text-slate-400">Session Forge checkpoints</p>
                    {checkpoints.map((cp) => (
                      <div key={cp.id} className="flex items-center justify-between gap-2 rounded-lg border border-ember/25 bg-ember/5 px-2.5 py-2 text-xs">
                        <div className="min-w-0">
                          <span className="font-mono text-ember-hot">{cp.hash}</span>
                          <p className="text-slate-200 truncate">{cp.message}</p>
                        </div>
                        <Button type="button" size="sm" variant="outline" disabled={busyGit} onClick={() => void rollbackCheckpoint(cp.id)}>
                          <RotateCcw className="h-3 w-3" /> Rollback
                        </Button>
                      </div>
                    ))}
                  </div>
                )}

                {gitDiff && (
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-slate-400">Current Git diff</p>
                    <pre className="max-h-56 overflow-auto rounded-lg border border-border bg-background p-2.5 text-[11px] font-mono text-slate-200 whitespace-pre-wrap">
                      {gitDiff}
                    </pre>
                  </div>
                )}
              </>
            )}
          </div>
        ) : (
          <div className="space-y-3">
            <p className="text-[11px] font-mono text-slate-400 break-all">
              cwd: {effectiveCwd}
            </p>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void runCommand(cmdInput, false);
              }}
              className="flex gap-2"
            >
              <input
                type="text"
                value={cmdInput}
                onChange={(e) => setCmdInput(e.target.value)}
                disabled={runningCmd}
                placeholder="Run command (e.g. pytest or npm test)"
                aria-label="Terminal command"
                className="flex-1 rounded-lg border border-border bg-background/70 px-2.5 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:border-ember/60"
              />
              {runningCmd ? (
                <Button type="button" size="sm" variant="danger" onClick={() => void stopCommand()}>
                  <Square className="h-3.5 w-3.5" /> Stop
                </Button>
              ) : (
                <Button type="submit" size="sm" variant="primary" disabled={!cmdInput.trim()}>
                  <Play className="h-3.5 w-3.5" /> Run
                </Button>
              )}
            </form>

            {pendingCmdApproval && (
              <div className="rounded-lg border-2 border-ember bg-surface-elevated p-3 space-y-2">
                <div className="flex items-center gap-2 text-xs font-semibold text-foreground">
                  <ShieldAlert className="h-4 w-4 text-ember-hot shrink-0" />
                  <span>Command approval required</span>
                </div>
                <p className="text-xs text-slate-300">{pendingCmdApproval.message}</p>
                <pre className="rounded bg-background p-2 text-sm font-mono text-foreground whitespace-pre-wrap break-all">
                  $ {pendingCmdApproval.command}
                </pre>
                <div className="flex justify-end gap-2">
                  <Button type="button" size="sm" variant="outline" onClick={() => setPendingCmdApproval(null)}>
                    Reject
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="primary"
                    onClick={() => void runCommand(pendingCmdApproval.command, true)}
                  >
                    Approve &amp; run
                  </Button>
                </div>
              </div>
            )}

            <div className="space-y-2">
              {terminalLogs.length === 0 ? (
                <p className="text-xs text-slate-500 text-center py-6">
                  Commands run inside the active project or workstream folder with approval protection.
                </p>
              ) : (
                terminalLogs.map((entry) => (
                  <div key={entry.id} className="rounded-lg border border-border bg-background p-2.5 text-xs font-mono space-y-1">
                    <div className="flex items-center justify-between gap-2 text-slate-300">
                      <span className="truncate">$ {entry.command}</span>
                      <Badge variant={entry.res.success ? "success" : "error"} className="text-[10px]">
                        {entry.res.cancelled ? "stopped" : entry.res.exit_code !== undefined ? `exit ${entry.res.exit_code}` : entry.res.success ? "ok" : "error"}
                      </Badge>
                    </div>
                    {entry.res.stdout && (
                      <pre className="max-h-36 overflow-auto text-[11px] text-slate-200 whitespace-pre-wrap">
                        {entry.res.stdout}
                      </pre>
                    )}
                    {(entry.res.stderr || entry.res.error) && (
                      <pre className="max-h-36 overflow-auto text-[11px] text-rose-300 whitespace-pre-wrap flex items-start gap-1">
                        <AlertCircle className="h-3 w-3 shrink-0 mt-0.5" />
                        <span>{entry.res.stderr || entry.res.error}</span>
                      </pre>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}
