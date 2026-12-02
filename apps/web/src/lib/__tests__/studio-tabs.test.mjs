import test from "node:test";
import assert from "node:assert/strict";

import {
  MAX_STUDIO_TABS,
  STUDIO_TABS_STORAGE_PREFIX,
  applyHydratedConversation,
  applyWsEventToTabs,
  attachConversationToTab,
  closeTab,
  createInitialStudioTabsState,
  getActiveTab,
  loadPersistedStudioTabs,
  openConversationTab,
  openNewDraftTab,
  reconcileTabsWithBackend,
  savePersistedStudioTabs,
  selectTab,
  serializeStudioTabsForStorage,
  updateTab,
} from "../studio-tabs.ts";

function makeMemoryStorage() {
  const store = new Map();
  return {
    store,
    getItem(k) {
      return store.has(k) ? store.get(k) : null;
    },
    setItem(k, v) {
      store.set(k, String(v));
    },
    removeItem(k) {
      store.delete(k);
    },
  };
}

const PROJ_A = {
  id: "proj-a",
  workspace_id: "ws-a",
  user_id: "user-1",
  name: "Frontend App",
  root_path: "C:/work/app-a",
  privacy_mode: "CLOUD_ASSISTED",
  status: "ACTIVE",
  created_at: "2026-11-30T00:00:00Z",
  settings: { is_fullstack: true },
};

const PROJ_B = {
  id: "proj-b",
  workspace_id: "ws-b",
  user_id: "user-1",
  name: "API Service",
  root_path: "C:/work/app-b",
  privacy_mode: "CLOUD_ASSISTED",
  status: "ACTIVE",
  created_at: "2026-11-30T00:00:00Z",
  settings: { is_fullstack: false },
};

const CONV_1 = {
  id: "conv-1",
  user_id: "user-1",
  project_id: "proj-a",
  title: "Fix navbar hover",
  agent_type: "engineer:frontend",
  work_mode: "frontend",
  status: "ACTIVE",
  created_at: "2026-11-30T00:00:00Z",
};

const CONV_2 = {
  id: "conv-2",
  user_id: "user-1",
  project_id: "proj-b",
  title: "Add health endpoint",
  agent_type: "reviewer",
  work_mode: null,
  status: "ACTIVE",
  created_at: "2026-11-30T00:00:00Z",
};

test("1-3. multiple draft tabs retain independent drafts, projects, work modes, and agent modes", () => {
  let state = createInitialStudioTabsState({ projectId: PROJ_A.id, projectName: PROJ_A.name });
  const tab1Id = state.activeTabId;

  // Customize tab 1
  state = updateTab(state, tab1Id, (t) => ({
    ...t,
    draftText: "Update header CSS",
    workMode: "frontend",
    agentMode: "review",
  }));

  // Create draft tab 2 with different project & modes
  const opened = openNewDraftTab(state, { projectId: PROJ_B.id, projectName: PROJ_B.name });
  assert.equal(opened.limitReached, false);
  state = opened.state;
  const tab2Id = state.activeTabId;
  assert.notEqual(tab2Id, tab1Id);

  state = updateTab(state, tab2Id, (t) => ({
    ...t,
    draftText: "Refactor SQL query",
    workMode: "backend",
    agentMode: "plan_only",
  }));

  // Switch back to tab 1 and verify complete isolation
  state = selectTab(state, tab1Id);
  const t1 = getActiveTab(state);
  assert.equal(t1.draftText, "Update header CSS");
  assert.equal(t1.projectId, PROJ_A.id);
  assert.equal(t1.workMode, "frontend");
  assert.equal(t1.agentMode, "review");

  // Switch back to tab 2
  state = selectTab(state, tab2Id);
  const t2 = getActiveTab(state);
  assert.equal(t2.draftText, "Refactor SQL query");
  assert.equal(t2.projectId, PROJ_B.id);
  assert.equal(t2.workMode, "backend");
  assert.equal(t2.agentMode, "plan_only");
});

