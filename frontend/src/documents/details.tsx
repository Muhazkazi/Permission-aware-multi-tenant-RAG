import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  EyeOff,
  ShieldCheck,
  Pencil,
  Plus,
  Trash2,
  UserRound,
  Users,
  X,
} from "lucide-react";
import {
  Badge,
  Button,
  DialogPanel,
  ErrorState,
  Field,
  Input,
  Select,
  Skeleton,
} from "../components/ui";
import { documentRequest, type Schema } from "../lib/session";
import {
  dateLabel,
  DocumentIcon,
  descriptions,
  labels,
  levels,
  type Level,
  post,
  type Row,
  Status,
  useDebounced,
} from "./controls";
import { ConfirmChange, type Proposal } from "./confirm";

type Grants = Schema["GrantView"];
type Kind = Schema["RecipientSearch"]["kind"];
type Propose = (proposal: Proposal) => void;

function Picker({ grants, propose }: { grants: Grants; propose: Propose }) {
  const [kind, setKind] = useState<Kind>("users");
  const [search, setSearch] = useState("");
  const term = useDebounced(search);
  const recipients = useQuery({
    queryKey: ["recipients", grants.document_id, kind, term],
    gcTime: 0,
    queryFn: ({ signal }) =>
      post<Schema["Recipient"][]>(
        `/documents/${grants.document_id}/recipients`,
        { kind, search: term },
        signal,
      ),
  });
  const available = recipients.data?.filter(
    (item) => !grants[kind].some((grant) => grant.id === item.id),
  );
  return (
    <div className="stack gap-2">
      <div className="flex gap-2 max-[370px]:flex-col">
        <Select
          aria-label="Recipient type"
          className="w-24 shrink-0 max-[370px]:w-full"
          value={kind}
          onChange={(e) => {
            setKind(e.target.value as Kind);
            setSearch("");
          }}
        >
          <option value="users">Users</option>
          <option value="roles">Roles</option>
        </Select>
        <Input
          type="search"
          aria-label="Find recipient"
          placeholder={kind === "users" ? "Search by email" : "Search roles"}
          maxLength={255}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>
      {recipients.isError ? (
        <ErrorState
          message="We couldn’t load recipients."
          retry={() => recipients.refetch()}
        />
      ) : !available || search !== term ? (
        <Skeleton label="Loading recipients" />
      ) : !available.length ? (
        <p className="text-muted py-2">No matches. Try a different search.</p>
      ) : (
        <div className="max-h-48 overflow-y-auto border rounded-md bg-bg p-1">
          {available.map((item) => (
            <Button
              key={item.id}
              variant="ghost"
              className="w-full text-ink justify-between text-left px-2 font-normal"
              aria-label={"Add " + item.label}
              onClick={() =>
                propose({
                  action: "Grant access",
                  description:
                    "Give " +
                    (kind === "roles" ? "the role " : "") +
                    item.label +
                    " read access to this document?",
                  change: { kind, value: item.id, revoke: false },
                })
              }
            >
              <span className="wrap-anywhere">{item.label}</span>
              <Plus />
            </Button>
          ))}
        </div>
      )}
    </div>
  );
}

