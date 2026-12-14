import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, test, vi } from "vitest";
import { CompanySignIn } from "@/sso";

test.each(["Google", "Microsoft"])(
  "starts %s with the chosen registration and no caller identity",
  async (name) => {
    const user = userEvent.setup();
    const request = vi
      .fn()
      .mockResolvedValue(Response.json({ url: "https://wrong.example.test" }));
    vi.stubGlobal("fetch", request);
    render(
      <MemoryRouter>
        <CompanySignIn step="start" />
      </MemoryRouter>,
    );
    await user.type(screen.getByLabelText("Company slug"), "example");
    await user.type(
      screen.getByLabelText("Invitation code (optional)"),
      "invite-code",
    );
    await user.click(
      screen.getByRole("button", { name: "Continue with " + name }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Check your company",
    );
    expect(request).toHaveBeenCalledOnce();
    expect(request.mock.calls[0][0]).toBe("/auth/sso/start");
    expect(JSON.parse(request.mock.calls[0][1].body)).toEqual({
      company_slug: "example",
      invitation: "invite-code",
      provider: name.toLowerCase(),
    });
  },
);

test("failed one-time completion offers a fresh flow", async () => {
  const user = userEvent.setup();
  const request = vi
    .fn()
    .mockResolvedValue(new Response(null, { status: 401 }));
  vi.stubGlobal("fetch", request);
  render(
    <MemoryRouter initialEntries={["/sso/finish"]}>
      <Routes>
        <Route path="/sso/finish" element={<CompanySignIn step="finish" />} />
        <Route path="/sso" element={<CompanySignIn step="start" />} />
      </Routes>
    </MemoryRouter>,
  );
  await user.type(
    screen.getByLabelText("Authenticator or recovery code"),
    "123456",
  );
  await user.click(screen.getByRole("button", { name: "Continue" }));
  expect(request.mock.calls[0][0]).toBe("/auth/sso/finish");
  expect(JSON.parse(request.mock.calls[0][1].body)).toEqual({ code: "123456" });
  await user.click(await screen.findByText("Start again"));
  expect(screen.getByLabelText("Company slug")).toBeVisible();
});
