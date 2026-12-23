import { expect, test, type Page } from "@playwright/test";

const PASSWORD = "e2e-password-123";

// Two A4 sheets, the second one longer than 296 mm: the browser would print a third page.
const OVERFLOW_HTML = `<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <title>CV</title>
    <style>
      body { margin: 0; }
      .sheet { min-height: 296mm; box-sizing: border-box; padding: 10mm; }
      .sheet-1 { break-after: page; }
      .overflowing { min-height: 380mm; }
    </style>
  </head>
  <body>
    <section class="sheet sheet-1">Page one</section>
    <section class="sheet sheet-2 overflowing">Page two overflows</section>
  </body>
</html>`;

// Two A4 sheets that each fit their page: no warning.
const FITTING_HTML = `<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <title>CV</title>
    <style>
      body { margin: 0; }
      .sheet { min-height: 296mm; box-sizing: border-box; padding: 10mm; }
      .sheet-1 { break-after: page; }
    </style>
  </head>
  <body>
    <section class="sheet sheet-1">Page one</section>
    <section class="sheet sheet-2">Page two</section>
  </body>
</html>`;

async function signUp(page: Page) {
  const email = `e2e-${Date.now()}-${Math.floor(Math.random() * 1_000_000)}@example.com`;
  await page.goto("/sign-up");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).not.toHaveURL(/\/sign-up$/);
}

test("the overflow warning appears for a long CV and disappears when it fits", async ({ page }) => {
  await signUp(page);
  let html = OVERFLOW_HTML;
  await page.route("**/api/v1/cv", (route) =>
    route.fulfill({ status: 200, contentType: "text/html; charset=utf-8", body: html }),
  );

  await page.goto("/cv");
  await expect(
    page.getByText("The CV is longer than two pages (page 2 overflows)"),
  ).toBeVisible();

  html = FITTING_HTML;
  await page.reload();
  await expect(page.getByRole("heading", { name: "CV", level: 1 })).toBeVisible();
  await expect(page.getByText(/longer than two pages/)).toHaveCount(0);
});

test("the committed public profile is read-only: no Save, with the README link", async ({
  page,
}) => {
  await signUp(page);
  await page.goto("/cv");

  await expect(page.getByText("This profile is read-only.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Save", exact: true })).toHaveCount(0);
  const link = page.locator('a[href$="#use-your-own-cv"]');
  await expect(link).toBeVisible();
  await expect(link).toHaveText("Use your own CV");
});
