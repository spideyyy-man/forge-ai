import test from "node:test";
import assert from "node:assert/strict";
import { toAudit } from "../studio-tabs.ts";

test("only known audit verdicts reach the screen", () => {
  assert.equal(toAudit({ verdict: "approved" }), null);
  const audit = toAudit({ verdict: "changes_needed", findings: [{ file: "a", issue: "b" }], will_fix: true });
  assert.equal(audit.willFix, true);
  assert.equal(audit.findings.length, 1);
});