test("1b. enforces MAX_STUDIO_TABS without silently discarding any draft or conversation", () => {
  let state = createInitialStudioTabsState({ projectId: PROJ_A.id, projectName: PROJ_A.name });
  state = updateTab(state, state.activeTabId, (t) => ({ ...t, draftText: "Keep my draft!" }));

  for (let i = 1; i < MAX_STUDIO_TABS; i++) {
    const res = openNewDraftTab(state);
    assert.equal(res.limitReached, false);
    state = res.state;
  }
  assert.equal(state.tabs.length, MAX_STUDIO_TABS);

  const blocked = openNewDraftTab(state);
  assert.equal(blocked.limitReached, true);
  assert.equal(blocked.tab, null);
  assert.equal(blocked.state.tabs.length, MAX_STUDIO_TABS);
  assert.equal(blocked.state.tabs[0].draftText, "Keep my draft!");
  assert.match(blocked.state.limitWarning || "", /Maximum of/i);
});

test("4. opening the same conversation from History twice focuses its existing tab without duplicating", () => {
  let state = createInitialStudioTabsState();
  const firstOpen = openConversationTab(state, CONV_1, [PROJ_A, PROJ_B]);
  assert.equal(firstOpen.reused, false);
  state = firstOpen.state;
  const conv1TabId = firstOpen.tab.tabId;
  assert.equal(state.tabs.length, 2);

  // Switch away to draft tab, then open CONV_1 again
  state = selectTab(state, state.tabs[0].tabId);
  const secondOpen = openConversationTab(state, CONV_1, [PROJ_A, PROJ_B]);
  assert.equal(secondOpen.reused, true);
  assert.equal(secondOpen.state.tabs.length, 2);
  assert.equal(secondOpen.state.activeTabId, conv1TabId);
  assert.equal(secondOpen.tab.workMode, "frontend");
});

test("5-7. closing active tab selects predictable neighbor; closing last tab leaves blank draft", () => {
  let state = createInitialStudioTabsState();
  const t1 = state.tabs[0].tabId;
  state = openConversationTab(state, CONV_1, [PROJ_A]).state;
  const t2 = state.activeTabId;
  state = openConversationTab(state, CONV_2, [PROJ_A, PROJ_B]).state;
  const t3 = state.activeTabId;

  // Select middle tab t2, close it -> moves to neighbor t3 (same index)
  state = selectTab(state, t2);
  state = closeTab(state, t2);
  assert.deepEqual(state.tabs.map((t) => t.tabId), [t1, t3]);
  assert.equal(state.activeTabId, t3);

  // Close last-index active tab t3 -> moves to previous neighbor t1
  state = closeTab(state, t3);
  assert.deepEqual(state.tabs.map((t) => t.tabId), [t1]);
  assert.equal(state.activeTabId, t1);

  // Close the final remaining tab -> automatically creates a usable blank draft tab
  state = closeTab(state, t1, { projectId: PROJ_A.id, projectName: PROJ_A.name });
  assert.equal(state.tabs.length, 1);
  assert.notEqual(state.tabs[0].tabId, t1);
  assert.equal(state.tabs[0].conversationId, null);
  assert.equal(state.tabs[0].title, "New task");
  assert.equal(state.tabs[0].projectId, PROJ_A.id);
});

