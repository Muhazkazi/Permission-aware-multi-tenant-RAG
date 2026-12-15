import { useEffect, useId, useRef, useState } from "react";
import {
  ArrowRight,
  Files,
  FileText,
  KeyRound,
  LockKeyhole,
  ShieldCheck,
  UserRound,
  Pencil,
  Plus,
  Search,
  Trash2,
  UserPlus,
  UserRoundX,
  UserRoundCheck,
  Ellipsis,
  CircleCheck,
  CircleOff,
  SearchX,
  Users,
} from "lucide-react";
import { DropdownMenu as Menu } from "radix-ui";
import {
  BentoGrid,
  FloatingCard,
  Skeleton,
  Button,
  DialogPanel,
  Input,
  Select,
  EmptyState,
} from "../components/ui";
import { PageHeader } from "../components/layout";
import { useDebounced } from "../documents/controls";
import type { Schema } from "../lib/session";
import {
  identifier,
  AdminTable,
  Results,
  Stepper,
  size,
  useAction,
  useDirectory,
  useReport,
} from "./shared";

import "./people.css";
import "./roles.css";

type Person = Schema["UserView"];
type Role = Schema["RoleSummary"];

const states = ["All", "Active", "Disabled"] as const;
type Status = (typeof states)[number];
const columns = ["Person", "Roles", "Status", "Last active", "Actions"];

function Avatar({ email }: { email: string }) {
  const [handle] = email.split("@");
  const parts = handle.split(/[._+-]+/).filter(Boolean);
  const initials =
    parts.length > 1 ? parts[0][0] + parts[1][0] : handle.slice(0, 2);
  return (
    <span aria-hidden className="people-avatar">
      {initials.toUpperCase()}
    </span>
  );
}

function PersonStatus({ active }: { active: boolean }) {
  const Icon = active ? CircleCheck : CircleOff;
  return (
    <span
      className={
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 border border-current/25 bg-current/8 text-xs font-semibold " +
        (active ? "text-success" : "text-danger")
      }
    >
      <Icon className="size-3.5" aria-hidden />
      {active ? "Active" : "Disabled"}
    </span>
  );
}

function PeopleSkeleton() {
  return (
    <div role="status">
      <span className="sr-only">Loading people</span>
      <div aria-hidden>
        <AdminTable
          head={columns}
          empty=""
          help=""
          rows={Array.from({ length: 4 }, (_, i) => ({
            id: String(i),
            cells: [
              <div className="flex items-center gap-3">
                <span className="skeleton size-10 rounded-full shrink-0" />
                <div className="grid flex-1 gap-2">
                  <span className="skeleton h-3.5 w-1/2" />
                  <span className="skeleton h-3 w-4/5" />
                </div>
              </div>,
              <div className="skeleton h-6 w-16" />,
              <div className="skeleton h-6 w-20 rounded-full" />,
              <div className="skeleton h-3 w-20" />,
              <div className="skeleton size-10 ml-auto" />,
            ],
          }))}
        />
      </div>
    </div>
  );
}

