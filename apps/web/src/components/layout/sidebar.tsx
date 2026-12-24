"use client";

import React from "react";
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
  PanelLeftClose,
  PanelLeftOpen,
  Laptop,
  RadioTower,
  Flame,
  Gauge,
  X,
} from "lucide-react";

const NAV_GROUPS = [
  {
    title: "Build",
    items: [
      { label: "Overview", href: "/", icon: LayoutDashboard, match: (p: string) => p === "/" || p === "/dashboard" },
      { label: "Projects", href: "/projects", icon: FolderKanban, match: (p: string) => p === "/projects" || p.startsWith("/projects/") },
      { label: "Agent Studio", href: "/agent-studio", icon: Bot, match: (p: string) => p === "/agent-studio" },
    ],
  },
  {
    title: "Configure",
    items: [
      { label: "Models", href: "/models", icon: Cpu, match: (p: string) => p === "/models" },
      { label: "Usage", href: "/usage", icon: Gauge, match: (p: string) => p === "/usage" },
      { label: "Skills", href: "/skills", icon: Blocks, match: (p: string) => p === "/skills" || p.startsWith("/skills/") },
      { label: "Settings", href: "/settings", icon: Settings, match: (p: string) => p === "/settings" },
    ],
  },
  {
    title: "Advanced",
    items: [
      { label: "Transport", href: "/transport", icon: RadioTower, match: (p: string) => p === "/transport" },
    ],
  },
];

export const Sidebar = ({ mobile = false }: { mobile?: boolean }) => {
  const pathname = usePathname();
  const { sidebarCollapsed, toggleSidebar, setIsPairingDialogOpen, setMobileNavOpen } =
    useUIStore();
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

  const collapsed = !mobile && sidebarCollapsed;
  const isConnected = readiness.device.state === "connected";
  const isOffline = readiness.device.state === "paired_stopped";

  return (
    <aside
      aria-label="Primary navigation"
      className={cn(
        "relative flex h-full flex-col border-r border-border bg-surface transition-[width] duration-200 z-30 select-none",
        collapsed ? "w-16" : "w-60"
      )}
    >
      {/* Brand Header */}
      <div className="flex h-14 items-center justify-between px-3.5 border-b border-border/80">
        <Link
          href="/"
          className="flex items-center gap-2.5 overflow-hidden rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60"
        >
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-ember">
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
            aria-label="Collapse sidebar"
            className="p-1.5 rounded-md text-slate-400 hover:text-white hover:bg-surface-elevated transition cursor-pointer"
          >
            <PanelLeftClose className="h-4 w-4" />
          </button>
        ) : null}
      </div>

      {/* Navigation */}
      <nav className="flex-1 overflow-y-auto py-4 px-2.5 space-y-5">
        {collapsed && (
          <button
            type="button"
            onClick={toggleSidebar}
            aria-label="Expand sidebar"
            className="flex w-full justify-center py-2 rounded-md text-slate-400 hover:text-white hover:bg-surface-elevated cursor-pointer"
          >
            <PanelLeftOpen className="h-4 w-4" />
          </button>
        )}
        {NAV_GROUPS.map((group) => (
          <div key={group.title} className="space-y-0.5">
            {!collapsed && <p className="px-2.5 pb-1 text-xs font-medium text-muted">{group.title}</p>}
            {group.items.map((item) => {
              const isActive = item.match(pathname);
              const Icon = item.icon;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={isActive ? "page" : undefined}
                  aria-label={collapsed ? item.label : undefined}
                  title={collapsed ? item.label : undefined}
                  className={cn(
                    "flex items-center gap-3 px-2.5 py-2 rounded-md text-sm font-medium transition-colors",
                    collapsed && "justify-center px-2",
                    isActive ? "bg-surface-elevated text-white" : "text-slate-400 hover:text-slate-100 hover:bg-surface-elevated/60"
                  )}
                >
                  <Icon className={cn("h-4 w-4 shrink-0", isActive && "text-ember")} />
                  {!collapsed && <span className="truncate">{item.label}</span>}
                </Link>
              );
            })}
          </div>
        ))}
      </nav>

      {/* Local Agent Status */}
      <div className="p-2.5 border-t border-border/80 bg-[var(--color-background)]">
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
