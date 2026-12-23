import { expect, test, type Page } from "@playwright/test";
import { register } from "./helpers";

// Parsed deterministically by the offline model (`AGENT_MODEL=test`): pull-ups state no sets or
// reps, so the draft flags them as missing.
const DESCRIPTION = "Push day: bench press 4x8 at 60 kg, dips 3x10, plank 3x45s, then pull-ups";

async function draft(page: Page, description: string) {
  await page.goto("/workouts/new");
  await page.getByLabel("Workout description").fill(description);
  await page.getByRole("button", { name: "Draft plan" }).click();
  await expect(page).toHaveURL(/\/workouts\/c\/[0-9a-f-]+$/);
  const card = page.getByTestId("draft-card");
  await expect(card).toBeVisible();
  return card;
}

test("a new description drafts a plan card with the gaps flagged", async ({ page }) => {
  await register(page);
  await page.goto("/workouts/new");
  await page.getByLabel("Workout description").fill(DESCRIPTION);
  await expect(page.getByText("/ 4,000")).toBeVisible();
  await page.getByRole("button", { name: "Draft plan" }).click();

  await expect(page).toHaveURL(/\/workouts\/c\/[0-9a-f-]+$/);
  const card = page.getByTestId("draft-card");
  await expect(card).toBeVisible();
  await expect(card.getByRole("heading", { name: "Push day" })).toBeVisible();
  const rows = card.getByTestId("draft-exercise");
  await expect(rows).toHaveCount(4);
  await expect(rows.nth(0).getByLabel("Sets", { exact: true })).toHaveValue("4");
  await expect(rows.nth(0).getByLabel("Load (kg)", { exact: true })).toHaveValue("60");
  await expect(rows.nth(2).getByLabel("Seconds", { exact: true })).toHaveValue("45");
  const pullUps = rows.nth(3);
  await expect(pullUps.getByLabel("Sets", { exact: true })).toHaveValue("");
  await expect(pullUps.getByLabel("Min reps", { exact: true })).toHaveValue("");
  await expect(pullUps.getByTestId("draft-missing")).toHaveText("Missing: sets, reps");
  await expect(card.getByTestId("draft-save")).toBeDisabled();
});

test("filling a gap saves the plan and a reload shows the saved state", async ({ page }) => {
  await register(page);
  const card = await draft(page, DESCRIPTION);
  const pullUps = card.getByTestId("draft-exercise").nth(3);
  await pullUps.getByLabel("Sets", { exact: true }).fill("3");
  await pullUps.getByLabel("Min reps", { exact: true }).fill("8");

  await expect(pullUps.getByTestId("draft-missing")).toHaveCount(0);
  const save = card.getByTestId("draft-save");
  await expect(save).toBeEnabled();
  await save.click();

  await expect(card.getByTestId("draft-saved")).toBeVisible();
  const link = await card.getByTestId("draft-link").getAttribute("href");
  expect(link).toMatch(/^\/w\/[A-Za-z0-9_-]{40,}$/);

  await page.reload();
  const reloaded = page.getByTestId("draft-card");
  await expect(reloaded.getByTestId("draft-saved")).toBeVisible();
  await expect(reloaded.getByTestId("draft-link")).toHaveAttribute("href", link ?? "");
  await expect(reloaded.getByTestId("draft-save")).toHaveCount(0);
  await expect(reloaded.getByRole("textbox")).toHaveCount(0);
  await expect(reloaded.getByText("4 × 8 @ 60 kg", { exact: true })).toBeVisible();
  await expect(reloaded.getByText("pull-ups", { exact: true })).toBeVisible();
  await expect(reloaded).not.toContainText("?");
  await expect(reloaded.getByTestId("copy-link")).toBeVisible();
});

test("markup in an exercise name stays text", async ({ page }) => {
  await register(page);
  const card = await draft(page, "Leg day\n<script>alert(1)</script> 3x8");
  const name = card.getByLabel("Exercise 1");
  await expect(name).toHaveValue("<script>alert(1)</script>");
  await expect(card.locator("script")).toHaveCount(0);
  await card.getByTestId("draft-save").click();
  await expect(card.getByTestId("draft-saved")).toBeVisible();
  await expect(card.getByText("<script>alert(1)</script>")).toBeVisible();
  await expect(card.locator("script")).toHaveCount(0);
  expect(await page.evaluate(() => "__xss" in window)).toBe(false);
});
