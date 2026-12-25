"use client";

import React, { useState } from "react";
import { Check, Undo2, X } from "lucide-react";
import { Button } from "@/components/ui/button";

const CHANGES = [
  ["<h1>Welcom to my bakery</h1>", "<h1>Fresh bread by 7 every morning</h1>"],
  ["<button>Click</button>", "<button>Order for pickup</button>"],
] as const;

/** Forge's one rule, playable before signing up: the page changes only if you approve. Runs no model. */
export function ApprovalDemo() {
  const [decision, setDecision] = useState<"waiting" | "approved" | "rejected">("waiting");
  const [taps, setTaps] = useState(0);
  const approved = decision === "approved";

  return (
    <figure className="min-w-0">
      <div className="sheet taped rounded-lg p-4 sm:p-5">
        <p className="text-sm">
          <span className="font-semibold">You asked:</span> “Fix the typo on my bakery page and make the button clearer.”
        </p>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <div className="min-w-0 space-y-3">
            <p className="text-sm font-semibold" role="status">
              {decision === "waiting" ? "Forge wants to change index.html" : approved ? "Changed. Your page is updated." : "Rejected. Nothing was touched."}
            </p>
            <div className="overflow-x-auto rounded-md bg-background py-2 font-mono text-[13px] leading-6">
              {CHANGES.map(([before, after]) => (
                <div key={before} className="w-max min-w-full">
                  <p className="bg-danger/12 px-3 text-danger">- {before}</p>
                  <p className="bg-success/14 px-3 text-success">+ {after}</p>
                </div>
              ))}
            </div>
            {decision === "waiting" ? (
              <div className="flex gap-2">
                <Button type="button" onClick={() => setDecision("approved")}>
                  <Check aria-hidden className="h-4 w-4" /> Approve
                </Button>
                <Button type="button" variant="outline" onClick={() => setDecision("rejected")}>
                  <X aria-hidden className="h-4 w-4" /> Reject
                </Button>
              </div>
            ) : (
              <Button type="button" variant="outline" onClick={() => { setDecision("waiting"); setTaps(0); }}>
                <Undo2 aria-hidden className="h-4 w-4" /> {approved ? "Undo the change" : "Ask again"}
              </Button>
            )}
          </div>

          <div key={String(approved)} className={`flex min-h-52 flex-col items-center justify-center gap-4 rounded-md border border-border bg-[#fdf3dc] p-5 text-center text-[#3b2410] ${approved ? "animate-in" : ""}`}>
            <svg aria-hidden viewBox="0 0 64 40" className="h-10 w-16">
              <path d="M6 34V22C6 10 18 5 32 5s26 5 26 17v12z" fill="#d99441" stroke="#3b2410" strokeWidth="2.5" />
              <path d="m20 12 6 12M31 9l6 14M42 11l6 12" stroke="#3b2410" strokeWidth="2.5" strokeLinecap="round" />
            </svg>
            <p className="font-display text-xl font-bold leading-tight">{approved ? "Fresh bread by 7 every morning" : "Welcom to my bakery"}</p>
            <button type="button" onClick={() => setTaps((n) => n + 1)} className="cursor-pointer rounded-md bg-[#3b2410] px-4 py-2 text-sm font-semibold text-[#fdf3dc]">
              {!approved ? "Click" : taps ? `Ordered: ${taps}` : "Order for pickup"}
            </button>
          </div>
        </div>
      </div>
      <figcaption className="mt-3 text-sm text-on-mat-muted">Try it. This is a small demo on this page; no AI model is running.</figcaption>
    </figure>
  );
}
