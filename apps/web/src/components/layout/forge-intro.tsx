"use client";

import React from "react";

interface ForgeSessionIntroProps {
  subtitle?: string;
}

/**
 * Branded Forge intro animation:
 * 1. The large molten "F" rises from below and scales into center position.
 * 2. "orge" smoothly reveals right after it.
 * Respects prefers-reduced-motion via CSS rules in globals.css.
 */
export function ForgeSessionIntro({ subtitle = "Preparing your workspace…" }: ForgeSessionIntroProps) {
  return (
    <main
      aria-label="Loading Forge AI"
      className="relative grid min-h-screen w-full place-items-center overflow-hidden bg-[#09090d] px-4 text-white"
    >
      {/* Subtle molten-ember ambient glow */}
      <div
        aria-hidden="true"
        className="forge-intro-glow pointer-events-none absolute h-72 w-72 sm:h-96 sm:w-96 rounded-full bg-ember/20 blur-[110px]"
      />

      <div className="relative flex flex-col items-center gap-5">
        <div className="flex items-baseline font-display text-6xl sm:text-8xl md:text-9xl font-bold tracking-tight select-none leading-none">
          <span className="forge-intro-f inline-block bg-gradient-to-b from-ember-hot via-ember to-ember-deep bg-clip-text text-transparent drop-shadow-[0_6px_32px_rgba(249,115,22,0.45)]">
            F
          </span>
          <span className="forge-intro-orge inline-block text-white">orge</span>
        </div>
        <p className="forge-intro-sub text-xs sm:text-sm text-slate-400 tracking-[0.18em] uppercase">
          {subtitle}
        </p>
      </div>
    </main>
  );
}
