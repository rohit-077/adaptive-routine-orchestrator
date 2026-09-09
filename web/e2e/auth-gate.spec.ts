import { test, expect } from "@playwright/test";

// Scoped to what's verifiable without a live backend: AuthGate's
// client-side redirect logic and that the app actually serves real pages.
// A fuller signup -> onboarding -> today's-plan flow needs a live API +
// Postgres and belongs in a follow-up once that's available in CI.

test("unauthenticated visit to a protected route redirects to /login", async ({ page }) => {
  await page.goto("/today");
  await page.waitForURL("**/login");
  await expect(page).toHaveURL(/\/login$/);
});

test("login page renders the sign-in form", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByRole("textbox", { name: /email/i })).toBeVisible();
  await expect(page.locator('input[type="password"]')).toBeVisible();
  await expect(page.getByRole("button", { name: /log in|sign in/i })).toBeVisible();
});
