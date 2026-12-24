import test from "node:test";
import assert from "node:assert/strict";
import { asUtc } from "../utc.ts";

test("only unmarked server timestamps are marked UTC", () => {
  assert.equal(asUtc("created_at", "2026-12-24T10:00:00.5"), "2026-12-24T10:00:00.5Z");
  assert.equal(asUtc("created_at", "2026-12-24T10:00:00+00:00"), "2026-12-24T10:00:00+00:00");
  assert.equal(asUtc("content", "2026-12-24T10:00:00"), "2026-12-24T10:00:00");
});
