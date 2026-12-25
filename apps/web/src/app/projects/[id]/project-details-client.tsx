"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { api } from "@/lib/api";
import { useDeviceStore } from "@/stores/device-store";
import { useUIStore } from "@/stores/ui-store";
import {
  FullStackConfig,
  IndexingState,
  Project,
  ProjectHistoryResponse,
  ProjectMemory,
  RepositoryMap,
  SkillCatalogItem,
  WorkstreamConfig,
} from "@/types";
import {
  createDefaultFullStackConfig,
  createEmptyProjectMemory,
  normalizeProjectSettingsForUI,
  resolveChildPath,
} from "@/lib/project-defaults";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { primaryLink } from "@/components/layout/page-header";
import {
  ArrowLeft,
  ArrowRight,
  FolderOpen,
  RefreshCw,
  Loader2,
  GitCommitHorizontal,
  ShieldCheck,
  Layers,
  ChevronDown,
  ChevronRight,
  Save,
  CheckCircle2,
  AlertCircle,
  FileCode2,
  FlaskConical,
  BookOpen,
  Sparkles,
  Plus,
} from "lucide-react";

function mapBadgeVariant(state: IndexingState | string) {
  switch (state) {
    case "ready":
      return "success" as const;
    case "indexing":
    case "queued":
    case "retrying":
      return "ember" as const;
    case "partial":
    case "offline":
      return "warning" as const;
    case "failed":
      return "error" as const;
    default:
      return "outline" as const;
  }
}

