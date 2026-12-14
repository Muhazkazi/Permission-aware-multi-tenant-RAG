import { expect, test } from "@playwright/test";

test("preview keeps assets local and respects appearance preferences", async ({
  page,
  baseURL,
  colorScheme,
}) => {
  const origins = new Set<string>();
  page.on("request", (request) => origins.add(new URL(request.url()).origin));
  await page.goto("/design");
  await page.getByRole("heading", { name: "Design system" }).waitFor();
  await page.evaluate(() => document.fonts.ready);
  const fonts = await page.evaluate(() =>
    Array.from(document.fonts)
      .filter((font) => font.status === "loaded")
      .map((font) => font.family),
  );
  expect(fonts).toEqual(
    expect.arrayContaining(["Inter Variable", "JetBrains Mono"]),
  );
  const root = page.locator("html");
  await expect(root).toHaveAttribute("data-theme", colorScheme!);
  const target = colorScheme === "dark" ? "light" : "dark";
  await page.getByRole("button", { name: "Use " + target + " theme" }).click();
  await expect(root).toHaveAttribute("data-theme", target);
  const drawer = page.getByRole("button", { name: "Open drawer" });
  await drawer.click();
  await expect(page.getByRole("dialog", { name: "Details" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(drawer).toBeFocused();
  await page.getByRole("button", { name: "Show toast" }).click();
  await expect(page.getByText("Changes saved")).toBeVisible();
  await page.getByRole("button", { name: "Dismiss", exact: true }).click();
  await expect(page.getByText("Changes saved")).toHaveCount(0);
  expect(await page.evaluate(() => document.getAnimations().length)).toBe(0);
  expect([...origins]).toEqual([new URL(baseURL!).origin]);
});
