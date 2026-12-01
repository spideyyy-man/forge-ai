import test from "node:test";
import assert from "node:assert/strict";
import { normalizeProjectSettingsForUI, resolveChildPath } from "../project-defaults.ts";

test("normalizeProjectSettingsForUI reads canonical Full Stack schema", () => {
  const result = normalizeProjectSettingsForUI({
    is_fullstack: true,
    fullstack: {
      default_role: "frontend",
      frontend: {
        relative_path: "apps/web",
        install_command: "npm ci",
        dev_command: "npm run dev",
        build_command: "npm run build",
        test_command: "npm test",
        role_instructions: "Use strict TypeScript.",
      },
      backend: {
        relative_path: "apps/api",
        install_command: "pip install -r requirements.txt",
        dev_command: "uvicorn app.main:app",
        build_command: "",
        test_command: "pytest",
        role_instructions: "Use Pydantic models.",
      },
    },
    instructions: "Project-wide note.",
    memory: {
      architecture_decisions: "REST API",
      api_contracts: "GET /health -> 200",
      data_models: "User(id)",
      conventions: "PEP8",
      constraints: "No secrets in logs",
    },
  });

  assert.equal(result.is_fullstack, true);
  assert.equal(result.default_role, "frontend");
  assert.equal(result.fullstack.frontend.relative_path, "apps/web");
  assert.equal(result.fullstack.frontend.role_instructions, "Use strict TypeScript.");
  assert.equal(result.fullstack.backend.relative_path, "apps/api");
  assert.equal(result.fullstack.backend.test_command, "pytest");
  assert.equal(result.instructions, "Project-wide note.");
  assert.equal(result.memory.api_contracts, "GET /health -> 200");
});

test("normalizeProjectSettingsForUI remains backward-compatible with legacy full_stack settings", () => {
  const result = normalizeProjectSettingsForUI({
    full_stack: {
      enabled: true,
      default_role: "backend",
      shared_memory: "Legacy shared contract",
      frontend: {
        path: "client",
        system_prompt: "Legacy FE rules",
      },
      backend: {
        path: "server",
        system_prompt: "Legacy BE rules",
        test_command: "pytest -q",
      },
    },
  });

  assert.equal(result.is_fullstack, true);
  assert.equal(result.default_role, "backend");
  assert.equal(result.fullstack.frontend.relative_path, "client");
  assert.equal(result.fullstack.frontend.role_instructions, "Legacy FE rules");
  assert.equal(result.fullstack.backend.relative_path, "server");
  assert.equal(result.fullstack.backend.role_instructions, "Legacy BE rules");
  assert.equal(result.fullstack.backend.test_command, "pytest -q");
  assert.equal(result.memory.architecture_decisions, "Legacy shared contract");
});

test("resolveChildPath joins Windows and POSIX paths cleanly", () => {
  assert.equal(resolveChildPath("D:\\projects\\demo", "frontend"), "D:\\projects\\demo\\frontend");
  assert.equal(resolveChildPath("/srv/demo", "backend/api"), "/srv/demo/backend/api");
  assert.equal(resolveChildPath("D:\\projects\\demo", "."), "D:\\projects\\demo");
});
