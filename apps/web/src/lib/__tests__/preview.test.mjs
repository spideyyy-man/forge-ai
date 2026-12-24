import assert from "node:assert/strict";
import test from "node:test";
import { resolveInProject } from "../preview.ts";

test("page links stay inside the project", () => {
  assert.equal(resolveInProject("public/index.html", "./css/a.css?v=2#x"), "public/css/a.css");
  assert.equal(resolveInProject("public/index.html", "../a.js"), "a.js");
  assert.equal(resolveInProject("index.html", "/a.js"), "a.js");
  for (const ref of ["../secret", "a/../../secret", "https://x.example/a.js", "//x.example/a.js", "file:///c:/a", "C:/a.js", "#top"])
    assert.equal(resolveInProject("index.html", ref), null, ref);
});
