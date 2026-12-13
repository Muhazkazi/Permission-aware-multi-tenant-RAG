import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, test, vi } from "vitest";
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
  await user.click(await screen.findByText("View query"));
  expect(screen.getByText("<em>literal</em>")).toBeVisible();
  expect(container.querySelector("em, b")).toBeNull();
  expect(api.mock.calls[1][0]).toBe("/admin/documents?limit=100&offset=100");
  expect(api.mock.calls[2][0]).toContain("/audit/documents/next?days=30");
});