test("8-9. persistence is user-scoped, strips runtime/secret data, handles corrupt JSON & account switch", () => {
  const storage = makeMemoryStorage();

  let state = createInitialStudioTabsState({ projectId: PROJ_A.id, projectName: PROJ_A.name });
  state = updateTab(state, state.activeTabId, (t) => ({
    ...t,
    draftText: "User 1 private draft",
    messages: [{ id: "m1", role: "assistant", content: "Sensitive file contents should never be stored" }],
  }));
  state = openConversationTab(state, CONV_1, [PROJ_A]).state;

  const saved = savePersistedStudioTabs("user-1", state, storage);
  assert.equal(saved, true);

  // Inspect raw serialized payload: no messages, no tokens, no file contents
  const raw = storage.getItem(`${STUDIO_TABS_STORAGE_PREFIX}user-1`);
  assert.ok(raw);
  assert.equal(raw.includes("Sensitive file contents"), false);
  const serialized = serializeStudioTabsForStorage(state);
  assert.equal("messages" in serialized.tabs[0], false);

  // Restore for user-1 succeeds (saved conversation marked unhydrated so backend is source of truth)
  const restoredU1 = loadPersistedStudioTabs("user-1", {}, storage);
  assert.equal(restoredU1.tabs.length, 2);
  assert.equal(restoredU1.tabs[0].draftText, "User 1 private draft");
  assert.equal(restoredU1.tabs[1].conversationId, CONV_1.id);
  assert.equal(restoredU1.tabs[1].hydrated, false);

  // Account switch to user-2: zero leakage from user-1
  const restoredU2 = loadPersistedStudioTabs("user-2", {}, storage);
  assert.equal(restoredU2.tabs.length, 1);
  assert.equal(restoredU2.tabs[0].conversationId, null);
  assert.equal(restoredU2.tabs[0].draftText, "");

  // Corrupted JSON & invalid enums degrade safely without throwing
  storage.setItem(`${STUDIO_TABS_STORAGE_PREFIX}user-corrupt`, "{not valid json");
  const fromCorrupt = loadPersistedStudioTabs("user-corrupt", {}, storage);
  assert.equal(fromCorrupt.tabs.length, 1);
  assert.equal(fromCorrupt.tabs[0].title, "New task");

  storage.setItem(
    `${STUDIO_TABS_STORAGE_PREFIX}user-bad-enum`,
    JSON.stringify({
      version: 1,
      activeTabId: "t-bad",
      tabs: [
        { tabId: "t-bad", conversationId: null, title: "Draft", workMode: "INVALID", agentMode: "HACK", draftText: "ok" },
      ],
    })
  );
  const fromBadEnum = loadPersistedStudioTabs("user-bad-enum", {}, storage);
  assert.equal(fromBadEnum.tabs[0].workMode, "fullstack");
  assert.equal(fromBadEnum.tabs[0].agentMode, "autonomous");
});

test("9b-10. reconciliation drops stale conversations, flags deleted projects safely, and restores ?c= deep link", () => {
  const storage = makeMemoryStorage();
  storage.setItem(
    `${STUDIO_TABS_STORAGE_PREFIX}user-1`,
    JSON.stringify({
      version: 1,
      activeTabId: "tab-stale",
      tabs: [
        { tabId: "tab-stale", conversationId: "conv-deleted-or-other-user", title: "Gone", workMode: "fullstack", agentMode: "autonomous", draftText: "" },
        { tabId: "tab-draft", conversationId: null, title: "New task", projectId: PROJ_A.id, workMode: "frontend", agentMode: "review", draftText: "Keep draft" },
      ],
    })
  );

  const loaded = loadPersistedStudioTabs("user-1", {}, storage);
  // Deep link to CONV_2 opens it cleanly while dropping stale conv and preserving draft
  const reconciled = reconcileTabsWithBackend(loaded, [CONV_1, CONV_2], [PROJ_A, PROJ_B], CONV_2.id);
  assert.equal(reconciled.tabs.some((t) => t.conversationId === "conv-deleted-or-other-user"), false);
  assert.equal(reconciled.tabs.some((t) => t.draftText === "Keep draft"), true);
  assert.equal(getActiveTab(reconciled).conversationId, CONV_2.id);

  // Deleted/archived project is flagged as projectMissing instead of silently redirecting
  const archivedProj = { ...PROJ_A, status: "ARCHIVED" };
  const withArchived = reconcileTabsWithBackend(
    openConversationTab(createInitialStudioTabsState(), CONV_1, [archivedProj, PROJ_B]).state,
    [CONV_1],
    [archivedProj, PROJ_B]
  );
  const conv1Tab = withArchived.tabs.find((t) => t.conversationId === CONV_1.id);
  assert.ok(conv1Tab);
  assert.equal(conv1Tab.projectMissing, true);
  assert.equal(conv1Tab.projectId, PROJ_A.id);
});

