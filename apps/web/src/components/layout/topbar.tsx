"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuthStore } from "@/stores/auth-store";
import { useDeviceStore } from "@/stores/device-store";
import { useUIStore } from "@/stores/ui-store";
import { Laptop, Cpu, LogOut, Menu, FolderOpen } from "lucide-react";

const PAGE_TITLES: Record<string, string> = {
  "/": "Agent Studio",
  "/agent-studio": "Agent Studio",
  "/workspace": "Code Workspace",
  "/models": "Models",
  "/intelligence": "Code Index",
  "/dashboard": "Overview",
  "/settings": "Settings",
};

export const Topbar = () => {
  const pathname = usePathname();
  const { user, isAuthenticated, logout } = useAuthStore();
  const { activeDevice, activeWorkspace, providers } = useDeviceStore();
  const { setIsPairingDialogOpen, toggleMobileNav } = useUIStore();

  const enabledProviders = providers.filter((p) => p.is_enabled);
  const agentConnected = !!activeDevice?.is_connected;
  const pageTitle = PAGE_TITLES[pathname] ?? "FORGE AI";

  const agentLabel = agentConnected
    ? activeDevice?.name || "Agent connected"
    : activeDevice
      ? "Start local agent"
      : "Connect agent";

  const modelLabel =
    enabledProviders.length === 0
      ? "Configure model"
      : enabledProviders.length === 1
        ? enabledProviders[0].display_name
        : `${enabledProviders.length} models ready`;

  return (
    <header className="h-14 shrink-0 border-b border-border bg-surface/80 backdrop-blur-md px-3 sm:px-5 flex items-center justify-between gap-3 z-20">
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

        {activeWorkspace && pathname !== "/agent-studio" && pathname !== "/" && (
          <Link
            href="/workspace"
            className="hidden sm:inline-flex items-center gap-1.5 rounded-md border border-border bg-surface-elevated/80 px-2.5 py-1 text-xs text-slate-300 hover:border-border-strong hover:text-white transition max-w-[200px]"
            title={activeWorkspace.root_path}
          >
            <FolderOpen className="h-3.5 w-3.5 text-ember-hot shrink-0" />
            <span className="truncate font-mono">{activeWorkspace.name}</span>
          </Link>
        )}
      </div>

      {/* Right: Actionable Model + Agent status + Account */}
      <div className="flex items-center gap-2 shrink-0">
        <Link
          href="/models"
          className={`inline-flex items-center gap-1.5 h-8 rounded-lg border px-2.5 text-xs font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60 ${
            enabledProviders.length > 0
              ? "border-border bg-surface-elevated/80 text-slate-200 hover:border-border-strong"
              : "border-amber-500/30 bg-amber-500/10 text-amber-200 hover:bg-amber-500/15"
          }`}
          title={
            enabledProviders.length > 0
              ? "Manage configured model providers"
              : "Add a model provider or local Ollama"
          }
        >
          <Cpu className={`h-3.5 w-3.5 shrink-0 ${enabledProviders.length > 0 ? "text-iris-bright" : "text-amber-300"}`} />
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
          title={agentConnected ? "Local agent is connected" : "Pair or start your local workspace agent"}
        >
          <span
            className={`h-2 w-2 rounded-full shrink-0 ${
              agentConnected ? "bg-emerald-400" : activeDevice ? "bg-amber-400" : "bg-slate-500"
            }`}
          />
          <Laptop className="h-3.5 w-3.5 shrink-0 opacity-80" />
          <span className="hidden md:inline max-w-[140px] truncate">{agentLabel}</span>
        </button>

        {isAuthenticated && user ? (
          <div className="flex items-center gap-1.5 pl-2 ml-0.5 border-l border-border">
            <div
              className="h-7 w-7 rounded-full bg-gradient-to-b from-ember-hot to-ember-deep flex items-center justify-center text-white font-semibold text-xs shrink-0"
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
