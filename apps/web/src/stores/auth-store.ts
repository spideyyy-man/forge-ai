import { create } from "zustand";
import { User } from "@/types";
import { api } from "@/lib/api";
import { wsClient } from "@/lib/ws";
import { useDeviceStore } from "@/stores/device-store";

interface AuthState {
  user: User | null;
  token: string | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  login: (credentials: { email: string; password: string }) => Promise<void>;
  register: (data: { email: string; username: string; password: string }) => Promise<void>;
  logout: () => void;
  checkAuth: () => Promise<void>;
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  token: typeof window !== "undefined" ? localStorage.getItem("forge_access_token") : null,
  isLoading: true,
  isAuthenticated: false,

  login: async (credentials) => {
    set({ isLoading: true });
    try {
      const { access_token } = await api.login(credentials);
      localStorage.setItem("forge_access_token", access_token);
      set({ token: access_token });
      const user = await api.getCurrentUser();
      set({ user, token: access_token, isAuthenticated: true, isLoading: false });
    } catch (error) {
      localStorage.removeItem("forge_access_token");
      set({ isLoading: false, isAuthenticated: false, user: null, token: null });
      throw error;
    }
  },

  register: async (data) => {
    set({ isLoading: true });
    try {
      await api.register(data);
      const { access_token } = await api.login({ email: data.email, password: data.password });
      localStorage.setItem("forge_access_token", access_token);
      set({ token: access_token });
      const user = await api.getCurrentUser();
      set({ user, token: access_token, isAuthenticated: true, isLoading: false });
    } catch (error) {
      localStorage.removeItem("forge_access_token");
      set({ isLoading: false, isAuthenticated: false, user: null, token: null });
      throw error;
    }
  },

  logout: () => {
    wsClient.disconnect();
    useDeviceStore.getState().reset();
    localStorage.removeItem("forge_access_token");
    set({ user: null, token: null, isAuthenticated: false, isLoading: false });
  },

  checkAuth: async () => {
    const token = typeof window !== "undefined" ? localStorage.getItem("forge_access_token") : null;
    if (!token) {
      set({ user: null, token: null, isAuthenticated: false, isLoading: false });
      return;
    }

    try {
      const user = await api.getCurrentUser();
      set({ user, token, isAuthenticated: true, isLoading: false });
    } catch {
      localStorage.removeItem("forge_access_token");
      useDeviceStore.getState().reset();
      set({ user: null, token: null, isAuthenticated: false, isLoading: false });
    }
  },
}));

// Any protected API request can be the first one to notice an expired token.
// Clear the session and return to sign-in instead of leaving the workspace in a stale error state.
if (typeof window !== "undefined") {
  window.addEventListener("forge:auth-expired", () => {
    useAuthStore.getState().logout();
  });
}
