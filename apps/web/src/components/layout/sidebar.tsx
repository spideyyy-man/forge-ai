"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import { useUIStore } from "@/stores/ui-store";
import { useDeviceStore } from "@/stores/device-store";
import {
  LayoutDashboard,
  Bot,
  Blocks,
  Code2,
  Cpu,
  FolderTree,
  Settings,
  ChevronLeft,
  ChevronRight,
  Laptop,
  Flame,
  X,
} from "lucide-react";

const PRIMARY_NAV = [
  { label: "Agent Studio", href: "/agent-studio", icon: Bot, matchRoot: true },
  { label: "Full Stack", href: "/full-stack", icon: Blocks, matchRoot: false },
  { label: "Code Workspace", href: "/workspace", icon: Code2, matchRoot: false },
];

const SECONDARY_NAV = [
  { label: "Models", href: "/models", icon: Cpu },
  { label: "Code Index", href: "/intelligence", icon: FolderTree },
  { label: "Overview", href: "/dashboard", icon: LayoutDashboard },
  { label: "Settings", href: "/settings", icon: Settings },
];

export const Sidebar = ({ mobile = false }: { mobile?: boolean }) => {
  const pathname = usePathname();
  const { sidebarCollapsed, toggleSidebar, setIsPairingDialogOpen, setMobileNavOpen } = useUIStore();
  const { activeDevice, devices } = useDeviceStore();

  const collapsed = !mobile && sidebarCollapsed;
  const isConnected = !!activeDevice?.is_connected;
  const hasPairedDevice = devices.some((d) => d.status === "ACTIVE" || d.is_connected);

  const deviceStatusText = isConnected
    ? "Connected"
    : hasPairedDevice
      ? "Paired · start agent"
      : "Not connected";

  return (
    <aside
      aria-label="Primary navigation"
      className={cn(
        "relative flex h-full flex-col border-r border-border bg-[#0c0c13]/95 backdrop-blur-md transition-all duration-200 z-30 select-none",
        collapsed ? "w-16" : "w-60"
      )}
    >
      {/* Brand Header */}
      <div className="flex h-14 items-center justify-between px-3.5 border-b border-border/80">
        <Link
          href="/agent-studio"
          className="flex items-center gap-2.5 overflow-hidden rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60"
        >
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-gradient-to-b from-ember-hot to-ember-deep shadow-[0_2px_14px_-4px_rgba(249,115,22,0.65)]">
            <Flame className="h-4 w-4 text-white" />
          </div>
          {!collapsed && (
            <span className="font-display font-bold text-sm tracking-wide text-white flex items-center gap-1.5">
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
        ) : (
          <button
            type="button"
            onClick={toggleSidebar}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="text-slate-400 hover:text-white p-1.5 rounded-md hover:bg-surface-elevated transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60"
          >
            {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        )}
      </div>

      {/* Navigation */}
      <nav className="flex-1 overflow-y-auto py-4 px-2.5 space-y-5">
        <div className="space-y-1">
          {!collapsed && (
            <p className="px-2.5 pb-1 text-[11px] font-medium uppercase tracking-wider text-slate-500">
              Build
            </p>
          )}
          {PRIMARY_NAV.map((item) => {
            const isActive = pathname === item.href || (item.matchRoot && pathname === "/");
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={isActive ? "page" : undefined}
                className={cn(
                  "flex items-center gap-3 px-2.5 py-2 rounded-lg text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60",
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
        </div>

        <div className="space-y-1 pt-2 border-t border-border/60">
          {!collapsed && (
            <p className="px-2.5 pb-1 text-[11px] font-medium uppercase tracking-wider text-slate-500">
              Configure
            </p>
          )}
          {SECONDARY_NAV.map((item) => {
            const isActive = pathname === item.href;
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={isActive ? "page" : undefined}
                className={cn(
                  "flex items-center gap-3 px-2.5 py-2 rounded-lg text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60",
                  collapsed && "justify-center px-2",
                  isActive
                    ? "bg-surface-elevated text-white border border-border-strong"
                    : "text-slate-400 hover:text-slate-200 hover:bg-surface-elevated/70 border border-transparent"
                )}
                title={collapsed ? item.label : undefined}
              >
                <Icon className={cn("h-4 w-4 shrink-0", isActive ? "text-slate-100" : "text-slate-500")} />
                {!collapsed && <span className="truncate">{item.label}</span>}
              </Link>
            );
          })}
        </div>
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
          title={collapsed ? `Local agent: ${deviceStatusText}` : "Manage local agent connection"}
        >
          <div className="relative shrink-0">
            <Laptop className="h-4 w-4 text-slate-300" />
            <span
              className={cn(
                "absolute -top-0.5 -right-0.5 h-2 w-2 rounded-full ring-2 ring-surface",
                isConnected ? "bg-emerald-400" : hasPairedDevice ? "bg-amber-400" : "bg-slate-500"
              )}
            />
          </div>
          {!collapsed && (
            <div className="min-w-0 flex-1">
              <div className="text-xs font-medium text-slate-200 truncate">
                {activeDevice ? activeDevice.name : "Connect local agent"}
              </div>
              <div
                className={cn(
                  "text-xs truncate",
                  isConnected ? "text-emerald-400" : hasPairedDevice ? "text-amber-300" : "text-slate-400"
                )}
              >
                {deviceStatusText}
              </div>
            </div>
          )}
        </button>
      </div>
    </aside>
  );
};
