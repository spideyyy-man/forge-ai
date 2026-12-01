import type { FullStackConfig, ProjectMemory, WorkstreamConfig } from "@/types";

export const DEFAULT_FRONTEND_INSTRUCTIONS =
  "Work strictly inside the frontend folder. Maintain responsive layouts, accessible controls, strict TypeScript types, and clean loading/empty/error states. Align API calls with the shared backend API contracts.";

export const DEFAULT_BACKEND_INSTRUCTIONS =
  "Work strictly inside the backend folder. Validate all inputs at API boundaries, preserve security and authorization checks, avoid breaking existing response schemas, and update tests for any endpoint or model change.";

export function createDefaultWorkstream(role: "frontend" | "backend"): WorkstreamConfig {
  return {
    relative_path: role,
    install_command: role === "frontend" ? "npm install" : "",
    dev_command: role === "frontend" ? "npm run dev" : "",
    build_command: role === "frontend" ? "npm run build" : "",
    test_command: role === "frontend" ? "npm test" : "",
    role_instructions: role === "frontend" ? DEFAULT_FRONTEND_INSTRUCTIONS : DEFAULT_BACKEND_INSTRUCTIONS,
    status: "unconfigured",
  };
}

export function createDefaultFullStackConfig(): FullStackConfig {
  return {
    frontend: createDefaultWorkstream("frontend"),
    backend: createDefaultWorkstream("backend"),
  };
}

export function createEmptyProjectMemory(): ProjectMemory {
  return {
    architecture_decisions: "",
    api_contracts: "",
    data_models: "",
    conventions: "",
    constraints: "",
  };
}

export function resolveChildPath(rootPath: string, relativePath: string): string {
  const cleanRoot = (rootPath || "").trim().replace(/[\\/]+$/, "");
  const cleanRel = (relativePath || "").trim().replace(/^[\\/]+/, "");
  if (!cleanRel || cleanRel === ".") return cleanRoot;
  const sep = cleanRoot.includes("\\") || /^[A-Za-z]:/.test(cleanRoot) ? "\\" : "/";
  const normalizedRel = sep === "\\" ? cleanRel.replace(/\//g, "\\") : cleanRel.replace(/\\/g, "/");
  return `${cleanRoot}${sep}${normalizedRel}`;
}

export interface NormalizedProjectSettings {
  is_fullstack: boolean;
  default_role: "fullstack" | "frontend" | "backend";
  fullstack: FullStackConfig;
  instructions: string;
  memory: ProjectMemory;
}

/**
 * Safely normalize both canonical (`is_fullstack`, `fullstack`, `relative_path`,
 * `role_instructions`, `memory`, `instructions`) and legacy (`full_stack.enabled`,
 * `full_stack.*.path`, `full_stack.*.system_prompt`, `full_stack.shared_memory`)
 * project settings without discarding saved values.
 */
export function normalizeProjectSettingsForUI(raw: Record<string, any> | null | undefined): NormalizedProjectSettings {
  const s = raw && typeof raw === "object" ? raw : {};
  const defaults = createDefaultFullStackConfig();
  const canonicalFs = s.fullstack && typeof s.fullstack === "object" ? s.fullstack : {};
  const legacyFs = s.full_stack && typeof s.full_stack === "object" ? s.full_stack : {};

  const is_fullstack =
    typeof s.is_fullstack === "boolean"
      ? s.is_fullstack
      : typeof canonicalFs.enabled === "boolean"
        ? canonicalFs.enabled
        : Boolean(legacyFs.enabled);

  const rawRole = String(canonicalFs.default_role || legacyFs.default_role || "fullstack").toLowerCase();
  const default_role: "fullstack" | "frontend" | "backend" =
    rawRole === "frontend" || rawRole === "backend" || rawRole === "fullstack" ? rawRole : "fullstack";

  const normWs = (role: "frontend" | "backend"): WorkstreamConfig => {
    const c = canonicalFs[role] && typeof canonicalFs[role] === "object" ? canonicalFs[role] : {};
    const l = legacyFs[role] && typeof legacyFs[role] === "object" ? legacyFs[role] : {};
    const d = defaults[role];
    return {
      relative_path: String(c.relative_path || c.path || l.relative_path || l.path || d.relative_path),
      install_command: String(c.install_command || l.install_command || d.install_command || ""),
      dev_command: String(c.dev_command || l.dev_command || d.dev_command || ""),
      build_command: String(c.build_command || l.build_command || d.build_command || ""),
      test_command: String(c.test_command || l.test_command || d.test_command || ""),
      role_instructions: String(
        c.role_instructions || c.system_prompt || l.role_instructions || l.system_prompt || d.role_instructions
      ),
      status: (c.status || l.status || "configured") as WorkstreamConfig["status"],
    };
  };

  const mem = { ...createEmptyProjectMemory(), ...(s.memory && typeof s.memory === "object" ? s.memory : {}) };
  const legacyShared = typeof legacyFs.shared_memory === "string" ? legacyFs.shared_memory.trim() : "";
  if (legacyShared && !mem.architecture_decisions && !Object.values(mem).some(Boolean)) {
    mem.architecture_decisions = legacyShared;
  }

  return {
    is_fullstack,
    default_role,
    fullstack: {
      frontend: normWs("frontend"),
      backend: normWs("backend"),
    },
    instructions: typeof s.instructions === "string" ? s.instructions : "",
    memory: mem,
  };
}
