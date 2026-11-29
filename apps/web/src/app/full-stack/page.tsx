"use client";

import React, { useEffect, useMemo, useState } from "react";
import { Blocks, BookOpen, Check, Code2, Layers3, Loader2, Plus, Save, Server, Settings2 } from "lucide-react";
import { api } from "@/lib/api";
import { Project, Workspace } from "@/types";

type Role = "frontend" | "backend" | "fullstack";
type Workstream = { path: string; install_command: string; dev_command: string; build_command: string; test_command: string; system_prompt: string };
type FullStackConfig = { enabled: boolean; default_role: Role; shared_memory: string; frontend: Workstream; backend: Workstream };

const starter: FullStackConfig = {
  enabled: true,
  default_role: "fullstack",
  shared_memory: "",
  frontend: {
    path: "frontend", install_command: "", dev_command: "", build_command: "", test_command: "",
    system_prompt: "Own the frontend workstream. Inspect the existing UI, routes, components, styles, and client state before editing. Keep the experience accessible and responsive. Use the frontend's existing design system and patterns. Do not change backend contracts without documenting the required API change.",
  },
  backend: {
    path: "backend", install_command: "", dev_command: "", build_command: "", test_command: "",
    system_prompt: "Own the backend workstream. Inspect the existing routes, schemas, models, migrations, services, and tests before editing. Preserve authorization, validation, data integrity, and API compatibility. Do not change frontend behavior without documenting the required client change.",
  },
};
const input = "w-full rounded-xl border border-border bg-black/30 px-3 py-2.5 text-sm text-slate-100 placeholder:text-slate-500 outline-none focus:border-ember/60 focus:ring-2 focus:ring-ember/20";
const label = "mb-1.5 block text-xs font-medium text-slate-300";

function isSafeRelativePath(value: string): boolean {
  const path = value.trim();
  if (!path || path === ".") return true;
  if (/^(?:[a-zA-Z]:[\\/]|[\\/])/.test(path)) return false;
  return !path.split(/[\\/]+/).includes("..");
}

function readConfig(project?: Project): FullStackConfig {
  const saved = project?.settings?.full_stack;
  if (!saved || typeof saved !== "object") return structuredClone(starter);
  return { ...structuredClone(starter), ...saved, frontend: { ...starter.frontend, ...(saved.frontend || {}) }, backend: { ...starter.backend, ...(saved.backend || {}) } };
}

function WorkstreamCard({ title, description, icon: Icon, value, onChange }: {
  title: string; description: string; icon: typeof Code2; value: Workstream; onChange: (next: Workstream) => void;
}) {
  const set = (key: keyof Workstream, next: string) => onChange({ ...value, [key]: next });
  const idPrefix = title.toLowerCase();
  return (
    <section className="space-y-4 rounded-2xl border border-border bg-surface/70 p-5 sm:p-6">
      <div className="flex items-start gap-3">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl border border-ember/20 bg-ember/10 text-ember-hot"><Icon className="h-5 w-5" /></span>
        <div><h2 className="font-display text-lg font-semibold text-white">{title}</h2><p className="mt-1 text-xs leading-5 text-slate-400">{description}</p></div>
      </div>
      <div>
        <label htmlFor={`${idPrefix}-path`} className={label}>Project folder, relative to project root</label>
        <input id={`${idPrefix}-path`} aria-invalid={!isSafeRelativePath(value.path)} className={`${input} ${isSafeRelativePath(value.path) ? "" : "border-rose-500/70 focus:border-rose-400 focus:ring-rose-500/20"}`} value={value.path} onChange={(e) => set("path", e.target.value)} placeholder="apps/web" />
        <p className={`mt-1.5 text-[11px] ${isSafeRelativePath(value.path) ? "text-slate-500" : "text-rose-300"}`}>
          {isSafeRelativePath(value.path) ? "Use a path like apps/web, or '.' for the project root." : "Use a project-relative path. Absolute paths and '..' are not allowed."}
        </p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {([
          ["install_command", "Install command", "npm ci"], ["dev_command", "Development command", "npm run dev"],
          ["build_command", "Build command", "npm run build"], ["test_command", "Test command", "npm test"],
        ] as const).map(([key, title, placeholder]) => {
          const fieldId = `${idPrefix}-${key}`;
          return <div key={key}><label htmlFor={fieldId} className={label}>{title}</label><input id={fieldId} className={input + " font-mono text-xs"} value={value[key]} onChange={(e) => set(key, e.target.value)} placeholder={placeholder} /></div>;
        })}
      </div>
      <p className="-mt-2 text-[11px] leading-5 text-slate-500">Commands run from this workstream folder and still require Forge approval before execution.</p>
      <div>
        <label htmlFor={`${idPrefix}-prompt`} className={label}>{title} system prompt</label>
        <textarea id={`${idPrefix}-prompt`} className={input + " min-h-36 resize-y leading-6"} value={value.system_prompt} onChange={(e) => set("system_prompt", e.target.value)} />
        <p className="mt-1.5 text-[11px] text-slate-500">Applied only when this workstream is selected. Forge safety and approval rules still apply.</p>
      </div>
    </section>
  );
}

