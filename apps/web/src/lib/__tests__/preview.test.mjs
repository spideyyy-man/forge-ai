import assert from "node:assert/strict";
import test from "node:test";
import { describePick, resolveInProject } from "../preview.ts";

test("page links stay inside the project", () => {
  assert.equal(resolveInProject("public/index.html", "./css/a.css?v=2#x"), "public/css/a.css");
  assert.equal(resolveInProject("public/index.html", "../a.js"), "a.js");
  assert.equal(resolveInProject("index.html", "/a.js"), "a.js");
  for (const ref of ["../secret", "a/../../secret", "https://x.example/a.js", "//x.example/a.js", "file:///c:/a", "C:/a.js", "#top"])
    assert.equal(resolveInProject("index.html", ref), null, ref);
});

test("a pointed-at element is described in words, whatever the page claims", () => {
  assert.equal(describePick({ tag: "button", id: "go", text: "Buy  now" }), 'the button "Buy now" (<button id=go>)');
  assert.equal(describePick({ tag: "h2", text: "" }), "the heading (<h2>)");
  assert.equal(describePick({ tag: "div", text: 'x"`\n'.repeat(100) }).length < 140, true);
  assert.equal(describePick({}), "the part (<element>)");
});
