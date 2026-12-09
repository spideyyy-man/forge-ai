"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import { useUIStore } from "@/stores/ui-store";
import { useDeviceStore } from "@/stores/device-store";
import { useSystemStore } from "@/stores/system-store";
import { computeReadiness } from "@/lib/setup-status";
import {
  LayoutDashboard,
  Bot,
  FolderKanban,
  Cpu,
  Blocks,
  Settings,
  Pin,
  PinOff,
  Laptop,
  RadioTower,
  Flame,
  X,
} from "lucide-react";

const NAV_ITEMS = [
  { label: "Overview", href: "/", icon: LayoutDashboard, match: (p: string) => p === "/" || p === "/dashboard" },
  { label: "Projects", href: "/projects", icon: FolderKanban, match: (p: string) => p === "/projects" || p.startsWith("/projects/") },
  { label: "Agent Studio", href: "/agent-studio", icon: Bot, match: (p: string) => p === "/agent-studio" },
  { label: "Transport", href: "/transport", icon: RadioTower, match: (p: string) => p === "/transport" },
  { label: "Skills", href: "/skills", icon: Blocks, match: (p: string) => p === "/skills" || p.startsWith("/skills/") },
  { label: "Models", href: "/models", icon: Cpu, match: (p: string) => p === "/models" },
  { label: "Settings", href: "/settings", icon: Settings, match: (p: string) => p === "/settings" },
];

export const Sidebar = ({ mobile = false }: { mobile?: boolean }) => {
  const pathname = usePathname();
  const { sidebarCollapsed, toggleSidebar, setIsPairingDialogOpen, setMobileNavOpen } =
    useUIStore();
  const [hovered, setHovered] = useState(false);
  const {
    activeDevice,
    devices,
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

  // Unpinned (sidebarCollapsed=true) opens on hover; pinned (sidebarCollapsed=false) stays open.
  const pinned = !sidebarCollapsed;
  const expanded = mobile || pinned || hovered;
  const collapsed = !expanded;
  const isConnected = readiness.device.state === "connected";
  const isOffline = readiness.device.state === "paired_stopped";

  return (
    <aside
      aria-label="Primary navigation"
      onMouseEnter={() => {
        if (!mobile) setHovered(true);
      }}
      onMouseLeave={() => {
        if (!mobile) setHovered(false);
      }}
      className={cn(
        "relative flex h-full flex-col border-r border-border bg-[#0c0c13]/95 backdrop-blur-md transition-all duration-200 z-30 select-none",
        collapsed ? "w-16" : "w-60"
      )}
    >
      {/* Brand Header */}
      <div className="flex h-14 items-center justify-between px-3.5 border-b border-border/80">
        <Link
          href="/"
          className="flex items-center gap-2.5 overflow-hidden rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60"
        >
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-gradient-to-b from-ember-hot to-ember-deep shadow-[0_2px_14px_-4px_rgba(249,115,22,0.65)]">
            <Flame className="h-4 w-4 text-white" />
          </div>
          {!collapsed && (
            <span className="font-display font-bold text-sm tracking-wide text-white flex items-center gap-1.5 whitespace-nowrap">
              FORGE <span className="text-ember-hot font-mono text-xs">AI</span>
            </span>
          )}
        </Link>
        {mobile ? (
          <button
            type="button"
            onClick={() => setMobileNavOpen(false)}
            aria-label="Close navigation menu"
            className="text-slate-400 hover:text-white p-1.5 rounded-md hover:bg-surface-elevated transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60"
          >
            <X className="h-4 w-4" />
          </button>
        ) : !collapsed ? (
          <button
            type="button"
            onClick={toggleSidebar}
            aria-label={pinned ? "Unpin sidebar" : "Pin sidebar open"}
            aria-pressed={pinned}
            title={pinned ? "Unpin sidebar (auto-hide on mouse leave)" : "Pin sidebar open"}
            className={cn(
              "p-1.5 rounded-md transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60",
              pinned
                ? "text-ember-hot bg-ember/12 hover:bg-ember/20"
                : "text-slate-400 hover:text-white hover:bg-surface-elevated"
            )}
          >
            {pinned ? <PinOff className="h-3.5 w-3.5" /> : <Pin className="h-3.5 w-3.5" />}
          </button>
        ) : null}
      </div>

      {/* Navigation */}
      <nav className="flex-1 overflow-y-auto py-4 px-2.5 space-y-1">
        {NAV_ITEMS.map((item) => {
          const isActive = item.match(pathname);
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              aria-current={isActive ? "page" : undefined}
              className={cn(
                "flex items-center gap-3 px-2.5 py-2.5 rounded-lg text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60",
                collapsed && "justify-center px-2",
                isActive
                  ? "bg-ember/12 text-white border border-ember/25"
                  : "text-slate-400 hover:text-slate-100 hover:bg-surface-elevated border border-transparent"
              )}
              title={collapsed ? item.label : undefined}
            >
              <Icon className={cn("h-4 w-4 shrink-0", isActive ? "text-ember-hot" : "text-slate-400")} />
              {!collapsed && <span className="truncate">{item.label}</span>}
            </Link>
          );
        })}
      </nav>

      {/* Local Agent Status */}
      <div className="p-2.5 border-t border-border/80 bg-[#0a0a11]">
        <button
          type="button"
          onClick={() => {
            setMobileNavOpen(false);
            setIsPairingDialogOpen(true);
          }}
          className={cn(
            "w-full flex items-center gap-2.5 p-2.5 rounded-lg border border-border bg-surface hover:border-border-strong transition text-left cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60",
            collapsed && "justify-center p-2"
          )}
          title={collapsed ? `Device: ${readiness.device.label}` : "Manage local device connection"}
        >
          <div className="relative shrink-0">
            <Laptop className="h-4 w-4 text-slate-300" />
            <span
              className={cn(
                "absolute -top-0.5 -right-0.5 h-2 w-2 rounded-full ring-2 ring-surface",
                isConnected ? "bg-emerald-400" : isOffline ? "bg-amber-400" : "bg-slate-500"
              )}
            />
          </div>
          {!collapsed && (
            <div className="min-w-0 flex-1">
              <div className="text-xs font-medium text-slate-200 truncate">
                {activeDevice ? activeDevice.name : "Connect device"}
              </div>
              <div
                className={cn(
                  "text-xs truncate",
                  isConnected ? "text-emerald-400" : isOffline ? "text-amber-300" : "text-slate-400"
                )}
              >
                {readiness.device.label}
              </div>
            </div>
          )}
        </button>
      </div>
    </aside>
  );
};
