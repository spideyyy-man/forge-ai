import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";

const user = { id: "e2e-user", email: "e2e@forge.local", username: "E2E User", is_verified: true };
const project = { id: "e2e-project", name: "Acceptance Project", description: "Isolated browser fixture", status: "ACTIVE", workspace_id: "e2e-workspace", root_path: "C:/forge-e2e", privacy_mode: "CLOUD_ASSISTED", settings: {}, created_at: new Date().toISOString() };
const conversation = { id: "e2e-conversation", title: "Approval acceptance task", project_id: project.id, model_id: "e2e-model", agent_type: "AUTONOMOUS", execution_mode: "AGENT", created_at: new Date().toISOString(), updated_at: new Date().toISOString() };
const device = { id: "e2e-device", name: "E2E Local Agent", device_type: "WINDOWS", status: "ACTIVE", is_connected: true, os_info: "Windows", created_at: new Date().toISOString() };
const workspace = { id: "e2e-workspace", device_id: device.id, name: "E2E Workspace", root_path: "C:/forge-e2e", is_active: true, created_at: new Date().toISOString() };

const totals = { calls: 4, failures: 1, prompt_tokens: 12000, completion_tokens: 2400, cost_usd: 0.031, unpriced_calls: 0, estimated_calls: 1 };
const usageFixture = {
  days: 30,
  total: totals,
  providers: [{ provider: "GROQ", status: "cooling", ...totals }, { provider: "GEMINI", status: "ready", ...totals }],
  daily: [{ date: "2026-12-23", ...totals, prompt_tokens: 4000 }, { date: "2026-12-24", ...totals }],
  tasks: [{ conversation_id: conversation.id, title: conversation.title, ...totals }],
  switches: [{ at: "2026-12-24T05:00:00+00:00", provider: "GROQ", model: "groq/llama", reason: "rate_limited" }],
};

type ReplayEvent = {
  sequence: number;
  message_id: string;
  type: string;
  tool?: string;
  tool_call_id?: string;
  ok?: boolean;
  target?: string;
};

async function mockApi(
  page: Page,
  getEvents: () => ReplayEvent[] = () => [],
  getExecutionId: () => string = () => "e2e-execution-1",
) {
  await page.route("**/api/**", async (route) => {
    const url = new URL(route.request().url());
    const { pathname } = url;
    const path = pathname.replace(/^.*\/api/, "");
    const method = route.request().method();
    let body: unknown = {};
    if (path === "/auth/login" && method === "POST") body = { access_token: "e2e-access-token", token_type: "bearer" };
    else if (path === "/auth/me") body = user;
    else if (["/devices/", "/devices"].includes(path)) body = [device];
    else if (["/workspaces/", "/workspaces"].includes(path)) body = [workspace];
    else if (["/projects/", "/projects"].includes(path)) body = [project];
    else if (["/providers/", "/providers"].includes(path)) body = [{ id: "e2e-provider", provider_type: "OPENAI", display_name: "E2E Provider", is_enabled: true, status: "ACTIVE" }];
    else if (path === "/providers/available-models") body = { models: [{ id: "e2e-model", litellm_id: "e2e-model", model_id: "e2e-model", name: "E2E Model", provider: "OPENAI", provider_type: "OPENAI", supports_tools: true }] };
    else if (path === "/providers/e2e-provider/models") body = [{ id: "e2e-model", model_id: "e2e-model", name: "E2E Model", provider: "OPENAI" }];
    else if (["/conversations/", "/conversations"].includes(path)) body = [conversation];
    else if (path === `/conversations/${conversation.id}`) body = conversation;
    else if (path === `/conversations/${conversation.id}/messages`) body = [];
    else if (path === `/conversations/${conversation.id}/run/events`) {
      const allEvents = getEvents();
      const after = Number(url.searchParams.get("after_sequence") || 0);
      const limit = Number(url.searchParams.get("limit") || 250);
      const executionId = getExecutionId();
      const events = allEvents.filter((event) => event.sequence > after).slice(0, limit);
      const lastSequence = allEvents.at(-1)?.sequence || 0;
      body = {
        conversation_id: conversation.id,
        execution_id: executionId,
        execution_status: "RUNNING",
        last_sequence: lastSequence,
        events,
        next_after_sequence: events.at(-1)?.sequence || after,
        has_more: events.length > 0 && events.at(-1)!.sequence < lastSequence,
        cursor_reset: !url.searchParams.has("execution_id") && after > lastSequence,
      };
    }
    else if (path === `/conversations/${conversation.id}/run`) body = { status: "RUNNING", conversation_id: conversation.id, pending_approval: null, events: [] };
    else if (path === "/settings/approval-policy") body = { modes: { file_read: "auto", file_write: "approve", command_exec: "approve", git_write: "approve" } };
    else if (path === "/skills/preferences") body = { enabled_skill_ids: [] };
    else if (path === "/usage") body = usageFixture;
    else if (path.startsWith("/health")) body = { status: "ok" };
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  });
}

