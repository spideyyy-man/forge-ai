"use client";

import React, { useSyncExternalStore } from "react";
import { ShieldCheck, ShieldOff } from "lucide-react";

const KEY = "forge.audit";
const subscribe = (notify: () => void) => {
  window.addEventListener(KEY, notify);
  return () => window.removeEventListener(KEY, notify);
};

/** Whether a second model reviews each run's changes. On unless you turn it off. */
export function AuditToggle() {
  const on = useSyncExternalStore(subscribe, () => window.localStorage.getItem(KEY) !== "off", () => true);
  const Icon = on ? ShieldCheck : ShieldOff;
  return (
    <button
      type="button"
      aria-pressed={on}
      title={on ? "A second model reviews the changes and can send them back once" : "Changes are not reviewed"}
      onClick={() => {
        window.localStorage.setItem(KEY, on ? "off" : "on");
        window.dispatchEvent(new Event(KEY));
      }}
      className={`inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ember/60 ${
        on ? "border-iris/40 bg-iris/10 text-iris-bright" : "border-border bg-surface-elevated text-slate-400"
      }`}
    >
      <Icon aria-hidden className="h-3.5 w-3.5" />
      Audit {on ? "on" : "off"}
    </button>
  );
}
