import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { expect, test, vi } from "vitest";
import { Badge, Field, Pagination, Table, Tabs, Toast } from "@/components/ui";
import { Forgot, SignIn, SetPassword, Unavailable } from "@/auth";
import { Answer } from "@/ask";

test("Ask keeps the verified quote separate from the written claim", () => {
  const { container } = render(
    <Answer
      passages={[
        {
          number: 1,
          filename: "Travel.docx",
          quote: "The closing date is Monday.",
          claim: "Closing date is Monday.",
          classification: "confidential",
        },
      ]}
    />,
  );
  expect(screen.getByText("Closing date is Monday.")).toBeVisible();
  expect(container.querySelector("mark")).toHaveTextContent(
    "The closing date is Monday.",
  );
});

test("Ask gives the same neutral guidance without an answer or citations", () => {
  const { container } = render(<Answer passages={[]} />);
  expect(screen.getByText("No information found")).toBeVisible();
  expect(screen.getByText(/Try rephrasing/)).toBeVisible();
  expect(container).not.toHaveTextContent(
    /access|permissions?|hidden|restricted|classified|denied/i,
  );
  expect(container.querySelector("button, dialog, mark")).toBeNull();
});

test("Ask pairs each citation number with its file, classification and quote", () => {
  const { container } = render(
    <Answer
      passages={[
        {
          number: 2,
          filename: "Leave.pdf",
          classification: "internal",
          quote: "Request leave online.",
        },
        {
          number: 1,
          filename: "Calendar.txt",
          classification: "public",
          quote: "Check the calendar.",
        },
      ]}
    />,
  );
  for (const [number, file, label, quote] of [
    ["2", "Leave.pdf", "Internal", "Request leave online."],
    ["1", "Calendar.txt", "Public", "Check the calendar."],
  ]) {
    const chip = screen.getByRole("button", {
      name: (name) =>
        name.replace(/,\s*/, ", ") === "Source " + number + ", " + file,
    });
    expect(chip).toHaveTextContent(number);
    const row = chip.parentElement!;
    expect(row.querySelector("dialog mark")).toHaveTextContent(quote);
    expect(row.querySelector("dialog")).toHaveTextContent(label);
    expect(row.querySelector(":scope > span")).toHaveTextContent(label);
  }
  expect(container.querySelectorAll("dialog")).toHaveLength(2);
});

test("Ask renders source names and verified passages as plain text", () => {
  const quote = "<b>Untrusted</b> [another/0]";
  const filename = "<em>Policy</em>.txt";
  const { container } = render(
    <Answer
      passages={[
        {
          number: 1,
          filename,
          quote,
          classification: "internal",
        },
      ]}
    />,
  );
  expect(screen.getByRole("button", { name: /Source 1/ })).toHaveTextContent(
    filename,
  );
  expect(container.querySelector("mark")).toHaveTextContent(quote);
  expect(container.querySelector("b, em")).toBeNull();
});

