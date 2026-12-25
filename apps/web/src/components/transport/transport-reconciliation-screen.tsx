"use client";

import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, CircleHelp, Clock3, Loader2, RefreshCw, Trash2 } from "lucide-react";
import { PageHeader } from "@/components/layout/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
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

  // A failed load is not an empty list: never claim there is nothing to review.
  const unknown = !!error && items.length === 0;

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 pb-8">
      <PageHeader
        title="Transport reconciliation"
        description="Review messages whose outcome could not be verified after a disconnect or interruption. Decide what happened before continuing dependent work."
        actions={
          <Button size="sm" variant="outline" onClick={() => void refresh()} disabled={loading}>
            {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />} Refresh
          </Button>
        }
      />

      <section className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto]">
        <div className="flex items-start gap-3 rounded-lg border border-amber-400/20 bg-amber-400/[0.06] p-4">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" />
          <div>
            <p className="text-sm font-semibold text-amber-100">No automatic retries for uncertain operations</p>
            <p className="mt-1 text-sm leading-5 text-slate-400">
              A missing acknowledgement does not prove failure. Check the target device or application
              before confirming completion. Abandoning a record also does not undo its side effects.
            </p>
          </div>
        </div>
        <div className="flex min-w-36 flex-col justify-center rounded-lg border border-border bg-surface px-5 py-4">
          <span className="text-xs text-muted-foreground">Needs review</span>
          <span className="mt-1 text-3xl font-semibold tabular-nums text-foreground">{loading || unknown ? "—" : items.length}</span>
        </div>
      </section>

      {error && <div role="alert" className="rounded-lg border border-rose-400/20 bg-rose-400/[0.06] px-4 py-3 text-sm text-rose-200">{error}</div>}
      {notice && <div role="status" className="rounded-lg border border-emerald-400/20 bg-emerald-400/[0.06] px-4 py-3 text-sm text-emerald-200">{notice}</div>}

      {loading ? (
        <div className="flex items-center justify-center gap-3 rounded-xl border border-border py-16 text-sm text-slate-400">
          <Loader2 className="h-5 w-5 animate-spin" /> Loading transport receipts…
        </div>
      ) : unknown ? null : items.length === 0 ? (
        <div className="rounded-lg border border-border bg-surface px-6 py-12 text-center">
          <CheckCircle2 className="mx-auto h-9 w-9 text-emerald-400" />
          <h2 className="mt-4 text-lg font-semibold text-foreground">Nothing needs reconciliation</h2>
          <p className="mt-1 text-sm text-slate-400">There are no unresolved uncertain transport messages.</p>
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <article key={item.id}><Card className="p-5">
              <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="warning">Uncertain</Badge>
                    <span className="text-xs text-muted-foreground">{item.direction.toLowerCase()} message</span>
                    {item.replay_safe && <Badge variant="info">Replay-safe class</Badge>}
                  </div>
                  <h2 className="mt-3 break-all text-base font-semibold text-foreground">{item.message_type}</h2>
                  <p className="mt-1 text-sm text-slate-400">{item.device_name}</p>
                  <dl className="mt-4 grid gap-x-8 gap-y-3 text-sm sm:grid-cols-2 xl:grid-cols-3">
                    <div><dt className="text-xs text-muted-foreground">Message ID</dt><dd className="mt-1 break-all font-mono text-xs text-slate-300">{item.message_id}</dd></div>
                    <div><dt className="text-xs text-muted-foreground">Delivery attempts</dt><dd className="mt-1 text-slate-200">{item.attempts}</dd></div>
                    <div><dt className="text-xs text-muted-foreground">Last attempted</dt><dd className="mt-1 inline-flex items-center gap-1.5 text-slate-300"><Clock3 className="h-3.5 w-3.5 text-muted-foreground" />{formatDate(item.last_sent_at)}</dd></div>
                    <div><dt className="text-xs text-muted-foreground">Recorded</dt><dd className="mt-1 text-slate-300">{formatDate(item.created_at)}</dd></div>
                  </dl>
                </div>
                <div className="flex shrink-0 flex-col gap-2 sm:flex-row lg:w-52 lg:flex-col">
                  <Button size="sm" variant="secondary" disabled={busyId !== null} onClick={() => void resolve(item, "confirm_processed")}>
                    {busyId === item.id ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />} Confirm completed
                  </Button>
                  <Button size="sm" variant="danger" disabled={busyId !== null} onClick={() => void resolve(item, "abandon")}>
                    <Trash2 className="h-4 w-4" /> Abandon record
                  </Button>
                </div>
              </div>
            </Card></article>
          ))}
        </div>
      )}
      <p className="flex items-start gap-2 text-xs leading-5 text-muted-foreground">
        <CircleHelp className="mt-0.5 h-4 w-4 shrink-0" />
        These actions only update the audit receipt. They do not execute, retry, cancel, or reverse the underlying operation.
      </p>
    </div>
  );
}
