import { useEffect, useId, useState, type ReactNode } from "react";
import {
  useMutation,
  useQuery,
  type UseQueryResult,
} from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  ChevronDown,
  CircleCheck,
  CircleMinus,
} from "lucide-react";
import {
  Button,
  DialogPanel,
  EmptyState,
  ErrorState,
  Field,
  FloatingCard,
  Skeleton,
  Toast,
} from "../components/ui";
import { adminRequest, ApiError, cache, type ReportPath } from "../lib/session";

import "./admin.css";

export const size = 10;

export function useReport<T>(path: ReportPath, enabled = true) {
  return useQuery({
    queryKey: ["admin", path],
    enabled,
    gcTime: 0,
    queryFn: ({ signal }) => adminRequest<T>(path, { signal }),
  });
}

// Pickers must include entries beyond the API's first page.
export function useDirectory<T>(path: "/admin/roles" | "/admin/documents") {
  return useQuery({
    queryKey: ["admin", path],
    gcTime: 0,
    queryFn: async ({ signal }) => {
      const items: T[] = [];
      for (;;) {
        const page = await adminRequest<T[]>(
          `${path}?limit=100&offset=${items.length}`,
          { signal },
        );
        items.push(...page);
        if (page.length < 100) return items;
      }
    },
  });
}

export function Results<T>({
  query,
  loading,
  children,
}: {
  query: UseQueryResult<T>;
  loading?: ReactNode;
  children: (data: T) => ReactNode;
}) {
  if (query.isError)
    return (
      <ErrorState
        message={
          query.error instanceof ApiError && query.error.status === 403
            ? "You no longer have administrator access."
            : "We couldn’t load these records."
        }
        retry={() => query.refetch()}
      />
    );
  if (query.isPending)
    return (
      loading ?? (
        <FloatingCard className="p-5">
          <Skeleton label="Loading records" />
        </FloatingCard>
      )
    );
  return children(query.data);
}

type AdminRow = {
  id: string;
  cells: ReactNode[];
  expand?: { column: number; prefix?: string; content: ReactNode };
};

// Use the IDs in the current response. Opening a row never fetches data.
export function identifier(column: number, title: string, id: string) {
  return {
    column,
    prefix: title + " for",
    content: (
      <p>
        <span className="admin-caption">{title}</span>
        <code className="text-xs">{id}</code>
      </p>
    ),
  };
}

function RecordRow({ row, labels }: { row: AdminRow; labels: string[] }) {
  const [open, setOpen] = useState(false);
  const panel = useId();
  const { cells, expand } = row;
  return (
    <tbody className="admin-record">
      <tr>
        {cells.map((cell, index) => (
          <td key={labels[index]}>
            <span aria-hidden className="admin-field">
              {labels[index]}
            </span>
            <div className="min-w-0">
              {expand?.column === index ? (
                <button
                  type="button"
                  className="admin-disclosure"
                  aria-expanded={open}
                  aria-controls={panel}
                  onClick={() => setOpen(!open)}
                >
                  {expand.prefix && (
                    <span className="sr-only">{expand.prefix} </span>
                  )}
                  {cell}
                  <ChevronDown aria-hidden />
                </button>
              ) : (
                cell
              )}
            </div>
          </td>
        ))}
      </tr>
      {expand && (
        <tr hidden={!open} id={panel} className="admin-expanded">
          <td colSpan={labels.length}>{open && expand.content}</td>
        </tr>
      )}
    </tbody>
  );
}

