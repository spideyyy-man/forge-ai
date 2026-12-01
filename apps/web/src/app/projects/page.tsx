"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import { useDeviceStore } from "@/stores/device-store";
import { useSystemStore } from "@/stores/system-store";
import { useUIStore } from "@/stores/ui-store";
import { computeReadiness } from "@/lib/setup-status";
import { AddProjectModal } from "@/components/projects/add-project-modal";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Project } from "@/types";
import {
  FolderKanban,
  FolderOpen,
  Plus,
  CheckCircle2,
  ArrowRight,
  Clock,
  Layers,
  AlertCircle,
  RotateCw,
  Settings2,
} from "lucide-react";

function formatLastUsed(project: Project): string {
  const iso = (project.settings?.last_used_at as string | undefined) || project.updated_at || project.created_at;
  if (!iso) return "Never opened";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "Recently";
  const mins = Math.floor((Date.now() - date.getTime()) / 60000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days}d ago`;
  return date.toLocaleDateString();
}

function indexingBadge(project: Project, agentConnected: boolean): {
  label: string;
  variant: "success" | "ember" | "warning" | "error" | "outline";
} {
  if (!agentConnected) return { label: "Agent offline", variant: "warning" };
  const state = String(project.settings?.indexing_state || "").toLowerCase();
  if (state === "indexing" || state === "queued" || state === "retrying") {
    return { label: state === "retrying" ? "Retrying map" : "Indexing", variant: "ember" };
  }
  if (state === "ready" || project.last_indexed_at) return { label: "Map ready", variant: "success" };
  if (state === "partial") return { label: "Map partial", variant: "warning" };
  if (state === "failed") return { label: "Map failed", variant: "error" };
  return { label: "Not mapped yet", variant: "outline" };
}

export default function ProjectsPage() {
  const {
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
    projectsError,
    hasLoadedWorkspaces,
    selectProject,
    refreshAll,
  } = useDeviceStore();
  const backendStatus = useSystemStore((s) => s.backendStatus);
  const { addToast } = useUIStore();
  const [addOpen, setAddOpen] = useState(false);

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

  const sortedProjects = useMemo(() => {
    return [...projects].sort((a, b) => {
      const ta = new Date((a.settings?.last_used_at as string) || a.updated_at || a.created_at).getTime();
      const tb = new Date((b.settings?.last_used_at as string) || b.updated_at || b.created_at).getTime();
      return tb - ta;
    });
  }, [projects]);

  const handleSelect = async (project: Project) => {
    await selectProject(project);
    addToast("info", `Active project: "${project.name}".`);
  };

  return (
    <div className="mx-auto w-full max-w-5xl space-y-6 animate-in">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-border">
        <div>
          <h1 className="font-display text-2xl font-semibold text-white tracking-tight flex items-center gap-2.5">
            <FolderKanban className="h-5 w-5 text-ember-hot" />
            Projects
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Select a project folder to work in, or open project details for repository maps, memory, and Full Stack settings.
          </p>
        </div>

        <div className="flex items-center gap-2">
          {readiness.allReady && (
            <Link href="/agent-studio">
              <Button size="sm" variant="outline">
                Start building
                <ArrowRight className="h-3.5 w-3.5" />
              </Button>
            </Link>
          )}
          <Button type="button" size="sm" variant="primary" onClick={() => setAddOpen(true)}>
            <Plus className="h-4 w-4" />
            Add project
          </Button>
        </div>
      </div>

      {/* Error banner */}
      {(projectsError || workspacesError) && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-200"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 text-rose-400 shrink-0" />
            <span>{projectsError || workspacesError}</span>
          </div>
          <Button type="button" size="sm" variant="outline" onClick={() => void refreshAll()}>
            <RotateCw className="h-3.5 w-3.5" /> Retry
          </Button>
        </div>
      )}

      {/* Project List or Plain Empty State */}
      {sortedProjects.length === 0 ? (
        <section className="rounded-2xl border border-border bg-surface/75 px-6 py-12 text-center space-y-4">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl border border-border bg-surface-elevated text-ember-hot">
            <FolderOpen className="h-6 w-6" />
          </div>
          <div className="space-y-1.5 max-w-md mx-auto">
            <h2 className="text-base font-semibold text-white">No projects yet</h2>
            <p className="text-sm text-slate-400 leading-6">
              Add your first project by selecting an existing folder your local agent can access, or create a new project folder inside an approved parent directory.
            </p>
          </div>
          <div className="pt-1">
            <Button type="button" variant="primary" onClick={() => setAddOpen(true)}>
              <Plus className="h-4 w-4" />
              Add project
            </Button>
          </div>
        </section>
      ) : (
        <div className="space-y-3">
          {sortedProjects.map((project) => {
            const isActive = activeProject?.id === project.id;
            const isFullStack = Boolean(project.settings?.is_fullstack);
            const idx = indexingBadge(project, readiness.device.ready);

            return (
              <div
                key={project.id}
                className={`rounded-2xl border p-4 sm:p-5 transition ${
                  isActive
                    ? "border-ember/45 bg-ember/[0.05]"
                    : "border-border bg-surface/75 hover:border-border-strong"
                }`}
              >
                <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        href={`/projects/${project.id}`}
                        className="text-base font-semibold text-white hover:text-ember-hot transition truncate"
                      >
                        {project.name}
                      </Link>
                      {isActive && (
                        <Badge variant="ember" className="text-[11px] gap-1">
                          <CheckCircle2 className="h-3 w-3" /> Active
                        </Badge>
                      )}
                      {isFullStack && (
                        <Badge variant="info" className="text-[11px] gap-1">
                          <Layers className="h-3 w-3" /> Full Stack
                        </Badge>
                      )}
                      <Badge variant={idx.variant} className="text-[11px]">
                        {idx.label}
                      </Badge>
                    </div>

                    <p className="text-xs font-mono text-slate-400 break-all">{project.root_path}</p>

                    <div className="flex flex-wrap items-center gap-3 text-xs text-slate-500">
                      <span className="inline-flex items-center gap-1">
                        <Clock className="h-3.5 w-3.5" />
                        Last used {formatLastUsed(project)}
                      </span>
                      {project.detected_languages && project.detected_languages.length > 0 && (
                        <span>{project.detected_languages.slice(0, 3).join(", ")}</span>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    {!isActive ? (
                      <Button type="button" size="sm" variant="secondary" onClick={() => void handleSelect(project)}>
                        Select
                      </Button>
                    ) : (
                      <Link href="/agent-studio">
                        <Button type="button" size="sm" variant="primary">
                          Open Studio
                          <ArrowRight className="h-3.5 w-3.5" />
                        </Button>
                      </Link>
                    )}
                    <Link href={`/projects/${project.id}`}>
                      <Button type="button" size="sm" variant="outline">
                        <Settings2 className="h-3.5 w-3.5" />
                        Details
                      </Button>
                    </Link>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <AddProjectModal
        open={addOpen}
        onClose={() => setAddOpen(false)}
        onCreated={() => {}}
      />
    </div>
  );
}