async function signInAndOpenConversation(page: Page) {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/agent-studio");
  await expect(page.getByRole("heading", { name: "Sign in to FORGE AI" })).toBeVisible();
  await page.getByLabel("Email").fill("e2e@forge.local");
  await page.getByLabel("Password").fill("e2e-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Agent Studio", { exact: true }).first()).toBeVisible();
  await page.goto(`/agent-studio?c=${conversation.id}`);
  await expect(page.getByRole("tab", { name: conversation.title })).toBeVisible();
}

test("sign in, receive an edit approval, and send the approval decision", async ({ page }) => {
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

  await signInAndOpenConversation(page);
  await ready;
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

test("recovers sequence gaps and replays a new execution generation after reconnect without duplicates", async ({ page }) => {
  let executionId = "e2e-execution-1";
  const history: ReplayEvent[] = [
    { sequence: 1, message_id: "event-1", type: "tool_call", tool: "read_file", tool_call_id: "call-1", target: "src/first.ts" },
  ];
  await mockApi(page, () => history, () => executionId);

  let activeSocket: WebSocketRoute | undefined;
  let authCount = 0;
  await page.routeWebSocket(/\/ws\/user\//, (socket) => {
    activeSocket = socket;
    socket.onMessage((raw) => {
      const message = JSON.parse(String(raw)) as Record<string, unknown>;
      if (message.type === "auth") {
        authCount += 1;
        socket.send(JSON.stringify({ type: "auth_success" }));
      }
    });
  });

  await signInAndOpenConversation(page);
  await expect(page.getByText("Task activity (1 step)")).toBeVisible();
  await expect(page.getByText("Reading src/first.ts")).toBeVisible();
  await expect.poll(() => authCount).toBeGreaterThanOrEqual(1);
  const authCountBeforeDisconnect = authCount;

  // The browser misses sequence 2 and receives sequence 3. The client must fetch
  // both durable records and apply them in order rather than dropping the gap.
  history.push(
    { sequence: 2, message_id: "event-2", type: "tool_result", tool: "read_file", tool_call_id: "call-1", ok: true, target: "src/first.ts" },
    { sequence: 3, message_id: "event-3", type: "tool_call", tool: "read_file", tool_call_id: "call-2", target: "src/second.ts" },
  );
  activeSocket!.send(JSON.stringify({
    type: "agent_event",
    conversation_id: conversation.id,
    execution_id: executionId,
    event_sequence: 3,
    event_type: "tool_call",
    message_id: "event-3",
    tool: "read_file",
    tool_call_id: "call-2",
    target: "src/second.ts",
  }));
  await expect(page.getByText("Task activity (2 steps)")).toBeVisible();
  await expect(page.getByRole("region", { name: "Task activity" }).getByText("Reading src/second.ts")).toBeVisible();

  // Duplicate and stale live frames must not create extra activity rows.
  activeSocket!.send(JSON.stringify({
    type: "agent_event", conversation_id: conversation.id, execution_id: executionId,
    event_sequence: 3, event_type: "tool_call", message_id: "event-3",
    tool: "read_file", tool_call_id: "call-2", target: "src/second.ts",
  }));
  activeSocket!.send(JSON.stringify({
    type: "agent_event", conversation_id: conversation.id, execution_id: executionId,
    event_sequence: 2, event_type: "tool_result", message_id: "event-2",
    tool: "read_file", tool_call_id: "call-1", ok: true, target: "src/first.ts",
  }));
  await page.waitForTimeout(100);
  await expect(page.getByText("Task activity (2 steps)")).toBeVisible();
  await expect(page.getByRole("region", { name: "Task activity" }).getByText("Reading src/second.ts")).toHaveCount(1);

  // Disconnect while the run is active. On reconnect the server has advanced to
  // a new execution generation whose sequence starts over at one.
  executionId = "e2e-execution-2";
  history.splice(0, history.length,
    { sequence: 1, message_id: "generation-2-event-1", type: "tool_call", tool: "read_file", tool_call_id: "call-new", target: "src/new-generation.ts" },
    { sequence: 2, message_id: "generation-2-event-2", type: "tool_result", tool: "read_file", tool_call_id: "call-new", ok: true, target: "src/new-generation.ts" },
  );
  await activeSocket!.close({ code: 1011, reason: "fault injection: browser disconnect" });
  await expect.poll(() => authCount, { timeout: 15_000 }).toBeGreaterThan(authCountBeforeDisconnect);
  await expect(page.getByText("Task activity (1 step)")).toBeVisible();
  await expect(page.getByRole("region", { name: "Task activity" }).getByText("Reading src/new-generation.ts")).toBeVisible();
  await expect(page.getByText("Reading src/first.ts")).toHaveCount(0);

  // Replayed events may race with already queued live frames; the cursor must
  // remain idempotent across both delivery paths.
  activeSocket!.send(JSON.stringify({
    type: "agent_event", conversation_id: conversation.id, execution_id: executionId,
    event_sequence: 1, event_type: "tool_call", message_id: "generation-2-event-1",
    tool: "read_file", tool_call_id: "call-new", target: "src/new-generation.ts",
  }));
  await page.waitForTimeout(100);
  await expect(page.getByText("Task activity (1 step)")).toBeVisible();
  await expect(page.getByRole("region", { name: "Task activity" }).getByText("Reading src/new-generation.ts")).toHaveCount(1);
});

test("shows run stages and model switches, and jumps to usage with Ctrl+K", async ({ page }) => {
  await mockApi(page);
  let browserSocket: WebSocketRoute | undefined;
  await page.routeWebSocket(/\/ws\/user\//, (socket) => {
    browserSocket = socket;
    socket.onMessage((raw) => {
      if (JSON.parse(String(raw)).type === "auth") socket.send(JSON.stringify({ type: "auth_success" }));
    });
  });
  await signInAndOpenConversation(page);
  await page.waitForTimeout(500);

  const stages = page.getByRole("navigation", { name: "Run stages" });
  await stages.getByRole("button", { name: "Test" }).click();
  await expect(stages.getByText("No commands or tests run yet.")).toBeVisible();

  const call = { type: "agent_event", event_type: "model_call", conversation_id: conversation.id };
  browserSocket!.send(JSON.stringify({ ...call, provider: "GROQ", model: "groq/llama", ok: false, reason: "rate_limited" }));
  browserSocket!.send(JSON.stringify({ ...call, provider: "GEMINI", model: "gemini/flash", ok: true, switched_from: "groq/llama" }));
  await expect(page.getByText("GROQ hit its rate limit. Switched to gemini/flash.")).toBeVisible();
  browserSocket!.send(JSON.stringify({ type: "agent_event", event_type: "audit_result", conversation_id: conversation.id, verdict: "changes_needed", summary: "One requirement is missing.", findings: [{ file: "src/example.ts", issue: "Empty input is not handled." }], model: "gemini/flash" }));
  await expect(page.getByText("Audit found problems")).toBeVisible();
  await expect(page.getByText("Empty input is not handled.")).toBeVisible();
  const audit = page.getByRole("button", { name: "Audit on" });
  await audit.click();
  await expect(page.getByRole("button", { name: "Audit off" })).toHaveAttribute("aria-pressed", "false");

  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/studio.png` });

  await page.keyboard.press("Control+k");
  const menu = page.getByRole("dialog", { name: "Command menu" });
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/menu.png` });
  await menu.getByLabel("Search pages and actions").fill("usa");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/usage$/);
  await expect(page.getByText("Cooling down")).toBeVisible();
  await expect(page.getByText("14,400").first()).toBeVisible();
  if (process.env.SHOTS) {
    await page.screenshot({ path: `${process.env.SHOTS}/usage.png`, fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.screenshot({ path: `${process.env.SHOTS}/usage-mobile.png` });
    await page.goto(`/agent-studio?c=${conversation.id}`);
    await expect(stages).toBeVisible();
    await page.screenshot({ path: `${process.env.SHOTS}/studio-mobile.png` });
  }
});

