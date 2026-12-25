import React from "react";

/** The wordmark: an F cut from tape, then the name. */
export function ForgeMark({ nameless = false, className = "" }: { nameless?: boolean; className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2 font-display text-lg font-bold leading-none ${className}`}>
      <span aria-hidden className="grid h-8 w-8 shrink-0 -rotate-3 place-items-center rounded-[3px] bg-ember text-xl text-on-ember">F</span>
      <span className={nameless ? "sr-only" : undefined}>Forge</span>
    </span>
  );
}
