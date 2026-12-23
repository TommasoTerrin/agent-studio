import { expect, type Page } from "@playwright/test";

const PASSWORD = "e2e-password-123";

/** A fresh email per test: the backend has no way to delete users. */
export function uniqueEmail(): string {
  return `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;
}

/** Registers through the UI and waits for the signed-in landing page. */
export async function register(page: Page): Promise<string> {
  const email = uniqueEmail();
  await page.goto("/sign-up");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/c\/new$/);
  return email;
}

/** Creates a conversation from inside the page, so cookies and the Origin check apply. */
export async function createConversation(page: Page, agentId: string): Promise<string> {
  return page.evaluate(async (agent_id) => {
    const response = await fetch("/api/v1/conversations", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ agent_id }),
    });
    if (!response.ok) throw new Error(`create conversation failed: ${response.status}`);
    return ((await response.json()) as { id: string }).id;
  }, agentId);
}
