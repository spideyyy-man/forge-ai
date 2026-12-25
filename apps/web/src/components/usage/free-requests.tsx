"use client";

import React, { useEffect, useState } from "react";
import { ExternalLink } from "lucide-react";
import { resetsIn, tasksLeft } from "@/lib/limits";
import { useLimitsStore } from "@/stores/limits-store";

// Where each provider shows its own limits, and what Forge can honestly say about them.
const WHERE: Record<string, [note: string, url: string]> = {
  GROQ: ["Groq sends the count with each reply, so it appears after your first message.", "https://console.groq.com/settings/limits"],
  GOOGLE: ["Google does not share how many are left. The free quota is per Google project and resets at midnight Pacific time.", "https://aistudio.google.com/rate-limit"],
  OPENROUTER: ["OpenRouter did not answer just now. Refresh to try again.", "https://openrouter.ai/settings/keys"],
};

/** One strip per count: a ticket roll that shortens as requests are used. */
function Meter({ label, remaining, limit, resetsAt, now }: { label: string; remaining: number; limit: number; resetsAt: string; now: number }) {
  const share = limit ? Math.min(1, remaining / limit) : 0;
  const low = share <= 0.15;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4">
        <p className="min-w-0 break-words text-sm text-muted-foreground">{label}</p>
        <p className="text-sm text-muted-foreground">
          {remaining === 0 ? "More" : "Resets"} {resetsIn(resetsAt, now)}
        </p>
      </div>
      <div
        role="meter"
        aria-label={`${label}: free requests left`}
        aria-valuemin={0}
        aria-valuemax={limit}
        aria-valuenow={remaining}
        className="h-4 overflow-hidden rounded-[3px] bg-surface-elevated"
      >
        <div
          className={`h-full transition-[width] duration-500 ${low ? "bg-ember" : "bg-primary"}`}
          // Cut into tickets, like a roll that shortens.
          style={{ width: `${share * 100}%`, maskImage: "repeating-linear-gradient(90deg, #000 0 14px, transparent 14px 16px)" }}
        />
      </div>
      <p className="text-sm">
        <strong className="font-display text-2xl font-bold">{remaining.toLocaleString()}</strong>{" "}
        <span className="text-muted-foreground">of {limit.toLocaleString()} free requests left</span>
      </p>
    </div>
  );
}

export function FreeRequests() {
  const { limits, refresh } = useLimitsStore();
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    void refresh();
    const timer = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(timer);
  }, [refresh]);

  if (!limits) return <p role="status" className="text-sm text-muted">Checking your free limits…</p>;
  const providers = limits.providers.filter((p) => p.provider !== "OLLAMA");
  if (!providers.length) return null;

  return (
    <section aria-labelledby="free-left" className="space-y-3">
      <div>
        <h2 id="free-left" className="text-xl font-bold">Free requests left today</h2>
        <p className="mt-1 max-w-prose text-sm text-muted-foreground">
          Counts come from the provider. When one runs out, Forge moves to your next model and tells you.
          {limits.requests_per_task ? ` Your recent tasks used about ${limits.requests_per_task} each.` : ""}
        </p>
      </div>
      <ul className="grid gap-3 md:grid-cols-2">
        {providers.map((p) => {
          const where = WHERE[p.provider];
          const estimate = p.free_requests.length === 1 ? tasksLeft(p.free_requests[0].remaining, limits.requests_per_task) : null;
          return (
            <li key={p.id} className="forge-plate space-y-4 rounded-lg p-5">
              <div className="flex items-baseline justify-between gap-3">
                <h3 className="min-w-0 truncate font-semibold">{p.name}</h3>
                <p className="shrink-0 text-sm text-muted-foreground">{p.calls_today.toLocaleString()} sent today</p>
              </div>
              {p.free_requests.map((c) => (
                <Meter key={c.model ?? "all"} label={c.model?.split("/").slice(1).join("/") ?? "All free models together"} remaining={c.remaining} limit={c.limit} resetsAt={c.resets_at} now={now} />
              ))}
              {estimate && <p className="text-sm">Enough for {estimate} like your recent ones.</p>}
              {!p.free_requests.length && (
                <p className="text-sm leading-6 text-muted-foreground">{where?.[0] ?? "This provider does not report a free daily count."}</p>
              )}
              {where && (
                <a href={where[1]} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 text-sm font-medium text-primary underline underline-offset-4">
                  See limits at {p.name} <ExternalLink aria-hidden className="h-3.5 w-3.5" />
                </a>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
