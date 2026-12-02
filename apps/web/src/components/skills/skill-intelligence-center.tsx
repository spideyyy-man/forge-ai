"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { useDeviceStore } from "@/stores/device-store";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import {
  OutcomeBadge,
  OwnershipBadge,
  SeverityBadge,
  shortSha,
  TrustBadge,
} from "@/components/skills/skill-badges";
import { SkillInspectorDrawer } from "@/components/skills/skill-inspector-drawer";
import type {
  SkillIntelAgent,
  SkillIntelCollection,
  SkillIntelDivergenceSummary,
  SkillIntelEvaluation,
  SkillIntelInstallation,
  SkillIntelInstallPlan,
  SkillIntelOverview,
  SkillIntelRecommendation,
  SkillIntelSearchResult,
  SkillIntelSecurityReview,
  SkillIntelSkill,
  SkillIntelUpdateCheck,
} from "@/types";
import {
  Activity,
  AlertTriangle,
  Archive,
  Blocks,
  CheckCircle2,
  Compass,
  FlaskConical,
  FolderArchive,
  GitBranch,
  HardDrive,
  Layers,
  Loader2,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldCheck,
  Sparkles,
  Upload,
} from "lucide-react";

type SectionTab =
  | "overview"
  | "discover"
  | "library"
  | "distribution"
  | "security"
  | "updates"
  | "evaluations";

const TABS: Array<{ id: SectionTab; label: string; icon: React.ComponentType<{ className?: string }> }> = [
  { id: "overview", label: "Overview", icon: Activity },
  { id: "discover", label: "Discover", icon: Compass },
  { id: "library", label: "Global Library", icon: Blocks },
  { id: "distribution", label: "Agent Distribution", icon: Layers },
  { id: "security", label: "Security Center", icon: ShieldCheck },
  { id: "updates", label: "Updates", icon: RefreshCw },
  { id: "evaluations", label: "Evaluations", icon: FlaskConical },
];

