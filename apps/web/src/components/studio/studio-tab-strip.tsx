"use client";

import React, { useRef } from "react";
import { Loader2, Plus, ShieldAlert, X, AlertTriangle, FolderOpen } from "lucide-react";
import type { Project } from "@/types";
import type { StudioTab } from "@/lib/studio-tabs";
import { MAX_STUDIO_TABS } from "@/lib/studio-tabs";
import { normalizeProjectSettingsForUI } from "@/lib/project-defaults";

interface StudioTabStripProps {
  tabs: StudioTab[];
  activeTabId: string;
  projects: Project[];
  limitWarning: string | null;
  onSelectTab: (tabId: string) => void;
  onCloseTab: (tabId: string) => void;
  onNewTab: () => void;
  onDismissLimitWarning: () => void;
}

const WORK_MODE_BADGE: Record<StudioTab["workMode"], { short: string; label: string }> = {
  fullstack: { short: "FS", label: "Full Stack mode" },
  frontend: { short: "FE", label: "Frontend mode" },
  backend: { short: "BE", label: "Backend mode" },
};

export function StudioTabStrip({
  tabs,
  activeTabId,
  projects,
  limitWarning,
  onSelectTab,
  onCloseTab,
  onNewTab,
  onDismissLimitWarning,
}: StudioTabStripProps) {
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const projectMap = new Map(projects.map((p) => [p.id, p]));

  const handleTabKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>, index: number, tabId: string) => {
    if (e.key === "ArrowRight") {
      e.preventDefault();
      const next = tabs[(index + 1) % tabs.length];
      if (next) {
        onSelectTab(next.tabId);
        tabRefs.current[next.tabId]?.focus();
      }
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      const prev = tabs[(index - 1 + tabs.length) % tabs.length];
      if (prev) {
        onSelectTab(prev.tabId);
        tabRefs.current[prev.tabId]?.focus();
      }
    } else if (e.key === "Home") {
      e.preventDefault();
      const first = tabs[0];
      if (first) {
        onSelectTab(first.tabId);
        tabRefs.current[first.tabId]?.focus();
      }
    } else if (e.key === "End") {
      e.preventDefault();
      const last = tabs[tabs.length - 1];
      if (last) {
        onSelectTab(last.tabId);
        tabRefs.current[last.tabId]?.focus();
      }
    } else if (e.key === "Delete") {
      e.preventDefault();
      onCloseTab(tabId);
    }
  };

  const atLimit = tabs.length >= MAX_STUDIO_TABS;
  const inactiveClosableTab = tabs.find((t) => t.tabId !== activeTabId && t.runStatus !== "running");

  return (
    <div className="shrink-0 border-b border-border bg-[var(--color-background)]/90">
      <div className="flex items-center gap-1.5 px-3 py-1.5 sm:px-5 min-w-0">
        {/* Horizontally scrollable tab list — prevents mobile viewport overflow */}
        <div
          role="tablist"
          aria-label="Agent Studio task tabs"
          className="flex flex-1 min-w-0 items-center gap-1 overflow-x-auto no-scrollbar py-0.5"
        >
          {tabs.map((tab, index) => {
            const selected = tab.tabId === activeTabId;
            const proj = tab.projectId ? projectMap.get(tab.projectId) || null : null;
            const projName = proj?.name || tab.projectName;
            const isFullStack = proj ? normalizeProjectSettingsForUI(proj.settings).is_fullstack : false;
            const isRunning = tab.runStatus === "running";
            const needsApproval = Boolean(tab.approval);
            const displayTitle = tab.title || "New task";
            const badge = WORK_MODE_BADGE[tab.workMode];

            return (
              <div
                key={tab.tabId}
                className={`group relative flex items-center shrink-0 max-w-[230px] sm:max-w-[260px] rounded-lg border transition ${
                  selected
                    ? "border-border-strong bg-surface-elevated text-white"
                    : "border-transparent text-slate-400 hover:bg-surface/80 hover:text-slate-200 hover:border-border"
                }`}
              >
                <button
                  ref={(el) => {
                    tabRefs.current[tab.tabId] = el;
                  }}
                  type="button"
                  role="tab"
                  id={`studio-tab-${tab.tabId}`}
                  aria-selected={selected}
                  aria-controls="studio-tabpanel"
                  tabIndex={selected ? 0 : -1}
                  onClick={() => onSelectTab(tab.tabId)}
                  onKeyDown={(e) => handleTabKeyDown(e, index, tab.tabId)}
                  className="flex items-center gap-1.5 min-w-0 min-h-9 pl-2.5 pr-1.5 py-1.5 text-left cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60 rounded-l-lg"
                  title={`${displayTitle}${projName ? ` · ${projName}` : ""}${isFullStack ? ` · ${badge.label}` : ""}`}
                >
                  {/* Status indicators with screen-reader text (never color-only) */}
                  {needsApproval ? (
                    <span className="inline-flex items-center shrink-0 text-ember-hot" title="Approval required">
                      <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                      <span className="sr-only">Approval required</span>
                    </span>
                  ) : isRunning ? (
                    <span className="inline-flex items-center shrink-0 text-iris-bright" title="Task running">
                      <Loader2 className="h-3.5 w-3.5 animate-spin motion-reduce:animate-none" aria-hidden="true" />
                      <span className="sr-only">Running</span>
                    </span>
                  ) : tab.projectMissing ? (
                    <span className="inline-flex items-center shrink-0 text-amber-400" title="Referenced project unavailable">
                      <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                      <span className="sr-only">Project unavailable</span>
                    </span>
                  ) : null}

                  <span className="text-xs font-medium truncate max-w-[115px] sm:max-w-[130px]">
                    {displayTitle}
                  </span>

                  {projName && (
                    <span className="hidden md:inline-flex items-center gap-1 shrink-0 rounded bg-black/35 border border-white/10 px-1.5 py-0.5 text-[10px] text-slate-400 max-w-[82px] truncate">
                      <FolderOpen className="h-2.5 w-2.5 shrink-0 text-slate-500" aria-hidden="true" />
                      <span className="truncate">{projName}</span>
                    </span>
                  )}

                  {isFullStack && (
                    <span
                      className={`shrink-0 rounded px-1 py-0.5 text-[10px] font-semibold tracking-wide ${
                        selected
                          ? "bg-background text-slate-200"
                          : "bg-white/5 text-slate-400"
                      }`}
                      aria-label={badge.label}
                    >
                      {badge.short}
                    </span>
                  )}
                </button>

                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onCloseTab(tab.tabId);
                  }}
                  aria-label={`Close ${displayTitle} tab`}
                  title={`Close ${displayTitle} tab (keeps saved conversation)`}
                  className={`mr-1 p-2 rounded-md transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60 ${
                    selected
                      ? "text-slate-400 hover:text-white hover:bg-white/10"
                      : "text-slate-500 hover:text-slate-200 hover:bg-white/10"
                  }`}
                >
                  <X className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              </div>
            );
          })}
        </div>

        {/* New Tab action */}
        <button
          type="button"
          onClick={onNewTab}
          aria-label="New tab"
          title={`New tab (Alt+T) · ${tabs.length}/${MAX_STUDIO_TABS}`}
          className={`inline-flex items-center gap-1 shrink-0 h-9 rounded-lg border px-2.5 text-xs font-medium transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60 ${
            atLimit
              ? "border-amber-500/35 bg-amber-500/10 text-amber-200 hover:bg-amber-500/15"
              : "border-border bg-surface-elevated text-slate-200 hover:border-border-strong hover:text-white"
          }`}
        >
          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
          <span className="hidden sm:inline">New tab</span>
        </button>
      </div>

      {/* Accessible Tab-Limit Notice */}
      {limitWarning && (
        <div
          role="status"
          aria-live="polite"
          className="flex flex-wrap items-center justify-between gap-2 border-t border-amber-500/25 bg-amber-500/10 px-4 py-1.5 text-xs text-amber-200"
        >
          <span>{limitWarning}</span>
          <div className="flex items-center gap-2">
            {inactiveClosableTab && (
              <button
                type="button"
                onClick={() => onCloseTab(inactiveClosableTab.tabId)}
                className="font-semibold text-amber-100 underline underline-offset-2 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60 rounded"
              >
                Close “{inactiveClosableTab.title || "New task"}”
              </button>
            )}
            <button
              type="button"
              onClick={onDismissLimitWarning}
              aria-label="Dismiss tab limit message"
              className="text-amber-300 hover:text-white p-0.5 cursor-pointer"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
