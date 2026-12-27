import test from "node:test";
import assert from "node:assert/strict";
import { findSkills, uploadBatches } from "../skill-folder.ts";

const file = (webkitRelativePath, size = 10) => ({ webkitRelativePath, size });

test("finds every skill in a folder and keeps only usable Markdown", () => {
  const { skills, skipped } = findSkills([
    file("skills/quiz/SKILL.md"),
    file("skills/quiz/references/scoring.md"),
    file("skills/quiz/references/huge.md", 13_000),
    file("skills/quiz/README.md"),
    file("skills/quiz/scripts/run.py"),
    file("skills/quiz/.env/secret.md"),
    file("skills/quiz/examples/demo/SKILL.md"),
    file("skills/My Skill/SKILL.md"),
    file("skills/long/SKILL.md", 40_000),
    file("skills/long/references/a.md"),
    file("skills/.git/x/SKILL.md"),
  ]);
  assert.deepEqual(skills.map((s) => [s.skill_id, Object.keys(s.files)]), [
    ["quiz", ["SKILL.md", "references/scoring.md", "examples/demo/SKILL.md"]],
    ["my-skill", ["SKILL.md"]],
  ]);
  assert.deepEqual(skipped.map((s) => s.skill_id), ["long"]);
});

test("one skill folder, a hidden parent and duplicate names", () => {
  assert.deepEqual(findSkills([file("quiz/SKILL.md")]).skills.map((s) => s.skill_id), ["quiz"]);
  const both = findSkills([file(".claude/skills/a/SKILL.md"), file(".claude/plugins/x/a/SKILL.md")]);
  assert.equal(both.skills.length, 1);
  assert.equal(both.skipped.length, 1);
});

test("uploads stay small", () => {
  const skills = Array.from({ length: 60 }, (_, i) => ({ skill_id: String(i), files: { "SKILL.md": file("", 100) } }));
  assert.deepEqual(uploadBatches(skills).map((b) => b.length), [25, 25, 10]);
  const big = skills.slice(0, 3).map((s) => ({ ...s, files: { "SKILL.md": file("", 600_000) } }));
  assert.equal(uploadBatches(big).length, 3);
});