export default function FullStackPage() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [config, setConfig] = useState<FullStackConfig>(() => structuredClone(starter));
  const [newName, setNewName] = useState("");
  const [workspaceId, setWorkspaceId] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const selected = useMemo(() => projects.find((p) => p.id === selectedId) || null, [projects, selectedId]);
  const invalidPaths = !isSafeRelativePath(config.frontend.path) || !isSafeRelativePath(config.backend.path);

  useEffect(() => {
    let active = true;
    Promise.all([api.getProjects(), api.getWorkspaces()])
      .then(([projectList, workspaceList]) => {
        if (!active) return;
        setProjects(projectList);
        setWorkspaces(workspaceList);
        const stored = window.localStorage.getItem("forge.fullstack.projectId");
        const current = (stored && projectList.some((p) => p.id === stored) ? stored : projectList[0]?.id) || "";
        setSelectedId(current);
        const selectedProject = projectList.find((p) => p.id === current);
        if (selectedProject) setConfig(readConfig(selectedProject));
        setWorkspaceId(workspaceList.find((w) => w.is_active)?.id || workspaceList[0]?.id || "");
        if (stored && !projectList.some((p) => p.id === stored)) window.localStorage.removeItem("forge.fullstack.projectId");
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "Could not load projects and folders."))
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!selected) return;
    window.localStorage.setItem("forge.fullstack.projectId", selected.id);
  }, [selected]);

  const updateStream = (side: "frontend" | "backend", value: Workstream) => setConfig((c) => ({ ...c, [side]: value }));

  const save = async () => {
    if (!selected) return;
    if (invalidPaths) {
      setError("Workstream folders must be relative to the project root and cannot contain '..'. Use '.' for the project root.");
      return;
    }
    setSaving(true); setError(""); setNotice("");
    try {
      const updated = await api.updateProject(selected.id, { settings: { ...(selected.settings || {}), full_stack: { ...config, enabled: true } } });
      setProjects((list) => list.map((p) => p.id === updated.id ? updated : p));
      setNotice("Saved. New Agent Studio tasks for this project will use these settings.");
    } catch (e: unknown) { setError(e instanceof Error ? e.message : "Could not save the project settings."); }
    finally { setSaving(false); }
  };

  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    const workspace = workspaces.find((w) => w.id === workspaceId);
    if (!workspace || !newName.trim()) return;
    if (invalidPaths) {
      setError("Workstream folders must be relative to the project root and cannot contain '..'. Use '.' for the project root.");
      return;
    }
    setCreating(true); setError(""); setNotice("");
    try {
      const project = await api.createProject({ workspace_id: workspace.id, name: newName.trim(), root_path: workspace.root_path, settings: { full_stack: { ...config, enabled: true } } });
      setProjects((list) => [project, ...list]);
      setSelectedId(project.id);
      setConfig(readConfig(project));
      window.localStorage.setItem("forge.fullstack.projectId", project.id);
      setNewName("");
      setNotice("Project created and selected for Agent Studio.");
    } catch (e: unknown) { setError(e instanceof Error ? e.message : "Could not create the project."); }
    finally { setCreating(false); }
  };

  if (loading) return <div className="grid min-h-[60vh] place-items-center text-sm text-slate-400"><Loader2 className="mr-2 inline h-4 w-4 animate-spin" />Loading Full Stack projects…</div>;

  return (
    <div className="mx-auto max-w-6xl space-y-6 pb-10">
      <header className="flex flex-col gap-4 border-b border-border pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div><div className="mb-2 flex items-center gap-2 text-ember-hot"><Blocks className="h-4 w-4" /><span className="text-xs font-semibold uppercase tracking-[0.18em]">Build workspace</span></div><h1 className="font-display text-3xl font-bold text-white">Full Stack</h1><p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">Keep frontend and backend workstreams separate while sharing project memory, architecture decisions, and conventions.</p></div>
        {selected && <div className="rounded-xl border border-emerald-500/20 bg-emerald-500/5 px-3.5 py-2 text-xs text-emerald-200"><Check className="mr-1.5 inline h-3.5 w-3.5" />Selected for new Agent Studio tasks</div>}
      </header>

      <section className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="rounded-2xl border border-border bg-surface/70 p-5 sm:p-6">
          <div className="mb-4 flex items-center gap-2"><Layers3 className="h-4 w-4 text-ember-hot" /><h2 className="font-semibold text-white">Choose a project</h2></div>
          {projects.length ? <div><label htmlFor="project-select" className={label}>Project</label><select id="project-select" className={input} value={selectedId} onChange={(e) => { const nextId = e.target.value; setSelectedId(nextId); const nextProject = projects.find((project) => project.id === nextId); if (nextProject) setConfig(readConfig(nextProject)); setError(""); setNotice(""); }}>{projects.map((p) => <option key={p.id} value={p.id}>{p.name} — {p.root_path}</option>)}</select>{selected && <p className="mt-2 break-all font-mono text-[11px] text-slate-500">{selected.root_path}</p>}</div> : <p className="mb-4 text-sm leading-6 text-slate-400">No projects yet. Create one from a registered local folder.</p>}
          <form onSubmit={create} className="mt-5 grid gap-3 border-t border-border pt-5 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
            <div><label htmlFor="new-project-name" className={label}>New project name</label><input id="new-project-name" className={input} value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="My full stack app" /></div>
            <div><label htmlFor="new-project-workspace" className={label}>Project folder</label><select id="new-project-workspace" className={input} value={workspaceId} onChange={(e) => setWorkspaceId(e.target.value)} disabled={!workspaces.length}>{workspaces.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select></div>
            <button type="submit" disabled={!newName.trim() || !workspaceId || creating} className="inline-flex h-10 items-center justify-center gap-2 rounded-xl border border-border-strong bg-surface-elevated px-4 text-sm font-medium text-slate-100 hover:border-ember/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60 disabled:opacity-50"><Plus className="h-4 w-4" />{creating ? "Creating…" : "Create project"}</button>
          </form>
          {!workspaces.length && <p className="mt-2 text-xs text-amber-200">Add a connected folder in Agent Studio first.</p>}
        </div>
        <aside className="rounded-2xl border border-border bg-surface/70 p-5"><div className="mb-3 flex items-center gap-2"><BookOpen className="h-4 w-4 text-iris-bright" /><h2 className="font-semibold text-white">Shared project memory</h2></div><p className="mb-3 text-xs leading-5 text-slate-400">Durable facts both sides need: architecture decisions, API contracts, data models, conventions, and known constraints.</p><textarea aria-label="Shared project memory" className={input + " min-h-[230px] resize-y leading-6"} value={config.shared_memory} onChange={(e) => setConfig((c) => ({ ...c, shared_memory: e.target.value }))} placeholder="Example: The frontend uses Next.js App Router. The API is FastAPI. Contracts are documented in docs/api.md." /></aside>
      </section>

      <section className="rounded-2xl border border-border bg-surface/50 p-5 sm:p-6"><div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between"><div><div className="flex items-center gap-2"><Settings2 className="h-4 w-4 text-ember-hot" /><h2 className="font-semibold text-white">Task work mode</h2></div><p className="mt-1 text-xs text-slate-400">Choose which role Agent Studio uses for new tasks.</p></div><select aria-label="Default task work mode" className={input + " md:max-w-xs"} value={config.default_role} onChange={(e) => setConfig((c) => ({ ...c, default_role: e.target.value as Role }))}><option value="fullstack">Full stack — coordinate both sides</option><option value="frontend">Frontend only</option><option value="backend">Backend only</option></select></div></section>

      <div className="grid gap-5 xl:grid-cols-2">
        <WorkstreamCard title="Frontend" description="Its own folder, commands, and role-specific prompt." icon={Code2} value={config.frontend} onChange={(v) => updateStream("frontend", v)} />
        <WorkstreamCard title="Backend" description="A separate folder, build environment, and role-specific prompt." icon={Server} value={config.backend} onChange={(v) => updateStream("backend", v)} />
      </div>

      {(error || notice) && <div role={error ? "alert" : "status"} className={error ? "rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200" : "rounded-xl border border-emerald-500/25 bg-emerald-500/5 px-4 py-3 text-sm text-emerald-200"}>{error || notice}</div>}
      <div className="sticky bottom-3 flex justify-end"><button type="button" onClick={() => void save()} disabled={!selected || saving || invalidPaths} className="inline-flex h-11 items-center gap-2 rounded-xl bg-gradient-to-r from-ember-hot to-ember-deep px-5 text-sm font-semibold text-white shadow-lg shadow-orange-950/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember-hot focus-visible:ring-offset-2 focus-visible:ring-offset-surface disabled:opacity-50"><Save className="h-4 w-4" />{saving ? "Saving…" : "Save Full Stack setup"}</button></div>
    </div>
  );
}
