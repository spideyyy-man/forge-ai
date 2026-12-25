import type { UsageLimits } from "@/types";

/** Free requests left across every provider that reports a count, or null when none does. */
export function freeLeft(limits: UsageLimits | null): { remaining: number; limit: number } | null {
  const counts = limits?.providers.flatMap((p) => p.free_requests) ?? [];
  if (!counts.length) return null;
  return {
    remaining: counts.reduce((sum, c) => sum + c.remaining, 0),
    limit: counts.reduce((sum, c) => sum + c.limit, 0),
  };
}

/** "in 5 h 20 min". */
export function resetsIn(at: string, now = Date.now()): string {
  const minutes = Math.max(1, Math.ceil((new Date(at).getTime() - now) / 60000));
  if (minutes < 60) return `in ${minutes} min`;
  const rest = minutes % 60;
  return `in ${Math.floor(minutes / 60)} h${rest ? ` ${rest} min` : ""}`;
}

/** Roughly how many more tasks that covers, going by this user's own recent ones. */
export function tasksLeft(remaining: number, perTask: number | null): string | null {
  if (!perTask) return null;
  const tasks = Math.floor(remaining / perTask);
  return tasks < 1 ? "less than one more task" : `about ${tasks} more ${tasks === 1 ? "task" : "tasks"}`;
}
