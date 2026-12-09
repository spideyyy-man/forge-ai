"use client";

import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, CircleHelp, Clock3, Loader2, RefreshCw, ShieldCheck, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import type { TransportReconciliationItem } from "@/types";

function formatDate(value?: string | null) {
  if (!value) return "Not recorded";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Not recorded" : date.toLocaleString();
}

export function TransportReconciliationScreen() {
  const [items, setItems] = useState<TransportReconciliationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await api.getTransportReconciliation();
      setItems(result.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load transport records.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    api.getTransportReconciliation()
      .then((result) => { if (active) setItems(result.items); })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load transport records.");
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  const resolve = async (item: TransportReconciliationItem, action: "confirm_processed" | "abandon") => {
    const prompt = action === "confirm_processed"
      ? "Confirm only if you checked the target system and know this operation completed. Forge will not resend it."
      : "Abandon this uncertain receipt? Forge will not resend it, and it will be removed from this attention list.";
    if (!window.confirm(prompt)) return;
    setBusyId(item.id);
    setError(null);
    setNotice(null);
    try {
      const result = await api.resolveTransportMessage(item.device_id, item.message_id, action);
      setItems((current) => current.filter((entry) => entry.id !== item.id));
      setNotice(result.resolution === "confirmed_processed"
        ? "Marked as completed based on your confirmation."
        : "Marked as abandoned. No retry was sent.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not resolve this message.");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <main className="mx-auto w-full max-w-6xl space-y-7 px-5 py-8 md:px-8">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.18em] text-amber-300">
            <ShieldCheck className="h-4 w-4" /> Device control plane
          </div>
          <h1 className="text-3xl font-semibold tracking-tight text-white">Transport reconciliation</h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">
            Review messages whose outcome could not be verified after a disconnect or interruption.
            Decide what happened before continuing dependent work.
          </p>
        </div>
        <button type="button" onClick={() => void refresh()} disabled={loading}
          className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-white/10 bg-white/[0.04] px-4 text-sm font-medium text-slate-200 transition hover:bg-white/[0.08] disabled:opacity-50">
          {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />} Refresh
        </button>
      </header>

      <section className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto]">
        <div className="flex items-start gap-3 rounded-xl border border-amber-400/20 bg-amber-400/[0.06] p-4">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" />
          <div>
            <p className="text-sm font-semibold text-amber-100">No automatic retries for uncertain operations</p>
            <p className="mt-1 text-sm leading-5 text-slate-400">
              A missing acknowledgement does not prove failure. Check the target device or application
              before confirming completion. Abandoning a record also does not undo its side effects.
            </p>
          </div>
        </div>
        <div className="flex min-w-36 flex-col justify-center rounded-xl border border-white/10 bg-white/[0.025] px-5 py-4">
          <span className="text-xs uppercase tracking-wider text-slate-500">Needs review</span>
          <span className="mt-1 text-3xl font-semibold tabular-nums text-white">{items.length}</span>
        </div>
      </section>

      {error && <div role="alert" className="rounded-lg border border-rose-400/20 bg-rose-400/[0.06] px-4 py-3 text-sm text-rose-200">{error}</div>}
      {notice && <div role="status" className="rounded-lg border border-emerald-400/20 bg-emerald-400/[0.06] px-4 py-3 text-sm text-emerald-200">{notice}</div>}

      {loading ? (
        <div className="flex items-center justify-center gap-3 rounded-xl border border-white/10 py-16 text-sm text-slate-400">
          <Loader2 className="h-5 w-5 animate-spin" /> Loading transport receipts…
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-white/10 bg-white/[0.02] px-6 py-16 text-center">
          <CheckCircle2 className="mx-auto h-9 w-9 text-emerald-400" />
          <h2 className="mt-4 text-lg font-semibold text-white">Nothing needs reconciliation</h2>
          <p className="mt-1 text-sm text-slate-400">There are no unresolved uncertain transport messages.</p>
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <article key={item.id} className="rounded-xl border border-white/10 bg-[#11111a] p-5">
              <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-md border border-amber-300/20 bg-amber-300/10 px-2 py-1 text-[11px] font-semibold uppercase tracking-wide text-amber-200">Uncertain</span>
                    <span className="text-xs text-slate-500">{item.direction.toLowerCase()} message</span>
                    {item.replay_safe && <span className="rounded-md border border-sky-300/20 bg-sky-300/10 px-2 py-1 text-[11px] text-sky-200">Replay-safe class</span>}
                  </div>
                  <h2 className="mt-3 break-all text-base font-semibold text-white">{item.message_type}</h2>
                  <p className="mt-1 text-sm text-slate-400">{item.device_name}</p>
                  <dl className="mt-4 grid gap-x-8 gap-y-3 text-sm sm:grid-cols-2 xl:grid-cols-3">
                    <div><dt className="text-xs text-slate-500">Message ID</dt><dd className="mt-1 break-all font-mono text-xs text-slate-300">{item.message_id}</dd></div>
                    <div><dt className="text-xs text-slate-500">Delivery attempts</dt><dd className="mt-1 text-slate-200">{item.attempts}</dd></div>
                    <div><dt className="text-xs text-slate-500">Last attempted</dt><dd className="mt-1 inline-flex items-center gap-1.5 text-slate-300"><Clock3 className="h-3.5 w-3.5 text-slate-500" />{formatDate(item.last_sent_at)}</dd></div>
                    <div><dt className="text-xs text-slate-500">Recorded</dt><dd className="mt-1 text-slate-300">{formatDate(item.created_at)}</dd></div>
                  </dl>
                </div>
                <div className="flex shrink-0 flex-col gap-2 sm:flex-row lg:w-52 lg:flex-col">
                  <button type="button" disabled={busyId === item.id} onClick={() => void resolve(item, "confirm_processed")}
                    className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-emerald-500/15 px-3 text-sm font-medium text-emerald-200 transition hover:bg-emerald-500/25 disabled:opacity-50">
                    {busyId === item.id ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />} Confirm completed
                  </button>
                  <button type="button" disabled={busyId === item.id} onClick={() => void resolve(item, "abandon")}
                    className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-white/10 px-3 text-sm font-medium text-slate-300 transition hover:border-rose-300/30 hover:bg-rose-400/[0.06] hover:text-rose-200 disabled:opacity-50">
                    <Trash2 className="h-4 w-4" /> Abandon record
                  </button>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
      <p className="flex items-start gap-2 text-xs leading-5 text-slate-500">
        <CircleHelp className="mt-0.5 h-4 w-4 shrink-0" />
        These actions only update the audit receipt. They do not execute, retry, cancel, or reverse the underlying operation.
      </p>
    </main>
  );
}
