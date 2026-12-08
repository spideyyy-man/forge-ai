import { expect, test, type WebSocketRoute } from "@playwright/test";

const user = { id: "e2e-user", email: "e2e@forge.local", username: "E2E User", is_verified: true };
const project = { id: "e2e-project", name: "Acceptance Project", description: "Isolated browser fixture", status: "ACTIVE", workspace_id: "e2e-workspace", root_path: "C:/forge-e2e", privacy_mode: "CLOUD_ASSISTED", settings: {}, created_at: new Date().toISOString() };
const conversation = { id: "e2e-conversation", title: "Approval acceptance task", project_id: project.id, model_id: "e2e-model", agent_type: "AUTONOMOUS", execution_mode: "AGENT", created_at: new Date().toISOString(), updated_at: new Date().toISOString() };
const device = { id: "e2e-device", name: "E2E Local Agent", device_type: "WINDOWS", status: "ACTIVE", is_connected: true, os_info: "Windows", created_at: new Date().toISOString() };
const workspace = { id: "e2e-workspace", device_id: device.id, name: "E2E Workspace", root_path: "C:/forge-e2e", is_active: true, created_at: new Date().toISOString() };

async function mockApi(page: import("@playwright/test").Page) {
  await page.route("**/api/**", async (route) => {
    const { pathname } = new URL(route.request().url());
    const path = pathname.replace(/^.*\/api/, "");
    const method = route.request().method();
    let body: unknown = {};
    if (path === "/auth/login" && method === "POST") body = { access_token: "e2e-access-token", token_type: "bearer" };
    else if (path === "/auth/me") body = user;
    else if (["/devices/", "/devices"].includes(path)) body = [device];
    else if (["/workspaces/", "/workspaces"].includes(path)) body = [workspace];
    else if (["/projects/", "/projects"].includes(path)) body = [project];
    else if (["/providers/", "/providers"].includes(path)) body = [{ id: "e2e-provider", provider_type: "OPENAI", display_name: "E2E Provider", is_enabled: true, status: "ACTIVE" }];
    else if (path === "/providers/available-models") body = { models: [{ id: "e2e-model", model_id: "e2e-model", name: "E2E Model", provider: "OPENAI", provider_type: "OPENAI", supports_tools: true }] };
    else if (path === "/providers/e2e-provider/models") body = [{ id: "e2e-model", model_id: "e2e-model", name: "E2E Model", provider: "OPENAI" }];
    else if (["/conversations/", "/conversations"].includes(path)) body = [conversation];
    else if (path === `/conversations/${conversation.id}`) body = conversation;
    else if (path === `/conversations/${conversation.id}/messages`) body = [];
    else if (path === `/conversations/${conversation.id}/run`) body = { status: "RUNNING", conversation_id: conversation.id, pending_approval: null, events: [] };
    else if (path === "/settings/approval-policy") body = { modes: { file_read: "auto", file_write: "approve", command_exec: "approve", git_write: "approve" } };
    else if (path === "/skills/preferences") body = { enabled_skill_ids: [] };
    else if (path.startsWith("/health")) body = { status: "ok" };
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  });
}

test("sign in, receive an edit approval, and send the approval decision", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await mockApi(page);
  const decisions: Record<string, unknown>[] = [];
  let signalReady!: () => void;
  const ready = new Promise<void>((resolve) => { signalReady = resolve; });
  let browserSocket: WebSocketRoute | undefined;

  await page.routeWebSocket(/\/ws\/user\//, (socket) => {
    browserSocket = socket;
    socket.onMessage((raw) => {
      const message = JSON.parse(String(raw)) as Record<string, unknown>;
      if (message.type === "auth") { socket.send(JSON.stringify({ type: "auth_success" })); signalReady(); }
      if (message.type === "approval_decision") decisions.push(message);
    });
  });

  await page.goto("/agent-studio");
  await expect(page.getByRole("heading", { name: "Sign in to FORGE AI" })).toBeVisible();
  await page.getByLabel("Email").fill("e2e@forge.local");
  await page.getByLabel("Password").fill("e2e-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Agent Studio", { exact: true }).first()).toBeVisible();
  await page.goto(`/agent-studio?c=${conversation.id}`);
  await ready;
  await expect(page.getByRole("tab", { name: conversation.title })).toBeVisible();
  // Let Agent Studio finish hydrating the deep-linked conversation and attach its WS subscriber.
  await page.waitForTimeout(500);

  expect(browserSocket).toBeTruthy();
  browserSocket!.send(JSON.stringify({ type: "approval_request", conversation_id: conversation.id, approval_id: "e2e-approval-1", proposal: { kind: "edit", path: "src/example.ts", created: false, diff: "@@ -1 +1 @@\n-oldValue\n+newValue", additions: 1, deletions: 1 } }));

  const approval = page.getByRole("region", { name: "Approval required: Edit src/example.ts" });
  await expect(approval).toBeVisible();
  await expect(approval.getByText("Review the proposed diff below before applying it to your local workspace.")).toBeVisible();
  await approval.getByRole("button", { name: "Approve & apply" }).click();
  await expect.poll(() => decisions.length).toBe(1);
  expect(decisions[0]).toMatchObject({ type: "approval_decision", approval_id: "e2e-approval-1", conversation_id: conversation.id, approved: true });
  await expect(approval).toHaveCount(0);
});
