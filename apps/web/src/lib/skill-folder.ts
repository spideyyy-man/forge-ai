/** The server's limits (apps/api/app/skills/runtime.py): longer files are never loaded into a build. */
const MAX_SKILL_BYTES = 32 * 1024;
const MAX_REFERENCE_BYTES = 12 * 1024;

export interface PickedFile {
  webkitRelativePath: string;
  size: number;
}
export interface FoundSkill<T> {
  skill_id: string;
  files: Record<string, T>;
}
export interface SkippedSkill {
  skill_id: string;
  reason: string;
}

/** Finds the skills in a picked folder, keeping only the Markdown that Forge can use. */
export function findSkills<T extends PickedFile>(picked: T[]): { skills: FoundSkill<T>[]; skipped: SkippedSkill[] } {
  // The picked folder itself may be hidden (.claude); hidden folders inside it are ignored.
  const files = picked
    .map((file) => ({ file, parts: file.webkitRelativePath.split("/") }))
    .filter(({ parts }) => !parts.slice(1).some((part) => part.startsWith(".") || part === "node_modules"));
  const entries = files
    .filter(({ parts }) => parts.at(-1) === "SKILL.md")
    .sort((a, b) => a.parts.length - b.parts.length);

  const found = new Map<string, FoundSkill<T>>(); // by folder path
  const skipped: SkippedSkill[] = [];
  const names = new Set<string>();
  const folders = new Set<string>();
  const owner = (parts: string[]) => {
    for (let end = 1; end < parts.length; end++) {
      const folder = parts.slice(0, end).join("/");
      if (folders.has(folder)) return { folder, inside: parts.slice(end) };
    }
  };

  for (const { file, parts } of entries) {
    if (owner(parts)) continue; // an example inside another skill
    const folder = parts.slice(0, -1).join("/");
    folders.add(folder);
    const skill_id = parts[parts.length - 2].toLowerCase().replace(/[^a-z0-9._-]+/g, "-").replace(/^[-._]+/, "").slice(0, 80);
    if (names.has(skill_id)) skipped.push({ skill_id, reason: "Another skill has the same name" });
    else if (file.size > MAX_SKILL_BYTES) skipped.push({ skill_id, reason: "SKILL.md is longer than 32 KB" });
    else {
      names.add(skill_id);
      found.set(folder, { skill_id, files: { "SKILL.md": file } });
    }
  }
  for (const { file, parts } of files) {
    const place = owner(parts);
    const skill = place && found.get(place.folder);
    if (!skill || place.inside.length < 2 || place.inside.length > 4) continue;
    if (file.size > MAX_REFERENCE_BYTES || !parts.at(-1)!.toLowerCase().endsWith(".md")) continue;
    skill.files[place.inside.join("/")] = file;
  }
  return { skills: [...found.values()], skipped };
}

/** Splits skills into uploads of at most 25 skills or about 1 MB. */
export function uploadBatches<T extends PickedFile>(skills: FoundSkill<T>[]): FoundSkill<T>[][] {
  const batches: FoundSkill<T>[][] = [];
  let bytes = 0;
  for (const skill of skills) {
    const size = Object.values(skill.files).reduce((sum, file) => sum + file.size, 0);
    const last = batches.at(-1);
    if (last && last.length < 25 && bytes + size <= 1_000_000) {
      last.push(skill);
      bytes += size;
    } else {
      batches.push([skill]);
      bytes = size;
    }
  }
  return batches;
}