test("all three classifications have a label and icon", () => {
  render(
    <>
      <Badge level="Public" />
      <Badge level="Internal" />
      <Badge level="Confidential" />
    </>,
  );
  for (const label of ["Public", "Internal", "Confidential"])
    expect(screen.getByText(label).querySelector("svg")).toHaveAttribute(
      "aria-hidden",
      "true",
    );
});
test("field associates the error and toggles visibility from the keyboard", async () => {
  const u = userEvent.setup();
  render(
    <Field
      label="Password"
      type="password"
      error="Choose a longer password."
    />,
  );
  const input = screen.getByLabelText("Password");
  expect(input).toHaveAccessibleDescription("Choose a longer password.");
  expect(input).toHaveAttribute("type", "password");
  await u.tab();
  await u.tab();
  await u.keyboard("{Enter}");
  expect(input).toHaveAttribute("type", "text");
  await u.keyboard(" ");
  expect(input).toHaveAttribute("type", "password");
});
test("pagination limits and plain text in table cells", async () => {
  const change = vi.fn();
  const value = "<em>Sample</em>";
  render(
    <>
      <Pagination page={1} pages={3} onChange={change} />
      <Table>
        <tbody>
          <tr>
            <td>{value}</td>
          </tr>
        </tbody>
      </Table>
    </>,
  );
  expect(screen.getByRole("cell")).toHaveTextContent(value);
  expect(screen.getByLabelText("Previous page")).toBeDisabled();
  await userEvent.click(screen.getByLabelText("Next page"));
  expect(change).toHaveBeenCalledWith(2);
});
test("tabs have keyboard navigation and toast can be dismissed", async () => {
  const close = vi.fn();
  render(
    <>
      <Tabs
        label="Views"
        items={{ First: "First view", Second: "Second view" }}
      />
      <Toast onClose={close}>Saved</Toast>
    </>,
  );
  const user = userEvent.setup();
  await user.tab();
  await user.keyboard("{ArrowRight}");
  expect(await screen.findByText("Second view")).toBeVisible();
  await user.click(screen.getByLabelText("Dismiss"));
  expect(close).toHaveBeenCalledOnce();
});
test("sign-in validation never sends empty fields", async () => {
  const send = vi.fn();
  vi.stubGlobal("fetch", send);
  render(
    <MemoryRouter>
      <SignIn />
    </MemoryRouter>,
  );
  await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect(
    await screen.findByText("Enter your work email address."),
  ).toBeVisible();
  expect(send).not.toHaveBeenCalled();
});
test("reset requests do not expose account existence, including on retry", async () => {
  const send = vi
    .fn()
    .mockRejectedValueOnce(new Error("private"))
    .mockResolvedValue(Response.json({ detail: "private" }));
  vi.stubGlobal("fetch", send);
  render(
    <MemoryRouter>
      <Forgot />
    </MemoryRouter>,
  );
  const u = userEvent.setup();
  await u.type(screen.getByLabelText("Company slug"), "acme");
  await u.type(screen.getByLabelText("Work email"), "alex@example.test");
  await u.click(screen.getByText("Send reset link"));
  await u.click(await screen.findByText("Try again"));
  expect(await screen.findByText("Check your email")).toBeVisible();
  expect(screen.queryByText(/private/)).toBeNull();
});
test("a reset link without a fragment shows the next action", () => {
  render(
    <MemoryRouter>
      <SetPassword />
    </MemoryRouter>,
  );
  expect(screen.getByText("Request a reset link")).toHaveAttribute(
    "href",
    "/forgot-password",
  );
});

test.each([true, false])(
  "unavailable pages never look up or echo the address (denied=%s)",
  (denied) => {
    const request = vi.fn();
    vi.stubGlobal("fetch", request);
    render(
      <MemoryRouter initialEntries={["/unlisted-example?ref=unlisted-example"]}>
        <Unavailable denied={denied} />
      </MemoryRouter>,
    );
    expect(screen.getByRole("main")).not.toHaveTextContent("unlisted-example");
    expect(
      screen.getByRole("link", { name: "Return to workspace" }),
    ).toHaveAttribute("href", "/");
    expect(request).not.toHaveBeenCalled();
  },
);

test.each([true, false])(
  "mismatched passwords cannot submit the form (invite=%s)",
  async (invite) => {
    const request = vi.fn();
    vi.stubGlobal("fetch", request);
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <SetPassword invite={invite} token={invite ? undefined : "example"} />
      </MemoryRouter>,
    );
    if (invite) {
      expect(
        screen.getByRole("link", { name: "Accept with Google or Microsoft" }),
      ).toHaveAttribute("href", "/sso");
      await user.type(screen.getByLabelText("Invitation code"), "example");
    } else {
      expect(screen.queryByLabelText("Invitation code")).toBeNull();
    }
    await user.type(screen.getByLabelText("New password"), crypto.randomUUID());
    await user.type(
      screen.getByLabelText("Confirm password"),
      crypto.randomUUID(),
    );
    await user.click(
      screen.getByRole("button", {
        name: invite ? "Accept invitation" : "Reset password",
      }),
    );
    expect(await screen.findByText("Passwords don’t match.")).toBeVisible();
    expect(screen.getByLabelText("Confirm password")).toHaveAttribute(
      "aria-invalid",
      "true",
    );
    expect(request).not.toHaveBeenCalled();
  },
);
