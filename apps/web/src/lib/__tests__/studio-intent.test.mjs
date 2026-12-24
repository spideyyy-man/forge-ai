import test from "node:test";
import assert from "node:assert/strict";
import { applyStudioIntent, createInitialStudioTabsState, getActiveTab } from "../studio-tabs.ts";

test("a draft intent opens a filled, unsent task", () => {
  const next = applyStudioIntent(createInitialStudioTabsState(), { draft: "add tests" }, []);
  assert.equal(getActiveTab(next).draftText, "add tests");
  assert.equal(getActiveTab(next).runStatus, "idle");
});

test("an unknown conversation changes nothing", () => {
  const state = createInitialStudioTabsState();
  assert.equal(applyStudioIntent(state, { conversationId: "gone" }, []), state);
});