function Access({ grants, propose }: { grants: Grants; propose: Propose }) {
  const [picker, setPicker] = useState(false);
  return (
    <section
      className="floating-card stack gap-3 p-4"
      aria-label="Document access"
    >
      <div className="flex flex-wrap justify-between items-center gap-2">
        <h3 className="flex items-center gap-2">
          <ShieldCheck aria-hidden className="size-5 text-primary" />
          Who has access
        </h3>
        <Button
          variant="outline"
          className="shrink-0 px-2.5 text-xs"
          onClick={() => setPicker(!picker)}
          aria-expanded={picker}
        >
          {picker ? (
            "Cancel"
          ) : (
            <>
              <Plus />
              Add access
            </>
          )}
        </Button>
      </div>
      <p className="text-muted">{descriptions[grants.classification]}</p>
      {picker && (
        <Picker
          grants={grants}
          propose={(p) => {
            setPicker(false);
            propose(p);
          }}
        />
      )}
      {!grants.users.length && !grants.roles.length && (
        <p className="border-t pt-3 text-muted text-xs">
          No additional users or roles.
        </p>
      )}
      {(["users", "roles"] as const).map((kind) =>
        grants[kind].map((item) => (
          <div
            key={kind + item.id}
            className="flex items-center gap-3 border-t pt-3"
          >
            <span
              aria-hidden
              className="grid size-9 shrink-0 place-items-center rounded-full bg-primary/10 text-primary"
            >
              {kind === "users" ? <UserRound /> : <Users />}
            </span>
            <span className="mr-auto wrap-anywhere">
              {item.label}
              <span className="block text-xs text-muted">
                {kind === "users" ? "User" : "Role"}
              </span>
            </span>
            <Button
              variant="ghost"
              size="icon"
              className="hover:text-danger hover:bg-danger/5"
              aria-label={"Remove " + item.label}
              onClick={() =>
                propose({
                  action: "Remove grant",
                  description:
                    "Remove the read grant for " +
                    (kind === "roles" ? "the role " : "") +
                    item.label +
                    "?",
                  change: { kind, value: item.id, revoke: true },
                })
              }
            >
              <X />
            </Button>
          </div>
        )),
      )}
      {grants.pending_approvals.map((item) => {
        const summary =
          item.kind === "classification"
            ? "change classification to " + item.label
            : "grant access to " +
              (item.kind === "roles" ? "the role " : "") +
              item.label;
        return (
          <div className="border-t pt-3 stack gap-2" key={item.id}>
            <h3 className="text-warning">Pending approval</h3>
            <p className="wrap-anywhere">
              {item.requester} requested to {summary}.
            </p>
            {item.can_approve && (
              <Button
                variant="outline"
                onClick={() =>
                  propose({
                    action: "Approve request",
                    description: "Approve the request to " + summary + "?",
                    change: { kind: "approval", value: item.id, revoke: false },
                  })
                }
              >
                Review request
              </Button>
            )}
          </div>
        );
      })}
    </section>
  );
}

export function DocumentDetails({ row }: { row: Row }) {
  return (
    <div className="stack gap-4">
      <div className="floating-card p-4">
        <h3 className="flex items-center gap-3 wrap-anywhere border-b pb-3 mb-4">
          <DocumentIcon />
          {row.name}
        </h3>
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2.5 items-center text-right [&_dt]:text-left">
          <dt className="text-muted">Owner</dt>
          <dd className="wrap-anywhere">{row.owner}</dd>
          <dt className="text-muted">Classification</dt>
          <dd>
            <Badge level={labels[row.classification]} />
          </dd>
          <dt className="text-muted">Status</dt>
          <dd>
            <Status status={row.status} />
          </dd>
          <dt className="text-muted">Updated</dt>
          <dd>{dateLabel(row.updated_at)}</dd>
          <dt className="text-muted">Created</dt>
          <dd>{dateLabel(row.created_at)}</dd>
        </dl>
      </div>
      {!row.can_read && row.status === "ready" && (
        <p className="flex items-start gap-2 rounded-md border border-warning/30 bg-warning/5 p-3 text-warning">
          <EyeOff aria-hidden className="mt-0.5" />
          Metadata only. You can manage this document but cannot read its
          contents.
        </p>
      )}
      {!row.can_manage && (
        <section
          className="floating-card p-4 stack gap-3"
          aria-label="Document access"
        >
          <h3 className="flex items-center gap-2">
            <ShieldCheck aria-hidden className="size-5 text-primary" />
            Who has access
          </h3>
          <p className="text-muted">{descriptions[row.classification]}</p>
        </section>
      )}
      {row.status === "failed" && (
        <p className="text-danger">
          Processing failed. Upload a file with readable text to try again.
        </p>
      )}
    </div>
  );
}

