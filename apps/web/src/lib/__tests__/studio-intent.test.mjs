import test from "node:test";
import assert from "node:assert/strict";
import { applyStudioIntent, createInitialStudioTabsState, getActiveTab } from "../studio-tabs.ts";

test("a draft intent opens a filled, unsent task", () => {
  const next = applyStudioIntent(createInitialStudioTabsState(), { draft: "add tests" }, []);
  assert.equal(getActiveTab(next).draftText, "add tests");
  assert.equal(getActiveTab(next).runStatus, "idle");
  assert.equal(next.tabs.length, 1, "an untouched draft is reused");
});

test("an audit intent arrives in plan-only mode", () => {
  const next = applyStudioIntent(createInitialStudioTabsState(), { draft: "audit", agentMode: "plan_only" }, []);
  assert.equal(getActiveTab(next).agentMode, "plan_only");
});

test("a reused draft follows the project the request was made about", () => {
  const stale = createInitialStudioTabsState({ projectId: "a", projectName: "A" });
  const next = applyStudioIntent(stale, { draft: "x" }, [], [], { projectId: "b", projectName: "B" });
  assert.equal(getActiveTab(next).projectId, "b");
});

test("an unknown conversation changes nothing", () => {
  const state = createInitialStudioTabsState();
  assert.equal(applyStudioIntent(state, { conversationId: "gone" }, []), state);
});
