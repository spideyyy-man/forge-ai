import { create } from "zustand";
import { Device, Workspace, Project, ProviderAccount } from "@/types";
import { api } from "@/lib/api";

interface DeviceState {
  devices: Device[];
  workspaces: Workspace[];
  projects: Project[];
  providers: ProviderAccount[];
  activeDevice: Device | null;
  activeWorkspace: Workspace | null;
  activeProject: Project | null;
  isLoading: boolean;
  hasLoadedDevices: boolean;
  hasLoadedWorkspaces: boolean;
  hasLoadedProviders: boolean;
  error: string | null;
  devicesError: string | null;
  workspacesError: string | null;
  providersError: string | null;
  projectsError: string | null;

  fetchDevices: () => Promise<void>;
  fetchWorkspaces: () => Promise<void>;
  fetchProjects: () => Promise<void>;
  fetchProviders: () => Promise<void>;
  refreshAll: () => Promise<void>;
  registerDevice: (name: string, device_type?: string) => Promise<Device>;
  createWorkspace: (data: { device_id: string; name: string; root_path: string }) => Promise<Workspace>;
  activateWorkspace: (workspace: Workspace) => Promise<void>;
  selectProject: (project: Project) => Promise<void>;
  pairDevice: (pairing_code: string, device_id: string) => Promise<void>;
  revokeDevice: (id: string) => Promise<void>;
  setActiveDevice: (device: Device | null) => void;
  setActiveWorkspace: (workspace: Workspace | null) => void;
  setActiveProject: (project: Project | null) => void;
  reset: () => void;
}

const initialState = {
  devices: [] as Device[],
  workspaces: [] as Workspace[],
  projects: [] as Project[],
  providers: [] as ProviderAccount[],
  activeDevice: null as Device | null,
  activeWorkspace: null as Workspace | null,
  activeProject: null as Project | null,
  isLoading: false,
  hasLoadedDevices: false,
  hasLoadedWorkspaces: false,
  hasLoadedProviders: false,
  error: null as string | null,
  devicesError: null as string | null,
  workspacesError: null as string | null,
  providersError: null as string | null,
  projectsError: null as string | null,
};

function pickActiveDevice(devices: Device[], currentActive: Device | null): Device | null {
  const nonRevoked = devices.filter((d) => d.status !== "REVOKED");
  if (nonRevoked.length === 0) return null;

  // Always prefer a device that currently holds a live WebSocket connection.
  if (currentActive) {
    const refreshed = nonRevoked.find((d) => d.id === currentActive.id);
    if (refreshed?.is_connected) return refreshed;
    const anyConnected = nonRevoked.find((d) => d.is_connected);
    if (anyConnected) return anyConnected;
    if (refreshed) return refreshed;
  }

  return (
    nonRevoked.find((d) => d.is_connected) ||
    nonRevoked.find((d) => d.status === "ACTIVE") ||
    nonRevoked[0]
  );
}

function pickActiveWorkspace(workspaces: Workspace[], currentActive: Workspace | null): Workspace | null {
  if (workspaces.length === 0) return null;
  const serverActive = workspaces.find((w) => w.is_active);
  if (serverActive) return serverActive;
  if (currentActive) {
    const refreshed = workspaces.find((w) => w.id === currentActive.id);
    if (refreshed) return refreshed;
  }
  return workspaces[0];
}

export const useDeviceStore = create<DeviceState>((set, get) => ({
  ...initialState,

  fetchDevices: async () => {
    set({ isLoading: true, error: null, devicesError: null });
    try {
      const devices = await api.getDevices();
      const activeDevice = pickActiveDevice(devices, get().activeDevice);
      set({ devices, activeDevice, isLoading: false, hasLoadedDevices: true, devicesError: null });
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Could not load local agents.";
      set({ error: message, devicesError: message, isLoading: false, hasLoadedDevices: true });
    }
  },

  fetchProviders: async () => {
    set({ providersError: null });
    try {
      const providers = await api.getProviders();
      set({ providers, hasLoadedProviders: true, providersError: null });
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Could not load model providers.";
      set({ providersError: message, hasLoadedProviders: true });
    }
  },

  fetchWorkspaces: async () => {
    set({ workspacesError: null });
    try {
      const workspaces = await api.getWorkspaces();
      const activeWorkspace = pickActiveWorkspace(workspaces, get().activeWorkspace);
      set({ workspaces, activeWorkspace, hasLoadedWorkspaces: true, workspacesError: null });
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Could not load workspaces.";
      set({ workspacesError: message, hasLoadedWorkspaces: true });
    }
  },

  fetchProjects: async () => {
    set({ projectsError: null });
    try {
      const projects = await api.getProjects();
      const current = get().activeProject;
      const activeProject =
        (current ? projects.find((p) => p.id === current.id) : null) || projects[0] || null;
      set({ projects, activeProject, projectsError: null });
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Could not load projects.";
      set({ projectsError: message });
    }
  },

  refreshAll: async () => {
    await Promise.allSettled([
      get().fetchDevices(),
      get().fetchWorkspaces(),
      get().fetchProjects(),
      get().fetchProviders(),
    ]);
  },

  registerDevice: async (name, device_type = "WINDOWS") => {
    const device = await api.registerDevice({ name, device_type });
    await get().fetchDevices();
    return device;
  },

  createWorkspace: async (data) => {
    const workspace = await api.createWorkspace(data);
    let activated = workspace;
    try {
      activated = await api.activateWorkspace(workspace.id);
    } catch (err) {
      await get().fetchWorkspaces();
      throw err;
    }
    await get().fetchWorkspaces();
    set({ activeWorkspace: { ...activated, is_active: true } });
    return activated;
  },

  activateWorkspace: async (workspace) => {
    const previousActive = get().activeWorkspace;
    const previousWorkspaces = get().workspaces;
    set((state) => ({
      activeWorkspace: { ...workspace, is_active: true },
      workspaces: state.workspaces.map((w) => ({ ...w, is_active: w.id === workspace.id })),
      workspacesError: null,
    }));
    try {
      const updated = await api.activateWorkspace(workspace.id);
      set((state) => ({
        activeWorkspace: updated,
        workspaces: state.workspaces.map((w) =>
          w.id === updated.id ? updated : { ...w, is_active: false }
        ),
      }));
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Could not switch workspace.";
      set({
        activeWorkspace: previousActive,
        workspaces: previousWorkspaces,
        workspacesError: message,
      });
      throw err;
    }
  },

  selectProject: async (project) => {
    set({ activeProject: project });
    const matchingWs = get().workspaces.find((w) => w.id === project.workspace_id);
    if (matchingWs && !matchingWs.is_active) {
      try {
        await get().activateWorkspace(matchingWs);
      } catch {
        /* workspace error already stored */
      }
    }
    try {
      const updated = await api.updateProject(project.id, {
        settings: { last_used_at: new Date().toISOString() },
      });
      set((state) => ({
        activeProject: updated,
        projects: state.projects.map((p) => (p.id === updated.id ? updated : p)),
      }));
    } catch {
      /* non-fatal last_used_at stamp */
    }
  },

  pairDevice: async (pairing_code, device_id) => {
    await api.pairDevice({ pairing_code, device_id });
    await get().fetchDevices();
  },

  revokeDevice: async (id) => {
    await api.revokeDevice(id);
    await get().fetchDevices();
  },

  setActiveDevice: (device) => set({ activeDevice: device }),
  setActiveWorkspace: (workspace) => set({ activeWorkspace: workspace }),
  setActiveProject: (project) => set({ activeProject: project }),
  reset: () => set({ ...initialState }),
}));
