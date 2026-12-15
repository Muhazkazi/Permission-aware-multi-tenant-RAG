import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import { People } from "@/admin/directory";
import * as session from "@/lib/session";

const members = [
  {
    id: "first",
    email: "kai.lee@example.test",
    is_active: true,
    role_ids: ["author"],
  },
  { id: "second", email: "other@example.test", is_active: false, role_ids: [] },
] satisfies session.Schema["UserView"][];

function showPeople() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <People me="first" />
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

test("People uses email initials, real roles and supported statuses without fetching on filter changes", async () => {
  const request = vi
    .spyOn(session, "adminRequest")
    .mockImplementation(async (path) =>
      path.startsWith("/admin/roles")
        ? [{ id: "author", name: "author", members: 1, grants: 0 }]
        : members,
    );
  const user = showPeople();
  const table = within(await screen.findByRole("table"));
  expect(table.getByText("KL")).toHaveAttribute("aria-hidden", "true");
  expect(table.getByText("kai.lee")).toBeVisible();
  expect(table.getByText("kai.lee@example.test")).toBeVisible();
  expect(table.getByText("You")).toBeVisible();
  expect(table.getByText("author")).toBeVisible();
  expect(table.getByText("No roles")).toBeVisible();
  expect(table.getAllByText("Not available")).toHaveLength(2);
  expect(screen.getAllByRole("radio")).toHaveLength(3);
  await user.click(screen.getByRole("radio", { name: "Disabled" }));
  expect(table.getByText("Disabled")).toBeVisible();
  expect(table.queryByText("kai.lee@example.test")).toBeNull();
  await user.click(screen.getByRole("radio", { name: "Active" }));
  expect(table.getByText("Active")).toBeVisible();
  expect(table.queryByText("other@example.test")).toBeNull();
  expect(request.mock.calls.map(([path]) => path).sort()).toEqual([
    "/admin/roles?limit=100&offset=0",
    "/admin/users?limit=11&offset=0&search=",
  ]);
});

test("status applies to the visible page and never includes the next-page sentinel", async () => {
  const first = Array.from({ length: 10 }, (_, i) => ({
    ...members[0],
    id: String(i),
    email: "user" + i + "@example.test",
  }));
  const request = vi
    .spyOn(session, "adminRequest")
    .mockImplementation(async (path) =>
      path.startsWith("/admin/roles")
        ? []
        : path.includes("offset=10")
          ? [members[1]]
          : [...first, members[1]],
    );
  const user = showPeople();
  await screen.findByRole("table");
  await user.click(screen.getByRole("radio", { name: "Disabled" }));
  expect(screen.getByText("No people match your search")).toBeVisible();
  expect(screen.queryByText(members[1].email)).toBeNull();
  await user.click(screen.getByRole("button", { name: "Next page" }));
  expect(await screen.findByText(members[1].email)).toBeVisible();
  expect(request.mock.calls.at(-1)?.[0]).toBe(
    "/admin/users?limit=11&offset=10&search=",
  );
  expect(screen.getByRole("radio", { name: "Disabled" })).toBeChecked();
});

test("People retains the admin access error and retries only the failed request", async () => {
  const request = vi
    .spyOn(session, "adminRequest")
    .mockImplementation(async (path) => {
      if (path.startsWith("/admin/users")) throw new session.ApiError(403);
      return [];
    });
  const user = showPeople();
  expect(screen.getByText("Loading people")).toBeInTheDocument();
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "You no longer have administrator access.",
  );
  expect(screen.queryByRole("table")).toBeNull();
  request.mockResolvedValueOnce(members);
  await user.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("table")).toBeVisible();
  expect(request).toHaveBeenCalledTimes(3);
  expect(request.mock.calls.at(-1)?.[0]).toBe(
    "/admin/users?limit=11&offset=0&search=",
  );
});
