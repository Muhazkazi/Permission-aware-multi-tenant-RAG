import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, test, vi } from "vitest";
import { Documents } from "@/documents";
import * as session from "@/lib/session";
import { DocumentDrawer } from "@/documents/details";
import { ClassificationChoices } from "@/documents/controls";
import { validateFile } from "@/documents/upload";
import { ImpactSummary } from "@/documents/confirm";

test.each([false, true])(
  "empty library respects can_upload=%s",
  async (can_upload) => {
    const page: session.Schema["DocumentPage"] = {
      items: [],
      total: 0,
      can_upload,
      max_upload_bytes: 1024,
    };
    const request = vi
      .spyOn(session, "documentRequest")
      .mockResolvedValue(page);
    render(
      <QueryClientProvider client={new QueryClient()}>
        <Documents />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("No documents yet")).toBeVisible();
    expect(
      screen.queryAllByRole("button", { name: "Upload document" }),
    ).toHaveLength(can_upload ? 1 : 0);
    expect(screen.queryAllByText(/Upload a DOCX/)).toHaveLength(
      can_upload ? 1 : 0,
    );
    if (!can_upload)
      expect(screen.getByText(/Documents shared with you/)).toBeVisible();
    expect(request).toHaveBeenCalledTimes(1);
    expect(request).toHaveBeenCalledWith(
      "/documents/browse",
      expect.objectContaining({ method: "POST" }),
    );
  },
);

function renderDrawer(canManage: boolean) {
  // jsdom lacks the native dialog methods. Playwright exercises the real modal.
  Object.assign(HTMLDialogElement.prototype, {
    showModal(this: HTMLDialogElement) {
      this.open = true;
    },
    close(this: HTMLDialogElement) {
      this.open = false;
    },
  });

  render(
    <QueryClientProvider client={new QueryClient()}>
      <DocumentDrawer
        close={vi.fn()}
        changed={vi.fn()}
        row={{
          name: "<b>Handbook</b>",
          document_id: "example",
          owner: "owner@example.test",
          classification: "confidential",
          status: "ready",
          can_manage: canManage,
          can_read: true,
          content_type: "application/pdf",
          created_at: "2026-04-01T12:00:00",
          updated_at: "2026-04-03T12:00:00",
        }}
      />
    </QueryClientProvider>,
  );
}

test.each([false, true])(
  "the drawer only offers review when can_approve=%s",
  async (can_approve) => {
    const grants: session.Schema["GrantView"] = {
      document_id: "example",
      classification: "confidential",
      role_ids: [],
      user_ids: [],
      users: [],
      roles: [],
      sync_pending: false,
      pending_approvals: [
        {
          id: "request",
          requester_id: "owner",
          requester: "owner@example.test",
          kind: "classification",
          value: "internal",
          label: "Internal",
          expires_at: "2026-04-04T12:00:00",
          can_approve,
        },
      ],
    };
    const request = vi
      .spyOn(session, "documentRequest")
      .mockResolvedValue(grants);
    renderDrawer(true);
    expect(await screen.findByText("Pending approval")).toBeVisible();
    expect(
      screen.queryAllByRole("button", { name: "Review request" }),
    ).toHaveLength(can_approve ? 1 : 0);
    expect(request).toHaveBeenCalledTimes(1);
    expect(request).toHaveBeenCalledWith(
      "/documents/example/grants",
      expect.anything(),
    );
  },
);

test("a shared reader sees plain text metadata without management requests or controls", () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  renderDrawer(false);
  expect(screen.getByText("<b>Handbook</b>").querySelector("b")).toBeNull();
  expect(screen.getAllByRole("button")).toHaveLength(1);
  expect(screen.getByRole("button", { name: "Close" })).toBeVisible();
  expect(
    screen.getByRole("region", { name: "Document access" }),
  ).toHaveTextContent("Only the owner and people granted access.");
  expect(fetch).not.toHaveBeenCalled();
});

test("PDF and text checks respect the server limit and reject mismatched media", () => {
  const file = (name: string, type: string) =>
    new File(["example"], name, { type });
  expect(validateFile(file("guide.PDF", "application/pdf"), 7)).toBeUndefined();
  const docx =
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
  expect(validateFile(file("guide.DOCX", docx), 7)).toBeUndefined();
  expect(validateFile(file("guide.docx", "text/plain"), 7)).toMatch(/matching/);
  expect(validateFile(file("guide.txt", "text/plain"), 7)).toBeUndefined();
  expect(validateFile(file("guide.txt", "application/pdf"), 7)).toMatch(
    /matching/,
  );
  expect(validateFile(file("guide.txt", "text/plain"), 6)).toMatch(/exceeds/);
  expect(validateFile(new File([], "empty.txt"), 7)).toMatch(/empty/);
});

test("classification descriptions and exact access counts", async () => {
  const change = vi.fn();
  render(
    <>
      <ClassificationChoices value="confidential" onChange={change} />
      <ImpactSummary impact={{ lost: 3, gained: 1 }} />
    </>,
  );
  expect(
    screen.getByRole("radio", { name: /Confidential.*owner/ }),
  ).toBeChecked();
  await userEvent.click(screen.getByRole("radio", { name: /Public.*company/ }));
  expect(change).toHaveBeenCalledWith("public");
  expect(screen.getByText("3 people will lose access.")).toBeVisible();
  expect(screen.getByText("1 person will gain access.")).toBeVisible();
});
