// Plays a quiz page nobody has seen before, the way a person would: pick an answer, move on, reach the end, play again.
//   node e2e/play-quiz.mjs <index.html> <screenshot folder>
import { chromium } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [page_, shots] = process.argv.slice(2);
mkdirSync(shots, { recursive: true });
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
page.setDefaultTimeout(5000);
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
page.on("dialog", (dialog) => { console.log("dialog:", dialog.message()); return dialog.accept(); });
await page.goto(pathToFileURL(resolve(page_)).href);

const AGAIN = /play again|restart|try again|start over/i;
const ONWARD = /next|submit|start|finish|continue|check|result/i;
const again = page.getByRole("button", { name: AGAIN }).filter({ visible: true });
const text = () => page.locator("body").innerText();
const screens = new Set();
let finished = false, last = "";
for (let step = 0; step < 80; step++) {
  const now = await text();
  if (!screens.has(now)) await page.screenshot({ path: `${shots}/${String(screens.size).padStart(2, "0")}.png` });
  screens.add(now);
  // The button may be on screen from the start, and the last question may stay on screen at the end:
  // it is over once ten questions have gone by and answering changes nothing any more.
  const answers = page.locator("input[type=radio]:not(:disabled), button:not(:disabled), [onclick], li, .option, .answer")
    .filter({ visible: true }).filter({ hasNotText: AGAIN }).filter({ hasNotText: ONWARD });
  const onward = page.getByRole("button", { name: ONWARD, disabled: false }).filter({ visible: true });
  if ((await again.count()) && !(await onward.count()) && (!(await answers.count()) || (screens.size > 10 && now === last))) { finished = true; break; }
  last = now;
  if (await answers.count()) await answers.nth(step % (await answers.count())).click().catch(() => {});
  await page.waitForTimeout(300);
  if (await onward.count()) await onward.first().click().catch(() => {});
  await page.waitForTimeout(1200);
}
const end = await text();
console.log("last screen:", JSON.stringify(end.slice(0, 400)));
if (finished) {
  await again.first().click();
  await page.waitForTimeout(1000);
  await page.screenshot({ path: `${shots}/again.png` });
}
const checks = {
  "no script errors": errors.length === 0,
  "it moves through questions": screens.size >= 10,
  "it reaches an end": finished,
  "it shows a score": /\d+\s*(?:\/|out of|of)\s*\d+|score\D{0,12}\d+/i.test(end),
  "play again starts over": finished && (await text()) !== end,
  "it fits a phone": await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
};
for (const [name, ok] of Object.entries(checks)) console.log(ok ? "PASS" : "FAIL", name);
if (errors.length) console.log(errors.slice(0, 5));
await browser.close();
process.exit(Object.values(checks).every(Boolean) ? 0 : 1);
