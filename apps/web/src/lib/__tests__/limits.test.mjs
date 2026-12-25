import assert from "node:assert/strict";
import test from "node:test";
import { freeLeft, resetsIn, tasksLeft } from "../limits.ts";

test("free requests are totalled only from providers that report them", () => {
  const p = (free_requests) => ({ id: "1", provider: "X", name: "X", calls_today: 0, free_requests });
  assert.equal(freeLeft(null), null);
  assert.equal(freeLeft({ providers: [p([])], requests_per_task: 3 }), null);
  const count = (remaining, limit) => ({ model: null, remaining, limit, resets_at: "" });
  assert.deepEqual(freeLeft({ providers: [p([count(0, 50)]), p([count(20, 100)])], requests_per_task: 3 }), { remaining: 20, limit: 150 });
});

test("reset times and task estimates read plainly", () => {
  const now = Date.parse("2026-12-25T10:00:00Z");
  assert.equal(resetsIn("2026-12-25T10:00:30Z", now), "in 1 min");
  assert.equal(resetsIn("2026-12-25T15:20:00Z", now), "in 5 h 20 min");
  assert.equal(resetsIn("2026-12-25T09:00:00Z", now), "in 1 min");
  assert.equal(tasksLeft(38, 12), "about 3 more tasks");
  assert.equal(tasksLeft(5, 12), "less than one more task");
  assert.equal(tasksLeft(5, null), null);
});
