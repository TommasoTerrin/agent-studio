import { expect, test, type Page } from "@playwright/test";
import { register } from "./helpers";

// No gaps and a rest after the bench press: the offline model parses it deterministically.
const PLAN = "Push day: bench press 4x8 at 60 kg, rest 2 minutes, plank 3x45s";

async function savePlan(page: Page, description: string): Promise<string> {
  await page.goto("/workouts/new");
  await page.getByLabel("Workout description").fill(description);
  await page.getByRole("button", { name: "Draft plan" }).click();
  const card = page.getByTestId("draft-card");
  await expect(card).toBeVisible();
  await card.getByTestId("draft-save").click();
  await expect(card.getByTestId("draft-saved")).toBeVisible();
  const link = await card.getByTestId("draft-link").getAttribute("href");
  expect(link).toMatch(/^\/w\/[A-Za-z0-9_-]{40,}$/);
  return link ?? "";
}

test("an anonymous visitor opening /workouts is sent to sign in", async ({ page }) => {
  await page.goto("/workouts");
  await expect(page).toHaveURL(/\/sign-in$/);
});

test("a new user sees the empty plans, drafts and insights notes", async ({ page }) => {
  await register(page);
  await page.goto("/workouts");

  await expect(page.getByRole("heading", { name: "Workouts", level: 1 })).toBeVisible();
  await expect(page.getByRole("link", { name: "New plan" })).toHaveAttribute(
    "href",
    "/workouts/new",
  );
  await expect(page.getByText("No plans yet.")).toBeVisible();
  await expect(page.getByText("No unsaved drafts.")).toBeVisible();
  await expect(page.getByTestId("insights-empty")).toContainText(
    "Insights appear after your first session logged from a tracker link",
  );
});

test("a saved plan, its tracked session and an unsaved draft all show up", async ({ page }) => {
  await register(page);
  const link = await savePlan(page, PLAN);

  await page.goto("/workouts");
  const plan = page.getByTestId("plan-row");
  await expect(plan).toHaveCount(1);
  await expect(plan.getByRole("heading", { name: "Push day" })).toBeVisible();
  await expect(plan).toContainText("2 exercises");
  await expect(plan).toContainText("no sessions yet");
  await expect(plan.getByTestId("plan-link")).toHaveAttribute("href", link);
  await expect(page.getByTestId("insights-empty")).toBeVisible();

  // One session from the tracker link: one bench press set at 60 kg.
  await page.goto(link);
  await page.getByTestId("start-session").click();
  await page.getByTestId("tracker-exercise").nth(0).getByTestId("log-set").click();
  await page.getByTestId("finish-session").click();
  await expect(page.getByTestId("session-finished")).toBeVisible();

  await page.goto("/workouts");
  await expect(page.getByTestId("plan-row")).toContainText("1 session");
  await expect(page.getByTestId("plan-row")).toContainText("last on");
  await expect(page.getByTestId("insights-empty")).toHaveCount(0);

  const load = page.getByTestId("load-chart");
  await expect(load).toContainText(/bench press/i);
  await expect(load.getByTestId("load-chart-summary")).toContainText("Latest: 60 kg");
  await expect(page.getByTestId("weeks-chart-summary")).toContainText(
    "1 session in the last 12 weeks",
  );
  const record = page.getByTestId("record-row");
  await expect(record).toHaveCount(1);
  await expect(record).toContainText(/bench press/i);
  await expect(record).toContainText("60 kg × 8 reps");
  await expect(record).toContainText("76 kg (from 8 reps at 60 kg)");
  const session = page.getByTestId("session-row");
  await expect(session).toHaveCount(1);
  await expect(session).toContainText("Push day");
  await expect(session).toContainText("1/7 sets, 0 below target");

  // Insights stay inside a 360 px wide screen.
  await page.setViewportSize({ width: 360, height: 740 });
  await page.reload();
  await expect(page.getByTestId("load-chart")).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(1);
  await page.setViewportSize({ width: 1280, height: 720 });

  // An unsaved draft is listed and opens its conversation with the card ready to save.
  await page.goto("/workouts/new");
  await page.getByLabel("Workout description").fill("Leg day: squat 3x5 at 80 kg");
  await page.getByRole("button", { name: "Draft plan" }).click();
  await expect(page).toHaveURL(/\/workouts\/c\/[0-9a-f-]+$/);
  await expect(page.getByTestId("draft-card")).toBeVisible();
  const conversationUrl = page.url();
  await page.goto("/workouts");
  const draft = page.getByTestId("draft-row");
  await expect(draft).toHaveCount(1);
  await expect(draft).toContainText("Leg day");
  await draft.getByRole("link").click();
  await expect(page).toHaveURL(conversationUrl);
  await expect(page.getByTestId("draft-card").getByTestId("draft-save")).toBeVisible();

  // Replacing the link asks first, then swaps the token and retires the old link.
  await page.goto("/workouts");
  await page.getByRole("button", { name: "Replace link" }).click();
  await expect(page.getByText("Replace the link? The old one stops working.")).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByTestId("plan-link")).toHaveAttribute("href", link);

  await page.getByRole("button", { name: "Replace link" }).click();
  await page.getByRole("button", { name: "Replace link" }).click();
  await expect(page.getByTestId("plan-link")).not.toHaveAttribute("href", link);
  const fresh = await page.getByTestId("plan-link").getAttribute("href");
  expect(fresh).toMatch(/^\/w\/[A-Za-z0-9_-]{40,}$/);
  expect((await page.request.get(link)).status()).toBe(404);
  expect((await page.request.get(fresh ?? "")).status()).toBe(200);
});
