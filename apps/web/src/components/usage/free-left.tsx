"use client";

import React from "react";
import Link from "next/link";
import { Ticket } from "lucide-react";
import { freeLeft, tasksLeft } from "@/lib/limits";
import { useLimitsStore } from "@/stores/limits-store";

/** Free requests left today, as the provider reported them. Renders nothing when no provider does. */
export function FreeLeft({ className = "" }: { className?: string }) {
  const limits = useLimitsStore((s) => s.limits);
  const left = freeLeft(limits);
  if (!left) return null;
  const low = left.remaining <= left.limit * 0.15;
  const tasks = tasksLeft(left.remaining, limits!.requests_per_task);
  return (
    <Link
      href="/usage"
      title={tasks ? `${left.remaining} of ${left.limit}, enough for ${tasks}` : `${left.remaining} of ${left.limit}`}
      className={`inline-flex items-center gap-1.5 underline-offset-4 hover:underline ${low ? "font-semibold text-ember" : ""} ${className}`}
    >
      <Ticket aria-hidden className="h-3.5 w-3.5 shrink-0" />
      {left.remaining.toLocaleString()} free {left.remaining === 1 ? "request" : "requests"} left today
    </Link>
  );
}
