import { readFile } from "node:fs/promises";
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

const limitsFixture = {
  providers: [
    { id: "p1", provider: "OPENROUTER", name: "OpenRouter", calls_today: 12, free_requests: [{ model: null, limit: 50, remaining: 38, resets_at: new Date(Date.now() + 5.5 * 3600_000).toISOString() }] },
    { id: "p2", provider: "GROQ", name: "Groq", calls_today: 95, free_requests: [{ model: "groq/openai/gpt-oss-120b", limit: 100, remaining: 5, resets_at: new Date(Date.now() + 1200_000).toISOString() }] },
    { id: "p3", provider: "GOOGLE", name: "Google Gemini", calls_today: 3, free_requests: [] },
  ],
  requests_per_task: 9,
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
    else if (path === "/usage/limits") body = limitsFixture;
    else if (path.startsWith("/health")) body = { status: "ok" };
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  });
}

async function signInAndOpenConversation(page: Page) {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/agent-studio");
  await expect(page.getByRole("heading", { name: "Sign in to Forge" })).toBeVisible();
  await page.getByLabel("Email").fill("e2e@forge.local");
  await page.getByLabel("Password").fill("e2e-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("link", { name: "Studio", exact: true }).first()).toBeVisible();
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
  browserSocket!.send(JSON.stringify({ ...call, event_type: "model_wait", seconds: 21 }));
  await expect(page.getByText(/Continuing in 21 seconds/)).toBeVisible();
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
  await expect(page.getByRole("meter", { name: /All free models/ })).toHaveAttribute("aria-valuenow", "38");
  await expect(page.getByText("Enough for about 4 more tasks like your recent ones.")).toBeVisible();
  await expect(page.getByText(/Google does not share how many are left/)).toBeVisible();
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

  await page.getByRole("link", { name: "Home", exact: true }).first().click();
  await expect(page.getByLabel(/What should we build in/)).toBeVisible();
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/home.png`, fullPage: true });
  await page.getByLabel(/What should we build in/).fill("add a health check");
  await page.getByRole("button", { name: "Continue in Studio" }).click();
  await expect(page.getByLabel("Describe a coding task")).toHaveValue("add a health check");

  await page.getByRole("link", { name: "Home", exact: true }).first().click();
  await expect(page.getByLabel(/What should we build in/)).toBeVisible();
  await page.keyboard.press("Control+k");
  await page.getByLabel("Search pages and actions").fill("acceptance task");
  await expect(page.getByRole("button", { name: `Task: ${conversation.title}` })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/agent-studio/);
  await expect(page.getByRole("tab", { name: conversation.title })).toHaveAttribute("aria-selected", "true");
  expect(sent).toBe(0);

  await page.getByRole("link", { name: "Home", exact: true }).first().click();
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

test("a newcomer adds a free model first and can chat before anything else", async ({ page }) => {
  await mockApi(page);
  let providers: unknown[] = [];
  const added: Record<string, unknown>[] = [];
  await page.route(/\/api\/(devices|workspaces|projects|conversations)\/?$/, (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: "[]" }));
  await page.route(/\/api\/providers\/?$/, (route) => {
    if (route.request().method() === "POST") {
      added.push(route.request().postDataJSON());
      providers = [{ id: "or", provider_type: "OPENROUTER", display_name: "OpenRouter", is_enabled: true, status: "ACTIVE", settings: { free_only: true } }];
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(providers[0]) });
    }
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(providers) });
  });
  const shot = async (name: string) => {
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${name}.png`, fullPage: true });
  };
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await page.getByLabel("Email").fill("e2e@forge.local");
  await page.getByLabel("Password").fill("e2e-password");
  await page.getByRole("button", { name: "Sign in" }).click();

  const steps = page.getByRole("list", { name: "Setup steps" }).getByRole("listitem");
  await expect(steps.first()).toContainText("Add a free model");
  await shot("new-home");
  await steps.first().getByRole("link", { name: "Get a free model" }).click();
  await expect(page.getByRole("heading", { name: "Start free" })).toBeVisible();
  await shot("new-models");
  await page.getByLabel(/Paste any API key/).fill("sk-or-v1-" + "0".repeat(40));
  await page.getByRole("button", { name: /^Add/ }).first().click();
  await expect.poll(() => added.length).toBe(1);
  expect(added[0]).toMatchObject({ provider_type: "OPENROUTER", settings: { free_only: true } });
  await expect(page.getByLabel("Use free models only")).toBeChecked();
  await expect(page.getByRole("heading", { name: "Start free" })).toHaveCount(0);

  await page.getByRole("link", { name: "Home", exact: true }).first().click();
  await page.getByLabel("Ask Forge anything").fill("What is an API?");
  await shot("new-home-chat");
  await page.getByRole("button", { name: "Continue in Studio" }).click();
  await expect(page.getByLabel("Write a message")).toHaveValue("What is an API?");
  await expect(page.getByRole("button", { name: "Chat", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("button", { name: "Send task to the agent" })).toBeEnabled();
  await shot("new-chat");
  await page.getByRole("button", { name: "Agent", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Finish setup to let the agent build" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Send task to the agent" })).toBeDisabled();
  await shot("new-agent");
  if (process.env.SHOTS) {
    await page.setViewportSize({ width: 390, height: 844 });
    await shot("new-agent-mobile");
    for (const path of ["models", ""]) {
      await page.goto(`/${path}`);
      await page.waitForTimeout(1500);
      await shot(`new-${path || "home"}-mobile`);
    }
  }
});

