import { useState } from "react";
import {
  CircleCheck,
  Cpu,
  Download,
  FileSearch,
  ShieldCheck,
  ShieldX,
  TriangleAlert,
} from "lucide-react";
import { CompanyUsage, TokenUsage } from "./charts";
import { PageHeader } from "../components/layout";
import {
  Button,
  EmptyState,
  ErrorState,
  Field,
  Pagination,
  Select,
  Toast,
} from "../components/ui";
import { ApiError, downloadReport, type Schema } from "../lib/session";
import {
  AdminTable,
  identifier,
  Results,
  size,
  Stepper,
  useAction,
  useDirectory,
  useReport,
} from "./shared";

export function Time({ value }: { value: string }) {
  const date = new Date(value + "Z");
  return (
    <time
      dateTime={date.toISOString()}
      className="inline-flex flex-wrap items-baseline gap-x-2 tabular-nums text-[13px]"
    >
      {date.toLocaleDateString("en-GB", {
        day: "numeric",
        month: "short",
        year: "numeric",
        timeZone: "UTC",
      })}
      <span className="text-muted">{date.toISOString().slice(11, 19)}</span>
    </time>
  );
}

function Range({
  days,
  change,
  custom,
}: {
  days: string;
  change: (v: string) => void;
  custom?: boolean;
}) {
  return (
    <label className="grid gap-1.5 text-xs font-medium text-muted">
      Date range
      <Select
        aria-label="Date range"
        className="text-ink sm:w-44"
        value={days}
        onChange={(e) => change(e.target.value)}
      >
        {[7, 30, 90].map((d) => (
          <option key={d} value={d}>
            Last {d} days
          </option>
        ))}
        {custom && <option value="custom">Custom range</option>}
      </Select>
    </label>
  );
}