export default function ProjectDetailsClient() {
  const params = useParams<{ id: string }>();
  const projectId = params?.id;
  const { activeProject, selectProject, fetchProjects } = useDeviceStore();
  const { addToast } = useUIStore();

  const [project, setProject] = useState<Project | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [refreshingMap, setRefreshingMap] = useState(false);

  const [history, setHistory] = useState<ProjectHistoryResponse | null>(null);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const [isFullStack, setIsFullStack] = useState(false);
  const [fullstack, setFullstack] = useState<FullStackConfig>(createDefaultFullStackConfig());
  const [savingFullstack, setSavingFullstack] = useState(false);
  const [fullstackSaved, setFullstackSaved] = useState(false);

  const [memoryOpen, setMemoryOpen] = useState(false);
  const [instructions, setInstructions] = useState("");
  const [memory, setMemory] = useState<ProjectMemory>(createEmptyProjectMemory());
  const [savingMemory, setSavingMemory] = useState(false);
  const [memorySaved, setMemorySaved] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const [skills, setSkills] = useState<SkillCatalogItem[]>([]);
  const [enabledSkillIds, setEnabledSkillIds] = useState<string[]>([]);
  const [globalSkillIds, setGlobalSkillIds] = useState<string[]>([]);
  const [skillSearch, setSkillSearch] = useState("");
  const [skillImporting, setSkillImporting] = useState(false);
  const [replaceImportedSkill, setReplaceImportedSkill] = useState(false);
  const [loadingSkills, setLoadingSkills] = useState(false);
  const [skillsLoadFailed, setSkillsLoadFailed] = useState(false);
  const [savingSkills, setSavingSkills] = useState(false);
  const [skillsSaved, setSkillsSaved] = useState(false);
  const [skillsError, setSkillsError] = useState<string | null>(null);

  const hydrateFromProject = useCallback((p: Project) => {
    setProject(p);
    const normalized = normalizeProjectSettingsForUI(p.settings);
    setIsFullStack(normalized.is_fullstack);
    setFullstack(normalized.fullstack);
    setInstructions(normalized.instructions);
    setMemory(normalized.memory);
  }, []);

  const loadProject = useCallback(async () => {
    if (!projectId) return;
    setLoading(true);
    setLoadError(null);
    try {
      const p = await api.getProject(projectId);
      hydrateFromProject(p);
    } catch (err: unknown) {
      setLoadError(err instanceof Error ? err.message : "Could not load project details.");
    } finally {
      setLoading(false);
    }
  }, [projectId, hydrateFromProject]);

  const loadSkills = useCallback(async () => {
    if (!projectId) return;
    setLoadingSkills(true);
    setSkillsError(null);
    try {
      const catalog = await api.getSkills(projectId);
      setSkills(catalog.skills || []);
      setEnabledSkillIds(catalog.enabled_skill_ids || []);
      setGlobalSkillIds(catalog.global_enabled_skill_ids || []);
      setSkillsLoadFailed(false);
    } catch (err: unknown) {
      setSkillsLoadFailed(true);
      setSkillsError(err instanceof Error ? err.message : "Could not load the skill catalogue.");
    } finally {
      setLoadingSkills(false);
    }
  }, [projectId]);

  const loadHistory = useCallback(async () => {
    if (!projectId) return;
    setLoadingHistory(true);
    try {
      const h = await api.getProjectHistory(projectId);
      setHistory(h);
      setHistoryError(null);
    } catch (err: unknown) {
      setHistory(null);
      setHistoryError(err instanceof Error ? err.message : "Could not load version history.");
    } finally {
      setLoadingHistory(false);
    }
  }, [projectId]);

  useEffect(() => {
    void loadProject();
    void loadHistory();
    void loadSkills();
  }, [loadProject, loadHistory, loadSkills]);

  const handleRefreshMap = async () => {
    if (!project) return;
    setRefreshingMap(true);
    try {
      const updated = await api.refreshProjectMap(project.id);
      hydrateFromProject(updated);
      await fetchProjects();
      const idxState = String(updated.settings?.indexing_state || "");
      if (idxState === "ready") {
        addToast("success", "Repository map updated.");
      } else if (idxState === "partial") {
        addToast("info", "Repository map updated with partial symbol index.");
      } else {
        addToast("error", String(updated.settings?.indexing_error || "Repository map scan did not complete."));
      }
    } catch (err: unknown) {
      addToast("error", err instanceof Error ? err.message : "Could not scan repository.");
    } finally {
      setRefreshingMap(false);
    }
  };

  const updateWorkstream = (
    role: "frontend" | "backend",
    field: keyof WorkstreamConfig,
    value: string
  ) => {
    setFullstackSaved(false);
    setFullstack((prev) => ({
      ...prev,
      [role]: { ...prev[role], [field]: value, status: "configured" },
    }));
  };

  const handleSaveFullStack = async () => {
    if (!project) return;
    setSavingFullstack(true);
    setSaveError(null);
    setFullstackSaved(false);
    try {
      const updated = await api.updateProject(project.id, {
        settings: { is_fullstack: isFullStack, fullstack },
      });
      hydrateFromProject(updated);
      await fetchProjects();
      setFullstackSaved(true);
      addToast("success", "Full Stack settings saved.");
    } catch (err: unknown) {
      setSaveError(err instanceof Error ? err.message : "Could not save Full Stack settings.");
    } finally {
      setSavingFullstack(false);
    }
  };

  const toggleSkill = (skillId: string, checked: boolean) => {
    setSkillsSaved(false);
    setEnabledSkillIds((current) => checked
      ? [...current, skillId]
      : current.filter((id) => id !== skillId));
  };

  const toggleGlobalSkill = async (skillId: string, checked: boolean) => {
    const previous = globalSkillIds;
    const next = checked ? [...previous, skillId] : previous.filter((id) => id !== skillId);
    setGlobalSkillIds(next);
    setSkillsError(null);
    try {
      await api.updateGlobalSkillPreferences(next);
      setSkills((current) => current.map((skill) => ({ ...skill, globally_enabled: next.includes(skill.skill_id) })));
    } catch (err: unknown) {
      setGlobalSkillIds(previous);
      setSkillsError(err instanceof Error ? err.message : "Could not save global skill preferences.");
    }
  };

  const handleReviewSkill = async (skillId: string, decision: "reviewed" | "unreviewed" | "rejected") => {
    setSkillsError(null);
    try {
      await api.reviewSkill(skillId, decision, projectId);
      await loadSkills();
    } catch (err: unknown) {
      setSkillsError(err instanceof Error ? err.message : "Could not update skill review status.");
    }
  };

  const handleImportSkill = async (file?: File) => {
    if (!file) return;
    setSkillImporting(true);
    setSkillsError(null);
    try {
      await api.importSkillArchive(file, replaceImportedSkill);
      await loadSkills();
    } catch (err: unknown) {
      setSkillsError(err instanceof Error ? err.message : "Could not import skill archive.");
    } finally {
      setSkillImporting(false);
    }
  };

  const handleSaveSkills = async () => {
    if (!project) return;
    setSavingSkills(true);
    setSkillsError(null);
    setSkillsSaved(false);
    try {
      const result = await api.updateProjectSkills(project.id, enabledSkillIds);
      setEnabledSkillIds(result.enabled_skill_ids);
      setSkills((current) => current.map((skill) => ({
        ...skill,
        enabled: result.enabled_skill_ids.includes(skill.skill_id),
      })));
      setSkillsSaved(true);
      addToast("success", "Project skills saved. Relevant enabled skills will load automatically for matching tasks.");
    } catch (err: unknown) {
      setSkillsError(err instanceof Error ? err.message : "Could not save project skills.");
    } finally {
      setSavingSkills(false);
    }
  };

  const handleSaveMemoryAndInstructions = async () => {
    if (!project) return;
    setSavingMemory(true);
    setSaveError(null);
    setMemorySaved(false);
    try {
      const updated = await api.updateProject(project.id, {
        settings: { instructions, memory },
      });
      hydrateFromProject(updated);
      await fetchProjects();
      setMemorySaved(true);
      addToast("success", "Project instructions and shared memory saved.");
    } catch (err: unknown) {
      setSaveError(err instanceof Error ? err.message : "Could not save project instructions and memory.");
    } finally {
      setSavingMemory(false);
    }
  };

  if (loading) {
    return (
      <div className="mx-auto w-full max-w-5xl py-16 flex items-center justify-center gap-2 text-sm text-slate-400">
        <Loader2 className="h-4 w-4 animate-spin text-ember-hot" />
        Loading project details…
      </div>
    );
  }

  if (loadError || !project) {
    return (
      <div className="mx-auto w-full max-w-3xl space-y-4">
        <Link href="/projects" className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-foreground">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Projects
        </Link>
        <div role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-5 text-sm text-rose-200 space-y-3">
          <p className="font-semibold text-rose-100">Could not load project</p>
          <p className="text-xs">{loadError || "Project not found."}</p>
          <Button type="button" size="sm" variant="outline" onClick={() => void loadProject()}>
            Retry
          </Button>
        </div>
      </div>
    );
  }

  const repoMap = (project.settings?.repository_map || null) as RepositoryMap | null;
  const indexingState: IndexingState = refreshingMap
    ? "indexing"
    : ((project.settings?.indexing_state as IndexingState) || (repoMap ? "ready" : "queued"));
  const indexingError = project.settings?.indexing_error as string | undefined;
  const isSelected = activeProject?.id === project.id;
  const curatedSkillIds = new Set([
    "refactoring-ui", "ux-heuristics", "hooked-ux",
    "frontend-design", "ios-hig-design", "design-sprint",
  ]);
  const visibleSkills = skills
    .filter((skill) => skillSearch.trim()
      ? `${skill.name} ${skill.skill_id} ${skill.description}`.toLowerCase().includes(skillSearch.toLowerCase())
      : curatedSkillIds.has(skill.skill_id) || enabledSkillIds.includes(skill.skill_id))
    .sort((a, b) => Number(enabledSkillIds.includes(b.skill_id)) - Number(enabledSkillIds.includes(a.skill_id))
      || a.name.localeCompare(b.name));

  return (
    <div className="mx-auto w-full max-w-5xl space-y-6 pb-8">
      <div className="space-y-3 border-b border-border pb-4">
        <Link href="/projects" className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-foreground">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Projects
        </Link>

        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="break-words text-2xl font-semibold text-foreground">{project.name}</h1>
              <Badge variant={mapBadgeVariant(indexingState)} className="text-xs capitalize">
                {indexingState}
              </Badge>
              {isFullStack && (
                <Badge variant="info" className="text-xs gap-1">
                  <Layers className="h-3 w-3" /> Full Stack
                </Badge>
              )}
            </div>
            <p className="text-xs font-mono text-slate-400 break-all">{project.root_path}</p>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {!isSelected && (
              <Button type="button" size="sm" variant="secondary" onClick={() => void selectProject(project)}>
                Set as active project
              </Button>
            )}
            <Link href="/agent-studio" className={primaryLink} onClick={() => void selectProject(project)}>
              Open in Studio
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>
      </div>

      {saveError && (
        <div role="alert" className="flex items-center gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          <AlertCircle className="h-4 w-4 text-rose-400 shrink-0" />
          <span>{saveError}</span>
        </div>
      )}

      {/* Repository map */}
      <section className="rounded-lg border border-border bg-surface/80 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-foreground">Repository map</h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Real folders, languages, frameworks, entry points, and test locations discovered on your local machine.
            </p>
          </div>
          <Button type="button" size="sm" variant="outline" disabled={refreshingMap} onClick={() => void handleRefreshMap()}>
            {refreshingMap ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
            {refreshingMap ? "Scanning…" : indexingState === "failed" || indexingState === "partial" ? "Retry scan" : "Refresh map"}
          </Button>
        </div>

        {indexingError && (
          <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-200">
            {indexingError}
          </div>
        )}

        {!repoMap ? (
          <div className="rounded-xl border border-border bg-background/50 p-5 text-center space-y-2">
            <p className="text-sm text-slate-300">No repository map scanned yet.</p>
            <p className="text-xs text-muted-foreground">
              Run a scan with your connected local agent to discover folders, entry points, and tests.
            </p>
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            <div className="rounded-xl border border-border bg-background/50 p-4 space-y-2">
              <p className="text-xs font-semibold text-slate-400 flex items-center gap-1.5">
                <FolderOpen className="h-3.5 w-3.5 text-ember-hot" /> Top-level folders ({repoMap.folders.length})
              </p>
              {repoMap.folders.length === 0 ? (
                <p className="text-xs text-muted-foreground">No subfolders found at project root.</p>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {repoMap.folders.map((f) => (
                    <span key={f} className="rounded-md border border-border bg-surface px-2 py-0.5 text-xs font-mono text-slate-200">
                      {f}/
                    </span>
                  ))}
                </div>
              )}
            </div>

            <div className="rounded-xl border border-border bg-background/50 p-4 space-y-2">
              <p className="text-xs font-semibold text-slate-400">
                Languages &amp; frameworks ({repoMap.total_source_files} source files)
              </p>
              <div className="flex flex-wrap gap-1.5">
                {repoMap.languages.length === 0 && repoMap.frameworks.length === 0 ? (
                  <p className="text-xs text-muted-foreground">No source files or framework manifests detected yet.</p>
                ) : (
                  <>
                    {repoMap.languages.map((l) => (
                      <Badge key={l.language} variant="default" className="text-xs">
                        {l.language} · {l.file_count}
                      </Badge>
                    ))}
                    {repoMap.frameworks.map((fw) => (
                      <Badge key={fw} variant="ember" className="text-xs">
                        {fw}
                      </Badge>
                    ))}
                  </>
                )}
              </div>
            </div>

            <div className="rounded-xl border border-border bg-background/50 p-4 space-y-2">
              <p className="text-xs font-semibold text-slate-400 flex items-center gap-1.5">
                <FileCode2 className="h-3.5 w-3.5 text-iris-bright" /> Entry points
              </p>
              {repoMap.entry_points.length === 0 ? (
                <p className="text-xs text-muted-foreground">No standard entry files detected.</p>
              ) : (
                <ul className="space-y-1 text-xs font-mono text-slate-300">
                  {repoMap.entry_points.map((ep) => (
                    <li key={ep}>{ep}</li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded-xl border border-border bg-background/50 p-4 space-y-2">
              <p className="text-xs font-semibold text-slate-400 flex items-center gap-1.5">
                <FlaskConical className="h-3.5 w-3.5 text-emerald-400" /> Test locations
              </p>
              {repoMap.test_locations.length === 0 ? (
                <p className="text-xs text-muted-foreground">No test directories or test files detected yet.</p>
              ) : (
                <ul className="space-y-1 text-xs font-mono text-slate-300 max-h-36 overflow-y-auto">
                  {repoMap.test_locations.map((t) => (
                    <li key={t}>{t}</li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}
      </section>

      {/* Version history */}
      <section className="rounded-lg border border-border bg-surface/80 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-foreground">Version history</h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Git commits and Forge checkpoints are tracked separately and never mixed.
            </p>
          </div>
          <Button type="button" size="sm" variant="ghost" disabled={loadingHistory} onClick={() => void loadHistory()}>
            {loadingHistory ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
            Refresh
          </Button>
        </div>

        {loadingHistory ? (
          <div className="py-6 flex items-center gap-2 text-xs text-slate-400">
            <Loader2 className="h-4 w-4 animate-spin" /> Reading Git history and Forge checkpoints…
          </div>
        ) : historyError ? (
          <p role="alert" className="text-xs text-rose-300">{historyError} Use Refresh to try again.</p>
        ) : !history || !history.connected ? (
          <p className="text-xs text-slate-400">
            {history?.error || "Connect your local device to view Git commits and Forge checkpoints."}
          </p>
        ) : !history.is_git_repo ? (
          <p className="text-xs text-slate-400">
            This folder is not initialized as a Git repository yet. Git commits and Forge checkpoints will appear once Git is initialized.
          </p>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            <div className="rounded-xl border border-border bg-background/50 p-4 space-y-2.5">
              <p className="text-xs font-semibold text-slate-400 flex items-center gap-1.5">
                <GitCommitHorizontal className="h-4 w-4 text-iris-bright" /> Git commits ({history.git_commits.length})
              </p>
              {history.git_commits.length === 0 ? (
                <p className="text-xs text-muted-foreground">No Git commits yet.</p>
              ) : (
                <ul className="space-y-2 max-h-56 overflow-y-auto">
                  {history.git_commits.map((c) => (
                    <li key={c.hash} className="rounded-lg border border-border/60 bg-surface/60 px-3 py-2 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-iris-bright">{c.hash}</span>
                        <Badge variant="outline" className="text-xs">Git commit</Badge>
                      </div>
                      <p className="text-slate-200 mt-1 break-words">{c.message}</p>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded-xl border border-border bg-background/50 p-4 space-y-2.5">
              <p className="text-xs font-semibold text-slate-400 flex items-center gap-1.5">
                <ShieldCheck className="h-4 w-4 text-ember-hot" /> Forge checkpoints ({history.forge_checkpoints.length})
              </p>
              {history.forge_checkpoints.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  No Forge checkpoints created yet. Create checkpoints from the Git panel inside Studio.
                </p>
              ) : (
                <ul className="space-y-2 max-h-56 overflow-y-auto">
                  {history.forge_checkpoints.map((cp) => (
                    <li key={cp.checkpoint_id} className="rounded-lg border border-ember/25 bg-ember/[0.04] px-3 py-2 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-ember-hot">{cp.hash || cp.checkpoint_id}</span>
                        <Badge variant="ember" className="text-xs">Forge checkpoint</Badge>
                      </div>
                      <p className="text-slate-200 mt-1 break-words">{cp.message}</p>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}
      </section>

      {/* Full Stack Workstreams */}
      <section className="rounded-lg border border-border bg-surface/80 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-foreground flex items-center gap-2">
              <Layers className="h-4 w-4 text-ember-hot" /> Full Stack configuration
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Keep frontend and backend folders, commands, and role instructions separate while sharing project memory.
            </p>
          </div>
          <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-200 cursor-pointer">
            <input
              type="checkbox"
              checked={isFullStack}
              onChange={(e) => {
                setIsFullStack(e.target.checked);
                setFullstackSaved(false);
              }}
              className="accent-orange-500"
            />
            Enable Full Stack mode
          </label>
        </div>

        {isFullStack && (
          <div className="grid gap-4 lg:grid-cols-2">
            {(["frontend", "backend"] as const).map((role) => {
              const ws = fullstack[role];
              const resolved = resolveChildPath(project.root_path, ws.relative_path);
              return (
                <div key={role} className="rounded-xl border border-border bg-background/50 p-4 space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold text-foreground capitalize">{role} workstream</h3>
                    <Badge variant="outline" className="text-xs capitalize">
                      {ws.status || "configured"}
                    </Badge>
                  </div>

                  <div className="space-y-2.5">
                    <label className="block space-y-1">
                      <span className="text-xs text-slate-400">Relative folder path</span>
                      <input
                        type="text"
                        value={ws.relative_path}
                        onChange={(e) => updateWorkstream(role, "relative_path", e.target.value)}
                        className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:border-ember/60"
                      />
                      <span className="block text-xs font-mono text-muted-foreground break-all">
                        Resolved: {resolved}
                      </span>
                    </label>

                    <div className="grid gap-2 sm:grid-cols-2">
                      <label className="block space-y-1">
                        <span className="text-xs text-slate-400">Install command</span>
                        <input
                          type="text"
                          value={ws.install_command}
                          onChange={(e) => updateWorkstream(role, "install_command", e.target.value)}
                          placeholder="e.g. npm install"
                          className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:border-ember/60"
                        />
                      </label>
                      <label className="block space-y-1">
                        <span className="text-xs text-slate-400">Dev command</span>
                        <input
                          type="text"
                          value={ws.dev_command}
                          onChange={(e) => updateWorkstream(role, "dev_command", e.target.value)}
                          placeholder="e.g. npm run dev"
                          className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:border-ember/60"
                        />
                      </label>
                      <label className="block space-y-1">
                        <span className="text-xs text-slate-400">Build command</span>
                        <input
                          type="text"
                          value={ws.build_command}
                          onChange={(e) => updateWorkstream(role, "build_command", e.target.value)}
                          placeholder="e.g. npm run build"
                          className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:border-ember/60"
                        />
                      </label>
                      <label className="block space-y-1">
                        <span className="text-xs text-slate-400">Test command</span>
                        <input
                          type="text"
                          value={ws.test_command}
                          onChange={(e) => updateWorkstream(role, "test_command", e.target.value)}
                          placeholder="e.g. pytest"
                          className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:border-ember/60"
                        />
                      </label>
                    </div>

                    <label className="block space-y-1">
                      <span className="text-xs text-slate-400">Role-specific instructions</span>
                      <textarea
                        rows={3}
                        value={ws.role_instructions}
                        onChange={(e) => updateWorkstream(role, "role_instructions", e.target.value)}
                        className="w-full rounded-lg border border-border bg-background px-2.5 py-2 text-xs text-slate-100 focus:outline-none focus:border-ember/60"
                      />
                    </label>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <span className="text-xs text-muted-foreground">
            Role instructions are project data and never override Forge&apos;s security, filesystem-scope, or approval safeguards.
          </span>
          <div className="flex items-center gap-2 shrink-0">
            {fullstackSaved && (
              <span className="inline-flex items-center gap-1 text-xs text-emerald-400">
                <CheckCircle2 className="h-3.5 w-3.5" /> Saved
              </span>
            )}
            <Button type="button" size="sm" variant="primary" disabled={savingFullstack} onClick={() => void handleSaveFullStack()}>
              {savingFullstack ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
              Save Full Stack settings
            </Button>
          </div>
        </div>
      </section>

      {/* Project skill runtime */}
      <section className="rounded-lg border border-border bg-surface/80 p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-2.5">
            <Sparkles className="h-4 w-4 text-ember-hot mt-0.5" />
            <div>
              <h2 className="text-base font-semibold text-foreground">Project skills</h2>
              <p className="text-xs text-slate-400 mt-0.5">
                Enable skills for this project. Forge loads at most four only when their activation guidance matches the task.
              </p>
            </div>
          </div>
          <Badge variant="outline">{enabledSkillIds.length} enabled</Badge>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-1">
            <p className="text-xs text-muted-foreground">Import a reviewed ZIP containing SKILL.md and optional references/*.md. Executable files are rejected.</p>
            <label className="inline-flex items-center gap-1.5 text-xs text-slate-400">
              <input type="checkbox" checked={replaceImportedSkill} onChange={(e) => setReplaceImportedSkill(e.target.checked)} className="accent-orange-500" /> Replace existing package with same skill ID
            </label>
          </div>
          <label className="inline-flex items-center gap-2 rounded-lg border border-border px-3 py-2 text-xs text-slate-200 cursor-pointer hover:bg-background/70">
            {skillImporting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
            Import skill ZIP
            <input type="file" accept=".zip,application/zip" className="sr-only" disabled={skillImporting} onChange={(e) => { void handleImportSkill(e.target.files?.[0]); e.currentTarget.value = ""; }} />
          </label>
        </div>
        <input
          type="search"
          value={skillSearch}
          onChange={(e) => setSkillSearch(e.target.value)}
          placeholder="Search the installed skill library…"
          aria-label="Search installed skills"
          className="w-full rounded-lg border border-border bg-background/70 px-3 py-2 text-xs text-slate-100 placeholder:text-muted-foreground focus:outline-none focus:border-ember/60"
        />

        {skillsError && !loadingSkills && (
          <div role="alert" className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200">
            {skillsError}
            <button type="button" onClick={() => void loadSkills()} className="ml-2 underline">Reload skills</button>
          </div>
        )}
        {loadingSkills ? (
          <div className="flex items-center gap-2 py-4 text-xs text-slate-400">
            <Loader2 className="h-3.5 w-3.5 animate-spin" /> Discovering installed skills…
          </div>
        ) : skillsLoadFailed ? null : visibleSkills.length === 0 ? (
          <p className="py-4 text-xs text-muted-foreground">
            {skills.length === 0 ? "No valid SKILL.md packages were discovered in the configured skill roots." : "No skills match this search."}
          </p>
        ) : (
          <div className="max-h-[420px] space-y-2 overflow-y-auto pr-1">
            {visibleSkills.map((skill) => (
              <div key={skill.skill_id} className="flex items-start gap-3 rounded-xl border border-border bg-background/40 p-3 hover:bg-background/70">
                <input
                  aria-label={`Enable ${skill.name} for this project`}
                  type="checkbox"
                  checked={enabledSkillIds.includes(skill.skill_id)}
                  onChange={(e) => toggleSkill(skill.skill_id, e.target.checked)}
                  className="mt-0.5 accent-orange-500"
                />
                <span className="min-w-0 flex-1 space-y-1">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-semibold text-slate-100">{skill.name}</span>
                    <span className="text-xs text-muted-foreground font-mono">{skill.skill_id}</span>
                    {skill.version && <Badge variant="outline" className="text-xs">v{skill.version}</Badge>}
                  </span>
                  <span className="block text-xs leading-relaxed text-slate-400">{skill.description}</span>
                  <span className="block text-xs text-muted-foreground">
                    Source: {skill.source} · {skill.license || "License unspecified"} · {skill.trust_status}
                  </span>
                  <span className="flex flex-wrap items-center gap-3 pt-1">
                    <label className="inline-flex items-center gap-1.5 text-xs text-slate-400">
                      <input type="checkbox" checked={globalSkillIds.includes(skill.skill_id)} onChange={(e) => void toggleGlobalSkill(skill.skill_id, e.target.checked)} className="accent-orange-500" /> Enable globally
                    </label>
                    {skill.trust_status === "reviewed" ? (
                      <button type="button" onClick={() => void handleReviewSkill(skill.skill_id, "unreviewed")} className="text-xs text-amber-300 hover:underline">Revoke review</button>
                    ) : skill.trust_status === "rejected" ? (
                      <button type="button" onClick={() => void handleReviewSkill(skill.skill_id, "unreviewed")} className="text-xs text-amber-300 hover:underline">Clear rejection</button>
                    ) : (
                      <>
                        <button type="button" onClick={() => void handleReviewSkill(skill.skill_id, "reviewed")} className="text-xs text-emerald-300 hover:underline">Mark reviewed</button>
                        <button type="button" onClick={() => void handleReviewSkill(skill.skill_id, "rejected")} className="text-xs text-rose-300 hover:underline">Reject skill</button>
                      </>
                    )}
                  </span>
                </span>
              </div>
            ))}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
          <p className="max-w-2xl text-xs text-muted-foreground">
            Skills are untrusted reference guidance. They cannot bypass Forge approvals or security rules; skill scripts are never auto-executed.
          </p>
          <div className="flex items-center gap-2 shrink-0">
            {skillsSaved && <span className="inline-flex items-center gap-1 text-xs text-emerald-400"><CheckCircle2 className="h-3.5 w-3.5" /> Saved</span>}
            <Button type="button" size="sm" variant="primary" disabled={savingSkills || loadingSkills || skillsLoadFailed} onClick={() => void handleSaveSkills()}>
              {savingSkills ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
              Save skills
            </Button>
          </div>
        </div>
      </section>

      {/* Expandable Project Instructions & Shared Memory */}
      <section className="rounded-lg border border-border bg-surface/80 overflow-hidden">
        <button
          type="button"
          onClick={() => setMemoryOpen((v) => !v)}
          aria-controls="project-memory"
          aria-expanded={memoryOpen}
          className="w-full flex items-center justify-between gap-3 px-5 py-4 text-left hover:bg-surface-elevated/50 transition cursor-pointer"
        >
          <div className="flex items-center gap-2.5">
            <BookOpen className="h-4 w-4 text-ember-hot shrink-0" />
            <div>
              <h2 className="text-base font-semibold text-foreground">Project instructions and memory</h2>
              <p className="text-xs text-slate-400 mt-0.5">
                Shared architecture decisions, API contracts, data models, conventions, constraints, and project-wide instructions.
              </p>
            </div>
          </div>
          {memoryOpen ? <ChevronDown className="h-4 w-4 text-slate-400" /> : <ChevronRight className="h-4 w-4 text-slate-400" />}
        </button>

        {memoryOpen && (
          <div id="project-memory" className="border-t border-border px-5 py-5 space-y-4">
            <label className="block space-y-1.5">
              <span className="text-xs font-medium text-slate-300">Project instructions (optional)</span>
              <textarea
                rows={3}
                value={instructions}
                onChange={(e) => {
                  setInstructions(e.target.value);
                  setMemorySaved(false);
                }}
                placeholder="Notes or coding guidance for Forge when working in this project…"
                className="w-full rounded-lg border border-border bg-background/70 px-3 py-2 text-sm text-slate-100 placeholder:text-muted-foreground focus:outline-none focus:border-ember/60"
              />
            </label>

            <div className="grid gap-3 md:grid-cols-2">
              {(
                [
                  ["architecture_decisions", "Architecture decisions", "Key system boundaries and design choices…"],
                  ["api_contracts", "API contracts", "Shared request/response shapes between frontend and backend…"],
                  ["data_models", "Data models", "Core tables, entities, and schema invariants…"],
                  ["conventions", "Conventions", "Naming, formatting, testing, and error handling conventions…"],
                  ["constraints", "Known constraints", "Platform limits, compatibility rules, or off-limits areas…"],
                ] as const
              ).map(([field, label, placeholder]) => (
                <label key={field} className="block space-y-1">
                  <span className="text-xs font-medium text-slate-300">{label}</span>
                  <textarea
                    rows={3}
                    value={memory[field]}
                    onChange={(e) => {
                      setMemory((prev) => ({ ...prev, [field]: e.target.value }));
                      setMemorySaved(false);
                    }}
                    placeholder={placeholder}
                    className="w-full rounded-lg border border-border bg-background/70 px-3 py-2 text-xs text-slate-100 placeholder:text-muted-foreground focus:outline-none focus:border-ember/60"
                  />
                </label>
              ))}
            </div>

            <div className="flex items-center justify-end gap-3 pt-1">
              {memorySaved && (
                <span className="inline-flex items-center gap-1 text-xs text-emerald-400">
                  <CheckCircle2 className="h-3.5 w-3.5" /> Saved
                </span>
              )}
              <Button type="button" size="sm" variant="primary" disabled={savingMemory} onClick={() => void handleSaveMemoryAndInstructions()}>
                {savingMemory ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
                Save instructions &amp; memory
              </Button>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
