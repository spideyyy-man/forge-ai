"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Layers, Loader2, RefreshCw, Search, Boxes, FileCode } from "lucide-react";
import { PageHeader } from "@/components/layout/page-header";
import { api } from "@/lib/api";
import { useUIStore } from "@/stores/ui-store";
import { IndexStatus, SymbolHit } from "@/types";

export default function IntelligencePage() {
  const { setIsPairingDialogOpen } = useUIStore();
  const [status, setStatus] = useState<IndexStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [indexing, setIndexing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SymbolHit[] | null>(null);
  const [searching, setSearching] = useState(false);

  const load = useCallback(async () => {
    try {
      setStatus(await api.getIndexStatus());
      setError(null);
    } catch (e: any) {
      setError(e.message || "Could not load index status.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const reindex = async () => {
    setIndexing(true);
    setError(null);
    try {
      await api.reindexWorkspace();
      await load();
    } catch (e: any) {
      setError(e.message || "Indexing failed.");
    } finally {
      setIndexing(false);
    }
  };

  const runSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = query.trim();
    if (!q) return;
    setSearching(true);
    setError(null);
    try {
      const res = await api.searchSymbols(q);
      setResults(res.results);
    } catch (e: any) {
      setError(e.message || "Search failed.");
      setResults([]);
    } finally {
      setSearching(false);
    }
  };

  const stats = status?.stats;
  const connected = status?.connected;
  const hasIndex = !!stats && stats.files > 0;

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 pb-8">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-ember/25 bg-ember/5 px-4 py-3 text-xs text-slate-200">
        <span>Repository maps and indexing now live inside each project&apos;s details page.</span>
        <Link href="/projects" className="font-semibold text-ember-hot hover:underline">
          Go to Projects →
        </Link>
      </div>
      <PageHeader
        title="Code intelligence"
        description={
          <>
            Symbol index of your active workspace, built by the local agent.
            {status?.workspace_path ? <span className="break-all font-mono"> · {status.workspace_path}</span> : null}
          </>
        }
        actions={
          connected && (
            <Button size="sm" variant="outline" onClick={reindex} disabled={indexing}>
              {indexing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
              {indexing ? "Indexing…" : hasIndex ? "Reindex" : "Index now"}
            </Button>
          )
        }
      />

      {error && (
        <div role="alert" className="text-xs text-rose-300 bg-rose-500/10 border border-rose-500/25 rounded-lg px-3 py-2">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex items-center gap-2 text-slate-400 py-10 justify-center">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading index…
        </div>
      ) : !status ? (
        <Button size="sm" variant="outline" onClick={() => { setLoading(true); void load(); }}>
          Try again
        </Button>
      ) : !connected ? (
        <Card>
          <CardContent className="min-h-56 flex flex-col items-center justify-center text-center">
            <Layers className="h-8 w-8 text-indigo-400/50 mb-2" />
            <p className="text-xs font-semibold text-slate-300">No local agent connected</p>
            <p className="text-xs text-muted-foreground max-w-sm mt-1">
              Connect a paired agent and select a workspace to index your codebase. Indexing runs entirely on your
              machine.
            </p>
            <Button size="sm" className="mt-3 text-xs" onClick={() => setIsPairingDialogOpen(true)}>
              Connect agent
            </Button>
          </CardContent>
        </Card>
      ) : !hasIndex ? (
        <Card>
          <CardContent className="min-h-56 flex flex-col items-center justify-center text-center">
            <Boxes className="h-8 w-8 text-indigo-400/50 mb-2" />
            <p className="text-xs font-semibold text-slate-300">Workspace not indexed yet</p>
            <p className="text-xs text-muted-foreground max-w-sm mt-1">
              Click <span className="text-slate-300 font-medium">Index now</span> to scan the active workspace and build
              the symbol index (Python &amp; TypeScript/JavaScript).
            </p>
          </CardContent>
        </Card>
      ) : (
        <>
          {/* Real stats from the agent's index */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <StatTile label="Files indexed" value={stats!.files} />
            <StatTile label="Symbols" value={stats!.symbols} />
            <StatTile label="Lines of code" value={stats!.total_lines} />
            <StatTile label="Languages" value={stats!.languages.length} />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            {/* Symbol search */}
            <Card className="md:col-span-2">
              <CardHeader className="pb-3">
                <CardTitle className="text-sm">Symbol search</CardTitle>
                <CardDescription>Find functions, classes, and components across the codebase.</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                <form onSubmit={runSearch} className="flex items-center gap-2">
                  <div className="flex min-w-0 items-center gap-2 flex-1 focus-within:border-iris-bright bg-[var(--color-surface-elevated)] border border-[var(--color-border)] rounded-lg px-2.5">
                    <Search className="h-3.5 w-3.5 text-muted-foreground" />
                    <input
                      aria-label="Search symbols"
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                      placeholder="e.g. handleSave, ConnectionManager…"
                      className="min-w-0 flex-1 bg-transparent text-sm text-slate-100 placeholder:text-muted-foreground focus:outline-none py-2"
                    />
                  </div>
                  <Button size="sm" type="submit" disabled={searching || !query.trim()} aria-label="Search">
                    {searching ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : "Search"}
                  </Button>
                </form>
                {results !== null && (
                  <div className="space-y-1 max-h-80 overflow-y-auto">
                    {results.length === 0 ? (
                      <p className="text-xs text-muted-foreground py-2">No symbols matched “{query}”.</p>
                    ) : (
                      results.map((r, i) => (
                        <div key={i} className="flex flex-wrap items-center gap-2 text-xs rounded-lg bg-[var(--color-surface-elevated)] px-2.5 py-1.5">
                          <FileCode className="h-3.5 w-3.5 text-indigo-400 shrink-0" />
                          <span className="font-mono text-slate-200">{r.name}</span>
                          <Badge variant="outline" className="text-xs py-0 px-1.5">{r.kind}</Badge>
                          <span className="text-xs text-muted-foreground break-all ml-auto font-mono">
                            {r.file_path}:{r.line}
                          </span>
                        </div>
                      ))
                    )}
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Language + symbol-kind breakdown */}
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-sm">Breakdown</CardTitle>
                <CardDescription>By language &amp; symbol kind</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <div>
                  <p className="text-xs font-medium text-slate-400 mb-1.5">Languages</p>
                  <div className="flex flex-wrap gap-1.5">
                    {stats!.languages.map((l) => (
                      <Badge key={l.language} variant="outline" className="text-xs bg-[var(--color-surface)]">
                        {l.language} · {l.files}
                      </Badge>
                    ))}
                  </div>
                </div>
                {stats!.symbol_kinds.length > 0 && (
                  <div>
                    <p className="text-xs font-medium text-slate-400 mb-1.5">Symbol kinds</p>
                    <div className="flex flex-wrap gap-1.5">
                      {stats!.symbol_kinds.map((k) => (
                        <Badge key={k.kind} variant="outline" className="text-xs bg-[var(--color-surface)]">
                          {k.kind} · {k.count}
                        </Badge>
                      ))}
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

function StatTile({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-lg border border-border bg-surface p-4">
      <p className="text-xs text-slate-400">{label}</p>
      <p className="text-xl font-bold text-foreground tabular-nums">{value.toLocaleString()}</p>
    </div>
  );
}
