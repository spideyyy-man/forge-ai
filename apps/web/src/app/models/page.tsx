"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { PageHeader, primaryLink, secondaryLink } from "@/components/layout/page-header";
import { api } from "@/lib/api";
import { detectProvider } from "@/lib/detect-provider";
import { useDeviceStore } from "@/stores/device-store";
import { ProviderAccount } from "@/types";
import {
  Search,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  ExternalLink,
  KeyRound,
  Loader2,
  ShieldCheck,
} from "lucide-react";

type Catalog = {
  id: string;
  type: string; // backend ProviderType enum value (what we persist)
  name: string;
  desc: string;
  keyUrl: string | null; // where to obtain an API key
  local?: boolean;
  custom?: boolean; // OpenAI-compatible endpoint: needs a base URL (freellmapi, LM Studio, vLLM…)
  free?: string; // short label if the provider offers free usage; omit if paid-only
};

// Provider catalog. `type` must match a backend ProviderType enum value.
// `keyUrl` points at each provider's official API-key console.
// `free` reflects the provider's free offering at the time of writing — these change,
// so the UI shows a "confirm current limits" caveat.
const PROVIDERS: Catalog[] = [
  { id: "nvidia", type: "NVIDIA", name: "NVIDIA NIM", desc: "Llama 3, DeepSeek-R1 and more via NVIDIA inference.", keyUrl: "https://build.nvidia.com/settings/api-keys", free: "Free credits to start" },
  { id: "gemini", type: "GOOGLE", name: "Google Gemini", desc: "Long-context, multimodal models.", keyUrl: "https://aistudio.google.com/app/apikey", free: "Free tier (rate-limited)" },
  { id: "groq", type: "GROQ", name: "Groq", desc: "Very low-latency inference on LPUs.", keyUrl: "https://console.groq.com/keys", free: "Free tier (rate-limited)" },
  { id: "cerebras", type: "CEREBRAS", name: "Cerebras", desc: "High-throughput token generation.", keyUrl: "https://cloud.cerebras.ai/platform/apikeys", free: "Free tier (daily limits)" },
  { id: "deepseek", type: "DEEPSEEK", name: "DeepSeek", desc: "DeepSeek-Coder and V3 reasoning models.", keyUrl: "https://platform.deepseek.com/api_keys" },
  { id: "openrouter", type: "OPENROUTER", name: "OpenRouter", desc: "One key, many models — unified gateway.", keyUrl: "https://openrouter.ai/keys", free: "Free models available (:free)" },
  { id: "mistral", type: "MISTRAL", name: "Mistral AI", desc: "Codestral and Mistral Large.", keyUrl: "https://console.mistral.ai/api-keys/", free: "Free experiment tier" },
  { id: "anthropic", type: "ANTHROPIC", name: "Anthropic", desc: "Claude models for coding and reasoning.", keyUrl: "https://console.anthropic.com/settings/keys" },
  { id: "openai", type: "OPENAI", name: "OpenAI", desc: "GPT models and tool use.", keyUrl: "https://platform.openai.com/api-keys" },
  { id: "github", type: "GITHUB", name: "GitHub Models", desc: "Free models (GPT-4o, Llama, Phi, Mistral) using a GitHub token.", keyUrl: "https://github.com/settings/tokens", free: "Free with a GitHub account" },
  { id: "sambanova", type: "SAMBANOVA", name: "SambaNova", desc: "Very fast Llama inference on RDUs.", keyUrl: "https://cloud.sambanova.ai/apis", free: "Free tier (rate-limited)" },
  { id: "dahl", type: "DAHL", name: "Dahl Inference", desc: "OpenAI-compatible access to MiniMax, DeepSeek and GLM models.", keyUrl: "https://inference.dahl.global/", free: "Token allocation required" },
  { id: "ollama", type: "OLLAMA", name: "Ollama (Local)", desc: "Fully private, local inference — no key needed.", keyUrl: null, local: true, free: "Free — runs locally" },
  { id: "custom", type: "CUSTOM", name: "Custom / OpenAI-compatible", desc: "Any OpenAI-compatible endpoint — freellmapi router, LM Studio, vLLM, or a proxy.", keyUrl: null, custom: true, free: "Depends on endpoint" },
];

