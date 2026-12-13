import { useEffect, useState, type ReactNode } from "react";
import {
  useMutation,
  useQuery,
  type UseQueryResult,
} from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, CircleCheck, CircleMinus } from "lucide-react";
import {
  Button,
  DialogPanel,
  EmptyState,
  ErrorState,
  Field,
  Skeleton,
  Table,
  Toast,
} from "../components/ui";
import { adminRequest, ApiError, cache, type ReportPath } from "../lib/session";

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
  children,
}: {
  query: UseQueryResult<T>;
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
  if (query.isPending) return <Skeleton />;
  return children(query.data);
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
  rows: { id: string; cells: ReactNode[] }[];
  empty: string;
  help: string;
}) {
  if (!rows.length)
    return (
      <div className="bg-surface border rounded-card p-6">
        <EmptyState title={empty}>
          <p className="text-muted">{help}</p>
        </EmptyState>
      </div>
    );
  return (
    <div className="@container">
      <div className="rounded-card border bg-surface overflow-hidden">
        <Table className="block @[760px]:table">
          <thead className="hidden @[760px]:table-header-group">
            <tr>
              {head.map((h) => (
                <th key={h} scope="col" className="px-4 whitespace-nowrap">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="block @[760px]:table-row-group">
            {rows.map(({ id, cells }) => (
              <tr
                key={id}
                className="block p-4 last:border-none @[760px]:table-row"
              >
                {cells.map((cell, i) => (
                  <td
                    key={head[i]}
                    className="grid grid-cols-[88px_minmax(0,1fr)] items-center gap-2 py-1 px-0 [overflow-wrap:anywhere] @[760px]:table-cell @[760px]:px-4 @[760px]:py-4"
                  >
                    <span className="text-xs text-muted shrink-0 leading-5 @[760px]:hidden">
                      {shortLabels[head[i]] ?? head[i]}
                    </span>
                    <div className="min-w-0">{cell}</div>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </Table>
      </div>
    </div>
  );
}

export function AccountStatus({ active }: { active: boolean }) {
  const Icon = active ? CircleCheck : CircleMinus;
  return (
    <span
      className={
        "inline-flex items-center gap-2 " +
        (active ? "text-success" : "text-muted")
      }
    >
      <Icon />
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
export function useAction() {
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
    feedback: (
      <>
        {task && (
          <ActionForm
            task={task}
            close={(saved) => {
              open(undefined);
              if (saved) show(task.success);
            }}
          />
        )}
        {message && <Toast onClose={() => show("")}>{message}</Toast>}
      </>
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
        className="stack"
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
            className={
              task.danger ? "bg-danger text-on-primary hover:bg-danger/90" : ""
            }
          >
            {busy ? "Saving…" : task.label}
          </Button>
        </div>
      </form>
    </DialogPanel>
  );
}
