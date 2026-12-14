import { useState } from "react";
import {
  KeyRound,
  Pencil,
  Plus,
  Search,
  Trash2,
  UserPlus,
  UserRound,
  Users,
} from "lucide-react";
import { Button, DialogPanel, Input, Select } from "../components/ui";
import { PageHeader } from "../components/layout";
import { useDebounced } from "../documents/controls";
import type { Schema } from "../lib/session";
import {
  AccountStatus,
  identifier,
  AdminTable,
  Results,
  Stepper,
  size,
  useAction,
  useDirectory,
  useReport,
} from "./shared";

type Person = Schema["UserView"];
type Role = Schema["RoleSummary"];

export function People({ me }: { me: string }) {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [selected, select] = useState<string>();
  const term = useDebounced(search.trim());
  const people = useReport<Person[]>(
    `/admin/users?limit=${size + 1}&offset=${page * size}&search=${encodeURIComponent(term)}`,
  );
  const roles = useDirectory<Role>("/admin/roles");
  const { open, feedback } = useAction();
  return (
    <>
      <PageHeader
        title="People"
        description="Invite colleagues and manage their roles and account access."
        action={
          <Button
            onClick={() =>
              open({
                title: "Invite a person",
                description:
                  "We’ll email an invitation that expires in 24 hours. Sending a new invitation replaces the previous one.",
                field: "email",
                path: "/admin/invitations",
                method: "POST",
                label: "Send invitation",
                success: "Invitation sent",
                conflict: "This person already has an account.",
              })
            }
          >
            <UserPlus />
            Invite person
          </Button>
        }
      />
      <div className="relative mb-5">
        <Search className="absolute left-3 top-3.5 text-muted" />
        <Input
          aria-label="Search people"
          type="search"
          placeholder="Search by email"
          maxLength={320}
          className="pl-10 shadow-card"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(0);
          }}
        />
      </div>
      <Results query={roles}>
        {(all) => (
          <Results query={people}>
            {(items) => {
              const person = items.find((p) => p.id === selected);
              return (
                <>
                  <AdminTable
                    head={["Person", "Roles", "Status", "Access"]}
                    empty="No matching people"
                    help="Try a different email or invite someone to join."
                    rows={items.slice(0, size).map((p) => ({
                      id: p.id,
                      expand: identifier(0, "User ID", p.id),
                      cells: [
                        <span className="flex gap-2.5 items-center font-semibold text-ink">
                          <span className="admin-icon">
                            <UserRound aria-hidden />
                          </span>
                          <span>
                            {p.email}
                            {p.id === me && (
                              <span className="ml-2 rounded-full bg-primary/10 text-primary px-2 py-1 text-xs">
                                You
                              </span>
                            )}
                          </span>
                        </span>,
                        <RoleChips
                          roles={all.filter((r) => p.role_ids.includes(r.id))}
                        />,
                        <AccountStatus active={p.is_active} />,
                        <button
                          className="admin-link"
                          aria-label={"Manage " + p.email}
                          onClick={() => select(p.id)}
                        >
                          Manage
                        </button>,
                      ],
                    }))}
                  />
                  <Stepper
                    page={page}
                    setPage={setPage}
                    next={items.length > size}
                  />
                  {person && (
                    <ManagePerson
                      person={person}
                      me={me}
                      roles={all}
                      close={() => select(undefined)}
                    />
                  )}
                </>
              );
            }}
          </Results>
        )}
      </Results>
      {feedback}
    </>
  );
}

function RoleChips({ roles }: { roles: Role[] }) {
  if (!roles.length) return <span className="text-muted">No roles</span>;
  return (
    <div className="flex flex-wrap gap-1.5">
      {roles.map((r) => (
        <span key={r.id} className="admin-chip">
          {r.name}
        </span>
      ))}
    </div>
  );
}

