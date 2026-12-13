import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, test, vi } from "vitest";
import { DocumentDrawer } from "@/documents/details";
import { ClassificationChoices } from "@/documents/controls";
import { validateFile } from "@/documents/upload";
import { ImpactSummary } from "@/documents/confirm";

test("a shared reader sees plain text metadata without management requests or controls", () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  // jsdom lacks the native dialog methods. Playwright exercises the real modal.
  Object.assign(HTMLDialogElement.prototype, {
    showModal(this: HTMLDialogElement) {
      this.open = true;
    },
    close(this: HTMLDialogElement) {
      this.open = false;
    },
  });
  const name = "<b>Handbook</b>";
  render(
    <QueryClientProvider client={new QueryClient()}>
      <DocumentDrawer
        close={vi.fn()}
        changed={vi.fn()}
        row={{
          name,
          document_id: "example",
          owner: "owner@example.test",
          classification: "confidential",
          status: "ready",
          can_manage: false,
          can_read: true,
          content_type: "application/pdf",
          created_at: "2026-04-01T12:00:00",
          updated_at: "2026-04-03T12:00:00",
        }}
      />
    </QueryClientProvider>,
  );
  expect(screen.getByText(name).querySelector("b")).toBeNull();
  expect(screen.getAllByRole("button")).toHaveLength(1);
  expect(screen.getByRole("button", { name: "Close" })).toBeVisible();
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
