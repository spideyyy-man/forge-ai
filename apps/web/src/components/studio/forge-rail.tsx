"use client";

import React, { useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { ClipboardList, FlaskConical, Flag, PenLine, ScanEye, Search, ShieldCheck } from "lucide-react";
import { cn } from "@/lib/utils";
import { currentStage, STAGES, toolStage, type Stage } from "@/lib/forge-stages";
import type { StudioTab } from "@/lib/studio-tabs";

const ICONS = { Plan: ClipboardList, Inspect: Search, Approve: ShieldCheck, Edit: PenLine, Test: FlaskConical, Audit: ScanEye, Report: Flag };

const EMPTY: Record<Stage, string> = {
  Plan: "The agent drafts a plan first. It appears in the conversation.",
  Inspect: "Files read and searches show up here.",
  Approve: "Nothing is waiting for your approval.",
  Edit: "No files changed yet.",
  Test: "No commands or tests run yet.",
  Audit: "A second model reviews the changes after they are made.",
  Report: "The summary appears when the run ends.",
};

function details(tab: StudioTab, stage: Stage): string[] {
  const steps = tab.activityLog.filter((item) => item.tool && toolStage(item.tool) === stage).map((item) => item.label);
  if (stage === "Edit") return [...steps, ...(tab.runRecord?.modified_files ?? []).map((f) => `Changed ${f}`)];
  if (stage === "Approve") return tab.approval ? ["A change is waiting for you below the conversation."] : [];
  if (stage === "Audit") return tab.audit ? [tab.audit.summary || "Reviewing the changes…"] : [];
  if (stage === "Report" && tab.runStatus !== "running" && tab.runStatus !== "idle") return [`Run ${tab.runStatus}.`];
  return steps;
}

/** The run as a line of stations: it shows where the agent is, and each station opens its own record. */
export function ForgeRail({ tab }: { tab: StudioTab }) {
  const reduced = useReducedMotion();
  const [open, setOpen] = useState<Stage | null>(null);
  const active = currentStage(tab);
  const activeIndex = active ? STAGES.indexOf(active) : -1;
  const running = tab.runStatus === "running";
  const lines = open ? details(tab, open) : [];

  return (
    <nav aria-label="Run stages" className="forge-plate rounded-xl px-2 py-3">
      <ol className="relative grid grid-cols-7">
        <span aria-hidden className="absolute left-[7.14%] right-[7.14%] top-[18px] h-0.5 rounded bg-border" />
        <motion.span
          aria-hidden
          className="absolute left-[7.14%] top-[18px] h-0.5 rounded bg-primary"
          initial={false}
          animate={{ width: `${(Math.max(activeIndex, 0) / (STAGES.length - 1)) * 85.72}%` }}
          transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 90, damping: 18 }}
        />
        {STAGES.map((stage, index) => {
          const Icon = ICONS[stage];
          const isActive = stage === active;
          const visited = details(tab, stage).length > 0;
          return (
            <li key={stage} className="relative flex justify-center">
              <button
                type="button"
                onClick={() => setOpen(open === stage ? null : stage)}
                aria-expanded={open === stage}
                aria-current={isActive ? "step" : undefined}
                className="group flex min-w-0 flex-col items-center gap-1.5 rounded-lg px-1"
              >
                <span
                  className={cn(
                    "relative flex h-9 w-9 items-center justify-center rounded-full border bg-surface transition-colors",
                    isActive ? "border-ember text-on-ember" : visited ? "border-success text-success" : "border-border-strong text-muted group-hover:text-foreground",
                    index < activeIndex && !visited && "border-primary text-primary",
                  )}
                >
                  {isActive && (
                    <motion.span
                      layoutId={`forge-glow-${tab.tabId}`}
                      className={cn("absolute inset-0 rounded-full bg-ember", running && "motion-safe:animate-ember-pulse")}
                      transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 260, damping: 26 }}
                    />
                  )}
                  <Icon aria-hidden className="relative h-4 w-4" />
                </span>
                <span className={cn("whitespace-nowrap text-[10.5px] font-medium tracking-tight sm:text-xs sm:tracking-normal", isActive ? "text-ember-hot" : "text-muted-foreground")}>{stage}</span>
              </button>
            </li>
          );
        })}
      </ol>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: reduced ? 0 : 0.2 }}
            className="overflow-hidden"
          >
            <ul className="mx-2 mt-3 max-h-44 space-y-1 overflow-y-auto border-t border-border pt-2 text-sm text-slate-300">
              {(lines.length ? lines : [EMPTY[open]]).map((line, i) => (
                <li key={i} className="break-words">{line}</li>
              ))}
            </ul>
          </motion.div>
        )}
      </AnimatePresence>
    </nav>
  );
}
