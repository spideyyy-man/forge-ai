import { Device, Project, ProviderAccount, Workspace } from "@/types";
import { BackendStatus } from "@/stores/system-store";

export type DeviceReadinessState =
  | "not_paired"
  | "paired_stopped"
  | "connecting"
  | "connected"
  | "failed";

export type ModelReadinessState =
  | "not_configured"
  | "validation_failed"
  | "ready";

export type ProjectReadinessState =
  | "none_selected"
  | "available"
  | "indexing"
  | "map_ready"
  | "map_incomplete";

export type StepDisplayStatus = "not_started" | "in_progress" | "complete" | "offline" | "failed";

export interface ReadinessSnapshot {
  device: {
    state: DeviceReadinessState;
    stepStatus: StepDisplayStatus;
    label: string;
    detail: string;
    ready: boolean;
  };
  model: {
    state: ModelReadinessState;
    stepStatus: StepDisplayStatus;
    label: string;
    detail: string;
    ready: boolean;
  };
  project: {
    state: ProjectReadinessState;
    stepStatus: StepDisplayStatus;
    label: string;
    detail: string;
    ready: boolean;
  };
  allReady: boolean;
  activeStep: 1 | 2 | 3 | "ready";
  missingItems: Array<{
    id: "device" | "model" | "project";
    label: string;
    href?: string;
    actionLabel: string;
  }>;
}

