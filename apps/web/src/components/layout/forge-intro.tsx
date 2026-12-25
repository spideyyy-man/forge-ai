import React from "react";
import { ForgeMark } from "@/components/layout/forge-mark";

/** Shown only while the session is being checked. */
export function ForgeSessionIntro() {
  return (
    <main aria-label="Loading Forge" className="mat grid min-h-dvh w-full place-items-center px-4">
      <div className="flex flex-col items-center gap-4">
        <ForgeMark className="animate-in scale-150" />
        <p role="status" className="mt-2 text-sm text-on-mat-muted">Opening your workspace…</p>
      </div>
    </main>
  );
}
