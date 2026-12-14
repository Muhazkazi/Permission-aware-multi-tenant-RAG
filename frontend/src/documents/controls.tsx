import { useEffect, useId, useState } from "react";
import {
  CheckCircle2,
  CircleAlert,
  Clock,
  FileText,
  LoaderCircle,
} from "lucide-react";
import { Badge } from "../components/ui";
import { documentRequest, type Schema } from "../lib/session";

export type Level = Schema["Classification"];
export type Row = Schema["DocumentRow"];
export type Change = Schema["ProposedChange"];

export const labels = {
  confidential: "Confidential",
  internal: "Internal",
  public: "Public",
} as const;
export const levels = Object.keys(labels) as Level[];
export const descriptions = {
  confidential: "Only the owner and people granted access.",
  internal: "Anyone with a company role or a direct grant.",
  public: "Everyone in this company.",
};

export const statuses = {
  ready: "Ready",
  queued: "Queued",
  processing: "Processing",
  failed: "Failed",
  deleted: "Deleted",
};
export function DocumentIcon() {
  return (
    <span
      className="grid size-9 shrink-0 place-items-center rounded-md bg-primary/10 text-primary"
      aria-hidden
    >
      <FileText className="size-[19px]" />
    </span>
  );
}

export function Status({ status }: { status: Row["status"] }) {
  const Icon = {
    ready: CheckCircle2,
    queued: Clock,
    processing: LoaderCircle,
    failed: CircleAlert,
    deleted: CircleAlert,
  }[status];
  const color = {
    ready: "text-success",
    queued: "text-muted",
    processing: "text-primary",
    failed: "text-danger",
    deleted: "text-muted",
  }[status];
  return (
    <span
      className={
        "inline-flex items-center gap-1.5 text-xs font-semibold " + color
      }
    >
      <Icon
        aria-hidden
        className={status === "processing" ? "animate-spin" : ""}
      />
      {statuses[status]}
    </span>
  );
}

export function ClassificationChoices({
  value,
  onChange,
}: {
  value: Level;
  onChange: (value: Level) => void;
}) {
  const group = useId();
  return (
    <fieldset className="stack min-w-0 gap-2">
      <legend className="mb-2 font-semibold">Classification</legend>
      {levels.map((level) => (
        <label
          key={level}
          className="flex gap-3 items-start rounded-xl border bg-surface p-3 cursor-pointer hover:border-control has-checked:border-primary has-checked:bg-primary/5"
        >
          <input
            type="radio"
            name={group}
            className="mt-1 size-4 shrink-0 accent-primary"
            value={level}
            checked={level === value}
            onChange={() => onChange(level)}
          />
          <span>
            <Badge level={labels[level]} />
            <span className="block text-xs mt-1 text-muted">
              {descriptions[level]}
            </span>
          </span>
        </label>
      ))}
    </fieldset>
  );
}

export function dateLabel(date: string) {
  return new Date(
    date + (/[Z+]|-\d\d:\d\d$/.test(date) ? "" : "Z"),
  ).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function useDebounced(value: string) {
  const [term, setTerm] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setTerm(value), 250);
    return () => clearTimeout(timer);
  }, [value]);
  return term;
}

export function post<T>(
  path: `/documents/${string}`,
  body: object,
  signal: AbortSignal,
) {
  return documentRequest<T>(path, {
    method: "POST",
    signal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}