const hasFreeUse = (p: Catalog) => Boolean(p.free) && !p.custom && p.id !== "dahl";

// Where a newcomer without a key should start.
const STARTERS = ["groq", "gemini", "openrouter"].map((id) => PROVIDERS.find((p) => p.id === id)!);

// One OpenRouter key reaches free and paid models, so a new key starts on free ones only.
const newKeySettings = (type: string) => (type === "OPENROUTER" ? { settings: { free_only: true } } : {});

export default function ModelsPage() {
  const [query, setQuery] = useState("");
  const [freeOnly, setFreeOnly] = useState(false);
  const [accounts, setAccounts] = useState<ProviderAccount[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [configuring, setConfiguring] = useState<Catalog | null>(null);
  const [apiKey, setApiKey] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [quickKey, setQuickKey] = useState("");
  const [replacing, setReplacing] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState<string | null>(null);
  const [toggling, setToggling] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; msg: string } | null>(null);

  const refresh = async () => {
    setLoadError(null);
    try {
      const list = await api.getProviders();
      setAccounts(list);
      useDeviceStore.getState().fetchProviders();
    } catch (err: any) {
      setLoadError(err.message || "Could not load configured providers. Check that the backend is online.");
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => {
    refresh();
  }, []);

  // Close the configure dialog on Escape.
  useEffect(() => {
    if (!configuring) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setConfiguring(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [configuring]);

  // Map ProviderType -> its configured accounts (multiple keys per provider → rotation).
  const byType = useMemo(() => {
    const m = new Map<string, ProviderAccount[]>();
    for (const a of accounts) {
      const k = a.provider_type.toUpperCase();
      m.set(k, [...(m.get(k) || []), a]);
    }
    return m;
  }, [accounts]);
  const acctsFor = (type: string) => byType.get(type) || [];

  const handleDelete = async (id: string) => {
    // Deleting a key is destructive and can't be undone — confirm first.
    if (!window.confirm("Remove this API key? The agent can no longer use this provider until you add a key again.")) return;
    try {
      await api.deleteProvider(id);
      await refresh();
    } catch (err: any) {
      setFeedback({ type: "err", msg: err.message || "Could not remove the key." });
    }
  };

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return PROVIDERS.filter(
      (p) => (!freeOnly || hasFreeUse(p)) && `${p.name} ${p.id} ${p.desc}`.toLowerCase().includes(q)
    );
  }, [query, freeOnly]);

  const openConfigure = (p: Catalog) => {
    setConfiguring(p);
    setApiKey("");
    setReplacing(null);
    if (p.local) {
      setBaseUrl(acctsFor(p.type)[0]?.base_url || "http://localhost:11434");
    } else if (p.custom) {
      setBaseUrl(acctsFor(p.type)[0]?.base_url || "");
    } else {
      setBaseUrl("");
    }
    setFeedback(null);
  };

  const handleToggleEnabled = async (account: ProviderAccount) => {
    setToggling(account.id);
    setFeedback(null);
    try {
      await api.updateProvider(account.id, { is_enabled: !account.is_enabled });
      await refresh();
    } catch (err: any) {
      setFeedback({ type: "err", msg: err.message || "Could not update provider status." });
    } finally {
      setToggling(null);
    }
  };

  const handleFreeOnly = async (list: ProviderAccount[], free_only: boolean) => {
    setFeedback(null);
    try {
      await Promise.all(list.map((a) => api.updateProvider(a.id, { settings: { ...a.settings, free_only } })));
      setFeedback({
        type: "ok",
        msg: free_only
          ? "OpenRouter will use free models only."
          : "OpenRouter may now use paid models, billed to your OpenRouter account.",
      });
    } catch (err: any) {
      setFeedback({ type: "err", msg: err.message || "Could not change this setting." });
    } finally {
      await refresh();
    }
  };

  const handleSave = async () => {
    if (!configuring) return;
    if (!configuring.local && !apiKey.trim()) {
      setFeedback({ type: "err", msg: "Enter an API key first." });
      return;
    }
    if (configuring.custom && !baseUrl.trim()) {
      setFeedback({ type: "err", msg: "Enter the endpoint base URL (e.g. http://localhost:8080/v1)." });
      return;
    }
    setSaving(true);
    setFeedback(null);
    try {
      if (replacing) {
        const updated = await api.updateProvider(replacing, { api_key: apiKey.trim() });
        setApiKey("");
        setReplacing(null);
        await handleTest(updated);
        return;
      }
      const created = await api.createProvider({
        provider_type: configuring.type,
        display_name: configuring.name,
        ...newKeySettings(configuring.type),
        ...(configuring.local ? {} : { api_key: apiKey.trim() }),
        ...(configuring.custom || configuring.local ? { base_url: baseUrl.trim() || "http://localhost:11434" } : {}),
      });
      setApiKey("");
      await handleTest(created);
    } catch (err: any) {
      setFeedback({ type: "err", msg: err.message || "Could not save provider." });
    } finally {
      setSaving(false);
    }
  };

  const quickMatch = PROVIDERS.find((p) => p.type === detectProvider(quickKey));

  const handleQuickAdd = async () => {
    if (!quickMatch) return;
    setSaving(true);
    setFeedback(null);
    try {
      const created = await api.createProvider({
        provider_type: quickMatch.type,
        display_name: quickMatch.name,
        api_key: quickKey.trim(),
        ...newKeySettings(quickMatch.type),
      });
      setQuickKey("");
      await handleTest(created);
    } catch (err: any) {
      setFeedback({ type: "err", msg: err.message || "Could not save the key." });
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async (account: ProviderAccount) => {
    setTesting(account.id);
    setFeedback(null);
    try {
      const res = await api.testProvider(account.id);
      if (res.success) {
        setFeedback({ type: "ok", msg: `${res.models_found == null ? "Key accepted" : `Connected — ${res.models_found} models`}, ${Math.round(res.latency_ms ?? 0)}ms.` });
      } else {
        setFeedback({ type: "err", msg: res.error || "Validation failed." });
      }
      await refresh();
    } catch (err: any) {
      setFeedback({ type: "err", msg: err.message || "Test request failed." });
    } finally {
      setTesting(null);
    }
  };

  const configuredCount = accounts.length;
  const enabledCount = accounts.filter((a) => a.is_enabled).length;
  const { activeProject, activeWorkspace } = useDeviceStore();
  const hasProjectSelected = !!(activeProject || activeWorkspace);

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 pb-8">
      <PageHeader
        title="Models"
        description="Add a provider once and every project can use it. Keys stay encrypted on the server."
        actions={
          !loading && !loadError && (
            <>
              <Badge variant={enabledCount > 0 ? "success" : "outline"}>
                {enabledCount > 0 ? `${enabledCount} enabled` : `${configuredCount} configured`}
              </Badge>
              {enabledCount > 0 && (
                <Link href={hasProjectSelected ? "/agent-studio" : "/"} className={primaryLink}>
                  {hasProjectSelected ? "Start building →" : "Next: chat or finish setup →"}
                </Link>
              )}
            </>
          )
        }
      />

      {!loading && !loadError && accounts.length === 0 && (
        <section aria-labelledby="start-free" className="space-y-4 rounded-xl border border-border bg-surface p-4 sm:p-6">
          <div>
            <h2 id="start-free" className="text-base font-semibold text-white">Start free</h2>
            <p className="mt-1 max-w-prose text-sm leading-6 text-muted-foreground">
              Open one of these, sign in there, create a key and copy it. Then paste it in the box below.
            </p>
          </div>
          <ul className="grid gap-2 sm:grid-cols-3">
            {STARTERS.map((p) => (
              <li key={p.id}>
                <a
                  href={p.keyUrl!}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex h-full items-center justify-between gap-3 rounded-lg border border-border-strong px-3.5 py-3 hover:border-ember/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60"
                >
                  <span>
                    <span className="block text-sm font-semibold text-white">{p.name}</span>
                    <span className="block text-xs text-muted-foreground">{p.free}</span>
                  </span>
                  <ExternalLink aria-hidden className="h-4 w-4 shrink-0 text-muted" />
                  <span className="sr-only">(opens in a new tab)</span>
                </a>
              </li>
            ))}
          </ul>
          <p className="max-w-prose text-xs leading-5 text-muted-foreground">
            Free limits change, and some free tiers may use what you send to improve their models. Check the
            provider&apos;s terms before sharing private code. To keep everything on your computer, set up Ollama below.
          </p>
        </section>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          handleQuickAdd();
        }}
        className="rounded-xl border border-ember/30 bg-surface p-4 sm:p-6"
      >
        <label htmlFor="quick-key" className="block text-sm font-semibold text-white">Paste any API key</label>
        <p className="mt-1 max-w-prose text-xs text-muted-foreground">
          FORGE recognises the provider, encrypts the key on your server and checks it works. The browser never gets it back.
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <input
            id="quick-key"
            type="password"
            autoComplete="off"
            value={quickKey}
            onChange={(e) => setQuickKey(e.target.value)}
            placeholder="gsk_…, sk-ant-…, AIza…"
            className="min-w-0 flex-1 basis-64 rounded-lg border border-border bg-background px-3 py-2 font-mono text-sm text-slate-200 focus:border-ember/60 focus:outline-none"
          />
          <Button type="submit" disabled={!quickMatch || saving}>
            {saving && <Loader2 className="h-4 w-4 animate-spin" />}
            {quickMatch ? `Add ${quickMatch.name} key` : "Add key"}
          </Button>
        </div>
        {quickKey.trim() && !quickMatch && (
          <p role="status" className="mt-2 text-xs text-muted-foreground">
            This key doesn&apos;t say which provider it belongs to. Pick the provider below.
          </p>
        )}
      </form>

      {/* Search + top-level status feedback */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="relative flex-1 min-w-[220px] max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
          <input
            aria-label="Search model providers"
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search providers…"
            className="w-full text-sm bg-surface border border-border rounded-lg pl-9 pr-3 py-2 text-slate-200 placeholder:text-muted-foreground focus:outline-none focus:border-ember/60 transition"
          />
        </div>
        <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-300">
          <input type="checkbox" checked={freeOnly} onChange={(e) => setFreeOnly(e.target.checked)} className="accent-ember" />
          Show only providers with free use
        </label>
        {loading && (
          <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <Loader2 className="h-3.5 w-3.5 animate-spin" /> Loading saved providers…
          </div>
        )}
      </div>

      {loadError && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{loadError} Saved keys are not shown below until this loads.</span>
          </div>
          <Button size="sm" variant="outline" className="h-7 text-xs" onClick={refresh}>
            Retry
          </Button>
        </div>
      )}

      {feedback && !configuring && (
        <div
          role={feedback.type === "err" ? "alert" : "status"}
          className={`flex items-center justify-between gap-2 text-xs rounded-lg p-2.5 border ${
            feedback.type === "ok"
              ? "bg-success/10 border-success/25 text-emerald-300"
              : "bg-danger/10 border-danger/25 text-rose-300"
          }`}
        >
          <div className="flex items-center gap-2">
            {feedback.type === "ok" ? (
              <CheckCircle2 className="h-4 w-4 shrink-0" />
            ) : (
              <AlertCircle className="h-4 w-4 shrink-0" />
            )}
            <span>{feedback.msg}</span>
          </div>
          <Button size="sm" variant="ghost" onClick={() => setFeedback(null)}>
            Dismiss
          </Button>
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {filtered.map((prov) => {
          const accts = acctsFor(prov.type);
          const account = accts[0];
          const connected = accts.length > 0;
          const validated = accts.some((a) => a.is_validated);
          return (
            <Card
              key={prov.id}
              className={`flex flex-col justify-between transition ${
                connected ? "border-ember/30" : "hover:border-border-strong"
              }`}
            >
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between gap-2">
                  <CardTitle className="text-sm font-semibold">{prov.name}</CardTitle>
                  <div className="flex items-center gap-1.5">
                    {accts.length > 1 && (
                      <Badge variant="outline" className="text-xs">{accts.length} keys</Badge>
                    )}
                    {validated ? (
                      <Badge variant="success" className="text-xs gap-1">
                        <ShieldCheck className="h-3 w-3" /> Validated
                      </Badge>
                    ) : connected ? (
                      <Badge variant="ember" className="text-xs">Key saved</Badge>
                    ) : prov.local ? (
                      <Badge variant="info" className="text-xs">Local</Badge>
                    ) : null}
                  </div>
                </div>
                <CardDescription className="text-xs line-clamp-2">{prov.desc}</CardDescription>
                {prov.free && (
                  <div className="mt-1.5 inline-flex items-center gap-1 text-xs text-emerald-300 bg-emerald-500/10 border border-emerald-500/20 rounded-full px-2 py-0.5 w-fit">
                    <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                    {prov.free}
                  </div>
                )}
                {prov.type === "OPENROUTER" && connected && (
                  <label className="mt-2 flex cursor-pointer items-center gap-2 text-xs text-slate-300">
                    <input
                      type="checkbox"
                      checked={accts.some((a) => Boolean(a.settings?.free_only))}
                      onChange={(e) => void handleFreeOnly(accts, e.target.checked)}
                      className="accent-ember"
                    />
                    Use free models only
                  </label>
                )}
              </CardHeader>
              <CardContent className="pt-2 flex gap-2">
                <Button
                  variant={connected ? "outline" : "secondary"}
                  size="sm"
                  className="flex-1 text-xs"
                  onClick={() => openConfigure(prov)}
                >
                  <KeyRound className="h-3.5 w-3.5" />
                  {connected ? "Manage" : prov.local ? "Set up" : "Configure"}
                </Button>
                {account && (
                  <Button
                    variant="ghost"
                    size="sm"
                    className="text-xs"
                    onClick={() => handleTest(account)}
                    disabled={testing === account.id}
                    title="Validate the saved key against the provider"
                    aria-label={`Test ${prov.name} key`}
                  >
                    {testing === account.id ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <RefreshCw className="h-3.5 w-3.5" />
                    )}
                  </Button>
                )}
              </CardContent>
            </Card>
          );
        })}
        {filtered.length === 0 && (
          <div className="col-span-full text-center text-sm text-muted-foreground py-10">
            No providers match “{query}”.
          </div>
        )}
      </div>

      {/* Configure dialog — opens centered on click (two paths: get a key, or enter one) */}
      {configuring && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4"
          onClick={() => setConfiguring(null)}
        >
          <div className="max-h-full w-full max-w-lg overflow-y-auto" role="dialog" aria-modal="true" aria-label={`Configure ${configuring.name}`} onClick={(e) => e.stopPropagation()}>
            <Card className="border-ember/30 bg-surface-elevated shadow-2xl animate-in">
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between">
              <CardTitle className="text-sm">Configure {configuring.name}</CardTitle>
              <Button autoFocus size="sm" variant="ghost" onClick={() => setConfiguring(null)}>
                Close
              </Button>
            </div>
            <CardDescription>
              {configuring.local
                ? "Ollama runs locally — no API key required. Install it and pull a model to use private inference."
                : configuring.custom
                ? "Connect any OpenAI-compatible endpoint (freellmapi, LM Studio, vLLM, a proxy). FORGE routes through it and auto-discovers its models. Base URL + key are encrypted at rest."
                : "Two steps: get a key from the provider, then paste it here. Keys are encrypted at rest."}
            </CardDescription>
            {configuring.free ? (
              <div className="mt-2 flex items-start gap-2 text-xs text-emerald-300 bg-emerald-500/10 border border-emerald-500/20 rounded-lg px-2.5 py-1.5">
                <span className="mt-1 h-1.5 w-1.5 rounded-full bg-emerald-400 shrink-0" />
                <span>
                  <span className="font-medium">{configuring.free}.</span> Free tiers and credits change —
                  confirm current limits on the provider&apos;s site.
                </span>
              </div>
            ) : (
              !configuring.local && (
                <div className="mt-2 text-xs text-muted-foreground">
                  No free tier — this provider is paid (usage billed to your account).
                </div>
              )
            )}
          </CardHeader>
          <CardContent className="space-y-4">
            {configuring.custom && (
              <div className="space-y-3">
                <div>
                  <label htmlFor="custom-base-url" className="text-xs text-muted-foreground font-medium block mb-1">Endpoint base URL</label>
                  <input
                    id="custom-base-url"
                    type="text"
                    value={baseUrl}
                    onChange={(e) => setBaseUrl(e.target.value)}
                    placeholder="http://localhost:8080/v1  or  https://your-freellmapi/v1"
                    className="w-full text-xs font-mono bg-surface border border-border rounded-lg px-3 py-2 text-slate-200 placeholder:text-muted-foreground focus:outline-none focus:border-ember/60"
                  />
                  <p className="text-xs text-muted-foreground mt-1">
                    Point this at your freellmapi router, LM Studio, vLLM, or any OpenAI-compatible server. Include the
                    <span className="font-mono"> /v1</span> path. FORGE auto-discovers the models it serves.
                  </p>
                </div>
                <div>
                  <label htmlFor="custom-api-key" className="text-xs text-muted-foreground font-medium block mb-1">API key</label>
                  <input
                    id="custom-api-key"
                    type="password"
                    value={apiKey}
                    onChange={(e) => setApiKey(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && handleSave()}
                    placeholder="Router / endpoint key — use any value (e.g. 'none') if it needs no auth"
                    className="w-full text-xs font-mono bg-surface border border-border rounded-lg px-3 py-2 text-slate-200 placeholder:text-muted-foreground focus:outline-none focus:border-ember/60"
                  />
                </div>
                <Button size="sm" className="w-full text-xs" onClick={handleSave} disabled={saving || !apiKey.trim() || !baseUrl.trim()}>
                  {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
                  Save endpoint
                </Button>
              </div>
            )}

            {!configuring.local && !configuring.custom && (
              <div className="grid gap-4 sm:grid-cols-2">
                {/* Option 1: where to get a key */}
                <div className="rounded-lg border border-border p-3 space-y-2">
                  <div className="flex items-center gap-2 text-xs font-semibold text-slate-200">
                    <span className="flex h-5 w-5 items-center justify-center rounded-full bg-iris/15 text-iris text-xs">1</span>
                    Get an API key
                  </div>
                  <p className="text-xs text-muted-foreground">
                    Opens {configuring.name}&apos;s key console in a new tab. Create a key, then copy it.
                  </p>
                  <a href={configuring.keyUrl ?? "#"} target="_blank" rel="noopener noreferrer" className={`${secondaryLink} w-full`}>
                    Open {configuring.name} console
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                </div>

                {/* Option 2: enter the key */}
                <div className="rounded-lg border border-border p-3 space-y-2">
                  <div className="flex items-center gap-2 text-xs font-semibold text-slate-200">
                    <span className="flex h-5 w-5 items-center justify-center rounded-full bg-ember/15 text-ember text-xs">2</span>
                    Enter your key
                  </div>
                  <input
                    type="password"
                    value={apiKey}
                    onChange={(e) => setApiKey(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && handleSave()}
                    aria-label={`${configuring.name} API key`}
                    placeholder={`${configuring.name} API key…`}
                    className="w-full text-xs bg-surface border border-border rounded-lg px-3 py-2 text-slate-200 placeholder:text-muted-foreground focus:outline-none focus:border-ember/60 font-mono"
                  />
                  <Button size="sm" className="w-full text-xs" onClick={handleSave} disabled={saving || !apiKey.trim()}>
                    {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
                    Save key securely
                  </Button>
                </div>
              </div>
            )}

            {configuring.local && (
              <div className="space-y-3">
                <div>
                  <label htmlFor="ollama-base-url" className="text-xs text-muted-foreground font-medium block mb-1">
                    Ollama server URL
                  </label>
                  <input
                    id="ollama-base-url"
                    type="text"
                    value={baseUrl}
                    onChange={(e) => setBaseUrl(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && handleSave()}
                    placeholder="http://localhost:11434"
                    className="w-full text-xs font-mono bg-surface border border-border rounded-lg px-3 py-2 text-slate-200 placeholder:text-muted-foreground focus:outline-none focus:border-ember/60"
                  />
                  <p className="text-xs text-muted-foreground mt-1">
                    No API key required. Requests stay on your machine when Local-Only mode is enabled.
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" className="text-xs" onClick={handleSave} disabled={saving}>
                    {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
                    Save Ollama endpoint
                  </Button>
                  <a href="https://ollama.com/download" target="_blank" rel="noopener noreferrer" className={secondaryLink}>
                    Get Ollama <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                </div>
              </div>
            )}

            {feedback && (
              <div
                role={feedback.type === "err" ? "alert" : "status"}
                className={`flex items-center gap-2 text-xs rounded-lg p-2.5 border ${
                  feedback.type === "ok"
                    ? "bg-success/10 border-success/25 text-emerald-300"
                    : "bg-danger/10 border-danger/25 text-rose-300"
                }`}
              >
                {feedback.type === "ok" ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0" />
                ) : (
                  <AlertCircle className="h-4 w-4 shrink-0" />
                )}
                <span>{feedback.msg}</span>
              </div>
            )}

            {/* Saved keys for this provider — add more for rate-limit rotation; test or remove each. */}
            {acctsFor(configuring.type).length > 0 && (
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <p className="text-xs font-medium text-slate-300">
                    Saved key{acctsFor(configuring.type).length > 1 ? "s" : ""} ({acctsFor(configuring.type).length})
                  </p>
                  {acctsFor(configuring.type).length > 1 && (
                    <span className="text-xs text-emerald-300">rotation active — spreads load & dodges rate limits</span>
                  )}
                </div>
                {acctsFor(configuring.type).map((a, i) => (
                  <div key={a.id} className="flex flex-wrap items-center gap-2 rounded-lg border border-border px-2.5 py-1.5">
                    <KeyRound className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
                    <span className="min-w-0 basis-[calc(100%-2rem)] break-words text-xs text-slate-300">
                      {configuring.local ? "Local Ollama" : a.key_hint ? <span className="font-mono">••••{a.key_hint}</span> : `Key ${i + 1}`}
                      {a.is_validated && (
                        <span className="text-emerald-400">
                          {" "}· verified{a.last_validated_at ? ` ${new Date(a.last_validated_at).toLocaleDateString()}` : ""}
                        </span>
                      )}
                      {!a.is_enabled && <span className="text-amber-400"> · disabled</span>}
                      {a.base_url && <span className="text-muted-foreground font-mono"> · {a.base_url}</span>}
                    </span>
                    <Button size="sm" variant="ghost" onClick={() => handleToggleEnabled(a)} disabled={toggling === a.id}>
                      {a.is_enabled ? "Disable" : "Enable"}
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => handleTest(a)} disabled={testing === a.id}>
                      {testing === a.id ? "Testing…" : "Test"}
                    </Button>
                    {!configuring.local && (
                      <Button size="sm" variant="ghost" aria-pressed={replacing === a.id} onClick={() => setReplacing(replacing === a.id ? null : a.id)}>
                        {replacing === a.id ? "Cancel replace" : "Replace"}
                      </Button>
                    )}
                    <Button size="sm" variant="danger" onClick={() => handleDelete(a.id)}>
                      Remove
                    </Button>
                  </div>
                ))}
                <p role="status" className="text-xs text-muted-foreground">
                  {replacing
                    ? "Paste the new key above and save. It takes the place of the selected key."
                    : "Add another key above to enable automatic rotation."}
                </p>
              </div>
            )}
          </CardContent>
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
