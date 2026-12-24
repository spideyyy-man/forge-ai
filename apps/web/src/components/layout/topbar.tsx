"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuthStore } from "@/stores/auth-store";
import { useDeviceStore } from "@/stores/device-store";
import { useSystemStore } from "@/stores/system-store";
import { useUIStore } from "@/stores/ui-store";
import { computeReadiness } from "@/lib/setup-status";
import { Laptop, Cpu, LogOut, Menu, FolderOpen } from "lucide-react";

function getPageTitle(pathname: string): string {
  if (pathname === "/" || pathname === "/dashboard") return "Overview";
  if (pathname === "/projects") return "Projects";
  if (pathname.startsWith("/projects/")) return "Project Details";
  if (pathname === "/agent-studio") return "Agent Studio";
  if (pathname === "/models") return "Models";
  if (pathname === "/settings") return "Settings";
  if (pathname === "/workspace") return "Workspace";
  if (pathname === "/intelligence") return "Code Index";
  if (pathname === "/transport") return "Transport";
  if (pathname === "/skills") return "Skills";
  if (pathname === "/usage") return "Usage";
  if (pathname === "/full-stack") return "Full Stack";
  return "FORGE AI";
}

export const Topbar = () => {
  const pathname = usePathname();
  const { user, isAuthenticated, logout } = useAuthStore();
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
  } = useDeviceStore();
  const backendStatus = useSystemStore((s) => s.backendStatus);
  const { setIsPairingDialogOpen, toggleMobileNav } = useUIStore();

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

  const enabledProviders = providers.filter((p) => p.is_enabled);
  const agentConnected = readiness.device.state === "connected";
  const pageTitle = getPageTitle(pathname);
  const activeProjectName = activeProject?.name || activeWorkspace?.name || null;

  const agentLabel = agentConnected
    ? activeDevice?.name || "Connected"
    : readiness.device.state === "paired_stopped"
      ? "Agent stopped"
      : "Connect device";

  const modelLabel =
    readiness.model.state === "ready"
      ? enabledProviders.length === 1
        ? enabledProviders[0].display_name
        : `${enabledProviders.length} models ready`
      : readiness.model.state === "validation_failed"
        ? "Model check failed"
        : "Configure models";

  return (
    <header className="h-14 shrink-0 border-b border-border bg-surface px-3 sm:px-5 flex items-center justify-between gap-3 z-20">
      {/* Left: Mobile menu + route context */}
      <div className="flex items-center gap-2.5 min-w-0">
        <button
          type="button"
          onClick={toggleMobileNav}
          aria-label="Open navigation menu"
          className="md:hidden inline-flex h-9 w-9 items-center justify-center rounded-lg border border-border bg-surface-elevated text-slate-300 hover:text-white transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60"
        >
          <Menu className="h-4 w-4" />
        </button>

        <span className="font-display text-sm font-semibold text-white truncate">{pageTitle}</span>

        {activeProjectName && pathname !== "/agent-studio" && (
          <Link
            href={activeProject ? `/projects/${activeProject.id}` : "/projects"}
            className="hidden sm:inline-flex items-center gap-1.5 rounded-md border border-border bg-surface-elevated/80 px-2.5 py-1 text-xs text-slate-300 hover:border-border-strong hover:text-white transition max-w-[200px]"
            title={activeProject?.root_path || activeWorkspace?.root_path}
          >
            <FolderOpen className="h-3.5 w-3.5 text-ember-hot shrink-0" />
            <span className="truncate font-mono">{activeProjectName}</span>
          </Link>
        )}
      </div>

      {/* Right: Actionable Model + Agent status + Account */}
      <div className="flex items-center gap-2 shrink-0">
        <button
          type="button"
          onClick={() => window.dispatchEvent(new Event("forge:command-menu"))}
          className="hidden sm:inline-flex h-8 items-center gap-1.5 rounded-lg border border-border bg-surface-elevated/80 px-2.5 text-xs text-slate-300 hover:border-border-strong hover:text-white cursor-pointer"
        >
          Jump to <kbd className="font-mono text-muted">Ctrl K</kbd>
        </button>

        <Link
          href="/models"
          className={`inline-flex items-center gap-1.5 h-8 rounded-lg border px-2.5 text-xs font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60 ${
            readiness.model.ready
              ? "border-border bg-surface-elevated/80 text-slate-200 hover:border-border-strong"
              : readiness.model.state === "validation_failed"
                ? "border-rose-500/35 bg-rose-500/10 text-rose-200 hover:bg-rose-500/15"
                : "border-amber-500/30 bg-amber-500/10 text-amber-200 hover:bg-amber-500/15"
          }`}
          title="Configure account-level model providers"
        >
          <Cpu
            className={`h-3.5 w-3.5 shrink-0 ${
              readiness.model.ready
                ? "text-iris-bright"
                : readiness.model.state === "validation_failed"
                  ? "text-rose-300"
                  : "text-amber-300"
            }`}
          />
          <span className="hidden sm:inline max-w-[140px] truncate">{modelLabel}</span>
        </Link>

        <button
          type="button"
          onClick={() => setIsPairingDialogOpen(true)}
          className={`inline-flex items-center gap-1.5 h-8 rounded-lg border px-2.5 text-xs font-medium transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60 ${
            agentConnected
              ? "border-emerald-500/25 bg-emerald-500/10 text-emerald-200 hover:bg-emerald-500/15"
              : "border-border bg-surface-elevated/80 text-slate-200 hover:border-border-strong"
          }`}
          title={readiness.device.detail}
        >
          <span
            className={`h-2 w-2 rounded-full shrink-0 ${
              agentConnected
                ? "bg-emerald-400"
                : readiness.device.state === "paired_stopped"
                  ? "bg-amber-400"
                  : "bg-slate-500"
            }`}
          />
          <Laptop className="h-3.5 w-3.5 shrink-0 opacity-80" />
          <span className="hidden md:inline max-w-[140px] truncate">{agentLabel}</span>
        </button>

        {isAuthenticated && user ? (
          <div className="flex items-center gap-1.5 pl-2 ml-0.5 border-l border-border">
            <div
              className="h-7 w-7 rounded-full bg-ember flex items-center justify-center text-on-ember font-semibold text-xs shrink-0"
              title={`${user.username} (${user.email})`}
            >
              {user.username.charAt(0).toUpperCase()}
            </div>
            <span className="text-xs font-medium text-slate-300 hidden lg:inline max-w-[110px] truncate">
              {user.username}
            </span>
            <button
              type="button"
              onClick={logout}
              aria-label="Sign out"
              className="text-slate-400 hover:text-rose-300 p-1.5 rounded-md hover:bg-surface-elevated transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60"
              title="Sign out"
            >
              <LogOut className="h-3.5 w-3.5" />
            </button>
          </div>
        ) : null}
      </div>
    </header>
  );
};
