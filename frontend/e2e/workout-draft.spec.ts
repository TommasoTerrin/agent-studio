import { expect, test } from "@playwright/test";
import { register } from "./helpers";

// Parsed deterministically by the offline model (`AGENT_MODEL=test`): pull-ups state no sets or
// reps, so the draft flags them as missing.
const DESCRIPTION = "Push day: bench press 4x8 at 60 kg, dips 3x10, plank 3x45s, then pull-ups";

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
  await expect(card.getByTestId("draft-exercise")).toHaveCount(4);
  await expect(card.getByText("4 × 8 @ 60 kg")).toBeVisible();
  await expect(card.getByText("3 × 45 s")).toBeVisible();
  await expect(card.getByTestId("draft-missing")).toHaveText("Missing: sets, reps");
  await expect(card.getByTestId("draft-save")).toBeDisabled();
});
