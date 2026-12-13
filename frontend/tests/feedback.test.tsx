import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { expect, test, vi } from "vitest";
import { Feedback } from "@/admin/feedback";
import { RateAnswer, SendFeedback } from "@/feedback";
import { DemoSignIn } from "@/demo";
import * as session from "@/lib/session";

test("A rating needs no comment and a product report only sends explicit text", async () => {
  Object.assign(HTMLDialogElement.prototype, {
    showModal(this: HTMLDialogElement) {
      this.open = true;
    },
    close(this: HTMLDialogElement) {
      this.open = false;
    },
  });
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
  await user.type(comment, "  ");
  expect(submit).toBeDisabled();
  send.mockRejectedValueOnce(new Error());
  await user.type(comment, "More formats");
  await user.click(submit);
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(comment).toHaveValue("  More formats");
  await user.click(submit);
  expect(await screen.findByText("Feedback sent")).toBeVisible();
  expect(send).toHaveBeenLastCalledWith({
    kind: "product",
    comment: "More formats",
  });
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
