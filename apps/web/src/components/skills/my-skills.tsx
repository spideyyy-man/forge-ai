"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { FolderUp, Loader2, Search } from "lucide-react";
import { api } from "@/lib/api";
import { findSkills, uploadBatches, type SkippedSkill } from "@/lib/skill-folder";
import { Button } from "@/components/ui/button";
import type { SkillCatalogItem } from "@/types";

const PAGE = 50;
const MAX_ON = 100; // the server's limit for skills used in every project

export function MySkills() {
  const [skills, setSkills] = useState<SkillCatalogItem[]>([]);
  const [on, setOn] = useState<string[]>([]);
  const [isOwner, setIsOwner] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const [result, setResult] = useState<{ imported: number; skipped: SkippedSkill[] } | null>(null);
  const [saving, setSaving] = useState(false);
  const [query, setQuery] = useState("");
  const [shown, setShown] = useState(PAGE);

  const load = useCallback(async () => {
    try {
      const catalog = await api.getSkills();
      setSkills(catalog.skills);
      setOn(catalog.global_enabled_skill_ids ?? []);
      setIsOwner(Boolean(catalog.is_site_owner));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load your skills.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const matches = useMemo(() => {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    return skills
      .filter((s) => words.every((word) => `${s.skill_id} ${s.name} ${s.description}`.toLowerCase().includes(word)))
      .sort((a, b) => Number(Boolean(b.globally_enabled)) - Number(Boolean(a.globally_enabled)));
  }, [skills, query]);

  const importFolder = async (picked: File[]) => {
    setResult(null);
    setError(null);
    const { skills: found, skipped } = findSkills(picked);
    if (!found.length && !skipped.length) {
      setError("That folder has no skills. Choose a folder whose subfolders contain a SKILL.md file.");
      return;
    }
    let imported = 0;
    let done = 0;
    setProgress({ done, total: found.length });
    try {
      for (const batch of uploadBatches(found)) {
        const packages = await Promise.all(
          batch.map(async ({ skill_id, files }) => ({
            skill_id,
            files: Object.fromEntries(
              await Promise.all(Object.entries(files).map(async ([path, file]) => [path, await file.text()] as const)),
            ),
          })),
        );
        const saved = await api.importSkillFolder(packages);
        imported += saved.imported.length;
        skipped.push(...saved.skipped);
        done += batch.length;
        setProgress({ done, total: found.length });
      }
    } catch (err) {
      const reason = err instanceof Error ? err.message : "The upload failed.";
      setError(`Import stopped after ${done} of ${found.length} skills: ${reason} Choose the folder again to finish.`);
    } finally {
      setResult({ imported, skipped });
      setProgress(null);
      await load();
    }
  };

  const toggle = async (skillId: string, checked: boolean) => {
    const previous = on;
    const next = checked ? [...on, skillId] : on.filter((id) => id !== skillId);
    setOn(next);
    setSaving(true);
    setError(null);
    try {
      await api.updateGlobalSkillPreferences(next);
    } catch (err) {
      setOn(previous);
      setError(err instanceof Error ? err.message : "Could not save that change.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-4 rounded-lg border border-border bg-surface p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="max-w-[60ch] text-sm leading-6">
          <h2 className="font-semibold text-foreground">{isOwner ? "Add skills for everyone on this site" : "Import skills from your PC"}</h2>
          <p className="text-muted-foreground">
            Choose your skills folder, such as <code className="font-mono text-xs">C:\Users\you\.claude\skills</code>. Forge
            uploads only the Markdown text in it, never scripts.{" "}
            {isOwner
              ? "You own this site, so every account gets these skills, and the ones you turn on are on for them by default."
              : "Skills you import are private to your account."}
          </p>
        </div>
        <label
          className={`inline-flex h-9 shrink-0 items-center justify-center gap-2 rounded-md bg-primary px-4 text-sm font-semibold text-on-primary focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-iris ${
            progress ? "opacity-50" : "cursor-pointer hover:bg-primary-hover"
          }`}
        >
          {progress ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <FolderUp className="h-4 w-4" aria-hidden="true" />}
          {progress ? `Importing ${progress.done} of ${progress.total}` : "Import folder"}
          <input
            type="file"
            className="sr-only"
            disabled={progress !== null}
            {...{ webkitdirectory: "" }}
            onChange={(e) => {
              const picked = [...(e.target.files ?? [])];
              e.target.value = "";
              if (picked.length) void importFolder(picked);
            }}
          />
        </label>
      </div>

      {error && (
        <p role="alert" className="rounded-md border border-danger/40 bg-danger/10 p-3 text-sm text-rose-200">
          {error}
        </p>
      )}
      {result && (
        <div role="status" className="rounded-md border border-success/40 bg-success/10 p-3 text-sm">
          Imported {result.imported} {result.imported === 1 ? "skill" : "skills"}. Turn on the ones you want Forge to use.
          {result.skipped.length > 0 && (
            <details className="mt-1">
              <summary className="cursor-pointer">{result.skipped.length} skipped</summary>
              <ul className="mt-2 max-h-48 space-y-1 overflow-y-auto text-muted-foreground">
                {result.skipped.map((s, i) => (
                  <li key={i}>
                    {s.skill_id}: {s.reason}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}

      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <label className="relative block sm:w-80">
          <span className="sr-only">Search skills</span>
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-muted" aria-hidden="true" />
          <input
            type="search"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setShown(PAGE);
            }}
            placeholder="Search skills"
            className="h-9 w-full rounded-md border border-border-strong bg-background pl-9 pr-3 text-sm placeholder:text-muted focus:border-iris"
          />
        </label>
        <p className="text-sm text-muted-foreground">
          {skills.length} skills, {on.length} of {MAX_ON} turned on. Forge uses up to 4 that match each task.
        </p>
      </div>

      {loading ? (
        <p className="flex items-center gap-2 py-10 text-sm text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> Loading your skills…
        </p>
      ) : matches.length === 0 ? (
        <p className="py-10 text-sm text-muted-foreground">
          {skills.length ? "No skill matches that search." : "No skills yet. Import a folder to add some."}
        </p>
      ) : (
        <ul className="divide-y divide-border border-y border-border">
          {matches.slice(0, shown).map((skill) => (
            <li key={skill.skill_id}>
              <label className="flex cursor-pointer items-start gap-3 py-3">
                <input
                  type="checkbox"
                  className="mt-1 h-4 w-4 shrink-0 accent-primary"
                  checked={on.includes(skill.skill_id)}
                  disabled={saving || skill.trust_status === "rejected" || (on.length >= MAX_ON && !on.includes(skill.skill_id))}
                  onChange={(e) => void toggle(skill.skill_id, e.target.checked)}
                />
                <span className="min-w-0">
                  <span className="block text-sm font-medium text-foreground">{skill.name}</span>
                  <span className="line-clamp-2 text-sm leading-6 text-muted-foreground">{skill.description}</span>
                </span>
              </label>
            </li>
          ))}
        </ul>
      )}
      {matches.length > shown && (
        <Button type="button" variant="secondary" onClick={() => setShown(shown + PAGE)}>
          Show more
        </Button>
      )}
    </div>
  );
}
