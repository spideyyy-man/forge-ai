"use client";

import React from "react";
import Link from "next/link";
import { useDeviceStore } from "@/stores/device-store";
import { useSystemStore } from "@/stores/system-store";
import { useUIStore } from "@/stores/ui-store";
import { computeReadiness, StepDisplayStatus } from "@/lib/setup-status";
import { Button } from "@/components/ui/button";
import { HomeStart } from "@/components/overview/home-start";
import { Badge } from "@/components/ui/badge";
import {
  Laptop,
  Cpu,
  FolderOpen,
  ArrowRight,
  CheckCircle2,
  Loader2,
  AlertCircle,
  WifiOff,
  Circle,
  RotateCw,
} from "lucide-react";

const linkClass = (primary: boolean) =>
  `inline-flex h-9 items-center justify-center gap-2 rounded-md px-4 text-sm font-medium ${
    primary
      ? "bg-ember font-semibold text-on-ember hover:bg-ember-hot"
      : "border border-border-strong text-slate-200 hover:bg-surface-elevated hover:text-white"
  }`;

function statusBadgeVariant(status: StepDisplayStatus) {
  switch (status) {
    case "complete":
      return "success" as const;
    case "in_progress":
      return "info" as const;
    case "offline":
      return "warning" as const;
    case "failed":
      return "error" as const;
    default:
      return "outline" as const;
  }
}

function StatusIcon({ status }: { status: StepDisplayStatus }) {
  switch (status) {
    case "complete":
      return <CheckCircle2 className="h-5 w-5 text-emerald-400 shrink-0" />;
    case "in_progress":
      return <Loader2 className="h-5 w-5 text-iris-bright animate-spin shrink-0" />;
    case "offline":
      return <WifiOff className="h-5 w-5 text-amber-400 shrink-0" />;
    case "failed":
      return <AlertCircle className="h-5 w-5 text-rose-400 shrink-0" />;
    default:
      return <Circle className="h-5 w-5 text-slate-500 shrink-0" />;
  }
}

export function OverviewScreen() {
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
    hasLoadedWorkspaces,
    refreshAll,
  } = useDeviceStore();
  const backendStatus = useSystemStore((s) => s.backendStatus);
  const { setIsPairingDialogOpen } = useUIStore();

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

  const completedCount = [readiness.device.ready, readiness.model.ready, readiness.project.ready].filter(Boolean).length;
  const anyError = devicesError || providersError || workspacesError;

  const steps = [
    {
      num: 1 as const,
      title: readiness.model.ready ? "Model" : "Add a free model",
      icon: Cpu,
      status: readiness.model.stepStatus,
      badge: readiness.model.label,
      detail: readiness.model.detail,
      isCurrent: readiness.activeStep === 1,
      action: (
        <Link href="/models" className={linkClass(readiness.activeStep === 1)}>
          {readiness.model.ready ? "Manage models" : "Get a free model"}
        </Link>
      ),
    },
    {
      num: 2 as const,
      title: "Connect your device",
      icon: Laptop,
      status: readiness.device.stepStatus,
      badge: readiness.device.label,
      detail: readiness.device.detail,
      isCurrent: readiness.activeStep === 2,
      action: (
        <Button
          type="button"
          size="sm"
          variant={readiness.activeStep === 2 ? "primary" : "outline"}
          onClick={() => setIsPairingDialogOpen(true)}
        >
          {readiness.device.ready
            ? "Manage device"
            : readiness.device.state === "paired_stopped"
              ? "Reconnect agent"
              : "Connect device"}
        </Button>
      ),
    },
    {
      num: 3 as const,
      title: "Choose a project",
      icon: FolderOpen,
      status: readiness.project.stepStatus,
      badge: readiness.project.label,
      detail: readiness.project.detail,
      isCurrent: readiness.activeStep === 3,
      action: (
        <Link href="/projects" className={linkClass(readiness.activeStep === 3)}>
          {readiness.project.ready ? "Switch project" : "Choose a project"}
        </Link>
      ),
    },
  ];

  return (
    <div className="mx-auto w-full max-w-3xl space-y-8 animate-in">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-2">
          <h1 className="text-2xl font-bold text-white sm:text-3xl">
            {readiness.allReady ? "Ready to build" : "Get Forge ready in 3 steps"}
          </h1>
          <p className="max-w-xl text-sm leading-6 text-muted-foreground" aria-live="polite">
            {readiness.allReady
              ? `Connected to ${activeDevice?.name}, working in ${activeProject?.name || activeWorkspace?.name}. Describe your next task in Agent Studio.`
              : `${completedCount} of 3 steps complete. ${readiness.model.ready ? "You can chat now. Finish the rest to let the agent build." : "Start with a model and you can chat right away."}`}
          </p>
        </div>
        <Link href="/agent-studio" className={`${linkClass(readiness.allReady)} shrink-0 self-start sm:self-auto`}>
          Open Agent Studio
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Link>
      </header>

      {anyError && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-danger/40 bg-danger/10 px-4 py-3 text-sm text-rose-200">
          <div className="flex items-start gap-2.5">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
            <div>
              <p className="font-medium text-rose-100">Some setup checks failed</p>
              <p className="mt-0.5 text-rose-200/90">{anyError}</p>
            </div>
          </div>
          <Button type="button" size="sm" variant="outline" onClick={() => void refreshAll()}>
            <RotateCw className="h-3.5 w-3.5" aria-hidden="true" />
            Retry
          </Button>
        </div>
      )}

      {readiness.allReady && activeProject ? (
        <HomeStart projectName={activeProject.name} />
      ) : (
        readiness.model.ready && !readiness.allReady && <HomeStart projectName={null} />
      )}

      <ol aria-label="Setup steps" className="divide-y divide-border overflow-hidden rounded-lg border border-border bg-surface">
        {steps.map((step) => {
          const Icon = step.icon;
          return (
            <li key={step.num} aria-current={step.isCurrent ? "step" : undefined} className={step.isCurrent ? "bg-ember/[0.07] p-5 sm:p-6" : "p-5 sm:p-6"}>
              <div className="flex gap-4">
                <span aria-hidden="true" className="relative mt-0.5 h-5 w-5 shrink-0">
                  <StatusIcon status={step.status} />
                </span>
                <div className="flex min-w-0 flex-1 flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                        <Icon className="h-4 w-4 text-muted" aria-hidden="true" />
                        {step.title}
                      </h2>
                      <Badge variant={statusBadgeVariant(step.status)}>{step.badge}</Badge>
                    </div>
                    <p className="break-words text-sm leading-6 text-muted-foreground">{step.detail}</p>
                  </div>
                  <div className="shrink-0">{step.action}</div>
                </div>
              </div>
            </li>
          );
        })}
      </ol>

      {readiness.allReady && (
        <section aria-labelledby="active-folder" className="flex flex-wrap items-center justify-between gap-4">
          <div className="min-w-0 space-y-1">
            <h2 id="active-folder" className="text-sm font-semibold text-white">Active folder</h2>
            <p className="break-all font-mono text-xs text-muted-foreground">
              {activeProject?.root_path || activeWorkspace?.root_path}
            </p>
          </div>
          {activeProject && (
            <Link href={`/projects/${activeProject.id}`} className={linkClass(false)}>
              Project details
            </Link>
          )}
        </section>
      )}
    </div>
  );
}
