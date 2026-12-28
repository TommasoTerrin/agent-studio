import { expect, test, type Page } from "@playwright/test";
import { register } from "./helpers";

// No gaps and a rest after the bench press: the offline model parses it deterministically.
const PLAN = "Push day: bench press 4x8 at 60 kg, rest 2 minutes, plank 3x45s";

async function expectNoOverflow(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(1);
}

test("a phone without cookies logs two sets, resumes after a reload and finishes", async ({
  page,
  browser,
}) => {
  await register(page);
  await page.goto("/workouts/new");
  await page.getByLabel("Workout description").fill(PLAN);
  await page.getByRole("button", { name: "Draft plan" }).click();
  const card = page.getByTestId("draft-card");
  await expect(card).toBeVisible();
  await card.getByTestId("draft-save").click();
  await expect(card.getByTestId("draft-saved")).toBeVisible();
  const link = await card.getByTestId("draft-link").getAttribute("href");
  expect(link).toBeTruthy();

  // The phone: a fresh context with no session cookie, 360 px wide.
  const phoneContext = await browser.newContext({ viewport: { width: 360, height: 740 } });
  const phone = await phoneContext.newPage();
  await phone.goto(link ?? "");

  await expect(phone.getByRole("heading", { name: "Push day" })).toBeVisible();
  const blocks = phone.getByTestId("tracker-exercise");
  await expect(blocks).toHaveCount(2);
  const bench = blocks.nth(0);
  await expect(bench.getByText("4 × 8 @ 60 kg · rest 120 s")).toBeVisible();
  await expect(bench.getByTestId("last-time")).toHaveCount(0);
  await expectNoOverflow(phone);

  await phone.getByTestId("start-session").click();
  await expect(phone.getByTestId("finish-session")).toBeVisible();

  await expect(bench.getByLabel("Reps", { exact: true })).toHaveValue("8");
  await expect(bench.getByLabel("Load (kg)", { exact: true })).toHaveValue("60");
  await bench.getByTestId("log-set").click();
  await expect(bench.getByTestId("logged-set")).toHaveCount(1);
  await expect(bench.getByTestId("logged-set").first()).toContainText("Set 1");
  await expect(bench.getByTestId("logged-set").first()).toContainText("8 × 60 kg");

  await bench.getByLabel("Reps", { exact: true }).fill("6");
  await bench.getByTestId("log-set").click();
  await expect(bench.getByTestId("logged-set")).toHaveCount(2);
  await expect(bench.getByTestId("logged-set").nth(1)).toContainText("Set 2");
  await expect(bench.getByTestId("logged-set").nth(1)).toContainText("6 × 60 kg");
  await expectNoOverflow(phone);

  await phone.reload();
  await expect(phone.getByTestId("finish-session")).toBeVisible();
  const resumed = phone.getByTestId("tracker-exercise").nth(0);
  await expect(resumed.getByTestId("logged-set")).toHaveCount(2);
  await expect(resumed.getByTestId("logged-set").nth(1)).toContainText("6 × 60 kg");
  await expect(resumed.getByTestId("log-set")).toHaveText("Log set 3");
  await expectNoOverflow(phone);

  await phone.getByTestId("finish-session").click();
  await expect(phone.getByTestId("session-finished")).toBeVisible();
  await expect(phone.getByTestId("start-session")).toHaveText("Start a new session");
  const finished = phone.getByTestId("tracker-exercise").nth(0);
  await expect(finished.getByTestId("last-time")).toHaveText("Last time: 6 × 60 kg");
  await expect(finished.getByTestId("logged-set")).toHaveCount(0);
  await expectNoOverflow(phone);

  await phoneContext.close();
});
