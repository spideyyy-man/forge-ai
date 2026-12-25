"use client";

import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import {
  formatBytes,
  OwnershipBadge,
  SeverityBadge,
  shortSha,
  TrustBadge,
} from "@/components/skills/skill-badges";
import type {
  SkillIntelAgent,
  SkillIntelInspectResponse,
  SkillIntelInstallPlan,
  SkillTrustStatus,
} from "@/types";
import {
  AlertTriangle,
  CheckCircle2,
  FileCode2,
  Layers,
  Loader2,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";

interface SkillInspectorDrawerProps {
  skillId: string | null;
  agents: SkillIntelAgent[];
  onClose: () => void;
  onMutated: () => void;
}

export function SkillInspectorDrawer({
  skillId,
  agents,
  onClose,
  onMutated,
}: SkillInspectorDrawerProps) {
  const [detail, setDetail] = useState<SkillIntelInspectResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<{ tone: "ok" | "err"; text: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  // Trust review state
  const [reviewNotes, setReviewNotes] = useState("");
  const [selectedVersionSha, setSelectedVersionSha] = useState<string>("");

  // Install planner state
  const [selectedAgents, setSelectedAgents] = useState<string[]>(["forge"]);
  const [adoptExisting, setAdoptExisting] = useState(false);
  const [allowUnreviewed, setAllowUnreviewed] = useState(false);
  const [plans, setPlans] = useState<SkillIntelInstallPlan[] | null>(null);

  useEffect(() => {
    if (!skillId) return;
    let active = true;
    async function load() {
      setLoading(true);
      setError(null);
      setActionMsg(null);
      setPlans(null);
      try {
        const res = await api.inspectSkillIntelSkill(skillId!);
        if (!active) return;
        setDetail(res);
        setSelectedVersionSha(res.skill.latest_sha256 || res.versions[0]?.sha256 || "");
      } catch (e) {
        if (!active) return;
        setError(e instanceof Error ? e.message : "Failed to inspect skill.");
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [skillId]);

  if (!skillId) return null;

  async function refresh() {
    if (!skillId) return;
    const res = await api.inspectSkillIntelSkill(skillId);
    setDetail(res);
    setSelectedVersionSha(res.skill.latest_sha256 || res.versions[0]?.sha256 || "");
    onMutated();
  }

  async function handleScan() {
    if (!skillId) return;
    setBusy("scan");
    setActionMsg(null);
    try {
      const res = await api.scanSkillIntelSecurity({ skill_id: skillId });
      setActionMsg({
        tone: "ok",
        text: `Static scan complete: severity=${res.review.severity}, ${res.review.findings.length} finding(s).`,
      });
      await refresh();
    } catch (e) {
      setActionMsg({ tone: "err", text: e instanceof Error ? e.message : "Security scan failed." });
    } finally {
      setBusy(null);
    }
  }

  async function handleTrust(decision: Exclude<SkillTrustStatus, "stale_review">) {
    if (!skillId || !selectedVersionSha) return;
    setBusy(`trust-${decision}`);
    setActionMsg(null);
    try {
      await api.reviewSkillIntelTrust({
        skill_id: skillId,
        version_sha256: selectedVersionSha,
        decision,
        notes: reviewNotes.trim(),
      });
      setActionMsg({
        tone: "ok",
        text: `Recorded hash-bound trust decision '${decision}' for ${shortSha(selectedVersionSha)}.`,
      });
      setReviewNotes("");
      await refresh();
    } catch (e) {
      setActionMsg({ tone: "err", text: e instanceof Error ? e.message : "Failed to record trust decision." });
    } finally {
      setBusy(null);
    }
  }

  async function handlePlan() {
    if (!skillId || selectedAgents.length === 0) return;
    setBusy("plan");
    setActionMsg(null);
    try {
      const res = await api.planSkillIntelInstall({
        skill_id: skillId,
        agent_ids: selectedAgents,
        version_sha256: selectedVersionSha || undefined,
        adopt_existing: adoptExisting,
      });
      setPlans(res.plans);
    } catch (e) {
      setActionMsg({ tone: "err", text: e instanceof Error ? e.message : "Install planning failed." });
    } finally {
      setBusy(null);
    }
  }

  async function handleApply() {
    if (!skillId || selectedAgents.length === 0) return;
    setBusy("apply");
    setActionMsg(null);
    try {
      const res = await api.applySkillIntelInstall({
        skill_id: skillId,
        agent_ids: selectedAgents,
        version_sha256: selectedVersionSha || undefined,
        adopt_existing: adoptExisting,
        allow_unreviewed: allowUnreviewed,
      });
      const appliedCount = res.results.filter((r) => r.status === "applied").length;
      const blockedCount = res.results.filter((r) => r.status === "blocked").length;
      const messages = res.results
        .filter((r) => r.status !== "applied")
        .map((r) => `${r.agent_id}: ${r.message || r.conflict || r.status}`);
      setActionMsg({
        tone: blockedCount > 0 && appliedCount === 0 ? "err" : "ok",
        text:
          `Applied to ${appliedCount}/${res.results.length} agent(s).` +
          (messages.length ? ` Notes: ${messages.join(" | ")}` : ""),
      });
      setPlans(null);
      await refresh();
    } catch (e) {
      setActionMsg({ tone: "err", text: e instanceof Error ? e.message : "Install apply failed." });
    } finally {
      setBusy(null);
    }
  }

  function toggleAgent(agentId: string) {
    setSelectedAgents((prev) =>
      prev.includes(agentId) ? prev.filter((id) => id !== agentId) : [...prev, agentId]
    );
    setPlans(null);
  }

  const latestReview = detail?.security_reviews[0] || null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-[#06281f]/60 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-label={`Inspect skill ${skillId}`}
    >
      <div className="relative flex h-full w-full max-w-2xl flex-col border-l border-border-strong bg-surface shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-border px-6 py-4 bg-[var(--color-background)]">
          <div className="min-w-0">
            <div className="flex items-center gap-2.5 flex-wrap">
              <h2 className="text-lg font-semibold text-foreground truncate">
                {detail?.skill.name || skillId}
              </h2>
              {detail && <TrustBadge status={detail.skill.trust_status} />}
              {latestReview && <SeverityBadge severity={latestReview.severity} />}
            </div>
            <p className="mt-1 font-mono text-xs text-slate-400 truncate">
              {skillId} · {detail?.skill.category || "—"} · license: {detail?.skill.license || "unknown"}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close skill inspector"
            className="rounded-lg p-1.5 text-slate-400 hover:bg-surface-elevated hover:text-foreground transition cursor-pointer"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-6 py-5 space-y-6">
          {loading ? (
            <div className="flex items-center justify-center py-16 text-slate-400 gap-2 text-sm">
              <Loader2 className="h-4 w-4 animate-spin text-ember-hot" /> Loading skill details…
            </div>
          ) : error ? (
            <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
              {error}
            </div>
          ) : detail ? (
            <>
              {actionMsg && (
                <div
                  className={
                    actionMsg.tone === "ok"
                      ? "rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2.5 text-xs text-emerald-200"
                      : "rounded-lg border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200"
                  }
                >
                  {actionMsg.text}
                </div>
              )}

              {/* Provenance Summary */}
              <div className="rounded-lg border border-border bg-surface-elevated p-4 space-y-2">
                <p className="text-sm text-slate-200">
                  {detail.skill.description || "No description declared in SKILL.md."}
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-2 text-xs text-slate-400 font-mono">
                  <div>Source: <span className="text-slate-200">{detail.skill.source_type}</span></div>
                  <div>Latest SHA: <span className="text-slate-200">{shortSha(detail.skill.latest_sha256)}</span></div>
                  <div className="sm:col-span-2 truncate">
                    Origin: <span className="text-slate-300">{detail.skill.source_location || "unavailable"}</span>
                  </div>
                </div>
              </div>

              {/* Hash-bound Security & Trust Governance */}
              <div className="rounded-lg border border-border bg-surface-elevated p-4 space-y-3">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <h3 className="text-sm font-semibold text-foreground flex items-center gap-2">
                    <ShieldCheck className="h-4 w-4 text-ember-hot" />
                    Hash-Bound Security Review
                  </h3>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={handleScan}
                    disabled={busy !== null}
                  >
                    {busy === "scan" && <Loader2 className="h-3.5 w-3.5 animate-spin mr-1.5" />}
                    Run Static Scan
                  </Button>
                </div>

                {detail.versions.length > 0 && (
                  <div className="space-y-2">
                    <label className="block text-xs text-slate-400">
                      Target Immutable Version
                      <select
                        value={selectedVersionSha}
                        onChange={(e) => {
                          setSelectedVersionSha(e.target.value);
                          setPlans(null);
                        }}
                        className="mt-1 w-full rounded-lg border border-border bg-background px-3 py-2 text-xs font-mono text-slate-200"
                      >
                        {detail.versions.map((v) => (
                          <option key={v.version_id} value={v.sha256}>
                            rev {v.revision} · {v.declared_version || "unversioned"} · {shortSha(v.sha256)} ({v.file_count} files, {formatBytes(v.total_bytes)})
                          </option>
                        ))}
                      </select>
                    </label>
                    <input
                      type="text"
                      value={reviewNotes}
                      onChange={(e) => setReviewNotes(e.target.value)}
                      placeholder="Optional reviewer note (bound to exact SHA-256)…"
                      className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs text-slate-200 placeholder:text-slate-500"
                    />
                    <div className="flex flex-wrap gap-2">
                      <Button
                        size="sm"
                        onClick={() => handleTrust("reviewed")}
                        disabled={busy !== null || !selectedVersionSha}
                        className="bg-emerald-600 hover:bg-emerald-500 text-white"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5 mr-1.5" />
                        Approve Reviewed
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => handleTrust("rejected")}
                        disabled={busy !== null || !selectedVersionSha}
                        className="border-rose-500/40 text-rose-300 hover:bg-rose-500/15"
                      >
                        Reject
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => handleTrust("blocked")}
                        disabled={busy !== null || !selectedVersionSha}
                        className="border-rose-600/50 text-rose-200 hover:bg-rose-600/20"
                      >
                        <ShieldAlert className="h-3.5 w-3.5 mr-1.5" />
                        Block
                      </Button>
                    </div>
                  </div>
                )}

                {latestReview && latestReview.findings.length > 0 && (
                  <div className="pt-2 space-y-1.5 border-t border-border/70">
                    <div className="text-xs font-medium text-slate-300">
                      Latest Static Findings ({latestReview.findings.length})
                    </div>
                    <ul className="space-y-1.5 max-h-44 overflow-y-auto">
                      {latestReview.findings.map((f, idx) => (
                        <li
                          key={`${f.code}-${idx}`}
                          className="rounded-lg border border-border/80 bg-background/70 px-3 py-2 text-xs flex items-start gap-2"
                        >
                          <SeverityBadge severity={f.severity} className="shrink-0 mt-0.5" />
                          <div className="min-w-0">
                            <div className="text-slate-200">{f.message}</div>
                            {(f.path || f.line) && (
                              <div className="font-mono text-[11px] text-slate-400">
                                {f.path}{f.line ? `:${f.line}` : ""}
                              </div>
                            )}
                          </div>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>

              {/* Multi-Agent Distribution Planner */}
              <div className="rounded-lg border border-border bg-surface-elevated p-4 space-y-3">
                <h3 className="text-sm font-semibold text-foreground flex items-center gap-2">
                  <Layers className="h-4 w-4 text-iris-bright" />
                  Distribute to Agent Environments (Dry-Run First)
                </h3>
                <div className="flex flex-wrap gap-2">
                  {agents.map((ag) => {
                    const active = selectedAgents.includes(ag.agent_id);
                    return (
                      <button
                        key={ag.agent_id}
                        type="button"
                        onClick={() => toggleAgent(ag.agent_id)}
                        className={
                          active
                            ? "rounded-lg border border-ember/50 bg-ember/15 px-3 py-1.5 text-xs font-medium text-foreground cursor-pointer"
                            : "rounded-lg border border-border bg-background px-3 py-1.5 text-xs text-slate-400 hover:text-slate-200 cursor-pointer"
                        }
                      >
                        {ag.display_name}
                      </button>
                    );
                  })}
                </div>
                <div className="flex flex-wrap gap-4 text-xs text-slate-300">
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={adoptExisting}
                      onChange={(e) => {
                        setAdoptExisting(e.target.checked);
                        setPlans(null);
                      }}
                      className="rounded border-border bg-background accent-ember"
                    />
                    Explicitly adopt unmanaged copies (creates backup first)
                  </label>
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={allowUnreviewed}
                      onChange={(e) => setAllowUnreviewed(e.target.checked)}
                      className="rounded border-border bg-background accent-ember"
                    />
                    Allow unreviewed install
                  </label>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={handlePlan}
                    disabled={busy !== null || selectedAgents.length === 0}
                  >
                    {busy === "plan" && <Loader2 className="h-3.5 w-3.5 animate-spin mr-1.5" />}
                    Preview Plan (Dry-Run)
                  </Button>
                  {plans && (
                    <Button
                      size="sm"
                      onClick={handleApply}
                      disabled={busy !== null}
                      className="bg-primary hover:bg-primary-hover text-on-primary"
                    >
                      {busy === "apply" && <Loader2 className="h-3.5 w-3.5 animate-spin mr-1.5" />}
                      Confirm & Apply Plan
                    </Button>
                  )}
                </div>

                {plans && (
                  <div className="space-y-2 pt-2 border-t border-border/70">
                    {plans.map((p) => (
                      <div
                        key={p.agent_id}
                        className="rounded-lg border border-border bg-background/80 p-3 text-xs space-y-1"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-foreground">{p.agent_id}</span>
                          <span className="font-mono text-[11px] text-slate-300">
                            action: {p.action}{p.conflict ? ` (${p.conflict})` : ""}
                          </span>
                        </div>
                        <div className="font-mono text-[11px] text-slate-400 break-all">
                          {p.destination_path}
                        </div>
                        {p.intended_changes.map((c, idx) => (
                          <div key={idx} className="text-slate-300">• {c}</div>
                        ))}
                        {p.warnings.map((w, idx) => (
                          <div key={idx} className="text-amber-300 flex items-center gap-1.5">
                            <AlertTriangle className="h-3.5 w-3.5 shrink-0" /> {w}
                          </div>
                        ))}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Active Installations */}
              {detail.installations.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-sm font-semibold text-foreground">
                    Active Installations ({detail.installations.length})
                  </h3>
                  <div className="space-y-1.5">
                    {detail.installations.map((inst) => (
                      <div
                        key={inst.installation_id}
                        className="rounded-lg border border-border bg-surface-elevated px-3.5 py-2.5 text-xs flex items-center justify-between gap-3 flex-wrap"
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="font-semibold text-foreground">{inst.agent_id}</span>
                            <OwnershipBadge ownership={inst.ownership} />
                            <span className="font-mono text-slate-400">{shortSha(inst.installed_sha256)}</span>
                          </div>
                          <div className="font-mono text-[11px] text-slate-400 truncate mt-0.5">
                            {inst.destination_path}
                          </div>
                        </div>
                        <span className={inst.verified ? "text-emerald-400" : "text-amber-300"}>
                          {inst.verified ? "Verified" : inst.status}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* SKILL.md Preview */}
              {detail.skill_md_preview && (
                <div className="space-y-2">
                  <h3 className="text-sm font-semibold text-foreground flex items-center gap-2">
                    <FileCode2 className="h-4 w-4 text-slate-400" />
                    SKILL.md Preview (Read-Only)
                  </h3>
                  <pre className="max-h-72 overflow-auto rounded-lg border border-border bg-[var(--color-background)] p-4 font-mono text-xs text-slate-300 whitespace-pre-wrap">
                    {detail.skill_md_preview}
                  </pre>
                </div>
              )}
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
