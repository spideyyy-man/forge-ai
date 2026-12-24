import type { StudioTab } from "@/lib/studio-tabs";

export const STAGES = ["Plan", "Inspect", "Approve", "Edit", "Test", "Audit", "Report"] as const;
export type Stage = (typeof STAGES)[number];

const EDIT_TOOLS = new Set(["apply_edit", "replace_in_file", "git_commit"]);
const TEST_TOOLS = new Set(["run_tests", "execute_command"]);

export function toolStage(tool: string): Stage {
  return EDIT_TOOLS.has(tool) ? "Edit" : TEST_TOOLS.has(tool) ? "Test" : "Inspect";
}

/** Where the run is now, from what the tab has actually observed. Null when nothing has run. */
export function currentStage(tab: Pick<StudioTab, "runStatus" | "approval" | "activityLog" | "audit">): Stage | null {
  if (tab.approval) return "Approve";
  if (tab.runStatus === "idle") return null;
  if (tab.runStatus !== "running") return "Report";
  if (tab.audit?.verdict === "reviewing") return "Audit";
  const last = [...tab.activityLog].reverse().find((item) => item.tool);
  return last?.tool ? toolStage(last.tool) : "Plan";
}
