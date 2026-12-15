import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

async function credentials(page: Page) {
  await page.getByLabel("Company slug").fill("acme");
  await page.getByLabel("Work email").fill("alex@example.test");
  await page.getByLabel("Password", { exact: true }).fill(crypto.randomUUID());
}

test("gallery and WCAG AA", async ({ page, context, baseURL }, info) => {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(e.name));
  page.on("console", (m) => {
    if (m.text().includes("Content Security Policy"))
      problems.push("CSP violation");
  });
  const folder = "screenshots/" + info.project.name + "/";
  const visit = async (path: string) => {
    await page.goto(path);
    await page.getByRole("heading", { level: 1 }).first().waitFor();
  };
  async function shot(name: string, fullPage = false) {
    await page.evaluate(() => document.fonts.ready);
    await page.mouse.move(0, 0);
    await page.screenshot({
      path: folder + name + ".png",
      fullPage,
      animations: "disabled",
    });
    expect
      .soft(
        await page.evaluate(() => document.documentElement.scrollWidth),
        name,
      )
      .toBeLessThanOrEqual(page.viewportSize()!.width);
    {
      const result = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
        .analyze();
      for (const v of result.violations)
        problems.push(
          name +
            " " +
            v.id +
            " " +
            v.nodes.map((n) => n.target + " " + n.failureSummary).join(", "),
        );
    }
  }
  await page.route("**/health", (route) =>
    route.fulfill({ json: { status: "ok" } }),
  );
  await page.route("**/auth/**", async (route) => {
    if (route.request().isNavigationRequest()) return route.continue();
    const path = new URL(route.request().url()).pathname;
    const replies: Record<string, object> = {
      "/auth/mfa/setup": { secret: "EXAMPLESETUPKEY" },
      "/auth/mfa/confirm": {
        recovery_codes: Array.from(
          { length: 8 },
          (_, i) => "example-recovery-code-0" + (i + 1),
        ),
      },
      "/auth/me": {
        tenant_id: "company",
        company_name: "Acme Studio",
        email: "alex@example.test",
        roles: [],
        user_id: "user",
      },
      "/auth/refresh": { access_token: crypto.randomUUID() },
    };
    return route.fulfill({ json: replies[path] ?? {} });
  });
  await visit("/sign-in");
  await shot("sign-in");
  expect(
    await page
      .getByLabel("Company slug")
      .evaluate((input) => input.getBoundingClientRect().height),
  ).toBe(44);
  expect(
    await page
      .locator("body")
      .evaluate((body) => getComputedStyle(body).fontSize),
  ).toBe("14px");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByLabel("Company slug")).toBeFocused();
  await shot("validation", true);
  await credentials(page);
  // Hold the synthetic response so the busy state is reproducible on fast hosts.
  const pendingLogin = page.waitForRequest("**/auth/login");
  let rejectLogin!: () => void;
  const waiting = new Promise<void>((resolve) => {
    rejectLogin = resolve;
  });
  await page.route(
    "**/auth/login",
    async (route) => {
      await waiting;
      await route.fulfill({ status: 401, json: {} });
    },
    { times: 1 },
  );
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await pendingLogin;
  try {
    await expect(
      page.getByRole("button", { name: "Please wait…" }),
    ).toBeDisabled();
    await shot("sign-in-loading");
  } finally {
    rejectLogin();
  }
  await expect(page.getByRole("alert")).toContainText("Check your company");
  await shot("sign-in-error", true);
  await visit("/sign-in");
  await credentials(page);
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("Verification code").waitFor();
  await shot("two-factor");
  await page.getByRole("button", { name: "Verify and sign in" }).click();
  await expect(page.getByLabel("Verification code")).toBeFocused();
  await expect(page.getByText("Enter the six-digit code.")).toBeVisible();
  await shot("two-factor-error");
  await page.getByText("Use a recovery code").click();
  await expect(page.getByLabel("Recovery code", { exact: true })).toHaveValue(
    "",
  );
  await shot("recovery");
  await page.getByText("Use an authenticator code").click();
  await page.getByText("Set up an authenticator").click();
  await page.getByText("Confirm setup").waitFor();
  await shot("setup");
  await page.getByLabel("Verification code").fill("123456");
  await page.getByText("Confirm setup").click();
  await page.getByText("I’ve saved my codes").waitFor();
  await expect(page.getByRole("listitem")).toHaveCount(8);
  await shot("codes");
  await page.getByText("I’ve saved my codes").click();
  await expect(page.getByLabel("Password", { exact: true })).toHaveValue("");
  await visit("/forgot-password");
  await shot("forgot");
  await page.getByText("Send reset link").click();
  await expect(page.getByLabel("Company slug")).toBeFocused();
  await shot("forgot-validation");
  await page.getByLabel("Company slug").fill("acme");
  await page.getByLabel("Work email").fill("alex@example.test");
  await page.getByText("Send reset link").click();
  await page.getByText("Check your email").waitFor();
  await expect(page.getByRole("main")).not.toContainText("alex@example.test");
  await shot("sent");
  await page.getByRole("button", { name: "Request another link" }).click();
  await expect(page.getByLabel("Work email")).toHaveValue("alex@example.test");
  for (const kind of ["invite", "reset"]) {
    await visit(
      kind === "invite" ? "/accept-invite" : "/auth/password-reset#example",
    );
    expect(new URL(page.url()).hash).toBe("");
    await shot(kind);
    await page.locator('button[type="submit"]').click();
    await expect(
      page.getByLabel(kind === "invite" ? "Invitation code" : "New password", {
        exact: true,
      }),
    ).toBeFocused();
    await shot(kind + "-validation");
    if (kind === "invite")
      await page.getByLabel("Invitation code").fill(crypto.randomUUID());
    const password = crypto.randomUUID();
    for (const label of ["New password", "Confirm password"])
      await page.getByLabel(label, { exact: true }).fill(password);
    await page.locator('button[type="submit"]').click();
    await page
      .getByText("You can now sign in with your new password.")
      .waitFor();
    await shot(kind + "-success");
  }
  for (const [path, name] of [
    ["/auth/password-reset", "missing-link"],
    ["/no-access", "no-access"],
    ["/unknown", "404"],
    ["/design", "design"],
  ]) {
    await visit(path);
    await shot(name);
    if (name === "404" || name === "no-access") {
      await expect(
        page.getByRole("link", { name: "Return to workspace" }),
      ).toHaveAttribute("href", "/");
      const neutral = await page.getByRole("main").innerText();
      await visit(
        (name === "404" ? "/unknown/private-example" : path) +
          "?ref=private-example",
      );
      await expect(page.getByRole("main")).toHaveText(neutral, {
        useInnerText: true,
      });
      await expect(page.getByRole("main")).not.toContainText("private-example");
    }
    if (name === "design") {
      await shot("design-full", true);
      await page.getByRole("button", { name: "Open dialog" }).first().click();
      await expect(page.getByRole("dialog")).toBeVisible();
      await shot("dialog");
      await page.keyboard.press("Escape");
      await expect(
        page.getByRole("button", { name: "Open dialog" }).first(),
      ).toBeFocused();
    }
  }
  await context.addCookies([
    {
      name: "__Host-rag-csrf",
      value: crypto.randomUUID(),
      url: baseURL!.replace("http:", "https:") + "/",
      secure: true,
    },
  ]);
  let release!: () => void;
  const blocked = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    "**/auth/refresh",
    async (route) => {
      await blocked;
      await route.fulfill({ status: 503, json: {} });
    },
    { times: 1 },
  );
  await visit("/");
  await page.getByRole("status").waitFor();
  await shot("loading");
  release();
  await page.getByRole("alert").waitFor();
  await shot("session-error");
  await page.getByText("Try again").click();
  await page.getByRole("heading", { name: "Ask" }).waitFor();
  await shot("workspace");
  const original = await page.locator("html").getAttribute("data-theme");
  const other = original === "dark" ? "light" : "dark";
  await page.getByRole("button", { name: "Use " + other + " theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", other);
  await page
    .getByRole("button", { name: "Use " + original + " theme" })
    .click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", original!);
  await page.getByLabel("Account menu").click();
  await shot("menu");
  await page.keyboard.press("Escape");
  if (page.viewportSize()?.width === 390) {
    await page.getByRole("button", { name: "Navigation" }).click();
    await shot("drawer");
    await page.keyboard.press("Escape");
  }
  const box = page.getByLabel("Your question");
  const send = page.getByRole("button", { name: "Ask", exact: true });
  await expect(send).toBeDisabled();
  await page.getByText("How do I submit an expense report?").click();
  await expect(page.getByText("Example questions")).toHaveCount(0);
  await expect(box).toBeFocused();
  await box.press("Shift+Enter");
  await box.pressSequentially("When is it due?");
  await expect(box).toHaveValue(
    "How do I submit an expense report?\nWhen is it due?",
  );
  await shot("ask-draft");
  let finish!: () => void;
  const hold = new Promise<void>((resolve) => {
    finish = resolve;
  });
  await page.route(
    "**/rag/query",
    async (route) => {
      await hold;
      await route.abort();
    },
    { times: 1 },
  );
  await box.press("Enter");
  await page.getByText("Searching your documents…").waitFor();
  await shot("ask-search");
  await page.getByRole("button", { name: "Cancel" }).click();
  finish();
  await expect(box).toBeEditable();
  await expect(box).toBeFocused();
  await page.route(
    "**/rag/query",
    (route) => route.fulfill({ status: 503, json: {} }),
    { times: 1 },
  );
  await send.click();
  await page.getByRole("alert").waitFor();
  await shot("ask-error");
  // Pause only this fixture's NDJSON body. The real client still selects
  // the generating state from the response headers, without a timer.
  await page.evaluate(() => {
    const read = Response.prototype.text;
    Response.prototype.text = async function () {
      if (this.headers.get("Content-Type") === "application/x-ndjson") {
        Response.prototype.text = read;
        await new Promise<void>((resolve) =>
          window.addEventListener("release-answer", () => resolve(), {
            once: true,
          }),
        );
      }
      return read.call(this);
    };
  });
  const quote =
    "Submit your expense report in the travel portal within 30 days of your trip. Attach an itemized receipt for each expense.";
  await page.route(
    "**/rag/query",
    (route) =>
      route.fulfill({
        contentType: "application/x-ndjson",
        body:
          JSON.stringify({ stage: "generating" }) +
          "\n" +
          JSON.stringify({
            request_id: crypto.randomUUID(),
            citations: [
              {
                chunk_id: "a",
                filename: "Travel and expenses.pdf",
                classification: "internal",
              },
            ],
            passages: [{ chunk_id: "a", quote }],
          }),
      }),
    { times: 1 },
  );
  await page.getByText("Try again").click();
  await expect(page.getByText("Preparing your answer…")).toBeVisible();
  await expect(page.getByText("Searching your documents…")).toHaveCount(0);
  await expect(box).not.toBeEditable();
  await shot("ask-generating");
  await page.evaluate(() => window.dispatchEvent(new Event("release-answer")));
  const citation = page.getByRole("button", { name: /Source 1/ });
  await expect(citation).toBeVisible();
  await expect(
    page.getByText("Internal", { exact: true }).filter({ visible: true }),
  ).toBeVisible();
  await expect(page.getByText("Preparing your answer…")).toHaveCount(0);
  await shot("ask-answer");
  await citation.click();
  await expect(page.getByRole("dialog").locator("mark")).toHaveText(quote);
  await shot("ask-source");
  await page.getByRole("dialog").getByRole("button", { name: "Close" }).click();
  await expect(citation).toBeFocused();
  await page.route(
    "**/rag/query",
    (route) =>
      route.fulfill({
        json: {
          request_id: crypto.randomUUID(),
          citations: [],
          passages: [],
        },
      }),
    { times: 1 },
  );
  await box.fill("Can I get an extension?");
  await box.press("Enter");
  await page.getByText("No information found", { exact: true }).waitFor();
  await expect(page.getByRole("article")).toHaveCount(2);
  const latest = page.getByRole("article").first();
  await expect(latest.getByRole("button", { name: /Source/ })).toHaveCount(0);
  await expect(latest).not.toContainText(
    /access|permission|restricted|hidden/i,
  );
  await shot("ask-no-results", true);
  await page.getByLabel("Account menu").click();
  await page.getByRole("menuitem", { name: "Sign out", exact: true }).click();
  await expect(page).toHaveURL("/sign-in");
  // Use the isolated demo server's personas, then simulate an unavailable account.
  await page.unroute("**/health");
  await visit("/sign-in");
  const picker = page.getByLabel("Demo account");
  await expect(picker).toBeVisible();
  const demo = page.getByRole("button", { name: "Try demo" });
  await expect(demo).toBeDisabled();
  await picker.selectOption("acme-employee");
  await shot("demo-picker");
  await page.route("**/auth/demo/login", async (route) => {
    expect(route.request().postDataJSON()).toEqual({ preset: "acme-employee" });
    await route.fulfill({ status: 503, json: {} });
  });
  await demo.click();
  await expect(page.getByRole("alert")).toContainText(
    "This sample account is unavailable.",
  );
  await shot("demo-error");
  await picker.selectOption("acme-hr");
  await expect(page.getByRole("alert")).toHaveCount(0);
  expect(problems).toEqual([]);
});
