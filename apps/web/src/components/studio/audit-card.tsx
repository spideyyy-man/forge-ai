"use client";

import React from "react";
import { motion, useReducedMotion } from "framer-motion";
import { Loader2, ShieldAlert, ShieldCheck, ShieldQuestion } from "lucide-react";
import type { AuditResult } from "@/lib/studio-tabs";

const LOOK = {
  reviewing: { Icon: Loader2, title: "Auditor is reviewing the changes", tone: "border-iris/40 bg-iris/10 text-iris-bright" },
  pass: { Icon: ShieldCheck, title: "Audit passed", tone: "border-emerald-500/30 bg-emerald-500/10 text-emerald-200" },
  changes_needed: { Icon: ShieldAlert, title: "Audit found problems", tone: "border-ember/40 bg-ember/10 text-ember-hot" },
  unavailable: { Icon: ShieldQuestion, title: "Not fully audited", tone: "border-border bg-surface-elevated text-slate-300" },
} as const;

/** The auditor's verdict: advice about the diff, never an approval. */
export function AuditCard({ audit }: { audit: AuditResult }) {
  const reduced = useReducedMotion();
  const { Icon, title, tone } = LOOK[audit.verdict];
  return (
    <motion.section
      initial={{ opacity: 0, y: reduced ? 0 : 8 }}
      animate={{ opacity: 1, y: 0 }}
      aria-live="polite"
      className={`rounded-lg border px-3 py-2 text-sm ${tone}`}
    >
      <p className="flex items-center gap-2 font-medium">
        <Icon aria-hidden className={`h-4 w-4 shrink-0 ${audit.verdict === "reviewing" ? "animate-spin motion-reduce:animate-none" : ""}`} />
        {title}
        {audit.willFix && <span className="font-normal">· sending it back to fix</span>}
      </p>
      {audit.summary && <p className="mt-1 text-slate-300">{audit.summary}</p>}
      {audit.findings.length > 0 && (
        <ul className="mt-1 list-disc space-y-0.5 pl-5 text-slate-300">
          {audit.findings.map((finding, index) => (
            <li key={index}><code className="text-xs">{finding.file}</code> {finding.issue}</li>
          ))}
        </ul>
      )}
      {audit.model && <p className="mt-1 text-xs text-slate-400">Reviewed by {audit.model}. A second opinion, not a guarantee.</p>}
    </motion.section>
  );
}
