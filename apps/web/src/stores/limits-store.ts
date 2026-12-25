import { create } from "zustand";
import { api } from "@/lib/api";
import type { UsageLimits } from "@/types";

interface LimitsState {
  limits: UsageLimits | null;
  refresh: () => Promise<void>;
}

/** Free requests left today. A failed read keeps the last count instead of inventing one. */
export const useLimitsStore = create<LimitsState>((set) => ({
  limits: null,
  refresh: async () => {
    try {
      set({ limits: await api.getUsageLimits() });
    } catch {
      /* The Usage page reports connection problems. */
    }
  },
}));
