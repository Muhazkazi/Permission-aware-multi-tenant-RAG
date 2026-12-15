import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, test, vi } from "vitest";
import { Feedback } from "@/admin/feedback";
import { RateAnswer, SendFeedback } from "@/feedback";
import { DemoSignIn } from "@/demo";
import * as session from "@/lib/session";

beforeEach(() => {
  Object.assign(HTMLDialogElement.prototype, {
    showModal(this: HTMLDialogElement) {
      this.open = true;
    },
    close(this: HTMLDialogElement) {
      this.open = false;
    },
  });
});

test("A rating needs no comment and a product report only sends explicit text", async () => {
  const user = userEvent.setup();
  const send = vi.spyOn(session, "sendFeedback").mockResolvedValue(undefined);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RateAnswer requestId="own" />
      <SendFeedback signedIn />
    </QueryClientProvider>,
  );
  await user.click(screen.getByRole("button", { name: "Helpful" }));
  await user.click(screen.getByText("Send rating"));
  await screen.findByText("Thanks for your feedback");
  expect(send).toHaveBeenCalledWith({
    kind: "answer",
    request_id: "own",
    vote: "up",
    reason: null,
    comment: null,
  });
  await user.click(screen.getByRole("button", { name: "Send feedback" }));
  const submit = screen.getByText("Submit feedback");
  const comment = screen.getByRole("textbox");
  expect(comment).toHaveAttribute("maxlength", "2000");
  expect(screen.getByRole("radio", { name: "Product feedback" })).toBeChecked();
  expect(screen.getByText("0 / 2000")).toBeVisible();
  await user.type(comment, "  ");
  expect(submit).toBeDisabled();
  send.mockRejectedValueOnce(new Error());
  await user.type(comment, "More formats");
  await user.click(submit);
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(comment).toHaveValue("  More formats");
  expect(screen.getByText("14 / 2000")).toBeVisible();
  await user.click(submit);
  expect(await screen.findByText("Feedback sent")).toBeVisible();
  expect(send).toHaveBeenLastCalledWith({
    kind: "product",
    comment: "More formats",
  });
});

test("the pill selection and live counter reflect only the submitted fields", async () => {
  const user = userEvent.setup();
  const send = vi.spyOn(session, "sendFeedback").mockResolvedValue(undefined);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SendFeedback signedIn />
    </QueryClientProvider>,
  );
  await user.click(screen.getByRole("button", { name: "Send feedback" }));
  await user.click(screen.getByRole("radio", { name: "Bug report" }));
  const comment = screen.getByRole("textbox");
  await user.click(comment);
  const text = "a".repeat(2000);
  await user.paste(text + "b");
  expect(comment).toHaveValue(text);
  expect(screen.getByText("2000 / 2000")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Submit feedback" }));
  await screen.findByText("Feedback sent");
  expect(send).toHaveBeenCalledExactlyOnceWith({ kind: "bug", comment: text });
});

test("Admin review renders comments as text", async () => {
  const comment = "<b>Example</b>";
  vi.spyOn(session, "adminRequest").mockResolvedValue({
    total: 1,
    items: [
      {
        id: "sample",
        kind: "bug",
        status: "new",
        created_at: "2026-12-13T00:00:00",
        comment,
      },
    ],
  });
  const { container } = render(
    <QueryClientProvider client={new QueryClient()}>
      <Feedback />
    </QueryClientProvider>,
  );
  expect(await screen.findByText(comment)).toBeVisible();
  expect(container.querySelector("b")).toBeNull();
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Details" }));
  expect(within(screen.getByRole("dialog")).getByText(comment)).toBeVisible();
  expect(container.querySelector("b")).toBeNull();
});

test("a short fragment after a paragraph break stays out of the collapsed preview", async () => {
  const paragraph = "First sentence. ".repeat(11).trim();
  const comment = paragraph + "\n\nAnother paragraph.";
  vi.spyOn(session, "adminRequest").mockResolvedValue({
    total: 1,
    items: [
      {
        id: "report-preview",
        kind: "product",
        status: "new",
        created_at: "2026-12-13T00:00:00",
        comment,
      },
    ],
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Feedback />
    </QueryClientProvider>,
  );
  expect(await screen.findByText(paragraph + "…")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Expand" }));
  expect(screen.getByText(/Another paragraph/).textContent).toBe(comment);
});

test("expansion and the detail drawer use the loaded text without changing status or fetching more data", async () => {
  const user = userEvent.setup();
  const comment =
    "First line\nSecond line\nThird line\n<strong>Last line</strong>";
  const request = vi.spyOn(session, "adminRequest").mockResolvedValue({
    total: 1,
    items: [
      {
        id: "report-42",
        kind: "answer",
        status: "new",
        vote: "down",
        reason: "wrong",
        created_at: "2026-12-13T00:00:00",
        comment,
      },
    ],
  });
  const { container } = render(
    <QueryClientProvider client={new QueryClient()}>
      <Feedback />
    </QueryClientProvider>,
  );
  expect(screen.getByText("Loading feedback")).toBeInTheDocument();
  const expand = await screen.findByRole("button", { name: "Expand" });
  expect(screen.queryByText(/Last line/)).toBeNull();
  await user.click(expand);
  expect(expand).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByText(/Last line/).textContent).toBe(comment);
  expect(container.querySelector("strong")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Show less" }));
  await user.click(screen.getByRole("button", { name: "Details" }));
  const drawer = within(screen.getByRole("dialog"));
  expect(drawer.getByText(/Last line/).textContent).toBe(comment);
  expect(container.querySelector("strong")).toBeNull();
  expect(drawer.getByText("report-42")).toBeVisible();
  expect(drawer.getByText("Not helpful · Wrong")).toBeVisible();
  await user.click(drawer.getByRole("button", { name: "Close" }));
  expect(screen.getByLabelText("Review status")).toHaveValue("new");
  expect(request.mock.calls.map(([path]) => path)).toEqual([
    "/admin/feedback?limit=10&offset=0",
  ]);
});

test("Ordinary deployments do not offer a demo account", async () => {
  const cache = new QueryClient();
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(Response.json({ status: "ok" })),
  );
  render(
    <MemoryRouter>
      <QueryClientProvider client={cache}>
        <DemoSignIn />
      </QueryClientProvider>
    </MemoryRouter>,
  );
  await vi.waitFor(() =>
    expect(cache.getQueryData(["demo-personas"])).toBeNull(),
  );
  expect(screen.queryByLabelText("Demo account")).toBeNull();
});
