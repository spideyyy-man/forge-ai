"use client";

import React from "react";

/** Shown only while the session is being checked; motion is disabled by the reduced-motion rule in globals.css. */
export function ForgeSessionIntro() {
  return (
    <main aria-label="Loading Forge AI" className="grid min-h-dvh w-full place-items-center bg-background px-4">
      <div className="flex flex-col items-center gap-3">
        <div className="flex items-baseline font-display text-5xl font-bold leading-none tracking-tight select-none">
          <span className="forge-intro-f inline-block text-ember">F</span>
          <span className="forge-intro-orge inline-block text-white">orge</span>
        </div>
        <p role="status" className="text-sm text-muted-foreground">Preparing your workspace…</p>
      </div>
    </main>
  );
}
