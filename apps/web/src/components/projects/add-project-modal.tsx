"use client";

import React, { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useDeviceStore } from "@/stores/device-store";
import { useUIStore } from "@/stores/ui-store";
import { DeviceFolderEntry, Project } from "@/types";
import {
  createDefaultFullStackConfig,
  createEmptyProjectMemory,
  resolveChildPath,
} from "@/lib/project-defaults";
import { Button } from "@/components/ui/button";
import {
  FolderOpen,
  FolderPlus,
  ChevronRight,
  ArrowLeft,
  Loader2,
  AlertCircle,
  Layers,
  X,
  Check,
  ShieldCheck,
  Laptop,
} from "lucide-react";

interface AddProjectModalProps {
  open: boolean;
  onClose: () => void;
  onCreated: (project: Project) => void;
}

type FlowMode = "choose" | "existing" | "new";

export function AddProjectModal({ open, onClose, onCreated }: AddProjectModalProps) {
  const { activeDevice, devices, workspaces, createWorkspace, fetchProjects, selectProject } =
    useDeviceStore();
  const { setIsPairingDialogOpen, addToast } = useUIStore();

  const connectedDevice =
    (activeDevice?.is_connected ? activeDevice : null) ||
    devices.find((d) => d.is_connected) ||
    null;

  const [mode, setMode] = useState<FlowMode>("choose");
  const [loadingFolders, setLoadingFolders] = useState(false);
  const [folderError, setFolderError] = useState<string | null>(null);
  const [approvedRoots, setApprovedRoots] = useState<string[]>([]);
  const [currentBrowsePath, setCurrentBrowsePath] = useState<string | null>(null);
  const [folders, setFolders] = useState<DeviceFolderEntry[]>([]);
  const [selectedFolder, setSelectedFolder] = useState<string | null>(null);

  // New folder creation fields
  const [newFolderName, setNewFolderName] = useState("");
  const [confirmCreate, setConfirmCreate] = useState(false);

  // Shared project options
  const [displayName, setDisplayName] = useState("");
  const [isFullStack, setIsFullStack] = useState(false);
  const [frontendRel, setFrontendRel] = useState("frontend");
  const [backendRel, setBackendRel] = useState("backend");

  // Optional one-off exact folder approval (when approved_workspaces is empty or user wants another root)
  const [showApproveRoot, setShowApproveRoot] = useState(false);
  const [approvePathInput, setApprovePathInput] = useState("");
  const [approveConfirmed, setApproveConfirmed] = useState(false);
  const [approving, setApproving] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const resetState = useCallback(() => {
    setMode("choose");
    setFolderError(null);
    setCurrentBrowsePath(null);
    setSelectedFolder(null);
    setNewFolderName("");
    setConfirmCreate(false);
    setDisplayName("");
    setIsFullStack(false);
    setFrontendRel("frontend");
    setBackendRel("backend");
    setShowApproveRoot(false);
    setApprovePathInput("");
    setApproveConfirmed(false);
    setSubmitError(null);
  }, []);

  const loadFolders = useCallback(
    async (path?: string) => {
      if (!connectedDevice) return;
      setLoadingFolders(true);
      setFolderError(null);
      try {
        const res = await api.listDeviceFolders(connectedDevice.id, path);
        setApprovedRoots(res.approved_workspaces || []);
        setCurrentBrowsePath(res.current_path);
        setFolders(res.folders || []);
      } catch (err: unknown) {
        setFolderError(err instanceof Error ? err.message : "Could not load allowed folders from the local agent.");
      } finally {
        setLoadingFolders(false);
      }
    },
    [connectedDevice]
  );

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        resetState();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose, resetState]);

  useEffect(() => {
    if (open && connectedDevice && (mode === "existing" || mode === "new")) {
      void loadFolders(undefined);
    }
  }, [open, connectedDevice, mode, loadFolders]);

  if (!open) return null;

  const handleClose = () => {
    resetState();
    onClose();
  };

  const handleApproveNewRoot = async () => {
    if (!connectedDevice || !approvePathInput.trim() || !approveConfirmed) return;
    setApproving(true);
    setFolderError(null);
    try {
      const inspected = await api.inspectWorkspaceFolder(connectedDevice.id, approvePathInput.trim());
      if (!inspected.already_approved) {
        await api.updateWorkspaceApproval(connectedDevice.id, {
          action: "approve",
          path: inspected.path,
          confirmed: true,
        });
      }
      setApprovePathInput("");
      setApproveConfirmed(false);
      setShowApproveRoot(false);
      await loadFolders(undefined);
      addToast("success", `Approved folder "${inspected.path}".`);
    } catch (err: unknown) {
      setFolderError(err instanceof Error ? err.message : "Could not approve that folder.");
    } finally {
      setApproving(false);
    }
  };

  const resolvedNewPath =
    mode === "new" && selectedFolder && newFolderName.trim()
      ? resolveChildPath(selectedFolder, newFolderName.trim())
      : null;

  const finalProjectPath = mode === "existing" ? selectedFolder : resolvedNewPath;

  const findOrCreateWorkspaceForRoot = async (projectRoot: string): Promise<string> => {
    if (!connectedDevice) throw new Error("Local agent is not connected.");

    // Prefer an existing workspace whose root covers projectRoot.
    const norm = (p: string) => p.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();
    const targetNorm = norm(projectRoot);
    const matching = workspaces.find((w) => {
      const wNorm = norm(w.root_path);
      return targetNorm === wNorm || targetNorm.startsWith(`${wNorm}/`);
    });
    if (matching) return matching.id;

    // Otherwise find the approved root covering projectRoot, or use projectRoot itself.
    const coveringRoot =
      approvedRoots.find((r) => {
        const rNorm = norm(r);
        return targetNorm === rNorm || targetNorm.startsWith(`${rNorm}/`);
      }) || projectRoot;

    const wsName = coveringRoot.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || "Workspace";
    const created = await createWorkspace({
      device_id: connectedDevice.id,
      name: wsName,
      root_path: coveringRoot,
    });
    return created.id;
  };

  const handleSubmit = async () => {
    if (!connectedDevice || !finalProjectPath) return;
    setSubmitError(null);

    if (mode === "new" && !confirmCreate) {
      setSubmitError("Confirm the exact path Forge will create before continuing.");
      return;
    }

    setSubmitting(true);
    try {
      let targetPath = finalProjectPath;

      if (mode === "new") {
        if (!selectedFolder || !newFolderName.trim()) {
          throw new Error("Select an approved parent folder and enter a folder name.");
        }
        const createdDir = await api.createDeviceFolder(connectedDevice.id, {
          parent_path: selectedFolder,
          folder_name: newFolderName.trim(),
          confirmed: true,
          children: isFullStack ? [frontendRel.trim() || "frontend", backendRel.trim() || "backend"] : [],
        });
        targetPath = createdDir.path;
      }

      const workspaceId = await findOrCreateWorkspaceForRoot(targetPath);
      const derivedName =
        displayName.trim() ||
        targetPath.replace(/[\\/]+$/, "").split(/[\\/]/).pop() ||
        "Untitled Project";

      const fullstack = createDefaultFullStackConfig();
      fullstack.frontend.relative_path = frontendRel.trim() || "frontend";
      fullstack.backend.relative_path = backendRel.trim() || "backend";
      fullstack.frontend.status = "configured";
      fullstack.backend.status = "configured";

      const project = await api.createProject({
        workspace_id: workspaceId,
        name: derivedName,
        root_path: targetPath,
        settings: {
          is_fullstack: isFullStack,
          fullstack: isFullStack ? fullstack : undefined,
          instructions: "",
          memory: createEmptyProjectMemory(),
          indexing_state: "queued",
          last_used_at: new Date().toISOString(),
        },
      });

      await fetchProjects();
      await selectProject(project);

      // Kick off background repository map discovery without blocking navigation.
      api.refreshProjectMap(project.id).then(() => void fetchProjects()).catch(() => {});

      addToast("success", `Project "${project.name}" added and selected.`);
      onCreated(project);
      handleClose();
    } catch (err: unknown) {
      setSubmitError(err instanceof Error ? err.message : "Could not add project.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="add-project-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
    >
      <div
        aria-hidden="true"
        className="fixed inset-0 bg-black/75 backdrop-blur-sm"
        onClick={handleClose}
      />
      <div className="relative z-10 w-full max-w-xl max-h-[90vh] flex flex-col overflow-hidden rounded-2xl border border-border-strong bg-surface shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between gap-3 border-b border-border px-5 py-4">
          <div className="flex items-center gap-2.5 min-w-0">
            {mode !== "choose" && (
              <button
                type="button"
                onClick={() => {
                  setMode("choose");
                  setSubmitError(null);
                  setSelectedFolder(null);
                  setCurrentBrowsePath(null);
                }}
                aria-label="Back to project type choice"
                className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-surface-elevated transition"
              >
                <ArrowLeft className="h-4 w-4" />
              </button>
            )}
            <div>
              <h2 id="add-project-title" className="text-base font-semibold text-white">
                {mode === "choose"
                  ? "Add project"
                  : mode === "existing"
                    ? "Use an existing folder"
                    : "Create a new project folder"}
              </h2>
              <p className="text-xs text-slate-400">
                {mode === "choose"
                  ? "Choose how you want to add a project on your connected device."
                  : "Access stays scoped only to folders approved on your local agent."}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleClose}
            aria-label="Close add project dialog"
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-surface-elevated transition"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-5 py-5 space-y-5">
          {!connectedDevice ? (
            <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 space-y-3">
              <div className="flex items-start gap-2.5">
                <Laptop className="h-4 w-4 text-amber-300 shrink-0 mt-0.5" />
                <div className="space-y-1">
                  <p className="text-sm font-medium text-amber-100">Connect your local device first</p>
                  <p className="text-xs text-amber-200/80">
                    Forge reads and creates project folders through your paired local agent so your filesystem stays scoped and safe.
                  </p>
                </div>
              </div>
              <Button
                type="button"
                size="sm"
                variant="primary"
                onClick={() => {
                  handleClose();
                  setIsPairingDialogOpen(true);
                }}
              >
                Connect device
              </Button>
            </div>
          ) : mode === "choose" ? (
            <div className="grid gap-3 sm:grid-cols-2">
              <button
                type="button"
                onClick={() => setMode("existing")}
                className="text-left rounded-xl border border-border-strong bg-background/60 p-4 hover:border-ember/50 hover:bg-surface-elevated transition space-y-2.5 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60"
              >
                <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-ember/12 text-ember-hot">
                  <FolderOpen className="h-5 w-5" />
                </div>
                <div className="space-y-1">
                  <p className="text-sm font-semibold text-white">Use an existing folder</p>
                  <p className="text-xs text-slate-400 leading-5">
                    Pick a repository or folder your local agent is allowed to access.
                  </p>
                </div>
              </button>

              <button
                type="button"
                onClick={() => setMode("new")}
                className="text-left rounded-xl border border-border-strong bg-background/60 p-4 hover:border-ember/50 hover:bg-surface-elevated transition space-y-2.5 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60"
              >
                <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-iris/15 text-iris-bright">
                  <FolderPlus className="h-5 w-5" />
                </div>
                <div className="space-y-1">
                  <p className="text-sm font-semibold text-white">Create a new project folder</p>
                  <p className="text-xs text-slate-400 leading-5">
                    Pick an approved parent folder, confirm the exact path, and create it safely.
                  </p>
                </div>
              </button>
            </div>
          ) : (
            <>
              {/* Step 1: Scoped Folder Browser */}
              <div className="space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <label className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    {mode === "existing" ? "1. Select a folder" : "1. Select an approved parent folder"}
                  </label>
                  <button
                    type="button"
                    onClick={() => setShowApproveRoot((v) => !v)}
                    className="text-xs font-medium text-ember-hot hover:underline cursor-pointer"
                  >
                    {showApproveRoot ? "Cancel" : "+ Approve another folder"}
                  </button>
                </div>

                {showApproveRoot && (
                  <div className="rounded-xl border border-border-strong bg-background/70 p-3.5 space-y-2.5">
                    <p className="text-xs text-slate-300">
                      Approve one exact folder on <span className="font-medium text-white">{connectedDevice.name}</span>.
                      Whole drives are not granted automatically.
                    </p>
                    <input
                      type="text"
                      value={approvePathInput}
                      onChange={(e) => setApprovePathInput(e.target.value)}
                      placeholder="e.g. D:\projects\my-workspace"
                      className="w-full rounded-lg border border-border bg-black/35 px-3 py-2 text-xs font-mono text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-ember/60"
                    />
                    <label className="flex items-start gap-2 text-xs text-slate-300 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={approveConfirmed}
                        onChange={(e) => setApproveConfirmed(e.target.checked)}
                        className="mt-0.5 accent-orange-500"
                      />
                      <span>Allow the local agent to access this exact folder and its subfolders.</span>
                    </label>
                    <div className="flex justify-end">
                      <Button
                        type="button"
                        size="sm"
                        disabled={!approvePathInput.trim() || !approveConfirmed || approving}
                        onClick={() => void handleApproveNewRoot()}
                      >
                        {approving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ShieldCheck className="h-3.5 w-3.5" />}
                        Approve folder
                      </Button>
                    </div>
                  </div>
                )}

                {folderError && (
                  <div role="alert" className="flex items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
                    <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-rose-400" />
                    <span>{folderError}</span>
                  </div>
                )}

                <div className="rounded-xl border border-border bg-background/50 overflow-hidden">
                  <div className="flex items-center justify-between gap-2 border-b border-border/70 px-3 py-2 text-xs">
                    <span className="font-mono text-slate-300 truncate">
                      {currentBrowsePath || "Approved roots on " + connectedDevice.name}
                    </span>
                    {currentBrowsePath && (
                      <button
                        type="button"
                        onClick={() => void loadFolders(undefined)}
                        className="text-xs text-iris-bright hover:underline shrink-0 cursor-pointer"
                      >
                        All approved roots
                      </button>
                    )}
                  </div>

                  {loadingFolders ? (
                    <div className="flex items-center justify-center gap-2 py-8 text-xs text-slate-400">
                      <Loader2 className="h-4 w-4 animate-spin text-ember-hot" /> Loading allowed folders…
                    </div>
                  ) : folders.length === 0 ? (
                    <div className="px-4 py-6 text-center space-y-2">
                      <p className="text-xs text-slate-400">
                        {currentBrowsePath
                          ? "No subfolders inside this directory."
                          : "No folders are approved on this local agent yet."}
                      </p>
                      {!currentBrowsePath && (
                        <Button type="button" size="sm" variant="outline" onClick={() => setShowApproveRoot(true)}>
                          Approve your first folder
                        </Button>
                      )}
                    </div>
                  ) : (
                    <div className="max-h-48 overflow-y-auto divide-y divide-border/50">
                      {folders.map((folder) => {
                        const isSelected = selectedFolder === folder.path;
                        return (
                          <div
                            key={folder.path}
                            className={`flex items-center justify-between gap-2 px-3 py-2 transition ${
                              isSelected ? "bg-ember/12" : "hover:bg-surface-elevated/60"
                            }`}
                          >
                            <button
                              type="button"
                              onClick={() => setSelectedFolder(folder.path)}
                              className="flex items-center gap-2 min-w-0 flex-1 text-left cursor-pointer"
                            >
                              <FolderOpen
                                className={`h-4 w-4 shrink-0 ${isSelected ? "text-ember-hot" : "text-slate-400"}`}
                              />
                              <div className="min-w-0">
                                <p className="text-xs font-medium text-slate-100 truncate">{folder.name}</p>
                                <p className="text-[11px] font-mono text-slate-500 truncate">{folder.path}</p>
                              </div>
                            </button>
                            <div className="flex items-center gap-1.5 shrink-0">
                              {isSelected && <Check className="h-4 w-4 text-ember-hot" />}
                              <button
                                type="button"
                                onClick={() => {
                                  setSelectedFolder(folder.path);
                                  void loadFolders(folder.path);
                                }}
                                aria-label={`Browse inside ${folder.name}`}
                                className="p-1 rounded text-slate-400 hover:text-white hover:bg-surface transition cursor-pointer"
                                title="Open subfolders"
                              >
                                <ChevronRight className="h-4 w-4" />
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                {selectedFolder && (
                  <p className="text-xs text-slate-400">
                    Selected: <code className="font-mono text-slate-200">{selectedFolder}</code>
                  </p>
                )}
              </div>

              {/* Step 2 (New project only): Folder name & exact path confirmation */}
              {mode === "new" && (
                <div className="space-y-3">
                  <label className="block space-y-1.5">
                    <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                      2. New folder name
                    </span>
                    <input
                      type="text"
                      value={newFolderName}
                      onChange={(e) => {
                        setNewFolderName(e.target.value);
                        setConfirmCreate(false);
                      }}
                      placeholder="e.g. my-saas-app"
                      className="w-full rounded-lg border border-border bg-background/70 px-3 py-2 text-sm font-mono text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-ember/60"
                    />
                  </label>

                  {resolvedNewPath && (
                    <div className="rounded-xl border border-ember/30 bg-ember/[0.05] p-3.5 space-y-2.5">
                      <div className="space-y-1">
                        <p className="text-xs font-medium text-ember-hot">Exact path Forge will create</p>
                        <code className="block text-xs font-mono text-white break-all">{resolvedNewPath}</code>
                        {isFullStack && (
                          <div className="text-[11px] font-mono text-slate-400 pt-1 space-y-0.5">
                            <div>• {resolveChildPath(resolvedNewPath, frontendRel || "frontend")}</div>
                            <div>• {resolveChildPath(resolvedNewPath, backendRel || "backend")}</div>
                          </div>
                        )}
                      </div>
                      <label className="flex items-start gap-2 text-xs text-slate-200 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={confirmCreate}
                          onChange={(e) => setConfirmCreate(e.target.checked)}
                          className="mt-0.5 accent-orange-500"
                        />
                        <span>Confirm creating this folder on {connectedDevice.name}.</span>
                      </label>
                    </div>
                  )}
                </div>
              )}

              {/* Optional display name */}
              <label className="block space-y-1.5">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Display name <span className="font-normal normal-case text-slate-500">(optional)</span>
                </span>
                <input
                  type="text"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder="Defaults to the folder name"
                  className="w-full rounded-lg border border-border bg-background/70 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-ember/60"
                />
              </label>

              {/* Full Stack toggle */}
              <div className="rounded-xl border border-border bg-background/50 p-3.5 space-y-3">
                <label className="flex items-start gap-2.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={isFullStack}
                    onChange={(e) => setIsFullStack(e.target.checked)}
                    className="mt-0.5 accent-orange-500"
                  />
                  <div>
                    <span className="text-sm font-medium text-white flex items-center gap-1.5">
                      <Layers className="h-3.5 w-3.5 text-ember-hot" />
                      Full Stack project
                    </span>
                    <p className="text-xs text-slate-400 mt-0.5">
                      Keep separate frontend and backend folders, commands, and role instructions while sharing project memory.
                    </p>
                  </div>
                </label>

                {isFullStack && (
                  <div className="grid gap-3 sm:grid-cols-2 pt-1 border-t border-border/60">
                    <label className="block space-y-1">
                      <span className="text-xs text-slate-400">Frontend folder</span>
                      <input
                        type="text"
                        value={frontendRel}
                        onChange={(e) => setFrontendRel(e.target.value)}
                        className="w-full rounded-lg border border-border bg-black/35 px-2.5 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:border-ember/60"
                      />
                    </label>
                    <label className="block space-y-1">
                      <span className="text-xs text-slate-400">Backend folder</span>
                      <input
                        type="text"
                        value={backendRel}
                        onChange={(e) => setBackendRel(e.target.value)}
                        className="w-full rounded-lg border border-border bg-black/35 px-2.5 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:border-ember/60"
                      />
                    </label>
                    {finalProjectPath && (
                      <div className="sm:col-span-2 text-[11px] font-mono text-slate-400 space-y-0.5">
                        <div>Frontend: {resolveChildPath(finalProjectPath, frontendRel || "frontend")}</div>
                        <div>Backend: {resolveChildPath(finalProjectPath, backendRel || "backend")}</div>
                      </div>
                    )}
                  </div>
                )}
              </div>

              {submitError && (
                <div role="alert" className="flex items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
                  <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-rose-400" />
                  <span>{submitError}</span>
                </div>
              )}
            </>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-end gap-2 border-t border-border px-5 py-3.5 bg-surface/90">
          <Button type="button" variant="ghost" size="sm" onClick={handleClose}>
            Cancel
          </Button>
          {mode !== "choose" && connectedDevice && (
            <Button
              type="button"
              size="sm"
              variant="primary"
              disabled={
                submitting ||
                !finalProjectPath ||
                (mode === "new" && !confirmCreate)
              }
              onClick={() => void handleSubmit()}
            >
              {submitting ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Saving…
                </>
              ) : mode === "new" ? (
                "Create & select project"
              ) : (
                "Save & select project"
              )}
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
