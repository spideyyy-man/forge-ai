import { create } from "zustand";

export type ToastKind = "success" | "error" | "info";
export interface StudioIntent {
  conversationId?: string;
  draft?: string;
  agentMode?: "autonomous" | "review" | "plan_only";
  chat?: boolean; // a plain conversation: needs a model, but no device or project
}

/** Reviews what is already changed. Plan-only, so trusted code blocks every write. */
export const AUDIT_INTENT: StudioIntent = {
  draft:
    "Audit my uncommitted changes. Read the git diff and the files around it, then list real bugs, security holes and missing tests, with a short plan to fix each. Change nothing.",
  agentMode: "plan_only",
};

export interface Toast {
  id: string;
  kind: ToastKind;
  message: string;
}

interface UIState {
  sidebarCollapsed: boolean;
  mobileNavOpen: boolean;
  activeTab: string;
  isPairingDialogOpen: boolean;
  toasts: Toast[];
  studioIntent: StudioIntent | null; // what Agent Studio should open next
  setStudioIntent: (intent: StudioIntent | null) => void;
  toggleSidebar: () => void;
  setSidebarCollapsed: (collapsed: boolean) => void;
  setMobileNavOpen: (open: boolean) => void;
  toggleMobileNav: () => void;
  setActiveTab: (tab: string) => void;
  setIsPairingDialogOpen: (open: boolean) => void;
  addToast: (kind: ToastKind, message: string) => void;
  dismissToast: (id: string) => void;
}

export const useUIStore = create<UIState>((set) => ({
  sidebarCollapsed: false,
  mobileNavOpen: false,
  activeTab: "overview",
  isPairingDialogOpen: false,
  toasts: [],
  studioIntent: null,
  setStudioIntent: (studioIntent) => set({ studioIntent }),
  toggleSidebar: () => set((state) => ({ sidebarCollapsed: !state.sidebarCollapsed })),
  setSidebarCollapsed: (collapsed) => set({ sidebarCollapsed: collapsed }),
  setMobileNavOpen: (open) => set({ mobileNavOpen: open }),
  toggleMobileNav: () => set((state) => ({ mobileNavOpen: !state.mobileNavOpen })),
  setActiveTab: (tab) => set({ activeTab: tab }),
  setIsPairingDialogOpen: (open) => set({ isPairingDialogOpen: open }),
  addToast: (kind, message) =>
    set((state) => {
      // De-dupe an identical message already on screen (avoids poller spam).
      if (state.toasts.some((t) => t.message === message && t.kind === kind)) return state;
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      return { toasts: [...state.toasts, { id, kind, message }] };
    }),
  dismissToast: (id) => set((state) => ({ toasts: state.toasts.filter((t) => t.id !== id) })),
}));
