import {
  ArrowRight,
  ChevronDown,
  CircleCheck,
  CircleDot,
  Eye,
  Inbox,
  LoaderCircle,
  Bug,
  MessageSquareText,
  Lightbulb,
} from "lucide-react";
import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { PageHeader } from "../components/layout";
import {
  Button,
  DialogPanel,
  EmptyState,
  FloatingCard,
  Select,
} from "../components/ui";
import { adminRequest, cache, type Schema } from "../lib/session";
import { reasons } from "../feedback";
import { Time } from "./activity";
import { identifier, Results, size, Stepper, useReport } from "./shared";

import "./feedback.css";

const kinds = { answer: "Answer", product: "Product", bug: "Bug" };
const icons = { answer: MessageSquareText, product: Lightbulb, bug: Bug };
const votes = { up: "Helpful", down: "Not helpful" };
const statuses = { new: "New", reviewed: "Reviewed", resolved: "Resolved" };
const filters = [
  ["kind", "Category", kinds],
  ["status", "Status", statuses],
  ["vote", "Rating", votes],
  ["reason", "Reason", reasons],
] as const;

type Report = Schema["FeedbackItem"];
const titles = {
  answer: "Answer rating",
  product: "Product feedback",
  bug: "Bug report",
};
const statusIcons = { new: CircleDot, reviewed: Eye, resolved: CircleCheck };

function ReportHeading({ item }: { item: Report }) {
  const Icon = icons[item.kind];
  return (
    <>
      <span className="feedback-symbol" data-kind={item.kind}>
        <Icon className="size-5" aria-hidden />
      </span>
      <div className="feedback-heading">
        <h3>{titles[item.kind]}</h3>
        {item.vote && (
          <p className="text-muted text-xs mt-0.5">
            {votes[item.vote]}
            {item.reason && " · " + reasons[item.reason]}
          </p>
        )}
      </div>
    </>
  );
}

function Received({ time }: { time: string }) {
  return (
    <div className="feedback-received text-muted">
      <Time value={time} /> UTC
    </div>
  );
}

function CommentPreview({ comment }: { comment: string | null }) {
  const [expanded, setExpanded] = useState(false);
  const id = useId();
  if (!comment)
    return <p className="feedback-preview text-muted">No comment</p>;
  // Avoid a fragment of the next paragraph or word at the cutoff.
  const characters = Array.from(comment.split("\n", 3).join("\n"));
  const excerpt = characters.slice(0, 180).join("");
  let preview = excerpt;
  if (characters.length > 180) {
    const paragraph = excerpt.replace(/\n[^\n]{0,24}$/u, "").trimEnd();
    if (paragraph && paragraph !== excerpt) preview = paragraph;
    else if (!/\s/u.test(characters[180]))
      preview = excerpt.replace(/\s\S+$/u, "").trimEnd() || excerpt;
  }
  return (
    <div className="feedback-preview">
      <p className="wrap-anywhere whitespace-pre-wrap" id={id}>
        {expanded || preview === comment ? comment : preview.trimEnd() + "…"}
      </p>
      {preview !== comment && (
        <button
          type="button"
          className="link min-h-11 text-sm"
          aria-controls={id}
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? "Show less" : "Expand"}
        </button>
      )}
    </div>
  );
}