export function computeReadiness(params: {
  backendStatus: BackendStatus;
  devices: Device[];
  activeDevice: Device | null;
  devicesError: string | null;
  hasLoadedDevices: boolean;
  providers: ProviderAccount[];
  providersError: string | null;
  hasLoadedProviders: boolean;
  workspaces: Workspace[];
  activeWorkspace: Workspace | null;
  projects: Project[];
  activeProject: Project | null;
  workspacesError: string | null;
  hasLoadedWorkspaces: boolean;
}): ReadinessSnapshot {
  const {
    backendStatus,
    devices,
    activeDevice,
    devicesError,
    hasLoadedDevices,
    providers,
    providersError,
    hasLoadedProviders,
    activeWorkspace,
    activeProject,
    workspacesError,
    hasLoadedWorkspaces,
  } = params;

  // 1. Device state
  const nonRevoked = devices.filter((d) => d.status !== "REVOKED");
  const connectedDevice =
    (activeDevice?.is_connected ? activeDevice : null) ||
    nonRevoked.find((d) => d.is_connected) ||
    null;
  const pairedOffline = nonRevoked.find((d) => d.status === "ACTIVE" && !d.is_connected) || null;
  const pendingDevice = nonRevoked.find((d) => d.status === "PENDING") || null;

  let device: ReadinessSnapshot["device"];
  if (backendStatus === "offline" || devicesError) {
    device = {
      state: "failed",
      stepStatus: "failed",
      label: "Connection failed",
      detail: devicesError || "Could not verify local agent status from the backend.",
      ready: false,
    };
  } else if (!hasLoadedDevices) {
    device = {
      state: "connecting",
      stepStatus: "in_progress",
      label: "Checking device…",
      detail: "Checking for a connected local workspace agent.",
      ready: false,
    };
  } else if (connectedDevice) {
    device = {
      state: "connected",
      stepStatus: "complete",
      label: "Connected",
      detail: `Connected to ${connectedDevice.name}.`,
      ready: true,
    };
  } else if (pairedOffline) {
    device = {
      state: "paired_stopped",
      stepStatus: "offline",
      label: "Agent stopped",
      detail: `${pairedOffline.name} is paired, but the local agent is not running.`,
      ready: false,
    };
  } else if (pendingDevice) {
    device = {
      state: "connecting",
      stepStatus: "in_progress",
      label: "Awaiting pairing",
      detail: `Finish pairing "${pendingDevice.name}" by running the local agent command.`,
      ready: false,
    };
  } else {
    device = {
      state: "not_paired",
      stepStatus: "not_started",
      label: "Not started",
      detail: "Pair your machine so Forge can inspect approved project folders and run commands.",
      ready: false,
    };
  }

  // 2. Model state (global to account/device)
  const enabledProviders = providers.filter((p) => p.is_enabled);
  const validatedProviders = enabledProviders.filter((p) => p.is_validated);
  const hasValidationFailure =
    enabledProviders.length > 0 &&
    validatedProviders.length === 0 &&
    enabledProviders.some((p) => p.settings?.last_validation_error || p.last_validated_at);

  let model: ReadinessSnapshot["model"];
  if (providersError) {
    model = {
      state: "validation_failed",
      stepStatus: "failed",
      label: "Failed",
      detail: providersError,
      ready: false,
    };
  } else if (!hasLoadedProviders) {
    model = {
      state: "not_configured",
      stepStatus: "in_progress",
      label: "Checking models…",
      detail: "Loading your configured model providers.",
      ready: false,
    };
  } else if (enabledProviders.length === 0) {
    model = {
      state: "not_configured",
      stepStatus: "not_started",
      label: "Not started",
      detail: "Use a free key from Groq, Google or OpenRouter, or run a model on your own computer with Ollama.",
      ready: false,
    };
  } else if (hasValidationFailure) {
    model = {
      state: "validation_failed",
      stepStatus: "failed",
      label: "Validation failed",
      detail: "A configured provider failed validation. Test or update its credentials in Models.",
      ready: false,
    };
  } else {
    const names = enabledProviders.map((p) => p.display_name).join(", ");
    model = {
      state: "ready",
      stepStatus: "complete",
      label: "Model ready",
      detail: `${names} available across all projects.`,
      ready: true,
    };
  }

  // 3. Project state
  const selectedName = activeProject?.name || activeWorkspace?.name || null;
  const selectedPath = activeProject?.root_path || activeWorkspace?.root_path || null;
  const idxState = String(
    activeProject?.settings?.indexing_state ||
      (activeProject?.status === "INDEXING" ? "indexing" : "")
  ).toLowerCase();

  let project: ReadinessSnapshot["project"];
  if (workspacesError) {
    project = {
      state: "map_incomplete",
      stepStatus: "failed",
      label: "Failed",
      detail: workspacesError,
      ready: false,
    };
  } else if (!hasLoadedWorkspaces) {
    project = {
      state: "none_selected",
      stepStatus: "in_progress",
      label: "Checking projects…",
      detail: "Loading your recent projects and folders.",
      ready: false,
    };
  } else if (!selectedName) {
    project = {
      state: "none_selected",
      stepStatus: "not_started",
      label: "Not started",
      detail: "Select an existing approved folder or create a new project folder.",
      ready: false,
    };
  } else if (idxState === "indexing" || idxState === "queued" || idxState === "retrying") {
    project = {
      state: "indexing",
      stepStatus: "complete",
      label: "Indexing in background",
      detail: `${selectedName} (${selectedPath}) — repository map is updating.`,
      ready: true,
    };
  } else if (idxState === "failed" || idxState === "partial") {
    project = {
      state: "map_incomplete",
      stepStatus: "complete",
      label: "Map incomplete",
      detail: `${selectedName} is selected, but its repository map is incomplete.`,
      ready: true,
    };
  } else if (idxState === "ready" || activeProject?.last_indexed_at) {
    project = {
      state: "map_ready",
      stepStatus: "complete",
      label: "Project map ready",
      detail: `${selectedName} (${selectedPath})`,
      ready: true,
    };
  } else {
    project = {
      state: "available",
      stepStatus: "complete",
      label: "Project selected",
      detail: `${selectedName} (${selectedPath})`,
      ready: true,
    };
  }

  const missingItems: ReadinessSnapshot["missingItems"] = [];
  if (!model.ready) {
    missingItems.push({
      id: "model",
      label: model.state === "validation_failed" ? "Fix model configuration" : "Configure a model",
      href: "/models",
      actionLabel: "Get a free model",
    });
  }
  if (!device.ready) {
    missingItems.push({
      id: "device",
      label: device.state === "paired_stopped" ? "Start your local agent" : "Connect your device",
      actionLabel: device.state === "paired_stopped" ? "Reconnect device" : "Connect device",
    });
  }
  if (!project.ready) {
    missingItems.push({
      id: "project",
      label: "Choose a project",
      href: "/projects",
      actionLabel: "Choose project",
    });
  }

  const allReady = device.ready && model.ready && project.ready;
  // The model comes first: it takes a minute and chat works from there.
  const activeStep: 1 | 2 | 3 | "ready" = !model.ready
    ? 1
    : !device.ready
      ? 2
      : !project.ready
        ? 3
        : "ready";

  return { device, model, project, allReady, activeStep, missingItems };
}