test("11-14. late hydration & WS events route strictly by conversationId and closed tabs never corrupt active tab", () => {
  let state = createInitialStudioTabsState();
  state = openConversationTab(state, CONV_1, [PROJ_A]).state;
  const tab1Id = state.activeTabId;
  state = openConversationTab(state, CONV_2, [PROJ_A, PROJ_B]).state;
  const tab2Id = state.activeTabId;

  // Start hydration request #1 on tab 1, then switch to tab 2
  state = updateTab(state, tab1Id, (t) => ({ ...t, hydrating: true, lastHydrateRequestId: 1 }));
  state = selectTab(state, tab2Id);

  // Late hydration response for tab 1 arrives while tab 2 is active -> updates ONLY tab 1
  state = applyHydratedConversation(state, tab1Id, 1, {
    conversation: CONV_1,
    messages: [{ id: "m-1", conversation_id: CONV_1.id, role: "assistant", content: "Tab 1 reply", created_at: "" }],
    run: {
      conversation_id: CONV_1.id,
      status: "RUNNING",
      events: [{ seq: 0, type: "tool_call", tool: "read_file", target: "app.js" }],
      modified_files: [],
      executed_commands: [],
      pending_approval: {
        approval_id: "apr-tab1",
        conversation_id: CONV_1.id,
        proposal: { kind: "edit", path: "app.js", diff: "+ok" },
      },
    },
    projects: [PROJ_A, PROJ_B],
  });

  const t1 = state.tabs.find((t) => t.tabId === tab1Id);
  const t2 = state.tabs.find((t) => t.tabId === tab2Id);
  assert.equal(state.activeTabId, tab2Id);
  assert.equal(t1.runStatus, "running");
  assert.equal(t1.approval?.approval_id, "apr-tab1");
  assert.equal(t2.messages.length, 0);
  assert.equal(t2.approval, null);

  // Streaming delta & approval for CONV_1 (background) never bleed into active CONV_2
  state = applyWsEventToTabs(state, { type: "agent_delta", conversation_id: CONV_1.id, delta: "hello from conv1" });
  assert.equal(state.tabs.find((t) => t.tabId === tab1Id).streamingText, "hello from conv1");
  assert.equal(state.tabs.find((t) => t.tabId === tab2Id).streamingText, "");

  // Close tab 1; late WS completion & late hydration for tab 1 must NOT corrupt tab 2
  state = closeTab(state, tab1Id);
  const beforeLate = state;
  state = applyWsEventToTabs(state, {
    type: "agent_event",
    event_type: "completion",
    conversation_id: CONV_1.id,
    content: "Late completion for closed tab",
  });
  assert.equal(state, beforeLate);
  state = applyHydratedConversation(state, tab1Id, 1, {
    conversation: CONV_1,
    messages: [{ id: "m-late", conversation_id: CONV_1.id, role: "assistant", content: "Stale", created_at: "" }],
    run: null,
    projects: [PROJ_A],
  });
  assert.equal(state, beforeLate);
  assert.equal(getActiveTab(state).tabId, tab2Id);
  assert.equal(getActiveTab(state).messages.length, 0);
});

test("attachConversationToTab updates tab title from authoritative API conversation response", () => {
  let state = createInitialStudioTabsState({ projectId: PROJ_A.id, projectName: PROJ_A.name });
  const draftId = state.activeTabId;
  assert.equal(getActiveTab(state).title, "New task");

  state = attachConversationToTab(state, draftId, { ...CONV_1, title: "Server Canonical Title" }, [PROJ_A]);
  assert.equal(getActiveTab(state).conversationId, CONV_1.id);
  assert.equal(getActiveTab(state).title, "Server Canonical Title");
});

test("WS checkpoint_created and batch_edit approval route cleanly to matching tab", () => {
  let state = openConversationTab(createInitialStudioTabsState(), CONV_1, [PROJ_A]).state;
  const tabId = state.activeTabId;

  state = applyWsEventToTabs(state, {
    type: "agent_event",
    event_type: "checkpoint_created",
    conversation_id: CONV_1.id,
    checkpoint_id: "cp-1234abcd",
  });
  assert.equal(state.tabs.find((t) => t.tabId === tabId).runRecord?.checkpoint_id, "cp-1234abcd");

  state = applyWsEventToTabs(state, {
    type: "approval_request",
    conversation_id: CONV_1.id,
    approval_id: "apr-batch-1",
    proposal: {
      kind: "batch_edit",
      edits: [
        { path: "frontend/app.js", diff: "+ok", additions: 1, deletions: 0 },
        { path: "backend/server.py", diff: "+ok", additions: 1, deletions: 0 },
      ],
    },
  });
  const tab = state.tabs.find((t) => t.tabId === tabId);
  assert.equal(tab.approval?.proposal.kind, "batch_edit");
  assert.equal(tab.approval?.proposal.edits.length, 2);
});
