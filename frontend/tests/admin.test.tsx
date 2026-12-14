import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, test, vi } from "vitest";
import { RecentActions, CompanyUsage, TokenUsage } from "@/admin/charts";
import { DocumentActivity } from "@/admin/activity";
import { AccountStatus, AdminTable } from "@/admin/shared";
import * as session from "@/lib/session";

test("Empty directories describe the next step and status includes text", () => {
  render(
    <>
      <AccountStatus active={false} />
      <AdminTable
        head={["Person"]}
        rows={[]}
        empty="No matches"
        help="Change your search."
      />
    </>,
  );
  expect(screen.getByText("Inactive")).toBeVisible();
  expect(screen.getByText("Change your search.")).toBeVisible();
  expect(screen.queryByRole("table")).toBeNull();
});

test("Document activity loads later pages and displays untrusted text literally", async () => {
  const user = userEvent.setup();
  const api = vi.spyOn(session, "adminRequest");
  api
    .mockResolvedValueOnce(
      Array.from({ length: 100 }, (_, i) => ({
        name: "File " + i,
        document_id: "id-" + i,
      })),
    )
    .mockResolvedValueOnce([{ name: "<b>More</b>", document_id: "next" }])
    .mockResolvedValueOnce([
      {
        request_id: "request",
        timestamp: "2026-06-01T12:00:00",
        person: "user@example.test",
        action: "rag.query",
        outcome: "success",
        query_text: "<em>literal</em>",
      },
    ]);
  const { container } = render(
    <QueryClientProvider client={new QueryClient()}>
      <DocumentActivity />
    </QueryClientProvider>,
  );
  await user.selectOptions(await screen.findByLabelText("Document"), "next");
  const toggle = await screen.findByRole("button", { name: "View query" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByText("<em>literal</em>")).toBeNull();
  await user.click(await screen.findByText("View query"));
  expect(screen.getByText("<em>literal</em>")).toBeVisible();
  expect(container.querySelector("em, b")).toBeNull();
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  await user.click(toggle);
  expect(screen.queryByText("<em>literal</em>")).toBeNull();
  expect(api).toHaveBeenCalledTimes(3);
  expect(api.mock.calls[1][0]).toBe("/admin/documents?limit=100&offset=100");
  expect(api.mock.calls[2][0]).toContain("/audit/documents/next?days=30");
});

test("the breakdown counts only the supplied actions and labels each bar", () => {
  render(
    <RecentActions
      actions={["Signed in", "Created role", "Signed in", "Viewed roles"]}
    />,
  );
  expect(screen.getByText("Latest 4 events")).toBeVisible();
  expect(screen.getAllByRole("listitem")).toHaveLength(3);
  const row = screen.getByText("Signed in").closest("li")!;
  expect(row).toHaveTextContent("2");
  expect(row.querySelector("rect")).toHaveAttribute("width", "50%");
  expect(
    screen.getByText("Created role").closest("li")?.querySelector("rect"),
  ).toHaveAttribute("width", "25%");
});

test("usage includes reservations and keeps exact amounts for zero or exceeded limits", () => {
  const quota = {
    used_bytes: 10,
    reserved_bytes: 5,
    storage_limit: 60,
    documents: 0,
    document_limit: 0,
    active_uploads: 0,
    upload_slots: 4,
    uploads_today: 8,
    upload_limit: 5,
    queries_today: 2,
    query_limit: 20,
  };
  const { container } = render(<CompanyUsage quota={quota} />);
  expect(screen.getByText("Storage (bytes)").closest("li")).toHaveTextContent(
    "15 of 60",
  );
  expect(screen.getByText("Uploads today").closest("li")).toHaveTextContent(
    "8 of 5",
  );
  expect(
    Array.from(container.querySelectorAll("li rect"), (bar) =>
      bar.getAttribute("width"),
    ),
  ).toEqual(["25%", "0%", "0%", "100%", "10%"]);
  expect(container.querySelector("[style]")).toBeNull();
});

test("token split labels estimates and avoids drawing an empty total", () => {
  const usage = {
    requests: 0,
    errors: 0,
    refusals: 0,
    allow_external_ai: false,
    external_attempts: 0,
    prompt_tokens: 0,
    completion_tokens: 0,
    estimated_requests: 0,
  };
  const { container, rerender } = render(<TokenUsage usage={usage} />);
  expect(container.querySelector("svg")).toBeNull();
  expect(container).toHaveTextContent("0 input tokens");
  rerender(
    <TokenUsage
      usage={{
        ...usage,
        prompt_tokens: 3,
        completion_tokens: 1,
        estimated_requests: 1,
      }}
    />,
  );
  expect(container.querySelector("rect")).toHaveAttribute("width", "75%");
  expect(container).toHaveTextContent("1 output token");
  expect(container).toHaveTextContent("Includes estimates");
});
