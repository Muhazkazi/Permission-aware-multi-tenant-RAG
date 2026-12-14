import { ChartNoAxesColumn, Gauge } from "lucide-react";
import { FloatingCard } from "../components/ui";
import type { Schema } from "../lib/session";

// Each bar has an adjacent label and exact values. SVG geometry keeps the
// proportions data-driven without inline styles or CSP exceptions.
function Bar({ value, total }: { value: number; total: number }) {
  const ratio = total > 0 ? Math.min(1, Math.max(0, value / total)) : 0;
  return (
    <svg
      aria-hidden
      className="block h-2 w-full rounded-full bg-line text-primary"
    >
      <rect
        width={ratio * 100 + "%"}
        height="100%"
        rx="4"
        fill="currentColor"
      />
    </svg>
  );
}

export function RecentActions({ actions }: { actions: string[] }) {
  const counts = new Map<string, number>();
  for (const label of actions) counts.set(label, (counts.get(label) ?? 0) + 1);

  return (
    <FloatingCard
      asChild
      className="admin-chart flex flex-col gap-5 p-5 sm:p-6"
    >
      <section aria-label="Action breakdown">
        <div className="flex flex-wrap gap-2 items-center justify-between">
          <h2 className="flex items-center gap-2 text-base">
            <ChartNoAxesColumn aria-hidden className="size-5 text-primary" />
            Action breakdown
          </h2>
          <p className="text-xs text-muted">
            {actions.length === 1
              ? "Latest event"
              : `Latest ${actions.length} events`}
          </p>
        </div>
        <ul className="flex flex-1 flex-col justify-evenly gap-3">
          {Array.from(counts)
            .sort((a, b) => b[1] - a[1])
            .map(([label, count]) => (
              <li
                key={label}
                className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 gap-y-2"
              >
                <span className="wrap-anywhere">{label}</span>
                <span className="font-semibold tabular-nums">{count}</span>
                <div className="col-span-full" aria-hidden>
                  <Bar value={count} total={actions.length} />
                </div>
              </li>
            ))}
        </ul>
      </section>
    </FloatingCard>
  );
}

export function CompanyUsage({ quota: q }: { quota: Schema["QuotaReport"] }) {
  const metrics = [
    ["Storage (bytes)", q.used_bytes + q.reserved_bytes, q.storage_limit],
    ["Documents", q.documents, q.document_limit],
    ["Uploads in progress", q.active_uploads, q.upload_slots],
    ["Uploads today", q.uploads_today, q.upload_limit],
    ["Queries today", q.queries_today, q.query_limit],
  ] as const;
  return (
    <FloatingCard asChild className="admin-usage stack p-5 sm:p-6">
      <section aria-label="Company usage">
        <h2 className="flex items-center gap-2 text-base">
          <Gauge aria-hidden className="size-5 text-primary" />
          Company usage
        </h2>
        <ul className="flex flex-1 flex-col justify-between gap-4">
          {metrics.map(([label, used, limit]) => (
            <li
              key={label}
              className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1.5"
            >
              <span>{label}</span>
              <span className="text-muted tabular-nums text-xs wrap-anywhere">
                <span className="text-ink font-semibold">
                  {used.toLocaleString()}
                </span>{" "}
                of {limit.toLocaleString()}
              </span>
              <Bar value={used} total={limit} />
            </li>
          ))}
        </ul>
        <p className="border-t pt-3 text-xs text-muted leading-5">
          Daily limits reset at midnight UTC. Storage includes{" "}
          {q.reserved_bytes.toLocaleString()} bytes reserved for uploads
          awaiting processing.
        </p>
      </section>
    </FloatingCard>
  );
}

export function TokenUsage({ usage }: { usage: Schema["AIReport"] }) {
  const input = usage.prompt_tokens;
  const output = usage.completion_tokens;
  const total = input + output;
  return (
    <div className="mt-3 text-xs text-muted tabular-nums">
      <div className="flex flex-wrap justify-between gap-x-3 gap-y-1">
        <span>
          {input.toLocaleString()} input {input === 1 ? "token" : "tokens"}
        </span>
        <span>
          {output.toLocaleString()} output {output === 1 ? "token" : "tokens"}
        </span>
      </div>
      {total > 0 && (
        <svg className="mt-1.5 h-2 w-full rounded-full bg-success" aria-hidden>
          <rect
            width={(input / total) * 100 + "%"}
            height="100%"
            fill="currentColor"
            className="text-primary"
          />
          {input > 0 && output > 0 && (
            <line
              x1={(input / total) * 100 + "%"}
              x2={(input / total) * 100 + "%"}
              y2="100%"
              stroke="var(--surface)"
              strokeWidth="2"
            />
          )}
        </svg>
      )}
      {usage.estimated_requests > 0 && (
        <p className="mt-1.5">Includes estimates</p>
      )}
    </div>
  );
}
