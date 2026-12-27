import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test } from "@playwright/test";

// The real UI against the real API, agent and scripted model. Started by:
//   scripts/e2e/run.py --ui
test.skip(!process.env.LIVE_PASSWORD, "needs the stack that scripts/e2e/run.py --ui starts");

test("a task from home to an audited change, through the real stack", async ({ page }) => {
  test.setTimeout(900_000); // the dev server compiles each page on first visit
  const shot = async (name: string) => {
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/live-${name}.png` });
  };
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("response", (response) => {
    if (response.url().includes("/api/") && response.status() >= 400 && response.status() !== 401)
      problems.push(`${response.status()} ${new URL(response.url()).pathname}`);
  });

  await page.goto("/");
  await page.getByLabel("Email").fill(process.env.LIVE_EMAIL!);
  await page.getByLabel("Password").fill(process.env.LIVE_PASSWORD!);
  await page.getByRole("button", { name: "Sign in" }).click();

  await page.getByLabel(/What should we build in/).fill("Create hello.py that prints 1 to 10, then run it.");
  await page.getByRole("button", { name: "Continue in Studio" }).click();
  await expect(page.getByLabel("Describe a coding task")).toHaveValue(/hello\.py/, { timeout: 60_000 });
  await page.getByRole("button", { name: "Review", exact: true }).click();
  await page.getByRole("button", { name: "Send task to the agent" }).click();

  // Reading does not ask; the first question is the change itself.
  // The first model call after the API starts also loads the model library, which is slow on a busy machine.
  await page.getByRole("button", { name: "Approve & apply" }).click({ timeout: 300_000 });
  await shot("command-approval");
  await page.getByRole("button", { name: "Approve & run" }).click({ timeout: 60_000 });
  await expect(page.getByText("Audit passed")).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText(/Forge run record/)).toBeVisible({ timeout: 60_000 });
  await shot("done");
  await expect(page.getByRole("button", { name: "Review", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText(/\dh ago/)).toHaveCount(0);

  await page.reload();
  await expect(page.getByText("Audit passed")).toBeVisible({ timeout: 60_000 });
  await shot("reloaded");

  await page.goto("/");
  await page.getByLabel(/What should we build in/).fill("Build a web page");
  await page.getByRole("button", { name: "Continue in Studio" }).click();
  await page.getByRole("button", { name: "Send task to the agent" }).click();
  await page.getByRole("button", { name: "Approve & apply" }).click({ timeout: 90_000 });
  await page.getByRole("button", { name: "Open preview" }).click({ timeout: 90_000 });
  const built = page.frameLocator('iframe[title="Preview of index.html"]');
  await built.getByRole("button", { name: "Click me" }).click({ timeout: 60_000 });
  await expect(built.getByRole("button", { name: "Clicked 1" })).toBeVisible();
  await shot("preview");

  await page.goto("/usage");
  await expect(page.getByText("CUSTOM").first()).toBeVisible({ timeout: 60_000 });
  await shot("usage");
  for (const [path, heading] of [["skills", /skill/i], ["projects", /projects/i], ["models", /models/i]] as const) {
    await page.goto(`/${path}`);
    await expect(page.getByRole("heading", { name: heading }).first()).toBeVisible({ timeout: 90_000 });
    await page.waitForLoadState("networkidle").catch(() => {});
    await shot(path);
  }

  const folder = mkdtempSync(join(tmpdir(), "forge-skills-"));
  mkdirSync(join(folder, "quiz-maker", "scripts"), { recursive: true });
  writeFileSync(join(folder, "quiz-maker", "SKILL.md"), "---\nname: Quiz maker\ndescription: Use when building a quiz.\n---\nAsk questions.");
  writeFileSync(join(folder, "quiz-maker", "scripts", "run.py"), "print('never uploaded')");
  await page.goto("/skills");
  await page.getByLabel("Import folder").setInputFiles(folder);
  await expect(page.getByText("Imported 1 skill.")).toBeVisible({ timeout: 60_000 });
  await page.getByLabel("Search skills").fill("quiz");
  await page.getByRole("checkbox", { name: /Quiz maker/ }).check();
  await expect(page.getByText(/1 of 100 turned on/)).toBeVisible();
  await shot("skills-imported");
  await page.reload();
  await expect(page.getByRole("checkbox", { name: /Quiz maker/ })).toBeChecked({ timeout: 60_000 });

  await expect(page.getByText("This page hit an error")).toHaveCount(0);
  expect(problems).toEqual([]);
});