export function AdminTable({
  head,
  shortLabels = {},
  rows,
  empty,
  help,
}: {
  head: string[];
  shortLabels?: Record<string, string>;
  rows: AdminRow[];
  empty: string;
  help: string;
}) {
  if (!rows.length)
    return (
      <FloatingCard className="list-empty">
        <EmptyState title={empty}>
          <p className="text-muted">{help}</p>
        </EmptyState>
      </FloatingCard>
    );
  const labels = head.map((title) => shortLabels[title] ?? title);
  return (
    <div className="@container">
      <div className="admin-table">
        <table className="w-full">
          <thead>
            <tr>
              {head.map((h) => (
                <th key={h} scope="col">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          {rows.map((row) => (
            <RecordRow key={row.id} row={row} labels={labels} />
          ))}
        </table>
      </div>
    </div>
  );
}

export function AccountStatus({ active }: { active: boolean }) {
  const Icon = active ? CircleCheck : CircleMinus;
  return (
    <span
      className={
        "inline-flex items-center gap-1.5 rounded-full bg-current/8 px-2.5 py-1 text-xs font-semibold " +
        (active ? "text-success" : "text-muted")
      }
    >
      <Icon aria-hidden />
      {active ? "Active" : "Inactive"}
    </span>
  );
}

export function Stepper({
  page,
  setPage,
  next,
}: {
  page: number;
  setPage: (n: number) => void;
  next: boolean;
}) {
  if (!page && !next) return null;
  return (
    <nav
      aria-label="Pagination"
      className="flex items-center gap-3 justify-end mt-4"
    >
      <Button
        variant="outline"
        size="icon"
        aria-label="Previous page"
        disabled={!page}
        onClick={() => setPage(page - 1)}
      >
        <ArrowLeft />
      </Button>
      Page {page + 1}
      <Button
        variant="outline"
        size="icon"
        aria-label="Next page"
        disabled={!next}
        onClick={() => setPage(page + 1)}
      >
        <ArrowRight />
      </Button>
    </nav>
  );
}

type Task = {
  title: string;
  description: string;
  label: string;
  success: string;
  danger?: boolean;
  field?: "email" | "name";
  initial?: string;
  method: "PATCH" | "PUT" | "POST" | "DELETE";
  path: ReportPath;
  body?: object;
  conflict?: string;
};
export function useAction(placement: "floating" | "inline" = "floating") {
  const [task, open] = useState<Task>();
  const [message, show] = useState("");
  useEffect(() => {
    if (message) {
      const timer = setTimeout(() => show(""), 3800);
      return () => clearTimeout(timer);
    }
  }, [message]);
  return {
    open,
    dialogOpen: !!task,
    dialog: task && (
      <ActionForm
        task={task}
        close={(saved) => {
          open(undefined);
          if (saved) show(task.success);
        }}
      />
    ),
    notice: message && (
      <Toast inline={placement === "inline"} onClose={() => show("")}>
        {message}
      </Toast>
    ),
  };
}

function ActionForm({
  task,
  close,
}: {
  task: Task;
  close: (saved: boolean) => void;
}) {
  const [value, setValue] = useState(task.initial ?? "");
  const mutation = useMutation({
    mutationFn: () =>
      adminRequest(task.path, {
        method: task.method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(
          task.field ? { [task.field]: value.trim() } : task.body,
        ),
      }),
    onSuccess: async () => {
      await Promise.all(
        ["admin", "identity", "documents"].map((key) =>
          cache.invalidateQueries({ queryKey: [key] }),
        ),
      );
      close(true);
    },
  });
  const busy = mutation.isPending;
  const status = mutation.error instanceof ApiError ? mutation.error.status : 0;
  const email = task.field === "email";
  return (
    <DialogPanel title={task.title} busy={busy} onDismiss={() => close(false)}>
      <form
        className="stack admin-action"
        data-danger={task.danger || undefined}
        onSubmit={(e) => {
          e.preventDefault();
          if (!busy) mutation.mutate();
        }}
      >
        <p className="text-muted [overflow-wrap:anywhere]">
          {task.description}
        </p>
        {task.field && (
          <Field
            required
            label={email ? "Work email" : "Role name"}
            type={email ? "email" : "text"}
            maxLength={email ? 254 : 100}
            value={value}
            disabled={busy}
            onChange={(e) => {
              setValue(e.target.value);
              mutation.reset();
            }}
            hint={
              email
                ? undefined
                : "Use letters, numbers, spaces, hyphens or underscores. Names are saved in lowercase."
            }
          />
        )}
        {mutation.isError && (
          <p role="alert" className="text-danger">
            {status === 409
              ? (task.conflict ??
                "This change conflicts with an existing record.")
              : status === 422
                ? "Check the format and try again."
                : status === 403
                  ? "You don’t have permission to make this change."
                  : status === 429
                    ? "Too many attempts. Try again later."
                    : email
                      ? "Delivery wasn’t confirmed. Retry to send a new invitation."
                      : "We couldn’t save this change. Please retry."}
          </p>
        )}
        <div className="flex flex-wrap justify-end gap-2">
          <Button
            type="button"
            variant="outline"
            disabled={busy}
            onClick={() => close(false)}
          >
            Cancel
          </Button>
          <Button
            type="submit"
            disabled={
              busy ||
              (!!task.field && (!value.trim() || value.trim() === task.initial))
            }
            variant={task.danger ? "danger" : "default"}
          >
            {busy ? "Saving…" : task.label}
          </Button>
        </div>
      </form>
    </DialogPanel>
  );
}