function PersonActions({
  person,
  onAction,
}: {
  person: Person;
  onAction: (action: "manage" | "access", trigger: HTMLButtonElement) => void;
}) {
  const trigger = useRef<HTMLButtonElement>(null);
  const pending = useRef<"manage" | "access">(undefined);
  const active = person.is_active;
  const Icon = active ? UserRoundX : UserRoundCheck;
  return (
    <Menu.Root modal={false}>
      <Menu.Trigger asChild>
        <Button
          ref={trigger}
          size="icon"
          variant="ghost"
          className="people-trigger ml-auto flex"
          aria-label={"Manage " + person.email}
        >
          <Ellipsis aria-hidden className="size-5" />
        </Button>
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content
          className="people-menu z-30 w-60 rounded-card bg-surface p-1.5 border shadow-float"
          align="end"
          sideOffset={6}
          collisionPadding={12}
          onCloseAutoFocus={(event) => {
            const action = pending.current;
            if (!action || !trigger.current) return;
            pending.current = undefined;
            event.preventDefault();
            onAction(action, trigger.current);
          }}
        >
          <Menu.Label className="px-3 py-2 text-xs text-muted truncate">
            {person.email}
          </Menu.Label>
          <Menu.Item
            onSelect={() => {
              pending.current = "manage";
            }}
          >
            <KeyRound aria-hidden />
            Manage access
          </Menu.Item>
          <Menu.Separator className="border-t my-1 mx-2" />
          <Menu.Item
            className={active ? "text-danger" : "text-success"}
            onSelect={() => {
              pending.current = "access";
            }}
          >
            <Icon aria-hidden />
            {active ? "Deactivate account" : "Reactivate account"}
          </Menu.Item>
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}

function accessChange(p: Person) {
  const active = p.is_active;
  return {
    title: active ? "Deactivate account?" : "Reactivate account?",
    label: active ? "Deactivate" : "Reactivate",
    danger: active,
    description: active
      ? p.email +
        " will be signed out on every device and won’t be able to sign in."
      : p.email + " will be able to sign in again.",
    method: "PATCH" as const,
    path: `/admin/users/${p.id}` as const,
    body: { is_active: !active },
    success: active ? "Account deactivated" : "Account reactivated",
    conflict: "Keep at least one active administrator.",
  };
}

export function People({ me }: { me: string }) {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [selected, select] = useState<string>();
  const [status, setStatus] = useState<Status>("All");
  const input = useRef<HTMLInputElement>(null);
  const term = useDebounced(search.trim());
  const people = useReport<Person[]>(
    `/admin/users?limit=${size + 1}&offset=${page * size}&search=${encodeURIComponent(term)}`,
  );
  const roles = useDirectory<Role>("/admin/roles");
  const { open, dialog, notice, dialogOpen } = useAction();
  const returnTo = useRef<HTMLButtonElement | null>(null);
  useEffect(() => {
    if (selected || dialogOpen || !returnTo.current) return;
    // A status change can remove the triggering row from the filtered page.
    const target = returnTo.current.isConnected
      ? returnTo.current
      : input.current;
    target?.focus();
    returnTo.current = null;
  }, [selected, dialogOpen]);
  return (
    <div className="people-page">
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
      <div className="people-toolbar mb-5 grid items-center gap-3 @[680px]/admin:grid-cols-[minmax(0,1fr)_auto]">
        <div className="relative">
          <Search
            aria-hidden
            className="absolute left-3.5 top-3 size-5 text-muted pointer-events-none"
          />
          <Input
            ref={input}
            aria-label="Search people"
            type="search"
            placeholder="Search by email"
            maxLength={320}
            className="pl-11 shadow-card"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(0);
            }}
          />
        </div>
        <fieldset className="people-filters">
          <legend className="sr-only">Account status on this page</legend>
          {states.map((state) => (
            <label key={state}>
              <input
                className="sr-only"
                type="radio"
                name="people-status"
                value={state}
                checked={status === state}
                onChange={() => setStatus(state)}
              />
              {state}
            </label>
          ))}
        </fieldset>
      </div>
      <div className="people-list">
        <Results query={roles} loading={<PeopleSkeleton />}>
          {(all) => (
            <Results query={people} loading={<PeopleSkeleton />}>
              {(items) => {
                const person = items.find((p) => p.id === selected);
                // The API pages by email only. The extra item is a pagination sentinel.
                const visible = items
                  .slice(0, size)
                  .filter(
                    (p) =>
                      status === "All" || p.is_active === (status === "Active"),
                  );
                const paged = page > 0 || items.length > size;
                return (
                  <>
                    {paged && (
                      <p className="mb-3 text-muted text-xs">
                        Status filters apply to this page. Search by email
                        across all pages.
                      </p>
                    )}
                    {visible.length ? (
                      <AdminTable
                        head={columns}
                        empty="No people match your search"
                        help="Try another email or status."
                        rows={visible.map((p) => ({
                          id: p.id,
                          expand: identifier(0, "User ID", p.id),
                          cells: [
                            <span className="flex min-w-0 gap-3 items-center text-ink">
                              <Avatar email={p.email} />
                              <span className="grid min-w-0 text-left gap-0.5">
                                <span className="font-semibold wrap-anywhere">
                                  {p.email.split("@")[0]}
                                  {p.id === me && (
                                    <span className="ml-2 rounded-full bg-primary/10 text-primary px-2 py-0.5 text-xs">
                                      You
                                    </span>
                                  )}
                                </span>
                                <span className="text-muted text-[13px] font-normal wrap-anywhere">
                                  {p.email}
                                </span>
                              </span>
                            </span>,
                            <RoleChips
                              roles={all.filter((r) =>
                                p.role_ids.includes(r.id),
                              )}
                            />,
                            <PersonStatus active={p.is_active} />,
                            <span className="text-muted text-[13px]">
                              Not available
                            </span>,
                            <PersonActions
                              person={p}
                              onAction={(action, trigger) => {
                                returnTo.current = trigger;
                                if (action === "manage") select(p.id);
                                else open(accessChange(p));
                              }}
                            />,
                          ],
                        }))}
                      />
                    ) : (
                      <div className="floating-card list-empty">
                        <EmptyState
                          title="No people match your search"
                          icon={SearchX}
                        >
                          <p className="text-muted">
                            {paged
                              ? "Try another page, email or status."
                              : "Try another email or account status."}
                          </p>
                          <Button
                            variant="outline"
                            onClick={() => {
                              setSearch("");
                              setStatus("All");
                              setPage(0);
                              input.current?.focus();
                            }}
                          >
                            Clear filters
                          </Button>
                        </EmptyState>
                      </div>
                    )}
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
      </div>
      {dialog}
      {notice}
    </div>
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
  const { open, dialog, notice } = useAction();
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
      <div className="stack people-drawer">
        <div className="floating-card flex gap-3 items-center p-4">
          <Avatar email={p.email} />
          <div className="grid gap-1 justify-items-start">
            <h3 className="wrap-anywhere">{p.email}</h3>
            <PersonStatus active={active} />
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
                className="text-danger hover:bg-danger/5 hover:text-danger"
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
        <section className="grid gap-3 justify-items-start border-t pt-4 px-1">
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
            onClick={() => open(accessChange(p))}
          >
            {active ? (
              <UserRoundX aria-hidden />
            ) : (
              <UserRoundCheck aria-hidden />
            )}
            {active ? "Deactivate account" : "Reactivate account"}
          </Button>
        </section>
      </div>
      {dialog}
      {notice}
    </DialogPanel>
  );
}

function RoleIdentity({
  role,
  heading: Heading = "h2",
}: {
  role: Role;
  heading?: "h2" | "h3";
}) {
  const reserved = role.name === "admin";
  const Icon = reserved ? ShieldCheck : KeyRound;
  return (
    <div className="flex items-center gap-3">
      <span className="role-symbol">
        <Icon aria-hidden className="size-5" />
      </span>
      <div className="min-w-0">
        <Heading className="text-xl wrap-anywhere">{role.name}</Heading>
        <span className="flex items-center gap-1 text-xs font-medium text-muted mt-1">
          {reserved && <LockKeyhole aria-hidden className="size-3" />}
          {reserved ? "Reserved role" : "Editable role"}
        </span>
      </div>
    </div>
  );
}

function RoleCard({
  role,
  details,
  rename,
  remove,
}: {
  role: Role;
  details: () => void;
  rename: () => void;
  remove: () => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const panel = useId();
  return (
    <FloatingCard
      asChild
      className="role-card"
      data-reserved={role.name === "admin" || undefined}
    >
      <article aria-label={role.name}>
        <RoleIdentity role={role} />
        <dl className="role-metrics">
          <div>
            <dt>
              <Users aria-hidden />
              Members
            </dt>
            <dd>{role.members}</dd>
          </div>
          <div>
            <dt>
              <Files aria-hidden />
              Document grants
            </dt>
            <dd>{role.grants}</dd>
          </div>
        </dl>
        <div className="flex items-center gap-1 border-t pt-2">
          <button
            type="button"
            className="role-open mr-auto inline-flex items-center gap-2 min-h-10 font-semibold text-primary"
            aria-haspopup="dialog"
            aria-label={"Details for " + role.name}
            onClick={details}
          >
            Details <ArrowRight aria-hidden />
          </button>
          <Button
            size="icon"
            variant="ghost"
            title="Role ID"
            aria-label={"Role ID for " + role.name}
            aria-controls={panel}
            aria-expanded={expanded}
            onClick={() => setExpanded(!expanded)}
          >
            <span className="rounded border border-current/60 px-1 text-xs font-semibold">
              ID
            </span>
          </Button>
          {role.name !== "admin" && (
            <>
              <Button
                size="icon"
                variant="ghost"
                title="Rename role"
                aria-label={"Rename " + role.name}
                onClick={rename}
              >
                <Pencil aria-hidden />
              </Button>
              <Button
                size="icon"
                variant="ghost"
                className="text-danger hover:bg-danger/5 hover:text-danger"
                title="Delete role"
                aria-label={"Delete " + role.name}
                onClick={remove}
              >
                <Trash2 aria-hidden />
              </Button>
            </>
          )}
        </div>
        <div
          id={panel}
          hidden={!expanded}
          className="mt-2 rounded-md bg-raised p-3 wrap-anywhere"
        >
          {expanded && identifier(0, "Role ID", role.id).content}
        </div>
      </article>
    </FloatingCard>
  );
}

function LoadingRoles() {
  return (
    <BentoGrid role="status" className="roles-grid">
      <span className="sr-only">Loading roles</span>
      {[0, 1, 2].map((key) => (
        <FloatingCard key={key} aria-hidden className="grid gap-5 p-5">
          <div className="flex items-center gap-3">
            <div className="skeleton size-11 rounded-md" />
            <div className="skeleton h-4 w-2/5" />
          </div>
          <div className="skeleton h-16" />
          <div className="skeleton w-1/3 h-5" />
        </FloatingCard>
      ))}
    </BentoGrid>
  );
}

function deletionEffect({ name, members, grants }: Role) {
  const effect = `This permanently removes the role “${name}”.`;
  if (!members && !grants)
    return effect + " It has no members or document grants.";
  const assignments = [
    members && `${members} ${members === 1 ? "member" : "members"}`,
    grants && `${grants} document ${grants === 1 ? "grant" : "grants"}`,
  ].filter(Boolean);
  return effect + " First remove " + assignments.join(" and ") + ".";
}

export function Roles() {
  const [search, setSearch] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const term = search.trim().toLowerCase();
  const roles = useDirectory<Role>("/admin/roles");
  const [selected, select] = useState<Role>();
  const { open, dialog, notice } = useAction();
  const edit = (r?: Role) =>
    open({
      title: r ? "Rename role" : "Create role",
      label: r ? "Save name" : "Create role",
      field: "name",
      initial: r?.name,
      description: r
        ? "Only the name changes. Members and document grants stay the same."
        : "Create a role, then assign it from People and grant access from Documents.",
      path: r ? `/admin/roles/${r.id}` : "/admin/roles",
      method: r ? "PATCH" : "POST",
      success: r ? "Role renamed" : "Role created",
      conflict: "Choose a role name that isn’t already in use.",
    });
  const remove = (r: Role) =>
    open({
      title: "Delete role?",
      label: "Delete role",
      description: deletionEffect(r),
      method: "DELETE",
      path: `/admin/roles/${r.id}`,
      danger: true,
      success: "Role deleted",
      conflict:
        "Remove all members and document grants before deleting this role.",
    });
  return (
    <div className="roles-page">
      <PageHeader
        title="Roles"
        description="Select a role to review its members and document access."
        action={
          <Button onClick={() => edit()}>
            <Plus aria-hidden />
            Create role
          </Button>
        }
      />
      <div className="relative mb-5">
        <Search
          aria-hidden
          className="absolute left-3.5 top-3 size-5 text-muted pointer-events-none"
        />
        <Input
          ref={input}
          aria-label="Search roles"
          type="search"
          placeholder="Search by role name"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="pl-11 shadow-card"
        />
      </div>
      <Results query={roles} loading={<LoadingRoles />}>
        {(items) => {
          const matches = items.filter((r) =>
            r.name.toLowerCase().includes(term),
          );
          return matches.length ? (
            <BentoGrid className="roles-grid">
              {matches.map((r) => (
                <RoleCard
                  key={r.id}
                  role={r}
                  details={() => select(r)}
                  rename={() => edit(r)}
                  remove={() => remove(r)}
                />
              ))}
            </BentoGrid>
          ) : (
            <FloatingCard className="list-empty">
              <EmptyState
                icon={term ? SearchX : KeyRound}
                title={term ? "No matching roles" : "No roles yet"}
              >
                <p className="text-muted">
                  {term
                    ? "Try another role name or clear your search."
                    : "Create a role to group people with the same access."}
                </p>
                {term && (
                  <Button
                    variant="outline"
                    onClick={() => {
                      setSearch("");
                      input.current?.focus();
                    }}
                  >
                    Clear search
                  </Button>
                )}
              </EmptyState>
            </FloatingCard>
          );
        }}
      </Results>
      {selected && (
        <RoleDetails role={selected} close={() => select(undefined)} />
      )}
      {dialog}
      {notice}
    </div>
  );
}

function RoleDetails({ role, close }: { role: Role; close: () => void }) {
  const query = useReport<Schema["RoleDetails"]>(`/admin/roles/${role.id}`);
  return (
    <DialogPanel title="Role details" drawer="right" onDismiss={close}>
      <FloatingCard
        className="mb-6 p-4"
        data-reserved={role.name === "admin" || undefined}
      >
        <RoleIdentity role={role} heading="h3" />
      </FloatingCard>
      <Results
        query={query}
        loading={<Skeleton label="Loading role details" />}
      >
        {({ members, grants }) => (
          <div className="grid gap-6 wrap-anywhere">
            <section>
              <h3 className="flex items-center gap-2 mb-3">
                <Users aria-hidden /> Members ({members.length})
              </h3>
              {members.length ? (
                <ul className="role-rows">
                  {members.map((email) => (
                    <li key={email}>
                      <UserRound aria-hidden className="text-muted" />
                      {email}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="role-hint">
                  <Users aria-hidden />
                  No members yet. Assign this role from People.
                </p>
              )}
            </section>
            <section>
              <h3 className="flex items-center gap-2 mb-3">
                <Files aria-hidden /> Document grants ({grants.length})
              </h3>
              {grants.length ? (
                <ul className="role-rows">
                  {grants.map((g) => (
                    <li key={g.document_id}>
                      <FileText aria-hidden className="text-muted" />
                      <span>{g.name}</span>
                      <span className="ml-auto inline-flex items-center gap-1 rounded-full px-2 py-1 font-medium text-xs text-success bg-success/10">
                        <CircleCheck aria-hidden className="size-3.5" /> Read
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="role-hint">
                  <LockKeyhole aria-hidden />
                  No document grants. Grant read access from Documents.
                </p>
              )}
            </section>
          </div>
        )}
      </Results>
    </DialogPanel>
  );
}
