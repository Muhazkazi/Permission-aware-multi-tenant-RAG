import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Button,
  DialogPanel,
  ErrorState,
  Field,
  Skeleton,
} from "../components/ui";
import { ApiError, documentRequest, type Schema } from "../lib/session";
import { type Change, type Row, post } from "./controls";

type Impact = Schema["AccessImpact"];
export type Proposal = { change: Change; description: string; action: string };

function people(n: number) {
  return n === 1 ? "1 person" : n + " people";
}

export function ImpactSummary({
  impact,
}: {
  impact: Pick<Impact, "gained" | "lost">;
}) {
  return (
    <div className="font-medium">
      {impact.gained > 0 && <p>{people(impact.gained)} will gain access.</p>}
      {impact.lost > 0 && <p>{people(impact.lost)} will lose access.</p>}
      {!impact.gained && !impact.lost && (
        <p>No one will gain or lose access.</p>
      )}
    </div>
  );
}

async function apply(
  id: string,
  change: Change,
  impact: Impact,
  reason: string,
) {
  const { kind, value, revoke } = change;
  const path = `/documents/${id}` as const;
  const headers = {
    "X-Access-Version": impact.version,
    "Content-Type": "application/json",
  };
  if (kind === "delete") {
    await documentRequest<Schema["LifecycleView"]>(path, {
      method: "DELETE",
      headers,
    });
    return "Document deleted.";
  }
  const options = {
    confirm: true,
    request_approval: impact.requirement === "approval",
    reason: reason.trim() || undefined,
  };
  let result: Schema["ChangeResult"];
  if (kind === "approval") {
    result = await documentRequest(
      `/admin/documents/${id}/approvals/${value}/approve`,
      {
        method: "POST",
        headers,
        body: JSON.stringify({ confirm: true }),
      },
    );
  } else if (kind === "classification") {
    result = await documentRequest(`${path}/classification`, {
      method: "PATCH",
      headers,
      body: JSON.stringify({ ...options, classification: value }),
    });
  } else {
    result = await documentRequest(`${path}/grants/${kind}/${value}`, {
      method: revoke ? "DELETE" : "PUT",
      headers,
      body: revoke ? undefined : JSON.stringify(options),
    });
  }
  if (result.approval_id) return "Approval requested. Access has not changed.";
  return result.sync_pending
    ? "Access saved. Search index sync is pending."
    : "Access updated.";
}

export function ConfirmChange({
  row,
  proposal,
  cancel,
  saved,
}: {
  row: Row;
  proposal: Proposal;
  cancel: () => void;
  saved: (message: string) => void;
}) {
  const { change, description, action } = proposal;
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [stale, setStale] = useState(false);
  const preview = useQuery({
    queryKey: ["impact", row.document_id, change],
    gcTime: 0,
    refetchOnWindowFocus: false,
    queryFn: ({ signal }) =>
      post<Impact>(`/documents/${row.document_id}/impact`, change, signal),
  });
  const impact = preview.data;
  const approval = impact?.requirement === "approval";
  const needsReason = impact?.requirement === "reason";

  async function confirm() {
    if (!impact || busy || stale) return;
    setBusy(true);
    setError("");
    try {
      saved(await apply(row.document_id, change, impact, reason));
    } catch (e) {
      if (e instanceof ApiError && [403, 404, 409].includes(e.status))
        setStale(true);
      else setError("We couldn’t save the change.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <DialogPanel title={action} onDismiss={cancel} busy={busy}>
      <div className="stack">
        <p className="wrap-anywhere">{description}</p>
        {stale ? (
          <p role="alert" className="text-danger">
            Access has changed. Close this dialog and review the latest details.
          </p>
        ) : preview.isError ? (
          <ErrorState
            message="We couldn’t check who would be affected."
            retry={() => preview.refetch()}
          />
        ) : !impact ? (
          <Skeleton label="Checking access" />
        ) : (
          <>
            {approval && (
              <p>
                Another admin must approve this request. If approved, the
                following changes will apply.
              </p>
            )}
            {row.status !== "ready" && change.kind !== "delete" && (
              <p>Access applies once the document is ready.</p>
            )}
            <ImpactSummary impact={impact} />
            {needsReason && (
              <Field
                label="Reason for access"
                hint="As the only admin, you must give a reason. It will be recorded in the audit log."
                value={reason}
                maxLength={500}
                onChange={(e) => setReason(e.target.value)}
              />
            )}
            {error && <ErrorState message={error} retry={confirm} />}
          </>
        )}
        <div className="flex flex-wrap justify-end gap-3">
          <Button variant="outline" disabled={busy} onClick={cancel}>
            Cancel
          </Button>
          {impact && !preview.isError && !stale && (
            <Button
              onClick={confirm}
              className={
                change.kind === "delete"
                  ? "bg-danger hover:bg-danger/90"
                  : undefined
              }
              disabled={busy || (needsReason && !reason.trim())}
            >
              {busy ? "Saving…" : approval ? "Request approval" : action}
            </Button>
          )}
        </div>
      </div>
    </DialogPanel>
  );
}