export function DocumentActivity() {
  const docs = useDirectory<Schema["AdminDocument"]>("/admin/documents");
  const names = new Set<string>();
  const duplicateNames = new Set<string>();
  for (const item of docs.data ?? []) {
    if (names.has(item.name)) duplicateNames.add(item.name);
    names.add(item.name);
  }
  const [doc, setDoc] = useState("");
  const [days, setDays] = useState("30");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [page, setPage] = useState(0);
  const [download, setDownload] = useState<
    "busy" | "failed" | "large" | "ok"
  >();
  const custom = days === "custom";
  const valid = !!doc && (!custom || (!!start && !!end && start <= end));
  const period = custom ? `start=${start}&end=${end}` : "days=" + days;
  const query = useReport<Schema["AuditEntry"][]>(
    `/audit/documents/${doc}?${period}&limit=${size + 1}&offset=${page * size}`,
    valid,
  );
  function reset() {
    setPage(0);
    setDownload(undefined);
  }
  async function save() {
    setDownload("busy");
    try {
      const blob = await downloadReport(
        `/audit/documents/${doc}/export.csv?${period}`,
      );
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "document-activity.csv";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
      setDownload("ok");
    } catch (e) {
      setDownload(
        e instanceof ApiError && e.status === 413 ? "large" : "failed",
      );
    }
  }
  return (
    <>
      <PageHeader
        title="Document activity"
        description="See who retrieved a document and the question they asked."
        action={
          <Button
            variant="outline"
            disabled={
              !valid ||
              !query.data?.length ||
              query.isError ||
              download === "busy"
            }
            onClick={save}
          >
            <Download />
            {download === "busy" ? "Preparing…" : "Export CSV"}
          </Button>
        }
      />
      <Results query={docs}>
        {(items) =>
          !items.length ? (
            <EmptyState title="No documents yet">
              Upload a document to start tracking retrievals.
            </EmptyState>
          ) : (
            <div className="stack">
              <fieldset
                disabled={download === "busy"}
                className="admin-filters grid sm:grid-cols-[1fr_auto] gap-3 min-w-0"
              >
                <label className="grid min-w-0 gap-1.5 text-xs font-medium text-muted">
                  Document
                  <Select
                    aria-label="Document"
                    className="text-ink"
                    value={doc}
                    onChange={(e) => {
                      setDoc(e.target.value);
                      reset();
                    }}
                  >
                    <option value="">Choose a document</option>
                    {items.map((d) => (
                      <option key={d.document_id} value={d.document_id}>
                        {d.name}
                        {duplicateNames.has(d.name)
                          ? " · " + d.document_id.slice(0, 8)
                          : ""}
                      </option>
                    ))}
                  </Select>
                </label>
                <Range
                  custom
                  days={days}
                  change={(v) => {
                    setDays(v);
                    reset();
                  }}
                />
              </fieldset>
              {custom && (
                <div className="grid min-[375px]:grid-cols-2 gap-3 max-w-lg">
                  <Field
                    type="date"
                    disabled={download === "busy"}
                    label="From (UTC)"
                    value={start}
                    max={end || undefined}
                    onChange={(e) => {
                      setStart(e.target.value);
                      reset();
                    }}
                  />
                  <Field
                    type="date"
                    disabled={download === "busy"}
                    label="Through (UTC)"
                    value={end}
                    min={start || undefined}
                    onChange={(e) => {
                      setEnd(e.target.value);
                      reset();
                    }}
                    error={
                      end && end < start
                        ? "Choose an end date on or after the start date."
                        : undefined
                    }
                  />
                </div>
              )}
              {download === "ok" && (
                <Toast onClose={() => setDownload(undefined)}>
                  CSV downloaded
                </Toast>
              )}
              {download === "failed" && (
                <ErrorState
                  message="We couldn’t export this report."
                  retry={save}
                />
              )}
              {download === "large" && (
                <p role="alert" className="text-danger">
                  Choose a shorter date range to export this report.
                </p>
              )}
              {!valid ? (
                <div className="floating-card list-empty">
                  <EmptyState
                    icon={FileSearch}
                    title={doc ? "Choose both dates" : "Select a document"}
                  >
                    <span className="text-muted">
                      {doc
                        ? "The start and end dates are included in the report."
                        : "Only retrievals for the selected document will appear here."}
                    </span>
                  </EmptyState>
                </div>
              ) : (
                <Results query={query}>
                  {(rows) => (
                    <>
                      <AdminTable
                        head={[
                          "Action",
                          "Time (UTC)",
                          "Person",
                          "Outcome",
                          "Query",
                        ]}
                        rows={rows.slice(0, size).map((r) => ({
                          id: r.request_id,
                          cells: [
                            <span className="event-title">
                              {actionName(r.action)}
                            </span>,
                            <Time value={r.timestamp} />,
                            r.person,
                            <span
                              className={
                                r.outcome === "success"
                                  ? "inline-flex items-center gap-1.5 text-success"
                                  : "text-muted"
                              }
                            >
                              {r.outcome === "success" && (
                                <CircleCheck aria-hidden />
                              )}
                              {actionName(r.outcome)}
                            </span>,
                            r.query_text ? "View query" : "Unavailable",
                          ],
                          expand: r.query_text
                            ? {
                                column: 4,
                                content: (
                                  <p className="border-l-2 border-primary pl-4 whitespace-pre-wrap">
                                    {r.query_text}
                                  </p>
                                ),
                              }
                            : undefined,
                        }))}
                        empty="No retrievals in this period"
                        help="Try a longer date range or choose another document."
                      />
                      <Stepper
                        page={page}
                        setPage={setPage}
                        next={rows.length > size}
                      />
                    </>
                  )}
                </Results>
              )}
            </div>
          )
        }
      </Results>
    </>
  );
}

export function actionName(code: string) {
  const labels: Record<string, string> = {
    "ai.external.allow": "Allowed external AI",
    "ai.external.block": "Blocked external AI",
    "quota.view": "Viewed company usage",
    "ai.usage.view": "Viewed AI usage",
    "login.success": "Signed in",
    "session.refresh": "Refreshed session",
    "session.logout": "Signed out",
    "user.list": "Viewed people",
    "role.list": "Viewed roles",
    "role.view": "Viewed role details",
    "role.create": "Created role",
    "role.rename": "Renamed role",
    "role.delete": "Deleted role",
    "document.list": "Viewed documents",
    "membership.assign": "Assigned role",
    "membership.remove": "Removed role",
    "user.deactivate": "Deactivated account",
    "user.reactivate": "Reactivated account",
    "invitation.issue": "Sent invitation",
    "invitation.accept": "Accepted invitation",
    "rag.query": "Ask",
    "retrieval.search": "Search",
    "login.denied": "Failed sign-in",
    "login.factor_denied": "Failed second factor",
    "company.admin_mfa.required": "Required admin two-factor authentication",
    "company.admin_mfa.optional": "Made admin two-factor optional",
    "audit.document_export": "Exported document activity",
  };
  const phrase = code.replace(/[._]/g, " ");
  return labels[code] ?? phrase.charAt(0).toUpperCase() + phrase.slice(1);
}

