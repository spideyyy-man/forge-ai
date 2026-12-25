"use client";

import React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { cn } from "@/lib/utils";
import { useUIStore } from "@/stores/ui-store";
import { useDeviceStore } from "@/stores/device-store";
import { useSystemStore } from "@/stores/system-store";
import { computeReadiness } from "@/lib/setup-status";
import { ForgeMark } from "@/components/layout/forge-mark";
import { FreeLeft } from "@/components/usage/free-left";
import {
  House,
  Bot,
  FolderKanban,
  Cpu,
  Blocks,
  Settings,
  PanelLeftClose,
  PanelLeftOpen,
  Laptop,
  RadioTower,
  Plus,
  Ticket,
  X,
} from "lucide-react";

const NAV_GROUPS = [
  {
    title: "Build",
    items: [
      { label: "Home", href: "/", icon: House, match: (p: string) => p === "/" || p === "/dashboard" },
      { label: "Projects", href: "/projects", icon: FolderKanban, match: (p: string) => p === "/projects" || p.startsWith("/projects/") },
      { label: "Studio", href: "/agent-studio", icon: Bot, match: (p: string) => p === "/agent-studio" },
    ],
  },
  {
    title: "Configure",
    items: [
      { label: "Models", href: "/models", icon: Cpu, match: (p: string) => p === "/models" },
      { label: "Usage and limits", href: "/usage", icon: Ticket, match: (p: string) => p === "/usage" },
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
  const router = useRouter();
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

  const iconButton = "cursor-pointer rounded-md p-2 text-on-mat-muted transition-colors hover:bg-on-mat/10 hover:text-on-mat";

  return (
    <aside
      aria-label="Primary navigation"
      className={cn(
        "mat relative z-30 flex h-full select-none flex-col transition-[width] duration-200",
        collapsed ? "w-16" : "w-60"
      )}
    >
      <div className={cn("flex h-16 items-center px-4", collapsed ? "justify-center px-0" : "justify-between")}>
        <Link href="/" className="rounded-md">
          <ForgeMark nameless={collapsed} className="text-on-mat" />
        </Link>
        {mobile ? (
          <button type="button" onClick={() => setMobileNavOpen(false)} aria-label="Close navigation menu" className={iconButton}>
            <X className="h-4 w-4" />
          </button>
        ) : !collapsed ? (
          <button type="button" onClick={toggleSidebar} aria-label="Collapse sidebar" className={iconButton}>
            <PanelLeftClose className="h-4 w-4" />
          </button>
        ) : null}
      </div>

      <nav className="flex-1 space-y-5 overflow-y-auto px-3 pb-4 pt-2">
        {collapsed && (
          <button type="button" onClick={toggleSidebar} aria-label="Expand sidebar" className={cn(iconButton, "flex w-full justify-center")}>
            <PanelLeftOpen className="h-4 w-4" />
          </button>
        )}
        <button
          type="button"
          onClick={() => {
            setMobileNavOpen(false);
            useUIStore.getState().setStudioIntent({ draft: "", chat: !readiness.allReady });
            router.push("/agent-studio");
          }}
          aria-label={collapsed ? "New task" : undefined}
          title={collapsed ? "New task" : undefined}
          className="flex h-10 w-full cursor-pointer items-center justify-center gap-2 rounded-md bg-ember text-sm font-semibold text-on-ember transition-colors hover:bg-ember-hot"
        >
          <Plus aria-hidden className="h-4 w-4" />
          {!collapsed && "New task"}
        </button>
        {NAV_GROUPS.map((group) => (
          <ul key={group.title} aria-label={group.title} className="space-y-0.5">
            {group.items.map((item) => {
              const isActive = item.match(pathname);
              const Icon = item.icon;
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    aria-current={isActive ? "page" : undefined}
                    aria-label={collapsed ? item.label : undefined}
                    title={collapsed ? item.label : undefined}
                    className={cn(
                      "flex items-center gap-3 rounded-md px-3 py-2 text-[15px] font-medium transition-colors",
                      collapsed && "justify-center px-2",
                      isActive ? "sheet" : "text-on-mat hover:bg-on-mat/10"
                    )}
                  >
                    <Icon aria-hidden className="h-4 w-4 shrink-0" />
                    {!collapsed && <span className="truncate">{item.label}</span>}
                  </Link>
                </li>
              );
            })}
          </ul>
        ))}
      </nav>

      {/* Local Agent Status */}
      <div className="space-y-2 px-3 pb-3">
        {!collapsed && <FreeLeft className="px-2 text-sm text-on-mat [&.text-ember]:text-ember-hot" />}
        <button
          type="button"
          onClick={() => {
            setMobileNavOpen(false);
            setIsPairingDialogOpen(true);
          }}
          className={cn(
            "flex w-full cursor-pointer items-center gap-2.5 rounded-md border border-on-mat/25 bg-mat p-2.5 text-left transition-colors hover:border-on-mat/50",
            collapsed && "justify-center p-2"
          )}
          title={collapsed ? `Device: ${readiness.device.label}` : "Manage local device connection"}
        >
          <div className="relative shrink-0">
            <Laptop className="h-4 w-4 text-on-mat" />
            <span
              className={cn(
                "absolute -top-0.5 -right-0.5 h-2 w-2 rounded-full ring-2 ring-mat",
                isConnected ? "bg-emerald-400" : isOffline ? "bg-ember" : "bg-on-mat-muted"
              )}
            />
          </div>
          {!collapsed && (
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-medium text-on-mat">
                {activeDevice ? activeDevice.name : "Connect device"}
              </div>
              <div className="truncate text-xs text-on-mat-muted">{readiness.device.label}</div>
            </div>
          )}
        </button>
      </div>
    </aside>
  );
};