export function DocumentDrawer({
  row,
  close,
  changed,
}: {
  row: Row;
  close: () => void;
  changed: (message: string) => void;
}) {
  const path = `/documents/${row.document_id}` as const;
  const [name, setName] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [notice, setNotice] = useState("");
  const [proposal, setProposal] = useState<Proposal>();
  const query = useQuery({
    queryKey: ["grants", row.document_id],
    enabled: row.can_manage,
    gcTime: 0,
    queryFn: ({ signal }) =>
      documentRequest<Grants>(`${path}/grants`, { signal }),
  });
  const grants = query.data;
  async function rename() {
    if (!name?.trim() || busy) return;
    setBusy(true);
    setError(false);
    try {
      await documentRequest(path, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name.trim() }),
      });
      setName(undefined);
      setNotice("Document renamed.");
      changed("Document renamed.");
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  function saved(message: string) {
    setProposal(undefined);
    if (proposal?.change.kind === "delete") close();
    else {
      setNotice(message);
      void query.refetch();
    }
    changed(message);
  }

  return (
    <DialogPanel
      title="Document details"
      drawer="right"
      onDismiss={close}
      busy={busy}
    >
      <div className="documents-drawer stack gap-4">
        <DocumentDetails row={row} />
        {notice && (
          <p role="status" className="text-success font-medium">
            {notice}
          </p>
        )}
        {row.can_manage &&
          (query.isError ? (
            <ErrorState
              message="We couldn’t load access settings."
              retry={() => query.refetch()}
            />
          ) : !grants ? (
            <div className="floating-card p-4">
              <Skeleton label="Loading access settings" />
            </div>
          ) : (
            <>
              {grants.sync_pending && (
                <ErrorState
                  message="Search index sync is pending."
                  retry={() => query.refetch()}
                />
              )}
              {name !== undefined ? (
                <form
                  className="stack gap-3"
                  onSubmit={(e) => {
                    e.preventDefault();
                    void rename();
                  }}
                >
                  <Field
                    label="Document name"
                    autoFocus
                    maxLength={255}
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                  />
                  {error && (
                    <ErrorState
                      message="We couldn’t rename this document."
                      retry={rename}
                    />
                  )}
                  <div className="flex gap-2 justify-end">
                    <Button
                      type="button"
                      variant="outline"
                      disabled={busy}
                      onClick={() => setName(undefined)}
                    >
                      Cancel
                    </Button>
                    <Button
                      disabled={
                        busy || !name.trim() || name.trim() === row.name
                      }
                    >
                      Save name
                    </Button>
                  </div>
                </form>
              ) : (
                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="outline"
                    onClick={() => {
                      setName(row.name);
                      setError(false);
                    }}
                  >
                    <Pencil />
                    Rename
                  </Button>
                  <Select
                    className="flex-1 min-w-48 text-sm"
                    aria-label="Change classification"
                    value=""
                    onChange={(e) => {
                      const level = e.target.value as Level;
                      setProposal({
                        action: "Change classification",
                        description:
                          "Change to " +
                          labels[level] +
                          "? " +
                          descriptions[level],
                        change: {
                          kind: "classification",
                          value: level,
                          revoke: false,
                        },
                      });
                    }}
                  >
                    <option value="" disabled>
                      Change classification
                    </option>
                    {levels
                      .filter((level) => level !== grants.classification)
                      .map((level) => (
                        <option key={level} value={level}>
                          {labels[level]}
                        </option>
                      ))}
                  </Select>
                </div>
              )}
              <Access grants={grants} propose={setProposal} />
              <hr />
              <Button
                className="self-start border-danger/80 text-danger hover:text-danger hover:bg-danger/5"
                variant="outline"
                onClick={() =>
                  setProposal({
                    action: "Delete document",
                    description:
                      "Delete “" +
                      row.name +
                      "”? It will stop appearing in Ask immediately. The file and indexed content will be removed. This cannot be undone.",
                    change: { kind: "delete", value: "", revoke: false },
                  })
                }
              >
                <Trash2 />
                Delete document
              </Button>
              {proposal && (
                <ConfirmChange
                  row={row}
                  proposal={proposal}
                  saved={saved}
                  cancel={() => {
                    setProposal(undefined);
                    void query.refetch();
                  }}
                />
              )}
            </>
          ))}
      </div>
    </DialogPanel>
  );
}