test("previews a project page, sealed off from Forge", async ({ page }) => {
  await mockApi(page);
  const files: Record<string, string> = {
    "index.html": `<html><head><link rel="stylesheet" href="./css/site.css"></head><body><h1>My page</h1>
      <p id="reach"></p><a href="about.html">About</a><img src="photo.png"><img src="photo.svg"><script src="https://cdn.example/x.js"></script>
      <script src="app.js" defer></script></body></html>`,
    "css/site.css": "h1 { color: rgb(1, 2, 3); }",
    "app.js": `localStorage.setItem("n", "1");
      let reach = "sealed"; try { reach = parent.document.title; } catch {}
      document.getElementById("reach").textContent = reach + " " + localStorage.getItem("n") + " <\/script>";
      fetch("/api/auth/me").then(() => { document.title = "escaped"; }).catch(() => {});
      setTimeout(() => { missingFunction(); }, 0);`,
    "about.html": "<h1>About me</h1>",
  };
  const asked: string[] = [];
  await page.route(/\/api\/workspaces\/[^/]+\/file\?/, (route) => {
    const path = new URL(route.request().url()).searchParams.get("path")!.replace(/\\/g, "/").replace(/^C:\/forge-e2e\//i, "");
    asked.push(path);
    if (path === "photo.svg") return route.fulfill({ status: 403, contentType: "application/json", body: JSON.stringify({ detail: "Protected file" }) });
    const content = files[path];
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(content === undefined ? { success: false, error: "not found" } : { success: true, content }) });
  });
  await signInAndOpenConversation(page);
  await page.getByRole("button", { name: "Preview", exact: true }).click();
  const frame = page.frameLocator('iframe[title="Preview of index.html"]');
  await expect(frame.getByRole("heading", { name: "My page" })).toHaveCSS("color", "rgb(1, 2, 3)");
  await expect(frame.locator("#reach")).toHaveText("sealed 1 </script>");
  await expect(page.locator("iframe")).toHaveAttribute("sandbox", "allow-scripts allow-forms allow-modals");
  await expect(page.getByText(/Not shown here: .*photo\.png/)).toContainText("cdn.example");
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/preview.png` });

  await frame.getByRole("link", { name: "About" }).click();
  await expect(page.frameLocator('iframe[title="Preview of about.html"]').getByRole("heading", { name: "About me" })).toBeVisible();
  await page.getByRole("button", { name: "Close preview" }).click();

  await page.getByRole("button", { name: "Preview", exact: true }).click();
  await page.getByRole("button", { name: "Ask the agent to fix it" }).click();
  await expect(page.getByLabel("Describe a coding task")).toHaveValue(/missingFunction/);
  expect(asked.every((path) => !path.includes(".."))).toBe(true);

  // Point at something: it is named in the message box, not pressed, and nothing is sent.
  await page.getByRole("button", { name: "Point and change" }).click();
  await frame.getByRole("link", { name: "About" }).click();
  await expect(page.getByLabel("Describe a coding task")).toHaveValue(/In index\.html, change the link "About"/);
  await expect(frame.getByRole("heading", { name: "My page" })).toBeVisible();

  const saved = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download this page" }).click();
  const file = await readFile(await (await saved).path(), "utf8");
  expect(file).toContain("rgb(1, 2, 3)");
  expect(file).not.toContain("forgePreview");
});

test("a visitor can try the approval step before signing up, and switch theme", async ({ page }) => {
  await mockApi(page);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Click", exact: true })).toBeVisible();
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/landing.png`, fullPage: true });
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await page.getByRole("button", { name: "Order for pickup" }).click();
  await expect(page.getByRole("button", { name: "Ordered: 1" })).toBeVisible();
  await page.getByRole("button", { name: "Undo the change" }).click();
  await page.getByRole("button", { name: "Reject", exact: true }).click();
  await expect(page.getByText("Rejected. Nothing was touched.")).toBeVisible();

  await page.getByRole("button", { name: "Use dark theme" }).click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.getByRole("button", { name: "Use light theme" })).toBeVisible();
  if (process.env.SHOTS) {
    await page.screenshot({ path: `${process.env.SHOTS}/landing-dark.png` });
    await signInAndOpenConversation(page);
    await page.screenshot({ path: `${process.env.SHOTS}/studio-dark.png` });
    await page.goto("/");
    await expect(page.getByLabel(/What should we build in/)).toBeVisible();
    await page.screenshot({ path: `${process.env.SHOTS}/home-dark.png`, fullPage: true });
    await page.getByRole("button", { name: "Use light theme" }).click();
    for (const path of ["projects", "projects/e2e-project", "models", "settings"]) {
      await page.goto(`/${path}`);
      await page.waitForTimeout(1200);
      await page.screenshot({ path: `${process.env.SHOTS}/page-${path.replace("/", "-")}.png` });
    }
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/");
    await page.waitForTimeout(1200);
    await page.screenshot({ path: `${process.env.SHOTS}/home-mobile.png`, fullPage: true });
  }
});
