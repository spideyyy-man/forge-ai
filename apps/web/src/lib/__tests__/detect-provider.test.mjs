import test from "node:test";
import assert from "node:assert/strict";
import { detectProvider } from "../detect-provider.ts";

test("recognises published key prefixes and refuses to guess", () => {
  const tail = "abcdefghij123456";
  assert.equal(detectProvider(`  sk-ant-${tail} `), "ANTHROPIC");
  assert.equal(detectProvider(`sk-or-${tail}`), "OPENROUTER");
  assert.equal(detectProvider(`gsk_${tail}`), "GROQ");
  assert.equal(detectProvider(`sk-${tail}`), null); // shared by several providers
  assert.equal(detectProvider("gsk_"), null);
});
