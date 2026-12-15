import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import { Roles } from "@/admin/directory";
import * as session from "@/lib/session";

const roles = [
  { id: "reserved", name: "admin", members: 3, grants: 0 },
  { id: "writers", name: "editors", members: 1, grants: 2 },
] satisfies session.Schema["RoleSummary"][];

function showRoles() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <Roles />
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

test("role cards preserve counts and reserved actions, with local search and ID disclosure", async () => {
  const request = vi.spyOn(session, "adminRequest").mockResolvedValue(roles);
  const user = showRoles();
  expect(screen.getByText("Loading roles")).toBeInTheDocument();
  const admin = within(await screen.findByRole("article", { name: "admin" }));
  expect(admin.getByText("Reserved role")).toBeVisible();
  expect(
    admin.getAllByRole("definition").map((item) => item.textContent),
  ).toEqual(["3", "0"]);
  expect(admin.queryByRole("button", { name: /Rename|Delete/ })).toBeNull();
  const search = screen.getByLabelText("Search roles");
  await user.type(search, " EdIT ");
  expect(screen.queryByRole("article", { name: "admin" })).toBeNull();
  const editors = within(screen.getByRole("article", { name: "editors" }));
  expect(
    editors.getAllByRole("definition").map((item) => item.textContent),
  ).toEqual(["1", "2"]);
  expect(editors.getByRole("button", { name: "Rename editors" })).toBeVisible();
  expect(editors.getByRole("button", { name: "Delete editors" })).toBeVisible();
  await user.click(
    editors.getByRole("button", { name: "Role ID for editors" }),
  );
  expect(editors.getByText("writers")).toBeVisible();
  await user.type(search, "missing");
  expect(screen.getByText("No matching roles")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Clear search" }));
  expect(search).toHaveFocus();
  expect(screen.getAllByRole("article")).toHaveLength(2);
  expect(request.mock.calls.map(([path]) => path)).toEqual([
    "/admin/roles?limit=100&offset=0",
  ]);
});

function mockDialog() {
  Object.assign(HTMLDialogElement.prototype, {
    showModal(this: HTMLDialogElement) {
      this.open = true;
    },
    close(this: HTMLDialogElement) {
      this.open = false;
    },
  });
}

test("details load only on selection and retry only the role's members and grants", async () => {
  mockDialog();
  const request = vi
    .spyOn(session, "adminRequest")
    .mockResolvedValueOnce(roles)
    .mockRejectedValueOnce(new session.ApiError(503))
    .mockResolvedValueOnce({
      members: ["editor@example.test"],
      grants: [
        { document_id: "a", name: "Guide" },
        { document_id: "b", name: "Handbook" },
      ],
    } satisfies session.Schema["RoleDetails"]);
  const user = showRoles();
  await user.click(
    await screen.findByRole("button", { name: "Details for editors" }),
  );
  const drawer = within(await screen.findByRole("dialog"));
  expect(await drawer.findByRole("alert")).toHaveTextContent(
    "We couldn’t load these records.",
  );
  await user.click(drawer.getByRole("button", { name: "Try again" }));
  expect(await drawer.findByText("editor@example.test")).toBeVisible();
  expect(drawer.getByText("Members (1)")).toBeVisible();
  expect(drawer.getByText("Document grants (2)")).toBeVisible();
  expect(drawer.getAllByText("Read")).toHaveLength(2);
  expect(drawer.getByText("Guide")).toBeVisible();
  expect(drawer.getByText("Handbook")).toBeVisible();
  expect(request.mock.calls.map(([path]) => path)).toEqual([
    "/admin/roles?limit=100&offset=0",
    "/admin/roles/writers",
    "/admin/roles/writers",
  ]);
});

test.each([
  [2, 0, "First remove 2 members."],
  [0, 1, "First remove 1 document grant."],
  [1, 2, "First remove 1 member and 2 document grants."],
  [0, 0, "It has no members or document grants."],
] as const)(
  "deletion explains %i members and %i grants before sending any mutation",
  async (members, grants, explanation) => {
    mockDialog();
    const request = vi
      .spyOn(session, "adminRequest")
      .mockResolvedValue([{ ...roles[1], members, grants }]);
    const user = showRoles();
    await user.click(
      await screen.findByRole("button", { name: "Delete editors" }),
    );
    const dialog = screen.getByRole("dialog", { name: "Delete role?" });
    expect(dialog).toHaveTextContent(
      "This permanently removes the role “editors”. " + explanation,
    );
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(request.mock.calls.map(([path]) => path)).toEqual([
      "/admin/roles?limit=100&offset=0",
    ]);
  },
);

test("a denied list shows the existing access error and an empty response offers role creation", async () => {
  vi.spyOn(session, "adminRequest")
    .mockRejectedValueOnce(new session.ApiError(403))
    .mockResolvedValueOnce([]);
  const user = showRoles();
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "You no longer have administrator access.",
  );
  expect(screen.queryByRole("article")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("No roles yet")).toBeVisible();
  expect(screen.getByRole("button", { name: "Create role" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Clear search" })).toBeNull();
});
