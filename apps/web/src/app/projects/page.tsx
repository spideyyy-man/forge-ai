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
  FolderOpen,
  Plus,
  ArrowRight,
  Loader2,
  AlertCircle,
  RotateCw,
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
  variant: "success" | "info" | "warning" | "error" | "outline";
} {
  if (!agentConnected) return { label: "Agent offline", variant: "warning" };
  const state = String(project.settings?.indexing_state || "").toLowerCase();
  if (state === "indexing" || state === "queued" || state === "retrying") {
    return { label: state === "retrying" ? "Retrying map" : "Indexing", variant: "info" };
  }
  if (state === "ready" || project.last_indexed_at) return { label: "Map ready", variant: "success" };
  if (state === "partial") return { label: "Map partial", variant: "warning" };
  if (state === "failed") return { label: "Map failed", variant: "error" };
  return { label: "Not mapped yet", variant: "outline" };
}

const linkClass =
  "inline-flex h-8 items-center justify-center gap-1.5 rounded-md border border-border-strong px-2.5 text-xs font-medium text-slate-200 hover:bg-surface-elevated hover:text-foreground";
const primaryLinkClass =
  "inline-flex h-8 items-center justify-center gap-1.5 rounded-md bg-primary px-2.5 text-xs font-semibold text-on-primary hover:bg-primary-hover";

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

  const loading = !hasLoadedWorkspaces && sortedProjects.length === 0;
  const error = projectsError || workspacesError;

  return (
    <div className="mx-auto w-full max-w-4xl space-y-6 animate-in">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-foreground">Projects</h1>
          <p className="mt-1 max-w-xl text-sm leading-6 text-muted-foreground">
            Pick the folder the agent works in. Open a project for its repository map, memory and Full Stack settings.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {readiness.allReady && (
            <Link href="/agent-studio" className={linkClass}>
              Open Studio
            </Link>
          )}
          <Button type="button" size="sm" onClick={() => setAddOpen(true)}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            Add project
          </Button>
        </div>
      </header>

      {error && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-danger/40 bg-danger/10 px-4 py-3 text-sm text-rose-200">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
            <span>{error}</span>
          </div>
          <Button type="button" size="sm" variant="outline" onClick={() => void refreshAll()}>
            <RotateCw className="h-3.5 w-3.5" aria-hidden="true" /> Retry
          </Button>
        </div>
      )}

      {loading ? (
        <p role="status" className="flex items-center justify-center gap-2 py-12 text-sm text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin text-iris-bright" aria-hidden="true" /> Loading projects…
        </p>
      ) : sortedProjects.length === 0 ? (
        // A failed load is not an empty account; the alert above covers it.
        !error && (
          <section className="rounded-lg border border-dashed border-border-strong px-6 py-14 text-center">
            <FolderOpen className="mx-auto h-7 w-7 text-muted" aria-hidden="true" />
            <h2 className="mt-4 text-lg font-semibold text-foreground">No projects yet</h2>
            <p className="mx-auto mt-1.5 max-w-md text-sm leading-6 text-muted-foreground">
              Choose a folder your local agent can access, or create one inside an approved parent folder.
            </p>
            <Button type="button" variant="secondary" className="mt-5" onClick={() => setAddOpen(true)}>
              Add your first project
            </Button>
          </section>
        )
      ) : (
        <ul className="divide-y divide-border overflow-hidden rounded-lg border border-border bg-surface">
          {sortedProjects.map((project) => {
            const isActive = activeProject?.id === project.id;
            const isFullStack = Boolean(project.settings?.is_fullstack);
            const idx = indexingBadge(project, readiness.device.ready);

            return (
              <li key={project.id} className={`flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5 ${isActive ? "bg-primary/[0.06]" : ""}`}>
                <div className="min-w-0 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="min-w-0 text-base font-semibold" style={{ fontFamily: "var(--font-sans)" }}>
                      <Link href={`/projects/${project.id}`} className="break-words text-foreground hover:text-primary">
                        {project.name}
                      </Link>
                    </h2>
                    {isActive && <Badge variant="success">Active</Badge>}
                    {isFullStack && <Badge variant="outline">Full Stack</Badge>}
                    <Badge variant={idx.variant}>{idx.label}</Badge>
                  </div>
                  <p className="break-all font-mono text-xs text-muted-foreground">{project.root_path}</p>
                  <p className="text-xs text-muted">
                    Last used {formatLastUsed(project)}
                    {project.detected_languages?.length ? `, ${project.detected_languages.slice(0, 3).join(", ")}` : ""}
                  </p>
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-2">
                  {isActive ? (
                    <Link href="/agent-studio" className={primaryLinkClass}>
                      Open Studio
                      <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </Link>
                  ) : (
                    <Button type="button" size="sm" variant="secondary" aria-label={`Select ${project.name}`} onClick={() => void handleSelect(project)}>
                      Select
                    </Button>
                  )}
                  <Link href={`/projects/${project.id}`} aria-label={`Details for ${project.name}`} className={linkClass}>
                    Details
                  </Link>
                </div>
              </li>
            );
          })}
        </ul>
      )}

      <AddProjectModal open={addOpen} onClose={() => setAddOpen(false)} onCreated={() => {}} />
    </div>
  );
}
