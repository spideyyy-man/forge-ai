"use client";

import React, { useCallback, useEffect, useState } from "react";
import { motion } from "framer-motion";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { FreeRequests } from "@/components/usage/free-requests";
import { useLimitsStore } from "@/stores/limits-store";
import { api } from "@/lib/api";
import { describeFailure } from "@/lib/model-switch";
import type { UsageSummary, UsageTotals } from "@/types";

const STATUS: Record<string, [string, string]> = {
  ready: ["Ready", "bg-success"],
  cooling: ["Cooling down", "bg-warning"],
  failing: ["Failing", "bg-warning"],
  key_rejected: ["Key rejected", "bg-danger"],
  out_of_credits: ["Out of credits", "bg-danger"],
};

const number = (n: number) => n.toLocaleString();
const tokens = (t: UsageTotals) => t.prompt_tokens + t.completion_tokens;
const cost = (t: UsageTotals) =>
  t.unpriced_calls && !t.cost_usd ? "Unknown" : `$${t.cost_usd.toFixed(t.cost_usd < 1 ? 4 : 2)}${t.unpriced_calls ? "+" : ""}`;

export default function UsagePage() {
  const [days, setDays] = useState(30);
  const [data, setData] = useState<UsageSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api.getUsage(days).then(
      (next) => {
        setData(next);
        setError(null);
      },
      (e: Error) => setError(e.message),
    );
  }, [days]);
  useEffect(load, [load]);

  const peak = Math.max(1, ...(data?.daily ?? []).map(tokens));

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <PageHeader
        title="Usage and free limits"
        description="What is left today, and what your tasks used."
        actions={
          <>
            {[1, 7, 30, 90].map((d) => (
              <Button key={d} size="sm" variant={d === days ? "primary" : "secondary"} aria-pressed={d === days} onClick={() => setDays(d)}>
                {d === 1 ? "Today" : `${d} days`}
              </Button>
            ))}
            <Button size="sm" variant="secondary" onClick={() => { load(); void useLimitsStore.getState().refresh(); }}>Refresh</Button>
          </>
        }
      />

      <FreeRequests />

      {error && <p role="alert" className="rounded-lg border border-danger/50 p-3 text-sm text-danger">Could not load usage: {error}</p>}
      {!data && !error && <p role="status" className="text-sm text-muted">Loading usage…</p>}
      {data && data.total.calls === 0 && (
        <p className="forge-plate rounded-lg p-6 text-sm text-muted-foreground">No model calls in this period. Run a task in Studio and it will appear here.</p>
      )}

      {data && data.total.calls > 0 && (
        <>
          <dl className="grid gap-3 sm:grid-cols-4">
            {[
              ["Tokens", number(tokens(data.total))],
              ["Model calls", number(data.total.calls)],
              ["Failed calls", number(data.total.failures)],
              ["Estimated cost", cost(data.total)],
            ].map(([label, value], i) => (
              <motion.div key={label} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.05 }} className="forge-plate rounded-lg p-4">
                <dt className="text-xs text-muted">{label}</dt>
                <dd className="mt-1 break-words font-display text-2xl font-semibold text-foreground">{value}</dd>
              </motion.div>
            ))}
          </dl>
          <p className="text-xs text-muted">
            Cost uses public list prices and is not your bill. &ldquo;+&rdquo; means some calls had no known price.
            {data.total.estimated_calls > 0 && ` Token counts for ${data.total.estimated_calls} calls are estimates.`}
          </p>

          <section aria-labelledby="by-provider" className="space-y-2">
            <h2 id="by-provider" className="text-lg font-semibold text-foreground">Providers</h2>
            <ul className="grid gap-3 sm:grid-cols-2">
              {data.providers.map((p) => (
                <li key={p.provider} className="forge-plate rounded-lg p-4">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-foreground">{p.provider}</span>
                    <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                      <span aria-hidden className={`h-2 w-2 rounded-full ${STATUS[p.status]?.[1] ?? "bg-muted"}`} />
                      {STATUS[p.status]?.[0] ?? p.status}
                    </span>
                  </div>
                  <p className="mt-2 text-sm text-slate-300">{number(tokens(p))} tokens in {number(p.calls)} calls, {number(p.failures)} failed. Cost: {cost(p)}</p>
                </li>
              ))}
            </ul>
          </section>

          <section aria-labelledby="by-day" className="space-y-2">
            <h2 id="by-day" className="text-lg font-semibold text-foreground">Tokens per day</h2>
            <ul className="forge-plate space-y-1.5 rounded-xl p-4">
              {data.daily.map((d) => (
                <li key={d.date} className="grid grid-cols-[6rem_1fr_6rem] items-center gap-3 text-xs">
                  <span className="text-muted">{d.date}</span>
                  <span aria-hidden className="h-2 overflow-hidden rounded bg-background">
                    <motion.span className="block h-full rounded bg-primary" initial={{ width: 0 }} animate={{ width: `${(tokens(d) / peak) * 100}%` }} />
                  </span>
                  <span className="text-right text-slate-300">{number(tokens(d))}</span>
                </li>
              ))}
            </ul>
          </section>

          {data.tasks.length > 0 && (
            <section aria-labelledby="by-task" className="space-y-2">
              <h2 id="by-task" className="text-lg font-semibold text-foreground">Recent tasks</h2>
              <ul className="forge-plate divide-y divide-border rounded-xl">
                {data.tasks.map((t) => (
                  <li key={t.conversation_id} className="flex flex-wrap justify-between gap-2 p-3 text-sm">
                    <span className="min-w-0 truncate text-slate-200">{t.title}</span>
                    <span className="text-muted-foreground">{number(tokens(t))} tokens, {cost(t)}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {data.switches.length > 0 && (
            <section aria-labelledby="switches" className="space-y-2">
              <h2 id="switches" className="text-lg font-semibold text-foreground">Recent failures and switches</h2>
              <ul className="forge-plate divide-y divide-border rounded-xl">
                {data.switches.map((s, i) => (
                  <li key={i} className="flex flex-wrap justify-between gap-2 p-3 text-sm">
                    <span className="min-w-0 break-words text-slate-200">{describeFailure(s.provider, s.reason)} <span className="text-muted">({s.model})</span></span>
                    <time dateTime={s.at} className="text-muted">{new Date(s.at).toLocaleString()}</time>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </div>
  );
}