export function SkillIntelligenceCenter() {
  const projects = useDeviceStore((s) => s.projects);

  const [tab, setTab] = useState<SectionTab>("overview");
  const [inspectSkillId, setInspectSkillId] = useState<string | null>(null);

  // Core loaded datasets
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ tone: "ok" | "err"; text: string } | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);

  const [overview, setOverview] = useState<SkillIntelOverview | null>(null);
  const [skills, setSkills] = useState<SkillIntelSkill[]>([]);
  const [agents, setAgents] = useState<SkillIntelAgent[]>([]);
  const [installations, setInstallations] = useState<SkillIntelInstallation[]>([]);
  const [divergenceSummary, setDivergenceSummary] = useState<SkillIntelDivergenceSummary | null>(null);
  const [divergentList, setDivergentList] = useState<
    Array<{
      skill_id: string;
      copy_count: number;
      unique_hashes: number;
      recommendation: string;
    }>
  >([]);
  const [securityReports, setSecurityReports] = useState<SkillIntelSecurityReview[]>([]);
  const [updates, setUpdates] = useState<SkillIntelUpdateCheck[]>([]);
  const [staleReviews, setStaleReviews] = useState<
    Array<{ skill_id: string; name: string; trust_status: string }>
  >([]);
  const [evaluations, setEvaluations] = useState<SkillIntelEvaluation[]>([]);
  const [fixtures, setFixtures] = useState<Array<{ fixture_name: string; case_count: number; mode?: string }>>([]);
  const [collections, setCollections] = useState<SkillIntelCollection[]>([]);

  // Global Library filters
  const [libSearch, setLibSearch] = useState("");
  const [libCategory, setLibCategory] = useState("all");
  const [libTrust, setLibTrust] = useState("all");
  const [libAgent, setLibAgent] = useState("all");

  // Discover state
  const [discQuery, setDiscQuery] = useState("");
  const [discIncludeRemote, setDiscIncludeRemote] = useState(true);
  const [discResults, setDiscResults] = useState<SkillIntelSearchResult[]>([]);
  const [discSourcesMeta, setDiscSourcesMeta] = useState<
    Record<string, { ok: boolean; count: number; cached?: boolean; error?: string | null }>
  >({});
  const [importType, setImportType] = useState<"local" | "git">("local");
  const [importLocation, setImportLocation] = useState("");
  const [importSkillId, setImportSkillId] = useState("");
  const [zipFile, setZipFile] = useState<File | null>(null);

  // Recommender state
  const [recProjectId, setRecProjectId] = useState("");
  const [recTask, setRecTask] = useState("");
  const [recLanguages, setRecLanguages] = useState("typescript, python");
  const [recFrameworks, setRecFrameworks] = useState("react, nextjs, fastapi");
  const [recTargetAgent, setRecTargetAgent] = useState("forge");
  const [recResults, setRecResults] = useState<SkillIntelRecommendation[]>([]);
  const [recSummary, setRecSummary] = useState<string | null>(null);

  // Distribution sync & rollback confirmation
  const [syncDryPlans, setSyncDryPlans] = useState<SkillIntelInstallPlan[] | null>(null);
  const [confirmRollbackId, setConfirmRollbackId] = useState<string | null>(null);
  const [distAgentFilter, setDistAgentFilter] = useState("all");
  const [distOwnershipFilter, setDistOwnershipFilter] = useState("all");

  // Security filter
  const [secSeverityFilter, setSecSeverityFilter] = useState("all");

  // Evaluation runner form
  const [evalSkillId, setEvalSkillId] = useState("");
  const [evalFixture, setEvalFixture] = useState("");
  const [evalAltSkillId, setEvalAltSkillId] = useState("");
  const [evalCustomPrompt, setEvalCustomPrompt] = useState("");
  const [evalMode, setEvalMode] = useState<"deterministic_static" | "live_ollama">("deterministic_static");
  const [evalLiveModel, setEvalLiveModel] = useState("qwen3:4b-instruct-2507-q4_K_M");
  const [selectedEvalId, setSelectedEvalId] = useState<string | null>(null);

  const loadAll = useCallback(async (showSpinner = false) => {
    if (showSpinner) {
      setLoading(true);
    }
    setLoadError(null);
    try {
      const [ov, sk, ag, inst, sec, upd, ev, fix, cols] = await Promise.all([
        api.getSkillIntelOverview(),
        api.listSkillIntelSkills({ limit: 500 }),
        api.listSkillIntelAgents(),
        api.listSkillIntelInstallations(),
        api.listSkillIntelSecurityReports(),
        api.listSkillIntelUpdates(false),
        api.listSkillIntelEvaluations(),
        api.listSkillIntelEvaluationFixtures(),
        api.listSkillIntelCollections(),
      ]);
      setOverview(ov);
      setSkills(sk.skills);
      setAgents(ag.agents);
      setInstallations(inst.installations);
      setDivergenceSummary(inst.duplicates);
      setDivergentList(inst.duplicates.divergent || []);
      setSecurityReports(sec.reports);
      setUpdates(upd.updates);
      setStaleReviews(upd.ecosystem_health.stale_reviews || []);
      setEvaluations(ev.evaluations);
      setFixtures(fix.fixtures);
      setCollections(cols.collections);
      if (sk.skills.length > 0) {
        setEvalSkillId((prev) => prev || sk.skills[0].skill_id);
      }
      if (ev.evaluations.length > 0) {
        setSelectedEvalId((prev) => prev || ev.evaluations[0].evaluation_id);
      }
    } catch (e) {
      setLoadError(
        e instanceof Error
          ? e.message
          : "Unable to load Skill Intelligence data. Ensure the Forge API backend is running."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    async function init() {
      try {
        const [ov, sk, ag, inst, sec, upd, ev, fix, cols] = await Promise.all([
          api.getSkillIntelOverview(),
          api.listSkillIntelSkills({ limit: 500 }),
          api.listSkillIntelAgents(),
          api.listSkillIntelInstallations(),
          api.listSkillIntelSecurityReports(),
          api.listSkillIntelUpdates(false),
          api.listSkillIntelEvaluations(),
          api.listSkillIntelEvaluationFixtures(),
          api.listSkillIntelCollections(),
        ]);
        if (!active) return;
        setOverview(ov);
        setSkills(sk.skills);
        setAgents(ag.agents);
        setInstallations(inst.installations);
        setDivergenceSummary(inst.duplicates);
        setDivergentList(inst.duplicates.divergent || []);
        setSecurityReports(sec.reports);
        setUpdates(upd.updates);
        setStaleReviews(upd.ecosystem_health.stale_reviews || []);
        setEvaluations(ev.evaluations);
        setFixtures(fix.fixtures);
        setCollections(cols.collections);
        if (sk.skills.length > 0) {
          setEvalSkillId((prev) => prev || sk.skills[0].skill_id);
        }
        if (ev.evaluations.length > 0) {
          setSelectedEvalId((prev) => prev || ev.evaluations[0].evaluation_id);
        }
      } catch (e) {
        if (!active) return;
        setLoadError(
          e instanceof Error
            ? e.message
            : "Unable to load Skill Intelligence data. Ensure the Forge API backend is running."
        );
      } finally {
        if (active) setLoading(false);
      }
    }
    void init();
    return () => {
      active = false;
    };
  }, []);

  // Derived filtered lists
  const categories = useMemo(() => {
    const set = new Set(skills.map((s) => s.category).filter(Boolean));
    return ["all", ...Array.from(set).sort()];
  }, [skills]);

  const filteredSkills = useMemo(() => {
    const q = libSearch.trim().toLowerCase();
    return skills.filter((s) => {
      if (libCategory !== "all" && s.category !== libCategory) return false;
      if (libTrust !== "all" && s.trust_status !== libTrust) return false;
      if (libAgent !== "all" && !(s.installations || []).some((i) => i.agent_id === libAgent)) {
        return false;
      }
      if (q) {
        const hay = `${s.skill_id} ${s.name} ${s.description} ${s.category}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [skills, libSearch, libCategory, libTrust, libAgent]);

  const filteredInstallations = useMemo(() => {
    return installations.filter((i) => {
      if (distAgentFilter !== "all" && i.agent_id !== distAgentFilter) return false;
      if (distOwnershipFilter !== "all" && i.ownership !== distOwnershipFilter) return false;
      return true;
    });
  }, [installations, distAgentFilter, distOwnershipFilter]);

  const filteredReports = useMemo(() => {
    if (secSeverityFilter === "all") return securityReports;
    return securityReports.filter((r) => r.severity === secSeverityFilter);
  }, [securityReports, secSeverityFilter]);

  const selectedEval = useMemo(
    () => evaluations.find((e) => e.evaluation_id === selectedEvalId) || evaluations[0] || null,
    [evaluations, selectedEvalId]
  );

  // Actions
  async function handleDiscoverLocal() {
    setBusyAction("discover-local");
    setBanner(null);
    try {
      const res = await api.discoverSkillIntelLocal({
        materialize_vault: false,
        run_security_scan: false,
      });
      setBanner({
        tone: "ok",
        text: `Local discovery complete: indexed ${res.installations_indexed} installation(s) across ${res.agents.length} agent(s), ${res.duplicates.divergent_count} divergent.`,
      });
      await loadAll();
    } catch (e) {
      setBanner({ tone: "err", text: e instanceof Error ? e.message : "Local discovery failed." });
    } finally {
      setBusyAction(null);
    }
  }

  async function handleCheckUpdates() {
    setBusyAction("check-updates");
    setBanner(null);
    try {
      const res = await api.checkSkillIntelUpdates();
      setBanner({
        tone: "ok",
        text: `Checked ${res.checked} skill(s): ${res.updates_available} update(s) available.`,
      });
      await loadAll();
    } catch (e) {
      setBanner({ tone: "err", text: e instanceof Error ? e.message : "Update check failed." });
    } finally {
      setBusyAction(null);
    }
  }

  async function handleVerifyAll() {
    setBusyAction("verify-all");
    setBanner(null);
    try {
      const res = await api.verifySkillIntelInstallations();
      const okCount = res.results.filter((r) => r.verified).length;
      setBanner({
        tone: okCount === res.total ? "ok" : "err",
        text: `Verified ${okCount}/${res.total} installation(s).`,
      });
      await loadAll();
    } catch (e) {
      setBanner({ tone: "err", text: e instanceof Error ? e.message : "Verification failed." });
    } finally {
      setBusyAction(null);
    }
  }

  async function handleCreateBackup() {
    setBusyAction("backup");
    setBanner(null);
    try {
      const res = await api.createSkillIntelBackup("forge-web");
      setBanner({
        tone: "ok",
        text: `Backup archived ${res.files_archived} file(s) to ${res.backup_path}.`,
      });
      await loadAll();
    } catch (e) {
      setBanner({ tone: "err", text: e instanceof Error ? e.message : "Backup failed." });
    } finally {
      setBusyAction(null);
    }
  }

  async function handleSearchDiscovery(e: React.FormEvent) {
    e.preventDefault();
    setBusyAction("search-disc");
    setBanner(null);
    try {
      const sources: Array<"local" | "skills_sh"> = discIncludeRemote
        ? ["local", "skills_sh"]
        : ["local"];
      const res = await api.searchSkillIntelDiscovery({
        query: discQuery,
        sources,
        use_cache: true,
      });
      setDiscResults(res.results);
      setDiscSourcesMeta(res.sources);
    } catch (err) {
      setBanner({ tone: "err", text: err instanceof Error ? err.message : "Search failed." });
    } finally {
      setBusyAction(null);
    }
  }

  async function handleImportSource(e: React.FormEvent) {
    e.preventDefault();
    if (!importLocation.trim()) return;
    setBusyAction("import-source");
    setBanner(null);
    try {
      await api.importSkillIntelSource({
        source_type: importType,
        source_location: importLocation.trim(),
        skill_id: importSkillId.trim() || undefined,
      });
      setBanner({ tone: "ok", text: `Imported skill from ${importType}: ${importLocation.trim()}` });
      setImportLocation("");
      setImportSkillId("");
      await loadAll();
    } catch (err) {
      setBanner({ tone: "err", text: err instanceof Error ? err.message : "Import failed." });
    } finally {
      setBusyAction(null);
    }
  }

  async function handleImportZip(e: React.FormEvent) {
    e.preventDefault();
    if (!zipFile) return;
    setBusyAction("import-zip");
    setBanner(null);
    try {
      await api.importSkillIntelZip(zipFile, importSkillId.trim() || undefined);
      setBanner({ tone: "ok", text: `Imported ZIP package '${zipFile.name}' into canonical vault.` });
      setZipFile(null);
      setImportSkillId("");
      await loadAll();
    } catch (err) {
      setBanner({ tone: "err", text: err instanceof Error ? err.message : "ZIP import failed." });
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRecommend(e: React.FormEvent) {
    e.preventDefault();
    setBusyAction("recommend");
    setBanner(null);
    try {
      const langs = recLanguages
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const fws = recFrameworks
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const res = await api.generateSkillIntelRecommendations({
        project_id: recProjectId || undefined,
        languages: langs,
        frameworks: fws,
        task_text: recTask.trim(),
        target_agent: recTargetAgent || undefined,
        limit: 15,
      });
      setRecResults(res.recommendations);
      setRecSummary(res.summary);
    } catch (err) {
      setBanner({ tone: "err", text: err instanceof Error ? err.message : "Recommendation failed." });
    } finally {
      setBusyAction(null);
    }
  }

  async function handleSync(dryRun: boolean) {
    setBusyAction(dryRun ? "sync-dry" : "sync-apply");
    setBanner(null);
    try {
      const res = await api.syncSkillIntelInstallations({ dry_run: dryRun });
      if (dryRun) {
        setSyncDryPlans(res.plans);
        setBanner({
          tone: "ok",
          text: `Dry-run checked ${res.checked_installations} managed installation(s): ${res.plans.length} pending update plan(s).`,
        });
      } else {
        setSyncDryPlans(null);
        setBanner({
          tone: "ok",
          text: `Sync complete: processed ${res.applied.length} managed installation plan(s). Unmanaged copies untouched.`,
        });
        await loadAll();
      }
    } catch (err) {
      setBanner({ tone: "err", text: err instanceof Error ? err.message : "Sync failed." });
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRollback(installationId: string) {
    setBusyAction(`rb-${installationId}`);
    setBanner(null);
    try {
      const res = await api.rollbackSkillIntelInstallation(installationId);
      setBanner({ tone: res.ok ? "ok" : "err", text: res.message });
      setConfirmRollbackId(null);
      await loadAll();
    } catch (err) {
      setBanner({ tone: "err", text: err instanceof Error ? err.message : "Rollback failed." });
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRunEvaluation(e: React.FormEvent) {
    e.preventDefault();
    if (!evalSkillId) return;
    setBusyAction("run-eval");
    setBanner(null);
    try {
      const res = await api.runSkillIntelEvaluation({
        skill_id: evalSkillId,
        fixture_name: evalFixture || (evalMode === "live_ollama" ? "live_python_safety" : undefined),
        alternative_skill_id: evalMode === "deterministic_static" ? evalAltSkillId || undefined : undefined,
        custom_prompts: evalMode === "deterministic_static" && evalCustomPrompt.trim() ? [evalCustomPrompt.trim()] : [],
        mode: evalMode,
        model: evalMode === "live_ollama" ? evalLiveModel.trim() || undefined : undefined,
      });
      setSelectedEvalId(res.evaluation.evaluation_id);
      setBanner({
        tone: "ok",
        text: `Evaluation '${res.evaluation.evaluation_id}' completed on ${res.evaluation.fixture_name} (n=${res.evaluation.sample_size}).`,
      });
      await loadAll();
    } catch (err) {
      setBanner({ tone: "err", text: err instanceof Error ? err.message : "Evaluation failed." });
    } finally {
      setBusyAction(null);
    }
  }

  return (
    <div className="mx-auto max-w-7xl px-4 sm:px-6 py-6 space-y-6">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-2 rounded-full border border-ember/30 bg-ember/10 px-3 py-1 text-xs font-medium text-ember-hot mb-2">
            <Blocks className="h-3.5 w-3.5" />
            Global Skill Intelligence Ecosystem
          </div>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-white">
            Skill Intelligence Control Center
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Discover, inspect, version, verify, evaluate, and distribute AI-agent skills across Claude Code, Antigravity, Gemini CLI, Codex, and Forge AI.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="secondary"
            onClick={handleDiscoverLocal}
            disabled={busyAction !== null}
          >
            {busyAction === "discover-local" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin mr-1.5" />
            ) : (
              <Compass className="h-3.5 w-3.5 mr-1.5" />
            )}
            Discover Local Agents
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={handleCheckUpdates}
            disabled={busyAction !== null}
          >
            {busyAction === "check-updates" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin mr-1.5" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5 mr-1.5" />
            )}
            Check Updates
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={handleCreateBackup}
            disabled={busyAction !== null}
          >
            {busyAction === "backup" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin mr-1.5" />
            ) : (
              <Archive className="h-3.5 w-3.5 mr-1.5" />
            )}
            Backup Registry
          </Button>
        </div>
      </div>

      {/* Status Banner */}
      {banner && (
        <div
          role="status"
          className={cn(
            "rounded-xl border px-4 py-3 text-sm flex items-center justify-between gap-3",
            banner.tone === "ok"
              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-200"
              : "border-rose-500/35 bg-rose-500/10 text-rose-200"
          )}
        >
          <span>{banner.text}</span>
          <button
            type="button"
            onClick={() => setBanner(null)}
            className="text-xs underline opacity-80 hover:opacity-100 cursor-pointer"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Section Tabs */}
      <div
        role="tablist"
        aria-label="Skill Intelligence sections"
        className="flex flex-wrap gap-1.5 border-b border-border pb-3"
      >
        {TABS.map((t) => {
          const Icon = t.icon;
          const active = tab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setTab(t.id)}
              className={cn(
                "inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs sm:text-sm font-medium transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60",
                active
                  ? "bg-ember/15 text-white border border-ember/35"
                  : "text-slate-400 hover:text-slate-100 hover:bg-surface-elevated border border-transparent"
              )}
            >
              <Icon className={cn("h-4 w-4", active ? "text-ember-hot" : "text-slate-400")} />
              {t.label}
            </button>
          );
        })}
      </div>

      {/* Global Loading / Error State */}
      {loading ? (
        <Card className="border-border bg-surface">
          <CardContent className="py-16 flex items-center justify-center gap-2.5 text-sm text-slate-400">
            <Loader2 className="h-5 w-5 animate-spin text-ember-hot" />
            Loading Global Skill Intelligence registry…
          </CardContent>
        </Card>
      ) : loadError ? (
        <Card className="border-rose-500/35 bg-rose-500/10">
          <CardContent className="py-8 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="space-y-1">
              <div className="text-sm font-semibold text-rose-200 flex items-center gap-2">
                <AlertTriangle className="h-4 w-4" />
                Could not reach Skill Intelligence API
              </div>
              <p className="text-xs text-rose-200/80">{loadError}</p>
            </div>
            <Button size="sm" variant="secondary" onClick={() => void loadAll()}>
              Retry
            </Button>
          </CardContent>
        </Card>
      ) : (
        <>
          {/* ── 1. OVERVIEW ─────────────────────────────────────────────── */}
          {tab === "overview" && overview && (
            <div className="space-y-6">
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
                <Card className="border-border bg-surface">
                  <CardContent className="pt-5">
                    <div className="text-xs text-slate-400">Canonical Skills</div>
                    <div className="mt-1 text-2xl font-bold text-white">{overview.total_skills}</div>
                    <div className="mt-1 text-xs text-slate-400 font-mono">
                      {overview.total_versions} immutable version(s)
                    </div>
                  </CardContent>
                </Card>
                <Card className="border-border bg-surface">
                  <CardContent className="pt-5">
                    <div className="text-xs text-slate-400">Agents Detected</div>
                    <div className="mt-1 text-2xl font-bold text-white">
                      {overview.agents_detected} / {overview.agents_total}
                    </div>
                    <div className="mt-1 text-xs text-slate-400">
                      {overview.total_installations} active installation(s)
                    </div>
                  </CardContent>
                </Card>
                <Card className="border-border bg-surface">
                  <CardContent className="pt-5">
                    <div className="text-xs text-slate-400">Reviewed / Stale / Blocked</div>
                    <div className="mt-1 text-2xl font-bold text-emerald-400">
                      {overview.trust_breakdown.reviewed}
                      <span className="text-slate-500 text-base font-normal mx-1">/</span>
                      <span className="text-amber-300">{overview.trust_breakdown.stale_review}</span>
                      <span className="text-slate-500 text-base font-normal mx-1">/</span>
                      <span className="text-rose-400">{overview.trust_breakdown.blocked + overview.trust_breakdown.rejected}</span>
                    </div>
                    <div className="mt-1 text-xs text-slate-400">
                      {overview.trust_breakdown.unreviewed} unreviewed
                    </div>
                  </CardContent>
                </Card>
                <Card className="border-border bg-surface">
                  <CardContent className="pt-5">
                    <div className="text-xs text-slate-400">Ecosystem Signals</div>
                    <div className="mt-1 text-2xl font-bold text-white">
                      {overview.updates_available} updates
                    </div>
                    <div className="mt-1 text-xs text-slate-400">
                      {overview.agent_divergent_skills ?? overview.divergent_skills} agent divergent ·{" "}
                      {overview.cross_root_divergent_skills ?? overview.multi_version_skills ?? 0} cross-root divergent ·{" "}
                      {overview.evaluations_count} eval(s)
                    </div>
                  </CardContent>
                </Card>
              </div>

              {/* Ownership & Curated Collections */}
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
                <Card className="border-border bg-surface lg:col-span-1">
                  <CardHeader>
                    <CardTitle className="text-sm text-white">Installation Ownership</CardTitle>
                    <CardDescription className="text-xs">
                      Unmanaged copies are never modified without explicit adoption.
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3 text-xs">
                    <div className="flex items-center justify-between">
                      <OwnershipBadge ownership="managed" />
                      <span className="font-mono text-sm text-white">{overview.ownership_breakdown.managed}</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <OwnershipBadge ownership="adopted" />
                      <span className="font-mono text-sm text-white">{overview.ownership_breakdown.adopted}</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <OwnershipBadge ownership="unmanaged" />
                      <span className="font-mono text-sm text-white">{overview.ownership_breakdown.unmanaged}</span>
                    </div>
                    <div className="pt-3 border-t border-border font-mono text-[11px] text-slate-400 break-all">
                      Home: {overview.home}
                    </div>
                  </CardContent>
                </Card>

                <Card className="border-border bg-surface lg:col-span-2">
                  <CardHeader>
                    <CardTitle className="text-sm text-white">
                      Curated Skill Collections ({collections.length})
                    </CardTitle>
                    <CardDescription className="text-xs">
                      Reusable engineering bundles across stacks and domains.
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    {collections.map((col) => (
                      <div
                        key={col.collection_id}
                        className="rounded-lg border border-border bg-surface-elevated p-3 space-y-1"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-semibold text-white">{col.name}</span>
                          <span className="font-mono text-[11px] text-slate-400">
                            {col.skill_ids.length} skill(s)
                          </span>
                        </div>
                        <p className="text-[11px] text-slate-400 line-clamp-2">{col.description}</p>
                      </div>
                    ))}
                  </CardContent>
                </Card>
              </div>

              {/* Recent Operation Log */}
              <Card className="border-border bg-surface">
                <CardHeader>
                  <CardTitle className="text-sm text-white">Recent Operation Audit Log</CardTitle>
                </CardHeader>
                <CardContent>
                  {overview.recent_operations.length === 0 ? (
                    <p className="text-xs text-slate-400">
                      No operations recorded yet. Click &ldquo;Discover Local Agents&rdquo; or import a skill to begin.
                    </p>
                  ) : (
                    <div className="divide-y divide-border/70">
                      {overview.recent_operations.map((op) => (
                        <div key={op.log_id} className="py-2.5 flex items-center justify-between gap-4 text-xs">
                          <div className="min-w-0">
                            <span className="font-mono text-ember-hot mr-2">{op.operation}</span>
                            <span className="text-slate-200">{op.summary}</span>
                          </div>
                          <span className="font-mono text-[11px] text-slate-500 shrink-0">
                            {op.status} · {op.created_at.slice(0, 19).replace("T", " ")}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </CardContent>
              </Card>
            </div>
          )}

          {/* ── 2. DISCOVER ─────────────────────────────────────────────── */}
          {tab === "discover" && (
            <div className="space-y-6">
              {/* Search Local + skills.sh */}
              <Card className="border-border bg-surface">
                <CardHeader>
                  <CardTitle className="text-base text-white flex items-center gap-2">
                    <Search className="h-4 w-4 text-ember-hot" />
                    Multi-Source Skill Discovery
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Search your canonical library and optionally query remote skills.sh (cached, bounded timeout, never auto-installs).
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <form onSubmit={handleSearchDiscovery} className="flex flex-col sm:flex-row gap-2.5">
                    <input
                      type="text"
                      value={discQuery}
                      onChange={(e) => setDiscQuery(e.target.value)}
                      placeholder="Search skills (e.g. react, fastapi, playwright, security)…"
                      className="flex-1 rounded-lg border border-border bg-background px-3.5 py-2 text-sm text-white placeholder:text-slate-500 focus:border-ember/60 focus:outline-none"
                    />
                    <label className="inline-flex items-center gap-2 text-xs text-slate-300 px-2">
                      <input
                        type="checkbox"
                        checked={discIncludeRemote}
                        onChange={(e) => setDiscIncludeRemote(e.target.checked)}
                        className="accent-ember"
                      />
                      Include skills.sh
                    </label>
                    <Button type="submit" disabled={busyAction !== null} className="bg-ember hover:bg-ember-hot text-white">
                      {busyAction === "search-disc" && <Loader2 className="h-3.5 w-3.5 animate-spin mr-1.5" />}
                      Search
                    </Button>
                  </form>

                  {Object.keys(discSourcesMeta).length > 0 && (
                    <div className="flex flex-wrap gap-2 text-xs">
                      {Object.entries(discSourcesMeta).map(([src, info]) => (
                        <span
                          key={src}
                          className={cn(
                            "rounded-full border px-2.5 py-0.5 font-mono",
                            info.ok
                              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                              : "border-amber-500/30 bg-amber-500/10 text-amber-300"
                          )}
                        >
                          {src}: {info.count} hit(s){info.cached ? " (cached)" : ""}
                          {info.error ? ` — ${info.error}` : ""}
                        </span>
                      ))}
                    </div>
                  )}

                  {discResults.length > 0 && (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      {discResults.map((item, idx) => (
                        <div
                          key={`${item.source_type}-${item.skill_id}-${idx}`}
                          className="rounded-xl border border-border bg-surface-elevated p-4 flex flex-col justify-between gap-2"
                        >
                          <div className="space-y-1">
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-sm font-semibold text-white truncate">{item.name}</span>
                              <TrustBadge status={item.trust_status} />
                            </div>
                            <p className="text-xs text-slate-400 line-clamp-2">
                              {item.description || item.package_ref || item.source_location}
                            </p>
                          </div>
                          <div className="flex items-center justify-between pt-2 border-t border-border/60 text-[11px] font-mono text-slate-400">
                            <span>{item.source_type} {item.installs_hint ? `· ${item.installs_hint} installs` : ""}</span>
                            {item.source_type === "local" || item.installed_locally ? (
                              <button
                                type="button"
                                onClick={() => setInspectSkillId(item.skill_id)}
                                className="text-ember-hot hover:underline cursor-pointer"
                              >
                                Inspect
                              </button>
                            ) : item.repository ? (
                              <button
                                type="button"
                                onClick={() => {
                                  setImportType("git");
                                  setImportLocation(item.repository || "");
                                }}
                                className="text-iris-bright hover:underline cursor-pointer"
                              >
                                Prefill Git Import
                              </button>
                            ) : null}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </CardContent>
              </Card>

              {/* Import & Project-Aware Recommender */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <Card className="border-border bg-surface">
                  <CardHeader>
                    <CardTitle className="text-sm text-white flex items-center gap-2">
                      <Upload className="h-4 w-4 text-ember-hot" />
                      Import into Immutable Canonical Vault
                    </CardTitle>
                    <CardDescription className="text-xs">
                      Imports from local directory, Git repository, or validated ZIP archive. Static security scan runs automatically; scripts are never executed.
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    <form onSubmit={handleImportSource} className="space-y-2.5">
                      <div className="flex gap-2">
                        <select
                          value={importType}
                          onChange={(e) => setImportType(e.target.value as "local" | "git")}
                          className="rounded-lg border border-border bg-background px-3 py-2 text-xs text-slate-200"
                        >
                          <option value="local">Local Folder</option>
                          <option value="git">Git Repository</option>
                        </select>
                        <input
                          type="text"
                          value={importLocation}
                          onChange={(e) => setImportLocation(e.target.value)}
                          placeholder={importType === "local" ? "D:\\path\\to\\skill-folder" : "https://github.com/owner/skills-repo"}
                          className="flex-1 rounded-lg border border-border bg-background px-3 py-2 text-xs font-mono text-white placeholder:text-slate-500"
                        />
                      </div>
                      <div className="flex gap-2">
                        <input
                          type="text"
                          value={importSkillId}
                          onChange={(e) => setImportSkillId(e.target.value)}
                          placeholder="Optional skill_id override"
                          className="flex-1 rounded-lg border border-border bg-background px-3 py-2 text-xs font-mono text-slate-200 placeholder:text-slate-500"
                        />
                        <Button type="submit" size="sm" disabled={busyAction !== null || !importLocation.trim()}>
                          {busyAction === "import-source" ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin mr-1.5" />
                          ) : (
                            <GitBranch className="h-3.5 w-3.5 mr-1.5" />
                          )}
                          Import Source
                        </Button>
                      </div>
                    </form>

                    <form onSubmit={handleImportZip} className="pt-3 border-t border-border/70 flex flex-col sm:flex-row gap-2.5 items-stretch sm:items-center">
                      <input
                        type="file"
                        accept=".zip,application/zip"
                        onChange={(e) => setZipFile(e.target.files?.[0] || null)}
                        className="flex-1 text-xs text-slate-300 file:mr-3 file:rounded-md file:border file:border-border file:bg-surface-elevated file:px-3 file:py-1.5 file:text-xs file:text-slate-200"
                      />
                      <Button type="submit" size="sm" variant="secondary" disabled={busyAction !== null || !zipFile}>
                        {busyAction === "import-zip" ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin mr-1.5" />
                        ) : (
                          <FolderArchive className="h-3.5 w-3.5 mr-1.5" />
                        )}
                        Upload ZIP
                      </Button>
                    </form>
                  </CardContent>
                </Card>

                {/* Project-Aware Recommender */}
                <Card className="border-border bg-surface">
                  <CardHeader>
                    <CardTitle className="text-sm text-white flex items-center gap-2">
                      <Sparkles className="h-4 w-4 text-iris-bright" />
                      Explainable Context Recommender
                    </CardTitle>
                    <CardDescription className="text-xs">
                      Uses Forge Project Map metadata + task context to explain which skills fit — never auto-installs.
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    <form onSubmit={handleRecommend} className="space-y-2.5">
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        <select
                          value={recProjectId}
                          onChange={(e) => setRecProjectId(e.target.value)}
                          className="rounded-lg border border-border bg-background px-3 py-2 text-xs text-slate-200"
                        >
                          <option value="">Manual stack context</option>
                          {projects.map((p) => (
                            <option key={p.id} value={p.id}>
                              Project: {p.name}
                            </option>
                          ))}
                        </select>
                        <select
                          value={recTargetAgent}
                          onChange={(e) => setRecTargetAgent(e.target.value)}
                          className="rounded-lg border border-border bg-background px-3 py-2 text-xs text-slate-200"
                        >
                          {agents.map((a) => (
                            <option key={a.agent_id} value={a.agent_id}>
                              Target: {a.display_name}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        <input
                          type="text"
                          value={recLanguages}
                          onChange={(e) => setRecLanguages(e.target.value)}
                          placeholder="Languages (comma-separated)"
                          className="rounded-lg border border-border bg-background px-3 py-2 text-xs text-slate-200"
                        />
                        <input
                          type="text"
                          value={recFrameworks}
                          onChange={(e) => setRecFrameworks(e.target.value)}
                          placeholder="Frameworks (comma-separated)"
                          className="rounded-lg border border-border bg-background px-3 py-2 text-xs text-slate-200"
                        />
                      </div>
                      <div className="flex gap-2">
                        <input
                          type="text"
                          value={recTask}
                          onChange={(e) => setRecTask(e.target.value)}
                          placeholder="Describe current engineering task…"
                          className="flex-1 rounded-lg border border-border bg-background px-3 py-2 text-xs text-white placeholder:text-slate-500"
                        />
                        <Button type="submit" size="sm" disabled={busyAction !== null}>
                          {busyAction === "recommend" && <Loader2 className="h-3.5 w-3.5 animate-spin mr-1.5" />}
                          Recommend
                        </Button>
                      </div>
                    </form>

                    {recSummary && <p className="text-xs text-slate-400">{recSummary}</p>}
                    {recResults.length > 0 && (
                      <div className="max-h-60 overflow-y-auto space-y-2 pt-1">
                        {recResults.map((r) => (
                          <div
                            key={r.recommendation_id}
                            className="rounded-lg border border-border bg-surface-elevated p-3 text-xs space-y-1"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <button
                                type="button"
                                onClick={() => setInspectSkillId(r.skill_id)}
                                className="font-semibold text-white hover:text-ember-hot cursor-pointer"
                              >
                                {r.skill_id}
                              </button>
                              <div className="flex items-center gap-2">
                                <span className="font-mono text-[11px] text-slate-400">
                                  score {r.score.toFixed(2)}
                                </span>
                                <OutcomeBadge outcome={r.outcome} />
                              </div>
                            </div>
                            <ul className="text-[11px] text-slate-400 space-y-0.5">
                              {r.reasons.slice(0, 3).map((reason, i) => (
                                <li key={i}>• {reason}</li>
                              ))}
                            </ul>
                          </div>
                        ))}
                      </div>
                    )}
                  </CardContent>
                </Card>
              </div>
            </div>
          )}

          {/* ── 3. GLOBAL LIBRARY ───────────────────────────────────────── */}
          {tab === "library" && (
            <div className="space-y-4">
              <div className="flex flex-wrap gap-2.5 items-center">
                <div className="relative flex-1 min-w-56">
                  <Search className="h-4 w-4 text-slate-500 absolute left-3 top-2.5" />
                  <input
                    type="text"
                    value={libSearch}
                    onChange={(e) => setLibSearch(e.target.value)}
                    placeholder="Filter canonical library by name, ID, or description…"
                    className="w-full rounded-lg border border-border bg-surface pl-9 pr-3 py-2 text-xs text-white placeholder:text-slate-500"
                  />
                </div>
                <select
                  aria-label="Filter by category"
                  value={libCategory}
                  onChange={(e) => setLibCategory(e.target.value)}
                  className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-200"
                >
                  {categories.map((c) => (
                    <option key={c} value={c}>
                      Category: {c}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Filter by trust status"
                  value={libTrust}
                  onChange={(e) => setLibTrust(e.target.value)}
                  className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-200"
                >
                  <option value="all">Trust: all</option>
                  <option value="reviewed">Reviewed</option>
                  <option value="unreviewed">Unreviewed</option>
                  <option value="stale_review">Stale review</option>
                  <option value="rejected">Rejected</option>
                  <option value="blocked">Blocked</option>
                </select>
                <select
                  aria-label="Filter by agent"
                  value={libAgent}
                  onChange={(e) => setLibAgent(e.target.value)}
                  className="rounded-lg border border-border bg-surface px-3 py-2 text-xs text-slate-200"
                >
                  <option value="all">Agent: all</option>
                  {agents.map((a) => (
                    <option key={a.agent_id} value={a.agent_id}>
                      {a.display_name}
                    </option>
                  ))}
                </select>
              </div>

              {filteredSkills.length === 0 ? (
                <Card className="border-border bg-surface">
                  <CardContent className="py-12 text-center text-sm text-slate-400">
                    No skills match the current filter. Run &ldquo;Discover Local Agents&rdquo; or import a skill from the Discover tab.
                  </CardContent>
                </Card>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
                  {filteredSkills.map((s) => (
                    <div
                      key={s.skill_id}
                      className="rounded-xl border border-border bg-surface hover:border-border-strong transition p-4 flex flex-col justify-between gap-3"
                    >
                      <div className="space-y-1.5">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <h3 className="text-sm font-semibold text-white truncate">{s.name}</h3>
                            <div className="font-mono text-[11px] text-slate-400 truncate">
                              {s.skill_id} · {s.category}
                            </div>
                          </div>
                          <TrustBadge status={s.trust_status} className="shrink-0" />
                        </div>
                        <p className="text-xs text-slate-400 line-clamp-2">
                          {s.description || "No description declared."}
                        </p>
                      </div>
                      <div className="space-y-2 pt-2 border-t border-border/70">
                        <div className="flex flex-wrap gap-1.5">
                          {(s.installations || []).length === 0 ? (
                            <span className="text-[11px] text-slate-500">Not installed on any agent</span>
                          ) : (
                            (s.installations || []).map((inst) => (
                              <span
                                key={inst.installation_id}
                                className="rounded-md border border-border bg-surface-elevated px-2 py-0.5 text-[10px] font-mono text-slate-300"
                              >
                                {inst.agent_id} ({inst.ownership})
                              </span>
                            ))
                          )}
                        </div>
                        <div className="flex items-center justify-between text-[11px] font-mono text-slate-400">
                          <span>sha: {shortSha(s.latest_sha256)}</span>
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => setInspectSkillId(s.skill_id)}
                            className="h-7 px-2.5 text-xs"
                          >
                            Inspect & Distribute
                          </Button>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* ── 4. AGENT DISTRIBUTION ───────────────────────────────────── */}
          {tab === "distribution" && (
            <div className="space-y-6">
              {/* 5 Agent Adapters */}
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-3">
                {agents.map((ag) => (
                  <Card key={ag.agent_id} className="border-border bg-surface">
                    <CardContent className="pt-4 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-white">{ag.display_name}</span>
                        <span
                          className={cn(
                            "h-2 w-2 rounded-full",
                            ag.detected ? "bg-emerald-400" : "bg-slate-600"
                          )}
                          title={ag.detected ? "Detected" : "Not detected"}
                        />
                      </div>
                      <div className="font-mono text-[11px] text-slate-400 break-all">
                        {ag.root_path}
                      </div>
                      <div className="pt-1 border-t border-border/70 text-[11px] text-slate-300 flex justify-between">
                        <span>Total: {ag.installation_counts?.total ?? 0}</span>
                        <span>Managed: {ag.installation_counts?.managed ?? 0}</span>
                      </div>
                    </CardContent>
                  </Card>
                ))}
              </div>

              {/* Distribution Actions */}
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap gap-2">
                  <select
                    aria-label="Filter installations by agent"
                    value={distAgentFilter}
                    onChange={(e) => setDistAgentFilter(e.target.value)}
                    className="rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-slate-200"
                  >
                    <option value="all">All Agents</option>
                    {agents.map((a) => (
                      <option key={a.agent_id} value={a.agent_id}>
                        {a.display_name}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label="Filter installations by ownership"
                    value={distOwnershipFilter}
                    onChange={(e) => setDistOwnershipFilter(e.target.value)}
                    className="rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-slate-200"
                  >
                    <option value="all">All Ownership</option>
                    <option value="managed">Managed</option>
                    <option value="adopted">Adopted</option>
                    <option value="unmanaged">Unmanaged</option>
                  </select>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="secondary" onClick={handleVerifyAll} disabled={busyAction !== null}>
                    {busyAction === "verify-all" ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin mr-1.5" />
                    ) : (
                      <CheckCircle2 className="h-3.5 w-3.5 mr-1.5" />
                    )}
                    Verify Integrity
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => handleSync(true)} disabled={busyAction !== null}>
                    Dry-Run Sync
                  </Button>
                  {syncDryPlans && syncDryPlans.length > 0 && (
                    <Button
                      size="sm"
                      onClick={() => handleSync(false)}
                      disabled={busyAction !== null}
                      className="bg-ember hover:bg-ember-hot text-white"
                    >
                      Apply Sync ({syncDryPlans.length})
                    </Button>
                  )}
                </div>
              </div>

              {/* Unified Divergence Summary (B3: Agent-Installed vs Cross-Root Copies) */}
              {divergenceSummary && (
                <div className="grid grid-cols-2 lg:grid-cols-5 gap-3 text-xs">
                  <div className="rounded-lg border border-border bg-surface p-3">
                    <div className="text-slate-400">Logical Skills</div>
                    <div className="mt-0.5 text-lg font-bold text-white font-mono">
                      {divergenceSummary.logical_skills_count ?? skills.length}
                    </div>
                    <div className="text-[11px] text-slate-500">
                      {divergenceSummary.immutable_versions_count ?? overview?.total_versions ?? 0} immutable versions
                    </div>
                  </div>
                  <div className="rounded-lg border border-border bg-surface p-3">
                    <div className="text-slate-400">Source-Root Copies</div>
                    <div className="mt-0.5 text-lg font-bold text-white font-mono">
                      {divergenceSummary.source_root_copies_count ?? installations.length}
                    </div>
                    <div className="text-[11px] text-slate-500">
                      {divergenceSummary.cross_root_duplicated_count ?? 0} duplicated across roots
                    </div>
                  </div>
                  <div className="rounded-lg border border-border bg-surface p-3">
                    <div className="text-slate-400">Agent Installations</div>
                    <div className="mt-0.5 text-lg font-bold text-white font-mono">
                      {divergenceSummary.agent_installations_count ?? installations.length}
                    </div>
                    <div className="text-[11px] text-slate-500">
                      {divergenceSummary.unmanaged_installations_count ?? 0} unmanaged protected
                    </div>
                  </div>
                  <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3">
                    <div className="text-amber-300">Agent-Installed Divergent</div>
                    <div className="mt-0.5 text-lg font-bold text-amber-200 font-mono">
                      {divergenceSummary.agent_divergent_count ?? divergentList.length}
                    </div>
                    <div className="text-[11px] text-amber-200/70">Different SHA across agent roots</div>
                  </div>
                  <div className="rounded-lg border border-iris/35 bg-iris/10 p-3">
                    <div className="text-iris-bright">Cross-Root Divergent</div>
                    <div className="mt-0.5 text-lg font-bold text-white font-mono">
                      {divergenceSummary.cross_root_divergent_count ?? 0}
                    </div>
                    <div className="text-[11px] text-slate-300">
                      {divergenceSummary.multi_version_skills_count ?? 0} multi-version logical skills
                    </div>
                  </div>
                </div>
              )}

              {/* Divergent Copies Alert */}
              {(divergentList.length > 0 || (divergenceSummary?.cross_root_divergent?.length ?? 0) > 0) && (
                <Card className="border-amber-500/35 bg-amber-500/10">
                  <CardHeader className="pb-2">
                    <CardTitle className="text-sm text-amber-200 flex items-center gap-2">
                      <AlertTriangle className="h-4 w-4" />
                      Divergent Copies Detected Across Agents ({divergentList.length} agent-level ·{" "}
                      {divergenceSummary?.cross_root_divergent_count ?? 0} cross-root)
                    </CardTitle>
                    <CardDescription className="text-xs text-amber-100/80">
                      Agent-installed divergence tracks differing SHA-256 hashes installed across detected agent roots; cross-root divergence also includes canonical shared and repository roots.
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3 text-xs text-amber-100/90">
                    {divergentList.length > 0 && (
                      <div className="space-y-1.5">
                        <div className="font-semibold text-amber-200">Agent-Installed Divergence</div>
                        {divergentList.slice(0, 10).map((d) => (
                          <div key={d.skill_id} className="flex items-center justify-between gap-2">
                            <button
                              type="button"
                              onClick={() => setInspectSkillId(d.skill_id)}
                              className="font-mono font-semibold hover:underline cursor-pointer"
                            >
                              {d.skill_id}
                            </button>
                            <span>
                              {d.copy_count} agent copies · {d.unique_hashes} distinct SHA-256 hashes
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                    {(divergenceSummary?.cross_root_divergent?.length ?? 0) > 0 && (
                      <div className="space-y-1.5 pt-2 border-t border-amber-400/20">
                        <div className="font-semibold text-amber-200">
                          Cross-Root Multi-Version Divergence (showing up to 10)
                        </div>
                        {(divergenceSummary?.cross_root_divergent ?? []).slice(0, 10).map((d) => (
                          <div key={`cr-${d.skill_id}`} className="flex items-center justify-between gap-2">
                            <button
                              type="button"
                              onClick={() => setInspectSkillId(d.skill_id)}
                              className="font-mono font-semibold hover:underline cursor-pointer"
                            >
                              {d.skill_id}
                            </button>
                            <span>
                              {d.copy_count} copies ({d.agent_copy_count ?? 0} agent · {d.source_only_copy_count ?? 0} shared/repo) · {d.unique_hashes} distinct SHA-256 hashes
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </CardContent>
                </Card>
              )}

              {/* Installations Table */}
              <Card className="border-border bg-surface">
                <CardHeader>
                  <CardTitle className="text-sm text-white flex items-center gap-2">
                    <HardDrive className="h-4 w-4 text-slate-400" />
                    Tracked Agent Installations ({filteredInstallations.length})
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  {filteredInstallations.length === 0 ? (
                    <p className="text-xs text-slate-400 py-6 text-center">
                      No installations tracked for the selected filter.
                    </p>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead>
                          <tr className="border-b border-border text-slate-400">
                            <th className="py-2 pr-3 font-medium">Skill</th>
                            <th className="py-2 pr-3 font-medium">Agent</th>
                            <th className="py-2 pr-3 font-medium">Ownership</th>
                            <th className="py-2 pr-3 font-medium">SHA-256</th>
                            <th className="py-2 pr-3 font-medium">Status</th>
                            <th className="py-2 text-right font-medium">Action</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-border/60">
                          {filteredInstallations.map((inst) => (
                            <tr key={inst.installation_id} className="hover:bg-surface-elevated/60">
                              <td className="py-2.5 pr-3">
                                <button
                                  type="button"
                                  onClick={() => setInspectSkillId(inst.skill_id)}
                                  className="font-medium text-white hover:text-ember-hot cursor-pointer"
                                >
                                  {inst.skill_id}
                                </button>
                              </td>
                              <td className="py-2.5 pr-3 font-mono text-slate-300">{inst.agent_id}</td>
                              <td className="py-2.5 pr-3">
                                <OwnershipBadge ownership={inst.ownership} />
                              </td>
                              <td className="py-2.5 pr-3 font-mono text-slate-400">
                                {shortSha(inst.installed_sha256)}
                              </td>
                              <td className="py-2.5 pr-3">
                                <span className={inst.verified ? "text-emerald-400" : "text-amber-300"}>
                                  {inst.verified ? "verified" : inst.status}
                                </span>
                              </td>
                              <td className="py-2.5 text-right">
                                {inst.ownership === "unmanaged" ? (
                                  <span className="text-[11px] text-slate-500">Protected (unmanaged)</span>
                                ) : confirmRollbackId === inst.installation_id ? (
                                  <div className="inline-flex items-center gap-1.5">
                                    <Button
                                      size="sm"
                                      onClick={() => handleRollback(inst.installation_id)}
                                      disabled={busyAction !== null}
                                      className="h-7 px-2 text-xs bg-rose-600 hover:bg-rose-500 text-white"
                                    >
                                      Confirm Rollback
                                    </Button>
                                    <Button
                                      size="sm"
                                      variant="secondary"
                                      onClick={() => setConfirmRollbackId(null)}
                                      className="h-7 px-2 text-xs"
                                    >
                                      Cancel
                                    </Button>
                                  </div>
                                ) : (
                                  <Button
                                    size="sm"
                                    variant="secondary"
                                    onClick={() => setConfirmRollbackId(inst.installation_id)}
                                    className="h-7 px-2.5 text-xs"
                                  >
                                    <RotateCcw className="h-3 w-3 mr-1" />
                                    Rollback
                                  </Button>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </CardContent>
              </Card>
            </div>
          )}

          {/* ── 5. SECURITY CENTER ──────────────────────────────────────── */}
          {tab === "security" && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="text-xs text-slate-400">
                  Static analysis only — untrusted skill scripts are never executed. Approvals are strictly hash-bound to SHA-256.
                </p>
                <select
                  aria-label="Filter security reports by severity"
                  value={secSeverityFilter}
                  onChange={(e) => setSecSeverityFilter(e.target.value)}
                  className="rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-slate-200"
                >
                  <option value="all">Severity: all</option>
                  <option value="critical">Critical</option>
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="low">Low</option>
                  <option value="info">Info</option>
                  <option value="clean">Clean</option>
                </select>
              </div>

              {filteredReports.length === 0 ? (
                <Card className="border-border bg-surface">
                  <CardContent className="py-12 text-center text-sm text-slate-400">
                    No security review reports match this filter yet. Inspect any skill to run a static security scan.
                  </CardContent>
                </Card>
              ) : (
                <div className="space-y-3">
                  {filteredReports.map((rep) => (
                    <Card key={rep.review_id} className="border-border bg-surface">
                      <CardContent className="pt-4 space-y-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2.5 flex-wrap">
                            <button
                              type="button"
                              onClick={() => setInspectSkillId(rep.skill_id)}
                              className="text-sm font-semibold text-white hover:text-ember-hot cursor-pointer"
                            >
                              {rep.skill_id}
                            </button>
                            <SeverityBadge severity={rep.severity} />
                            <TrustBadge status={rep.trust_status} />
                            <span className="font-mono text-xs text-slate-400">
                              {shortSha(rep.version_sha256)}
                            </span>
                          </div>
                          <span className="font-mono text-[11px] text-slate-500">
                            reviewer: {rep.reviewer} · {rep.created_at.slice(0, 19).replace("T", " ")}
                          </span>
                        </div>
                        {rep.notes && <p className="text-xs text-slate-300">{rep.notes}</p>}
                        {rep.script_inventory.length > 0 && (
                          <div className="text-xs text-amber-300 font-mono">
                            Scripts ({rep.script_inventory.length}): {rep.script_inventory.slice(0, 6).join(", ")}
                          </div>
                        )}
                        {rep.findings.length > 0 && (
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5 pt-1">
                            {rep.findings.slice(0, 6).map((f, idx) => (
                              <div
                                key={`${f.code}-${idx}`}
                                className="rounded-lg border border-border/80 bg-surface-elevated px-2.5 py-1.5 text-xs flex items-center gap-2"
                              >
                                <SeverityBadge severity={f.severity} />
                                <span className="text-slate-200 truncate">{f.message}</span>
                              </div>
                            ))}
                          </div>
                        )}
                      </CardContent>
                    </Card>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* ── 6. UPDATES ──────────────────────────────────────────────── */}
          {tab === "updates" && (
            <div className="space-y-5">
              <div className="flex items-center justify-between gap-3 flex-wrap">
                <p className="text-xs text-slate-400">
                  Update checks compare installed SHA-256 digests against latest canonical/source packages. Updates are never applied silently.
                </p>
                <Button size="sm" onClick={handleCheckUpdates} disabled={busyAction !== null} className="bg-ember hover:bg-ember-hot text-white">
                  {busyAction === "check-updates" && <Loader2 className="h-3.5 w-3.5 animate-spin mr-1.5" />}
                  Check Updates Now
                </Button>
              </div>

              {staleReviews.length > 0 && (
                <Card className="border-amber-500/35 bg-amber-500/10">
                  <CardHeader className="pb-2">
                    <CardTitle className="text-sm text-amber-200">
                      Stale Security Reviews Requiring Re-Approval ({staleReviews.length})
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="flex flex-wrap gap-2">
                    {staleReviews.map((sr) => (
                      <button
                        key={sr.skill_id}
                        type="button"
                        onClick={() => setInspectSkillId(sr.skill_id)}
                        className="rounded-lg border border-amber-400/40 bg-amber-950/50 px-3 py-1.5 text-xs font-mono text-amber-100 hover:bg-amber-900/50 cursor-pointer"
                      >
                        {sr.skill_id}
                      </button>
                    ))}
                  </CardContent>
                </Card>
              )}

              {updates.length === 0 ? (
                <Card className="border-border bg-surface">
                  <CardContent className="py-12 text-center text-sm text-slate-400">
                    No update checks recorded yet. Click &ldquo;Check Updates Now&rdquo; to inspect all installed skills.
                  </CardContent>
                </Card>
              ) : (
                <div className="space-y-3">
                  {updates.map((u) => (
                    <Card key={u.check_id} className="border-border bg-surface">
                      <CardContent className="pt-4 space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2.5 flex-wrap">
                            <button
                              type="button"
                              onClick={() => setInspectSkillId(u.skill_id)}
                              className="text-sm font-semibold text-white hover:text-ember-hot cursor-pointer"
                            >
                              {u.skill_id}
                            </button>
                            <span
                              className={cn(
                                "rounded-full border px-2 py-0.5 text-[11px] font-medium",
                                u.update_available
                                  ? "border-ember/40 bg-ember/15 text-ember-hot"
                                  : "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                              )}
                            >
                              {u.update_available ? "Update available" : "Up to date"}
                            </span>
                            {u.review_invalidated && (
                              <span className="rounded-full border border-amber-500/35 bg-amber-500/15 px-2 py-0.5 text-[11px] text-amber-300">
                                Review invalidated
                              </span>
                            )}
                            {u.compatibility_changed && (
                              <span className="rounded-full border border-iris/35 bg-iris/15 px-2 py-0.5 text-[11px] text-iris-bright">
                                Compatibility changed
                              </span>
                            )}
                          </div>
                          <span className="font-mono text-xs text-slate-400">
                            {shortSha(u.installed_sha256)} → {shortSha(u.latest_sha256)}
                          </span>
                        </div>
                        {u.changed_files.length > 0 && (
                          <div className="rounded-lg border border-border bg-background p-2.5 font-mono text-[11px] text-slate-300 max-h-32 overflow-y-auto">
                            {u.changed_files.map((cf, i) => (
                              <div key={i}>{cf}</div>
                            ))}
                          </div>
                        )}
                      </CardContent>
                    </Card>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* ── 7. EVALUATIONS ──────────────────────────────────────────── */}
          {tab === "evaluations" && (
            <div className="space-y-6">
              <Card className="border-border bg-surface">
                <CardHeader>
                  <CardTitle className="text-sm text-white flex items-center gap-2">
                    <FlaskConical className="h-4 w-4 text-ember-hot" />
                    Run Repeatable Isolated A/B Benchmark
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Compares baseline vs skill-enabled execution in isolated temporary fixtures. Skill scripts are never executed.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <form onSubmit={handleRunEvaluation} className="grid grid-cols-1 md:grid-cols-4 gap-2.5">
                    <select
                      aria-label="Select evaluation mode"
                      value={evalMode}
                      onChange={(e) => {
                        const nextMode = e.target.value as "deterministic_static" | "live_ollama";
                        setEvalMode(nextMode);
                        setEvalFixture(nextMode === "live_ollama" ? "live_python_safety" : "");
                      }}
                      className="md:col-span-2 rounded-lg border border-border bg-background px-3 py-2 text-xs text-slate-200"
                    >
                      <option value="deterministic_static">
                        Deterministic Static Harness (Default · Free · Offline)
                      </option>
                      <option value="live_ollama">
                        Local Ollama — Live Patch &amp; Unit Tests (Opt-in · Free Local)
                      </option>
                    </select>
                    {evalMode === "live_ollama" ? (
                      <input
                        type="text"
                        aria-label="Local Ollama model"
                        value={evalLiveModel}
                        onChange={(e) => setEvalLiveModel(e.target.value)}
                        placeholder="Ollama model (e.g. qwen3:4b-instruct-2507-q4_K_M)"
                        className="md:col-span-2 rounded-lg border border-border bg-background px-3 py-2 text-xs font-mono text-slate-200 placeholder:text-slate-500"
                      />
                    ) : (
                      <div className="md:col-span-2 flex items-center text-[11px] text-slate-400 px-1">
                        Static mode measures deterministic activation &amp; context overhead; switch to Local Ollama for real generated-code unit tests.
                      </div>
                    )}
                    <select
                      aria-label="Select skill to evaluate"
                      value={evalSkillId}
                      onChange={(e) => setEvalSkillId(e.target.value)}
                      className="rounded-lg border border-border bg-background px-3 py-2 text-xs text-slate-200"
                    >
                      <option value="">Select skill…</option>
                      {skills.map((s) => (
                        <option key={s.skill_id} value={s.skill_id}>
                          {s.skill_id}
                        </option>
                      ))}
                    </select>
                    <select
                      aria-label="Select fixture suite"
                      value={evalFixture}
                      onChange={(e) => setEvalFixture(e.target.value)}
                      className="rounded-lg border border-border bg-background px-3 py-2 text-xs text-slate-200"
                    >
                      <option value="">
                        {evalMode === "live_ollama" ? "live_python_safety (default)" : "Auto-match fixture suite"}
                      </option>
                      {fixtures
                        .filter((f) =>
                          evalMode === "live_ollama"
                            ? f.mode === "live"
                            : f.mode !== "live"
                        )
                        .map((f) => (
                          <option key={f.fixture_name} value={f.fixture_name}>
                            {f.fixture_name} ({f.case_count} cases)
                          </option>
                        ))}
                    </select>
                    <select
                      aria-label="Optional alternative skill"
                      value={evalAltSkillId}
                      onChange={(e) => setEvalAltSkillId(e.target.value)}
                      disabled={evalMode === "live_ollama"}
                      className="rounded-lg border border-border bg-background px-3 py-2 text-xs text-slate-200 disabled:opacity-50"
                    >
                      <option value="">No alternative skill</option>
                      {skills
                        .filter((s) => s.skill_id !== evalSkillId)
                        .map((s) => (
                          <option key={s.skill_id} value={s.skill_id}>
                            vs {s.skill_id}
                          </option>
                        ))}
                    </select>
                    <Button
                      type="submit"
                      disabled={busyAction !== null || !evalSkillId}
                      className="bg-ember hover:bg-ember-hot text-white"
                    >
                      {busyAction === "run-eval" && <Loader2 className="h-3.5 w-3.5 animate-spin mr-1.5" />}
                      Run Benchmark
                    </Button>
                    {evalMode === "deterministic_static" && (
                      <input
                        type="text"
                        value={evalCustomPrompt}
                        onChange={(e) => setEvalCustomPrompt(e.target.value)}
                        placeholder="Optional custom benchmark task prompt…"
                        className="md:col-span-4 rounded-lg border border-border bg-background px-3 py-2 text-xs text-slate-200 placeholder:text-slate-500"
                      />
                    )}
                  </form>
                </CardContent>
              </Card>

              {evaluations.length === 0 ? (
                <Card className="border-border bg-surface">
                  <CardContent className="py-12 text-center text-sm text-slate-400">
                    No evaluations recorded yet. Select a skill above and run a benchmark to measure activation precision, recall, context overhead, and task delta.
                  </CardContent>
                </Card>
              ) : (
                <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
                  {/* History List */}
                  <div className="space-y-2">
                    {evaluations.map((ev) => {
                      const active = selectedEval?.evaluation_id === ev.evaluation_id;
                      const delta = ev.metrics.delta?.task_success_rate ?? 0;
                      return (
                        <button
                          key={ev.evaluation_id}
                          type="button"
                          onClick={() => setSelectedEvalId(ev.evaluation_id)}
                          className={cn(
                            "w-full text-left rounded-xl border p-3.5 transition cursor-pointer",
                            active
                              ? "border-ember/45 bg-ember/10"
                              : "border-border bg-surface hover:border-border-strong"
                          )}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-xs font-semibold text-white">{ev.skill_id}</span>
                            <span
                              className={cn(
                                "font-mono text-xs font-semibold",
                                delta >= 0 ? "text-emerald-400" : "text-rose-400"
                              )}
                            >
                              {delta >= 0 ? "+" : ""}
                              {(delta * 100).toFixed(1)}%
                            </span>
                          </div>
                          <div className="mt-1 font-mono text-[11px] text-slate-400">
                            {ev.fixture_name} · n={ev.sample_size} · {shortSha(ev.version_sha256)}
                          </div>
                        </button>
                      );
                    })}
                  </div>

                  {/* Selected Evaluation Detail */}
                  {selectedEval && (() => {
                    const isLiveEval =
                      selectedEval.metrics.evaluation_mode === "live_ollama" ||
                      selectedEval.metrics.evaluation_mode === "live_byok";
                    const baseMissing = selectedEval.metrics.baseline?.missing_observations ?? 0;
                    const skillMissing = selectedEval.metrics.with_skill?.missing_observations ?? 0;
                    return (
                    <Card className="border-border bg-surface lg:col-span-2">
                      <CardHeader>
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <CardTitle className="text-sm text-white">
                            {selectedEval.skill_id} — {selectedEval.fixture_name} (n={selectedEval.sample_size})
                          </CardTitle>
                          <span
                            className={cn(
                              "rounded-full border px-2.5 py-0.5 text-[11px] font-medium",
                              isLiveEval
                                ? "border-emerald-500/35 bg-emerald-500/15 text-emerald-300"
                                : "border-slate-600/60 bg-slate-800/70 text-slate-300"
                            )}
                          >
                            {isLiveEval
                              ? "Live Measured (Real Unit Tests)"
                              : "Deterministic Static / Heuristic Proxy"}
                          </span>
                        </div>
                        <CardDescription className="text-xs font-mono">
                          {selectedEval.provider} / {selectedEval.model} · sha {shortSha(selectedEval.version_sha256)} · status: {selectedEval.status}
                        </CardDescription>
                      </CardHeader>
                      <CardContent className="space-y-4">
                        {/* Side-by-side metrics */}
                        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                          <div className="rounded-lg border border-border bg-surface-elevated p-3 space-y-1">
                            <div className="text-slate-400 font-medium">Baseline</div>
                            <div className="text-lg font-bold text-white">
                              {((selectedEval.metrics.baseline?.task_success_rate ?? 0) * 100).toFixed(0)}% success
                            </div>
                            <div className="text-slate-400 font-mono">
                              patch: {((selectedEval.metrics.baseline?.patch_correctness_rate ?? 0) * 100).toFixed(0)}%
                            </div>
                            <div className="text-slate-400 font-mono">
                              {isLiveEval
                                ? `latency: ${selectedEval.metrics.baseline?.avg_latency_ms ?? 0} ms · missing: ${baseMissing}`
                                : `ctx: ${selectedEval.metrics.baseline?.avg_context_bytes ?? 0} B`}
                            </div>
                          </div>
                          <div className="rounded-lg border border-ember/35 bg-ember/10 p-3 space-y-1">
                            <div className="text-ember-hot font-medium">With Skill</div>
                            <div className="text-lg font-bold text-white">
                              {((selectedEval.metrics.with_skill?.task_success_rate ?? 0) * 100).toFixed(0)}% success
                            </div>
                            <div className="text-slate-300 font-mono">
                              {isLiveEval
                                ? `latency: ${selectedEval.metrics.with_skill?.avg_latency_ms ?? 0} ms · missing: ${skillMissing}`
                                : `precision: ${((selectedEval.metrics.with_skill?.activation_precision ?? 0) * 100).toFixed(0)}% · recall: ${((selectedEval.metrics.with_skill?.activation_recall ?? 0) * 100).toFixed(0)}%`}
                            </div>
                            <div className="text-slate-300 font-mono">
                              ctx: {selectedEval.metrics.with_skill?.avg_context_bytes ?? 0} B ·{" "}
                              {selectedEval.metrics.with_skill?.tokens_measured_by_provider ? "" : "~"}
                              {selectedEval.metrics.with_skill?.avg_tokens ?? selectedEval.metrics.with_skill?.avg_token_estimate ?? 0} tok
                            </div>
                          </div>
                          <div className="rounded-lg border border-border bg-surface-elevated p-3 space-y-1">
                            <div className="text-slate-400 font-medium">Delta (With − Base)</div>
                            <div
                              className={cn(
                                "text-lg font-bold",
                                (selectedEval.metrics.delta?.task_success_rate ?? 0) >= 0
                                  ? "text-emerald-400"
                                  : "text-rose-400"
                              )}
                            >
                              {((selectedEval.metrics.delta?.task_success_rate ?? 0) * 100) >= 0 ? "+" : ""}
                              {((selectedEval.metrics.delta?.task_success_rate ?? 0) * 100).toFixed(1)}%
                            </div>
                            <div className="text-slate-400 font-mono">
                              regressions: {((selectedEval.metrics.with_skill?.regression_rate ?? 0) * 100).toFixed(0)}%
                            </div>
                            <div className="text-slate-400 font-mono">
                              overhead: +{selectedEval.metrics.delta?.context_bytes_overhead ?? 0} B
                              {isLiveEval && selectedEval.metrics.with_skill?.cost_usd === 0 ? " · $0.00 local" : ""}
                            </div>
                          </div>
                        </div>

                        {/* Honest Limitations */}
                        <div className="rounded-lg border border-border/80 bg-background/80 p-3 text-xs space-y-1">
                          <div className="font-medium text-slate-300">Methodology &amp; Limitations</div>
                          <ul className="text-slate-400 space-y-0.5">
                            {selectedEval.limitations.map((lim, i) => (
                              <li key={i}>• {lim}</li>
                            ))}
                          </ul>
                        </div>

                        {/* Case breakdown */}
                        <div className="space-y-1.5">
                          <div className="text-xs font-medium text-slate-300">
                            Benchmark Cases ({selectedEval.cases.length})
                          </div>
                          <div className="max-h-56 overflow-y-auto space-y-1.5">
                            {selectedEval.cases.map((c) => (
                              <div
                                key={c.case_id}
                                className="rounded-lg border border-border/70 bg-surface-elevated px-3 py-2 text-xs flex items-center justify-between gap-3"
                              >
                                <div className="min-w-0">
                                  <span className="font-mono text-ember-hot mr-2">[{c.variant}]</span>
                                  <span className="text-slate-200">{c.task_prompt}</span>
                                </div>
                                <span
                                  className={cn(
                                    "font-mono shrink-0",
                                    c.regression
                                      ? "text-rose-400"
                                      : c.success
                                      ? "text-emerald-400"
                                      : "text-amber-300"
                                  )}
                                >
                                  {c.regression ? "REGRESSION" : c.success ? "PASS" : "MISS"}
                                </span>
                              </div>
                            ))}
                          </div>
                        </div>
                      </CardContent>
                    </Card>
                    );
                  })()}
                </div>
              )}
            </div>
          )}
        </>
      )}

      {/* Skill Inspector Drawer */}
      <SkillInspectorDrawer
        skillId={inspectSkillId}
        agents={agents}
        onClose={() => setInspectSkillId(null)}
        onMutated={() => void loadAll()}
      />
    </div>
  );
}