function ManagePerson({
  person: p,
  me,
  roles,
  close,
}: {
  person: Person;
  me: string;
  roles: Role[];
  close: () => void;
}) {
  const { open, feedback } = useAction();
  const [add, setAdd] = useState("");
  const current = roles.filter((r) => p.role_ids.includes(r.id));
  const choices = roles.filter((r) => !p.role_ids.includes(r.id));
  const role = choices.find((r) => r.id === add);
  const active = p.is_active;
  const self = me === p.id;
  const membership = (r: Role, assign: boolean) =>
    open({
      title: assign ? "Assign role?" : "Remove role?",
      label: assign ? "Assign role" : "Remove role",
      danger: !assign,
      description: assign
        ? `${p.email} will gain the ${r.name} role on their next sign-in or token refresh. ${r.name === "admin" ? "This allows them to manage users, permissions and security." : ""}`
        : `${p.email} will lose access granted by ${r.name}. Other roles and direct grants will stay in place.`,
      path: `/admin/users/${p.id}/roles/${r.id}`,
      method: assign ? "PUT" : "DELETE",
      success: assign ? "Role assigned" : "Role removed",
      conflict: "Keep at least one active administrator.",
    });
  return (
    <DialogPanel title="Manage access" drawer="right" onDismiss={close}>
      <div className="stack">
        <div className="floating-card flex gap-3 items-center p-4">
          <span className="admin-icon">
            <UserRound aria-hidden />
          </span>
          <div className="grid gap-1 justify-items-start">
            <h3 className="wrap-anywhere">{p.email}</h3>
            <AccountStatus active={active} />
          </div>
        </div>
        <section className="floating-card p-4 grid gap-3">
          <h3>Assigned roles</h3>
          {!current.length && <p className="text-muted">No roles assigned.</p>}
          {current.map((r) => (
            <div key={r.id} className="flex items-center gap-3">
              <KeyRound className="text-muted" />
              <span className="mr-auto break-all">{r.name}</span>
              <Button
                variant="ghost"
                className="hover:bg-danger/5 hover:text-danger"
                aria-label={"Remove " + r.name}
                onClick={() => membership(r, false)}
              >
                Remove
              </Button>
            </div>
          ))}
          {self ? (
            <p className="text-muted">
              Only another admin can assign you a role.
            </p>
          ) : (
            choices.length > 0 && (
              <div className="flex gap-2">
                <Select
                  aria-label="Role to assign"
                  value={role?.id ?? ""}
                  onChange={(e) => setAdd(e.target.value)}
                >
                  <option value="">Choose a role</option>
                  {choices.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name}
                    </option>
                  ))}
                </Select>
                <Button
                  disabled={!role}
                  onClick={() => role && membership(role, true)}
                >
                  Assign
                </Button>
              </div>
            )
          )}
        </section>
        <section className="grid gap-3 justify-items-start px-1">
          <h3>Account access</h3>
          <p className="text-muted">
            {active
              ? "Deactivating this account ends all sessions and prevents sign-in."
              : "Reactivating restores sign-in with the roles shown above."}
          </p>
          <Button
            variant="outline"
            className={
              active ? "text-danger border-danger/80 hover:bg-danger/5" : ""
            }
            onClick={() =>
              open({
                title: active ? "Deactivate account?" : "Reactivate account?",
                label: active ? "Deactivate" : "Reactivate",
                danger: active,
                description: active
                  ? p.email +
                    " will be signed out on every device and won’t be able to sign in."
                  : p.email + " will be able to sign in again.",
                method: "PATCH",
                path: `/admin/users/${p.id}`,
                body: { is_active: !active },
                success: active ? "Account deactivated" : "Account reactivated",
                conflict: "Keep at least one active administrator.",
              })
            }
          >
            {active ? "Deactivate account" : "Reactivate account"}
          </Button>
        </section>
      </div>
      {feedback}
    </DialogPanel>
  );
}

