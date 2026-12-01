"use client";

import React from "react";
import Link from "next/link";
import { useDeviceStore } from "@/stores/device-store";
import { useSystemStore } from "@/stores/system-store";
import { useUIStore } from "@/stores/ui-store";
import { computeReadiness, StepDisplayStatus } from "@/lib/setup-status";
import { Button } from "@/components/ui/button";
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
  Sparkles,
  RotateCw,
} from "lucide-react";

function statusBadgeVariant(status: StepDisplayStatus) {
  switch (status) {
    case "complete":
      return "success" as const;
    case "in_progress":
      return "ember" as const;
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
      return <Loader2 className="h-5 w-5 text-ember-hot animate-spin shrink-0" />;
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
      title: "Connect your device",
      icon: Laptop,
      status: readiness.device.stepStatus,
      badge: readiness.device.label,
      detail: readiness.device.detail,
      isCurrent: readiness.activeStep === 1,
      action: (
        <Button
          type="button"
          size="sm"
          variant={readiness.activeStep === 1 ? "primary" : "outline"}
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
      num: 2 as const,
      title: "Configure models",
      icon: Cpu,
      status: readiness.model.stepStatus,
      badge: readiness.model.label,
      detail: readiness.model.detail,
      isCurrent: readiness.activeStep === 2,
      action: (
        <Link href="/models">
          <Button type="button" size="sm" variant={readiness.activeStep === 2 ? "primary" : "outline"}>
            {readiness.model.ready ? "Manage models" : "Configure models"}
          </Button>
        </Link>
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
        <Link href="/projects">
          <Button type="button" size="sm" variant={readiness.activeStep === 3 ? "primary" : "outline"}>
            {readiness.project.ready ? "Switch project" : "Choose a project"}
          </Button>
        </Link>
      ),
    },
  ];

  return (
    <div className="mx-auto w-full max-w-4xl space-y-6 animate-in">
      {/* Header */}
      <section className="relative overflow-hidden rounded-2xl border border-border bg-surface/85 p-6 sm:p-7">
        <div className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-ember/70 to-transparent" />
        <div className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-2">
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-ember-hot">Overview</p>
            <h1 className="font-display text-2xl sm:text-3xl font-semibold tracking-tight text-white">
              {readiness.allReady ? "Ready to build" : "Get Forge ready in 3 steps"}
            </h1>
            <p className="text-sm text-slate-400 max-w-xl leading-6">
              {readiness.allReady
                ? `Connected to ${activeDevice?.name}, working in ${activeProject?.name || activeWorkspace?.name}. Open Agent Studio to describe your next task.`
                : `${completedCount} of 3 prerequisites complete. Connect your machine, configure a model for your account, and pick a project folder.`}
            </p>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            {readiness.allReady ? (
              <Link href="/agent-studio">
                <Button size="md" variant="primary">
                  <Sparkles className="h-4 w-4" />
                  Start building
                  <ArrowRight className="h-4 w-4" />
                </Button>
              </Link>
            ) : (
              <Link href="/agent-studio">
                <Button size="sm" variant="outline">
                  Open Agent Studio
                </Button>
              </Link>
            )}
          </div>
        </div>
      </section>

      {/* Real error state with retry */}
      {anyError && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200"
        >
          <div className="flex items-start gap-2.5">
            <AlertCircle className="h-4 w-4 text-rose-400 shrink-0 mt-0.5" />
            <div>
              <p className="font-medium text-rose-100">Some setup status checks failed</p>
              <p className="text-xs text-rose-200/80 mt-0.5">{anyError}</p>
            </div>
          </div>
          <Button type="button" size="sm" variant="outline" onClick={() => void refreshAll()}>
            <RotateCw className="h-3.5 w-3.5" />
            Retry
          </Button>
        </div>
      )}

      {/* Three Ordered Setup Steps */}
      <section aria-label="Setup steps" className="space-y-3">
        {steps.map((step) => {
          const Icon = step.icon;
          return (
            <div
              key={step.num}
              className={`rounded-2xl border p-5 transition-colors ${
                step.isCurrent
                  ? "border-ember/50 bg-ember/[0.06] shadow-[0_0_0_1px_rgba(249,115,22,0.18)]"
                  : step.status === "complete"
                    ? "border-emerald-500/20 bg-surface/75"
                    : "border-border bg-surface/65"
              }`}
            >
              <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex items-start gap-3.5 min-w-0">
                  <div
                    className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border ${
                      step.isCurrent
                        ? "border-ember/40 bg-ember/15 text-ember-hot"
                        : step.status === "complete"
                          ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                          : "border-border bg-surface-elevated text-slate-400"
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                  </div>
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-mono text-slate-500">0{step.num}</span>
                      <h2 className="text-base font-semibold text-white">{step.title}</h2>
                      <Badge variant={statusBadgeVariant(step.status)} className="text-[11px]">
                        {step.badge}
                      </Badge>
                      {step.isCurrent && (
                        <span className="text-[11px] font-medium text-ember-hot">Current step</span>
                      )}
                    </div>
                    <p className="text-sm text-slate-400 break-words">{step.detail}</p>
                  </div>
                </div>

                <div className="flex items-center gap-3 sm:shrink-0 pl-12 sm:pl-0">
                  <StatusIcon status={step.status} />
                  {step.action}
                </div>
              </div>
            </div>
          );
        })}
      </section>

      {/* Secondary quick summary when ready */}
      {readiness.allReady && (
        <section className="rounded-2xl border border-border bg-surface/60 p-5 flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1">
            <p className="text-sm font-semibold text-white">Active workspace</p>
            <p className="text-xs font-mono text-slate-400 break-all">
              {activeProject?.root_path || activeWorkspace?.root_path}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {activeProject && (
              <Link href={`/projects/${activeProject.id}`}>
                <Button type="button" size="sm" variant="outline">
                  Project details
                </Button>
              </Link>
            )}
            <Link href="/agent-studio">
              <Button type="button" size="sm" variant="primary">
                Open Agent Studio
                <ArrowRight className="h-3.5 w-3.5" />
              </Button>
            </Link>
          </div>
        </section>
      )}
    </div>
  );
}