test("starts a task from home without sending it, and finds tasks with Ctrl+K", async ({ page }) => {
  await mockApi(page);
  let sent = 0;
  page.on("request", (request) => { if (request.method() === "POST" && request.url().includes("/messages")) sent += 1; });
  await signInAndOpenConversation(page);

  await page.getByRole("link", { name: "Overview" }).first().click();
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/home.png`, fullPage: true });
  await page.getByLabel(/What should change in/).fill("add a health check");
  await page.getByRole("button", { name: "Continue in Studio" }).click();
  await expect(page.getByLabel("Describe a coding task")).toHaveValue("add a health check");

  await page.getByRole("link", { name: "Overview" }).first().click();
  await expect(page.getByLabel(/What should change in/)).toBeVisible();
  await page.keyboard.press("Control+k");
  await page.getByLabel("Search pages and actions").fill("acceptance task");
  await expect(page.getByRole("button", { name: `Task: ${conversation.title}` })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/agent-studio/);
  await expect(page.getByRole("tab", { name: conversation.title })).toHaveAttribute("aria-selected", "true");
  expect(sent).toBe(0);

  await page.getByRole("link", { name: "Overview" }).first().click();
  await page.getByRole("button", { name: "Audit my uncommitted changes" }).click();
  await expect(page.getByLabel("Describe a coding task")).toHaveValue(/^Audit my uncommitted changes/);
  await expect(page.getByRole("button", { name: "Plan only" })).toHaveAttribute("aria-pressed", "true");
  expect(sent).toBe(0);
});

test("offers to build a finished plan, in review mode", async ({ page }) => {
  await mockApi(page);
  let browserSocket: WebSocketRoute | undefined;
  await page.routeWebSocket(/\/ws\/user\//, (socket) => {
    browserSocket = socket;
    socket.onMessage((raw) => {
      if (JSON.parse(String(raw)).type === "auth") socket.send(JSON.stringify({ type: "auth_success" }));
    });
  });
  const bodies: Record<string, unknown>[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().endsWith("/messages")) bodies.push(request.postDataJSON());
  });
  await signInAndOpenConversation(page);
  await page.getByRole("button", { name: "Plan only" }).click();
  await page.waitForTimeout(500);
  browserSocket!.send(JSON.stringify({ type: "agent_event", event_type: "completion", conversation_id: conversation.id, message_id: "plan-1", status: "COMPLETED", content: "1. Add a health check" }));
  await page.getByRole("button", { name: "Build this plan" }).click();
  await expect.poll(() => bodies.length).toBe(1);
  expect(bodies[0]).toMatchObject({ content: "Implement the plan above.", agent_mode: "review", audit: true });
  await expect(page.getByRole("button", { name: "Review", exact: true })).toHaveAttribute("aria-pressed", "true");
});
