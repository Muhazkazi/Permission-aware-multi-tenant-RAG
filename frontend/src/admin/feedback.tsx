import { Bug, MessageSquareText, Lightbulb } from "lucide-react";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { PageHeader } from "../components/layout";
import { Button, Select } from "../components/ui";
import { adminRequest, cache, type Schema } from "../lib/session";
import { reasons } from "../feedback";
import { Time } from "./activity";
import {
  identifier,
  AdminTable,
  Results,
  size,
  Stepper,
  useReport,
} from "./shared";

const kinds = { answer: "Answer", product: "Product", bug: "Bug" };
const icons = { answer: MessageSquareText, product: Lightbulb, bug: Bug };
const votes = { up: "Helpful", down: "Not helpful" };
const statuses = { new: "New", reviewed: "Reviewed", resolved: "Resolved" };
const filters = [
  ["kind", "Type", kinds],
  ["status", "Status", statuses],
  ["vote", "Rating", votes],
  ["reason", "Reason", reasons],
] as const;

export function Feedback() {
  const [page, setPage] = useState(0);
  const [values, setValues] = useState<Record<string, string>>({});
  const params = new URLSearchParams({
    limit: String(size),
    offset: String(size * page),
  });
  for (const [field, value] of Object.entries(values))
    if (value) params.set(field, value);
  const report = useReport<Schema["FeedbackPage"]>(`/admin/feedback?${params}`);
  const update = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      adminRequest(`/admin/feedback/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status }),
      }),
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: ["admin"] });
    },
    onError: () => report.refetch(),
  });

  return (
    <>
      <PageHeader
        title="Feedback"
        description="Review answer ratings, product suggestions and bug reports from your company."
      />
      <div className="admin-filters grid grid-cols-2 @[720px]/admin:grid-cols-4 gap-3 mb-4">
        {filters.map(([key, label, options]) => (
          <label
            key={key}
            className="grid min-w-0 gap-1.5 text-xs font-semibold text-muted"
          >
            {label}
            <Select
              className="font-normal text-ink"
              value={values[key] ?? ""}
              onChange={(e) => {
                setPage(0);
                setValues({ ...values, [key]: e.target.value });
                update.reset();
              }}
              disabled={update.isPending}
            >
              <option value="">All</option>
              {Object.entries(options).map(([value, text]) => (
                <option key={value} value={value}>
                  {text}
                </option>
              ))}
            </Select>
          </label>
        ))}
      </div>
      {update.isError && (
        <p className="mb-4 text-danger" role="alert">
          We couldn’t update the status. Please try again.
        </p>
      )}
      <Results query={report}>
        {({ items, total }) => (
          <>
            <div className="flex justify-between items-center gap-3 mb-3 min-h-10">
              <h2>
                {total} {total === 1 ? "report" : "reports"}
              </h2>
              {Object.values(values).some(Boolean) && (
                <Button
                  variant="ghost"
                  disabled={update.isPending}
                  onClick={() => {
                    setPage(0);
                    setValues({});
                  }}
                >
                  Clear filters
                </Button>
              )}
            </div>
            <AdminTable
              head={["Received (UTC)", "Type", "Comment", "Status"]}
              shortLabels={{ "Received (UTC)": "Date (UTC)" }}
              rows={items.map((item) => {
                const Icon = icons[item.kind];
                const rating = item.vote
                  ? votes[item.vote] +
                    (item.reason ? " · " + reasons[item.reason] : "")
                  : "";
                return {
                  id: item.id,
                  expand: identifier(1, "Report ID", item.id),
                  cells: [
                    <Time value={item.created_at} />,
                    <span className="text-ink">
                      <span className="inline-flex items-center gap-2 font-semibold">
                        <Icon aria-hidden className="text-primary" />
                        {kinds[item.kind]}
                      </span>
                      {item.vote && (
                        <span className="block font-normal text-muted mt-1 text-xs">
                          {rating}
                        </span>
                      )}
                    </span>,
                    item.comment ? (
                      <p className="whitespace-pre-wrap">{item.comment}</p>
                    ) : (
                      <span className="text-muted">No comment</span>
                    ),
                    <Select
                      aria-label="Review status"
                      className="w-auto text-sm"
                      value={
                        update.isPending && update.variables.id === item.id
                          ? update.variables.status
                          : item.status
                      }
                      disabled={update.isPending}
                      onChange={(e) =>
                        update.mutate({ id: item.id, status: e.target.value })
                      }
                    >
                      {Object.entries(statuses).map(([key, label]) => (
                        <option key={key} value={key}>
                          {label}
                        </option>
                      ))}
                    </Select>,
                  ],
                };
              })}
              empty="No feedback here"
              help={
                page
                  ? "Check the previous page."
                  : Object.values(values).some(Boolean)
                    ? "Try clearing your filters."
                    : "Reports will appear here when someone sends feedback."
              }
            />
            <Stepper
              page={page}
              setPage={setPage}
              next={total > (page + 1) * size}
            />
          </>
        )}
      </Results>
    </>
  );
}
