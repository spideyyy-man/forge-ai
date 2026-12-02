"use client";

import React from "react";
import { cn } from "@/lib/utils";
import type {
  SkillOwnership,
  SkillRecommendationOutcome,
  SkillSeverity,
  SkillTrustStatus,
} from "@/types";

const TRUST_STYLES: Record<SkillTrustStatus, string> = {
  reviewed: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  unreviewed: "bg-slate-500/15 text-slate-300 border-slate-500/30",
  stale_review: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  rejected: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  blocked: "bg-rose-600/20 text-rose-200 border-rose-500/45",
};

const OWNERSHIP_STYLES: Record<SkillOwnership, string> = {
  managed: "bg-ember/15 text-ember-hot border-ember/30",
  adopted: "bg-iris/15 text-iris-bright border-iris/30",
  unmanaged: "bg-slate-700/35 text-slate-300 border-slate-600/40",
};

const SEVERITY_STYLES: Record<SkillSeverity, string> = {
  clean: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  info: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  low: "bg-indigo-500/15 text-indigo-300 border-indigo-500/30",
  medium: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  high: "bg-orange-500/20 text-orange-300 border-orange-500/40",
  critical: "bg-rose-600/25 text-rose-200 border-rose-500/50",
};

const OUTCOME_STYLES: Record<SkillRecommendationOutcome, string> = {
  recommend: "bg-emerald-500/15 text-emerald-300 border-emerald-500/35",
  review_required: "bg-amber-500/15 text-amber-300 border-amber-500/35",
  already_installed: "bg-iris/15 text-iris-bright border-iris/30",
  duplicate: "bg-orange-500/15 text-orange-300 border-orange-500/30",
  incompatible: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  not_relevant: "bg-slate-700/35 text-slate-400 border-slate-600/40",
  insufficient_evidence: "bg-slate-700/35 text-slate-300 border-slate-600/40",
};

export function TrustBadge({ status, className }: { status: SkillTrustStatus; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize",
        TRUST_STYLES[status] || TRUST_STYLES.unreviewed,
        className
      )}
    >
      {status.replace("_", " ")}
    </span>
  );
}

export function OwnershipBadge({ ownership, className }: { ownership: SkillOwnership; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize",
        OWNERSHIP_STYLES[ownership] || OWNERSHIP_STYLES.unmanaged,
        className
      )}
    >
      {ownership}
    </span>
  );
}

export function SeverityBadge({ severity, className }: { severity: SkillSeverity; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium uppercase tracking-wide",
        SEVERITY_STYLES[severity] || SEVERITY_STYLES.info,
        className
      )}
    >
      {severity}
    </span>
  );
}

export function OutcomeBadge({ outcome, className }: { outcome: SkillRecommendationOutcome; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize",
        OUTCOME_STYLES[outcome] || OUTCOME_STYLES.not_relevant,
        className
      )}
    >
      {outcome.replace("_", " ")}
    </span>
  );
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function shortSha(sha?: string | null): string {
  if (!sha) return "unavailable";
  return sha.slice(0, 12);
}
