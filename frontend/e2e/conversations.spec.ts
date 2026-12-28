import { expect, test } from "@playwright/test";
import { createConversation, register } from "./helpers";

test("workout conversations stay out of the screening sidebar", async ({ page }) => {
  await register(page);
  const screening = await createConversation(page, "job-screening");
  await createConversation(page, "workout");

  await page.goto("/c/new");
  const sidebar = page.locator("#conversation-list");
  await expect(sidebar.locator(`a[href="/c/${screening}"]`)).toBeVisible();
  await expect(sidebar.locator('a[href^="/c/"]')).toHaveCount(2); // "New screening" + one conversation
});

test("a workout conversation opened at the workspace URL redirects", async ({ page }) => {
  await register(page);
  const workout = await createConversation(page, "workout");

  await page.goto(`/c/${workout}`);
  await expect(page).toHaveURL(new RegExp(`/workouts/c/${workout}$`));
});