export function ActivityList({
  items,
}: {
  items: Schema["ManagementEvent"][];
}) {
  return (
    <AdminTable
      head={["Action", "Time (UTC)", "Person", "Target ID"]}
      empty="No matching activity"
      help="Change the action or date range to see other events."
      rows={items.map((r) => ({
        id: r.id,
        cells: [
          <span className="event-title">
            {actionName(r.action)}
            {r.self_grant_reason && (
              <span className="block text-muted text-xs mt-1">
                {r.self_grant_reason}
              </span>
            )}
          </span>,
          <Time value={r.created_at} />,
          r.actor,
          <span className="font-mono text-xs text-muted">{r.target}</span>,
        ],
        expand: {
          column: 3,
          prefix: "Event details for target",
          content: (
            <div className="flex flex-wrap gap-x-8 gap-y-3">
              <p>
                <span className="admin-caption">Event ID</span>
                <code className="text-xs">{r.id}</code>
              </p>
              <p>
                <span className="admin-caption">Action code</span>
                <code className="text-xs">{r.action}</code>
              </p>
            </div>
          ),
        },
      }))}
    />
  );
}

export function AdminActivity() {
  const [days, setDays] = useState("30");
  const [page, setPage] = useState(1);
  const [action, setAction] = useState("");
  const query = useReport<Schema["ActivityPage"]>(
    `/admin/activity?days=${days}&limit=${size}&offset=${(page - 1) * size}&action=${encodeURIComponent(action)}`,
  );
  return (
    <>
      <PageHeader
        title="Admin activity"
        description="Review account, permission and security events in your company."
      />
      <div className="admin-filters grid min-[375px]:grid-cols-2 sm:grid-cols-[1fr_auto] gap-3 mb-5">
        <label className="grid min-w-0 gap-1.5 text-xs font-medium text-muted">
          Action
          <Select
            aria-label="Filter by action"
            className="text-ink"
            value={action}
            onChange={(e) => {
              setAction(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All actions</option>
            {(query.data?.actions ?? (action ? [action] : [])).map((a) => (
              <option key={a} value={a}>
                {actionName(a)}
              </option>
            ))}
          </Select>
        </label>
        <Range
          days={days}
          change={(v) => {
            setDays(v);
            setPage(1);
          }}
        />
      </div>
      <Results query={query}>
        {(data) => (
          <div className="stack">
            <ActivityList items={data.items} />
            {data.total > size && (
              <Pagination
                page={page}
                pages={Math.ceil(data.total / size)}
                onChange={setPage}
              />
            )}
          </div>
        )}
      </Results>
    </>
  );
}

export function Security() {
  const quota = useReport<Schema["QuotaReport"]>("/admin/usage");
  const ai = useReport<Schema["AIReport"]>("/admin/ai");
  const [kind, setKind] = useState("all");
  const [page, setPage] = useState(1);
  const query = useReport<Schema["SecurityPage"]>(
    `/admin/security?kind=${kind}&limit=${size}&offset=${(page - 1) * size}`,
  );
  const { open, dialog, notice } = useAction("inline");
  return (
    <>
      <PageHeader
        title="Security"
        description="Manage sign-in and external AI access, and investigate security alerts."
      />
      <Results query={query}>
        {(data) => {
          const required = data.require_admin_mfa;
          return (
            <div className="stack">
              <div className="admin-policies">
                <section className="admin-policy floating-card">
                  <span className="admin-icon">
                    <ShieldCheck aria-hidden />
                  </span>
                  <div className="mr-auto">
                    <h2 className="text-base">Two-factor authentication</h2>
                    <p className="text-muted mt-1">
                      {required ? "Required" : "Optional"} for all
                      administrators
                    </p>
                  </div>
                  <Button
                    variant="outline"
                    className="w-full sm:w-auto"
                    onClick={() =>
                      open({
                        title: required
                          ? "Make two-factor optional?"
                          : "Require two-factor authentication?",
                        description: required
                          ? "Admins can sign in with just a password if they haven’t enrolled. Existing enrollments stay active."
                          : "This signs out every admin who signed in without a second factor, including you if you used only a password. Choose “Use two-factor authentication” at sign-in to enroll.",
                        method: "PATCH",
                        path: "/admin/security",
                        body: { require_admin_mfa: !required },
                        danger: required,
                        label: required
                          ? "Make optional"
                          : "Require for admins",
                        success: "Sign-in policy updated",
                      })
                    }
                  >
                    {required ? "Make optional" : "Require for admins"}
                  </Button>
                </section>
                <Results query={quota}>
                  {(q) => <CompanyUsage quota={q} />}
                </Results>
                <Results query={ai}>
                  {(usage) => {
                    const allowed = usage.allow_external_ai;
                    const label = allowed
                      ? "Block external AI"
                      : "Allow external AI";
                    return (
                      <section className="admin-policy floating-card">
                        <span className="admin-icon">
                          <Cpu aria-hidden />
                        </span>
                        <div className="min-w-0">
                          <h2 className="text-base">
                            External AI · {allowed ? "Allowed" : "Blocked"}
                          </h2>
                          <p className="text-muted mt-1">
                            All time · {usage.requests.toLocaleString()}{" "}
                            {usage.requests === 1 ? "question" : "questions"} ·{" "}
                            {usage.external_attempts.toLocaleString()} external{" "}
                            {usage.external_attempts === 1
                              ? "attempt"
                              : "attempts"}
                          </p>
                          <TokenUsage usage={usage} />
                        </div>
                        <Button
                          variant="outline"
                          className="w-full sm:w-auto"
                          onClick={() =>
                            open({
                              title: label + "?",
                              description: allowed
                                ? "Questions and documents will stay local. Answers will use the built-in passage selector."
                                : "When an external model is configured, this allows sending company questions and readable document excerpts to that provider.",
                              method: "PUT",
                              path: "/admin/ai",
                              body: { allow_external_ai: !allowed },
                              danger: !allowed,
                              label,
                              success: "External AI policy updated",
                            })
                          }
                        >
                          {label}
                        </Button>
                      </section>
                    );
                  }}
                </Results>
              </div>
              {notice}
              <div className="flex items-center justify-between flex-wrap gap-3 mt-2">
                <h2>
                  Alerts{" "}
                  <span className="rounded-full text-sm bg-raised px-2 py-1 tabular-nums">
                    {data.total.toLocaleString()}
                  </span>{" "}
                  <span className="text-muted text-sm font-normal ml-2">
                    Last 30 days
                  </span>
                </h2>
                <Select
                  aria-label="Filter alerts"
                  className="sm:w-52"
                  value={kind}
                  onChange={(e) => {
                    setKind(e.target.value);
                    setPage(1);
                  }}
                >
                  <option value="all">All alerts</option>
                  <option value="login">Failed sign-ins</option>
                  <option value="drop">Dropped results</option>
                </Select>
              </div>
              <AdminTable
                head={["Alert", "Time (UTC)", "Person", "Details"]}
                rows={data.items.map((r) => ({
                  id: r.id,
                  cells: [
                    <span className="event-title inline-flex gap-2 items-center">
                      {r.request_id ? (
                        <TriangleAlert aria-hidden className="text-warning" />
                      ) : (
                        <ShieldX aria-hidden className="text-danger" />
                      )}
                      {r.request_id ? "Dropped result" : actionName(r.reason)}
                    </span>,
                    <Time value={r.created_at} />,
                    r.person ?? "Unverified",
                    r.request_id ? actionName(r.reason) : "Sign-in blocked",
                  ],
                  expand: r.request_id
                    ? identifier(3, "Request ID", r.request_id)
                    : undefined,
                }))}
                empty="No alerts in this period"
                help="Failed sign-ins and dropped results appear here when detected."
              />
              {data.total > size && (
                <Pagination
                  page={page}
                  pages={Math.ceil(data.total / size)}
                  onChange={setPage}
                />
              )}
            </div>
          );
        }}
      </Results>
      {dialog}
    </>
  );
}