function ReportCard({
  item,
  status,
  busy,
  change,
}: {
  item: Report;
  status: string;
  busy: boolean;
  change: (status: string) => void;
}) {
  const [showId, setShowId] = useState(false);
  const [open, setOpen] = useState(false);
  const panel = useId();
  const StatusIcon = statusIcons[item.status];
  return (
    <FloatingCard asChild className="feedback-item">
      <article data-status={item.status} aria-label={titles[item.kind]}>
        <ReportHeading item={item} />
        <Received time={item.created_at} />
        <CommentPreview comment={item.comment} />
        <div className="feedback-state" data-state={status}>
          <Select
            aria-label="Review status"
            value={status}
            disabled={busy}
            onChange={(e) => change(e.target.value)}
          >
            {Object.entries(statuses).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </Select>
          {busy && status !== item.status ? (
            <LoaderCircle className="motion-safe:animate-spin" aria-hidden />
          ) : (
            <StatusIcon aria-hidden />
          )}
          <ChevronDown aria-hidden />
        </div>
        <div className="feedback-actions flex items-center gap-1">
          <Button
            variant="ghost"
            size="icon"
            title="Report ID"
            aria-label={"Report ID for " + kinds[item.kind]}
            aria-expanded={showId}
            aria-controls={panel}
            onClick={() => setShowId(!showId)}
          >
            <span className="rounded border border-current/60 px-1 text-xs font-semibold">
              ID
            </span>
          </Button>
          <Button
            variant="link"
            className="p-1 text-[13px]"
            aria-haspopup="dialog"
            onClick={() => setOpen(true)}
          >
            Details <ArrowRight aria-hidden />
          </Button>
        </div>
        <div
          id={panel}
          hidden={!showId}
          className="col-span-full bg-raised p-3 rounded-md wrap-anywhere"
        >
          {showId && identifier(1, "Report ID", item.id).content}
        </div>
        {open && (
          <DialogPanel
            title="Feedback details"
            drawer="right"
            onDismiss={() => setOpen(false)}
          >
            <div className="grid gap-5">
              <div className="flex gap-3 items-center">
                <ReportHeading item={item} />
                <span
                  className="feedback-badge ml-auto"
                  data-state={item.status}
                >
                  <StatusIcon aria-hidden />
                  {statuses[item.status]}
                </span>
              </div>
              <FloatingCard className="p-4">
                <h3 className="text-sm mb-2">Comment</h3>
                <p className="whitespace-pre-wrap wrap-anywhere leading-relaxed">
                  {item.comment || "No comment"}
                </p>
              </FloatingCard>
              <div className="border-t pt-4">
                <h3 className="text-sm mb-1">Received</h3>
                <Received time={item.created_at} />
              </div>
              <div className="wrap-anywhere">
                {identifier(1, "Report ID", item.id).content}
              </div>
            </div>
          </DialogPanel>
        )}
      </article>
    </FloatingCard>
  );
}

function LoadingFeedback() {
  return (
    <div role="status" className="grid gap-3">
      <span className="sr-only">Loading feedback</span>
      <div className="skeleton h-5 w-24 my-3" aria-hidden />
      {[0, 1, 2].map((index) => (
        <FloatingCard
          key={index}
          aria-hidden
          className="flex gap-3 items-start p-5"
        >
          <div className="skeleton size-10 shrink-0" />
          <div className="grid gap-3 flex-1">
            <div className="skeleton w-1/3 h-4" />
            <div className="skeleton w-4/5 h-3" />
          </div>
          <div className="skeleton w-20 h-8 rounded-full" />
        </FloatingCard>
      ))}
    </div>
  );
}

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
    <div className="feedback-inbox">
      <PageHeader
        title="Feedback"
        description="Read feedback from your company and update each report’s status."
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
      <Results query={report} loading={<LoadingFeedback />}>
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
            {items.length ? (
              <div className="grid gap-3">
                {items.map((item) => (
                  <ReportCard
                    key={item.id}
                    item={item}
                    status={
                      update.isPending && update.variables.id === item.id
                        ? update.variables.status
                        : item.status
                    }
                    busy={update.isPending}
                    change={(status) => update.mutate({ id: item.id, status })}
                  />
                ))}
              </div>
            ) : (
              <FloatingCard className="list-empty">
                <EmptyState icon={Inbox} title="No feedback yet">
                  <p className="text-muted">
                    {page
                      ? "Check the previous page."
                      : Object.values(values).some(Boolean)
                        ? "Try clearing your filters."
                        : "Reports will appear here when someone sends feedback."}
                  </p>
                </EmptyState>
              </FloatingCard>
            )}
            <Stepper
              page={page}
              setPage={setPage}
              next={total > (page + 1) * size}
            />
          </>
        )}
      </Results>
    </div>
  );
}