export function Roles() {
  const [search, setSearch] = useState("");
  const term = search.trim().toLowerCase();
  const roles = useDirectory<Role>("/admin/roles");
  const [selected, select] = useState<Role>();
  const { open, feedback } = useAction();
  const edit = (r?: Role) =>
    open({
      title: r ? "Rename role" : "Create role",
      label: r ? "Save name" : "Create role",
      field: "name",
      initial: r?.name,
      description: r
        ? "All existing members and grants will keep this role."
        : "Create a role, then assign it from People and grant access from Documents.",
      path: r ? `/admin/roles/${r.id}` : "/admin/roles",
      method: r ? "PATCH" : "POST",
      success: r ? "Role renamed" : "Role created",
      conflict: "Choose a role name that isn’t already in use.",
    });
  return (
    <>
      <PageHeader
        title="Roles"
        description="Review role members and document grants."
        action={
          <Button onClick={() => edit()}>
            <Plus />
            Create role
          </Button>
        }
      />
      <div className="relative mb-5">
        <Search aria-hidden className="absolute left-3 top-3.5 text-muted" />
        <Input
          aria-label="Search roles"
          type="search"
          placeholder="Search by role name"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="pl-10 shadow-card"
        />
      </div>
      <Results query={roles}>
        {(items) => (
          <AdminTable
            head={["Role", "Members", "Document grants", "Actions"]}
            shortLabels={{ "Document grants": "Grants" }}
            rows={items
              .filter((r) => r.name.toLowerCase().includes(term))
              .map((r) => ({
                id: r.id,
                expand: identifier(0, "Role ID", r.id),
                cells: [
                  <span className="font-semibold text-ink flex gap-2.5 items-center">
                    <span className="admin-icon">
                      <KeyRound aria-hidden />
                    </span>
                    {r.name}
                  </span>,
                  r.members,
                  r.grants,
                  <div className="flex gap-2 items-center flex-wrap">
                    <button
                      className="admin-link"
                      aria-label={"Details for " + r.name}
                      onClick={() => select(r)}
                    >
                      Details
                    </button>
                    {r.name === "admin" ? (
                      <span className="admin-chip">Reserved</span>
                    ) : (
                      <>
                        <Button
                          size="icon"
                          variant="ghost"
                          title="Rename role"
                          aria-label={"Rename " + r.name}
                          onClick={() => edit(r)}
                        >
                          <Pencil />
                        </Button>
                        <Button
                          size="icon"
                          variant="ghost"
                          className="hover:bg-danger/5 hover:text-danger"
                          title="Delete role"
                          aria-label={"Delete " + r.name}
                          onClick={() =>
                            open({
                              title: "Delete role?",
                              label: "Delete role",
                              description:
                                "This permanently removes the role “" +
                                r.name +
                                "”. Only roles without members or grants can be deleted.",
                              method: "DELETE",
                              path: `/admin/roles/${r.id}`,
                              danger: true,
                              success: "Role deleted",
                              conflict:
                                "Remove all members and document grants before deleting this role.",
                            })
                          }
                        >
                          <Trash2 />
                        </Button>
                      </>
                    )}
                  </div>,
                ],
              }))}
            empty={term ? "No matching roles" : "No roles yet"}
            help={
              term
                ? "Try another role name or clear your search."
                : "Create a role to group people with the same access."
            }
          />
        )}
      </Results>
      {selected && (
        <RoleDetails role={selected} close={() => select(undefined)} />
      )}
      {feedback}
    </>
  );
}

function RoleDetails({ role, close }: { role: Role; close: () => void }) {
  const query = useReport<Schema["RoleDetails"]>(`/admin/roles/${role.id}`);
  return (
    <DialogPanel title="Role details" drawer="right" onDismiss={close}>
      <div className="floating-card flex gap-3 items-center mb-6 p-4">
        <span className="admin-icon">
          <KeyRound aria-hidden />
        </span>
        <h3 className="break-all">{role.name}</h3>
      </div>
      <Results query={query}>
        {(data) => (
          <div className="stack [overflow-wrap:anywhere]">
            <h3 className="flex items-center gap-2 border-t pt-5">
              <Users />
              Members ({data.members.length})
            </h3>
            {data.members.length ? (
              <ul className="floating-card divide-y px-4 [&_li]:py-3">
                {data.members.map((m) => (
                  <li key={m}>{m}</li>
                ))}
              </ul>
            ) : (
              <p className="text-muted">Assign this role from People.</p>
            )}
            <h3 className="border-t pt-5">
              Document grants ({data.grants.length})
            </h3>
            {data.grants.length ? (
              <ul className="floating-card divide-y px-4 [&_li]:py-3">
                {data.grants.map((g) => (
                  <li key={g.document_id}>{g.name}</li>
                ))}
              </ul>
            ) : (
              <p className="text-muted">Grant read access from Documents.</p>
            )}
          </div>
        )}
      </Results>
    </DialogPanel>
  );
}
