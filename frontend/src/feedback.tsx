import { useEffect, useId, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Bug,
  CircleCheck,
  Lightbulb,
  LoaderCircle,
  LockKeyhole,
  Send,
  MessageSquarePlus,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import { Link } from "react-router-dom";
import { Button, DialogPanel, Select, Toast } from "./components/ui";
import { ApiError, identity, sendFeedback, type Schema } from "./lib/session";

import "./feedback.css";

const commentLimit = 2000;
const categories = [
  ["product", "Product feedback", Lightbulb],
  ["bug", "Bug report", Bug],
] as const;

type Rating = Schema["Rating"];
type Vote = Rating["vote"];
type Reason = NonNullable<Rating["reason"]>;
export const reasons: Record<Reason, string> = {
  wrong: "Wrong",
  incomplete: "Incomplete",
  bad_source: "Bad source",
  too_slow: "Too slow",
  other: "Other",
};

export function SendFeedback({ signedIn = false }: { signedIn?: boolean }) {
  const [open, setOpen] = useState(false);
  const [sent, setSent] = useState(false);
  useEffect(() => {
    if (!sent) return;
    const timer = setTimeout(() => setSent(false), 4000);
    return () => clearTimeout(timer);
  }, [sent]);
  return (
    <>
      <Button
        variant="ghost"
        className="px-2 shrink-0"
        aria-label="Send feedback"
        title="Send feedback"
        onClick={() => {
          setSent(false);
          setOpen(true);
        }}
      >
        <MessageSquarePlus />
        <span className="hidden lg:inline">Send feedback</span>
      </Button>
      {open && (
        <FeedbackForm
          signedIn={signedIn}
          close={(saved) => {
            setOpen(false);
            setSent(saved);
          }}
        />
      )}
      {sent && <Toast onClose={() => setSent(false)}>Feedback sent</Toast>}
    </>
  );
}

export function RateAnswer({ requestId }: { requestId: string }) {
  const [vote, setVote] = useState<Vote>();
  const [rated, setRated] = useState(false);
  return (
    <div className="flex gap-2 items-center text-muted mt-3 min-h-10">
      {rated ? (
        <span role="status" className="inline-flex gap-2 items-center">
          <CircleCheck className="text-success" />
          Thanks for your feedback
        </span>
      ) : (
        <>
          Was this helpful?
          <Button
            variant="ghost"
            size="icon"
            aria-label="Helpful"
            title="Helpful"
            onClick={() => setVote("up")}
          >
            <ThumbsUp />
          </Button>
          <Button
            variant="ghost"
            size="icon"
            aria-label="Not helpful"
            title="Not helpful"
            onClick={() => setVote("down")}
          >
            <ThumbsDown />
          </Button>
        </>
      )}
      {vote && (
        <FeedbackForm
          signedIn
          rating={{ kind: "answer", request_id: requestId, vote }}
          close={(saved) => {
            setRated(saved);
            setVote(undefined);
          }}
        />
      )}
    </div>
  );
}

function FeedbackForm({
  signedIn,
  rating,
  close,
}: {
  signedIn: boolean;
  rating?: Rating;
  close: (saved: boolean) => void;
}) {
  const session = useQuery({
    queryKey: ["identity"],
    queryFn: identity,
    enabled: !signedIn,
  });
  const [kind, setKind] =
    useState<Schema["ProductFeedback"]["kind"]>("product");
  const [reason, setReason] = useState<Reason | "">("");
  const field = useId();
  const [comment, setComment] = useState("");
  const mutation = useMutation({
    gcTime: 0,
    mutationFn: () =>
      sendFeedback(
        rating
          ? {
              ...rating,
              reason: reason || null,
              comment: comment.trim() || null,
            }
          : { kind, comment: comment.trim() },
      ),
    onSuccess: () => close(true),
    onError: (error) => {
      if (rating && error instanceof ApiError && error.status === 409)
        close(true);
    },
  });
  const busy = mutation.isPending;
  return (
    <DialogPanel
      title={
        rating
          ? rating.vote === "up"
            ? "Helpful answer"
            : "Unhelpful answer"
          : "Send feedback"
      }
      busy={busy}
      onDismiss={() => close(false)}
    >
      {!signedIn && !session.data ? (
        <p>
          {session.isFetching ? (
            "Checking your session…"
          ) : (
            <>
              <Link to="/sign-in" onClick={() => close(false)}>
                Sign in
              </Link>{" "}
              to send feedback to your company’s administrators.
            </>
          )}
        </p>
      ) : (
        <form
          className="feedback-form stack text-ink"
          aria-busy={busy}
          onSubmit={(e) => {
            e.preventDefault();
            if (!busy && (rating || comment.trim())) mutation.mutate();
          }}
        >
          {rating ? (
            <label className="grid gap-2 font-medium">
              Reason (optional)
              <Select
                value={reason}
                disabled={busy}
                onChange={(e) => setReason(e.target.value as Reason | "")}
              >
                <option value="">Choose a reason</option>
                {Object.entries(reasons).map(([id, name]) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </Select>
            </label>
          ) : (
            <fieldset className="min-w-0" disabled={busy}>
              <legend className="mb-2 font-medium">Feedback type</legend>
              <div className="flex gap-2 flex-wrap">
                {categories.map(([value, label, Icon]) => (
                  <label key={value} className="feedback-pill">
                    <input
                      type="radio"
                      name="kind"
                      value={value}
                      checked={kind === value}
                      onChange={() => setKind(value)}
                      className="sr-only"
                    />
                    {kind === value ? (
                      <CircleCheck aria-hidden />
                    ) : (
                      <Icon aria-hidden />
                    )}
                    {label}
                  </label>
                ))}
              </div>
            </fieldset>
          )}
          <div>
            <div className="flex items-baseline justify-between gap-2 mb-2">
              <label htmlFor={field} className="font-medium">
                {rating ? "Comment (optional)" : "Comment"}
              </label>
              <span
                id={field + "-count"}
                aria-live="polite"
                aria-atomic="true"
                className="text-xs text-muted tabular-nums"
              >
                {comment.length} / {commentLimit}
                <span className="sr-only"> characters</span>
              </span>
            </div>
            <textarea
              id={field}
              autoComplete="off"
              className="control block p-3 min-h-28 h-36 resize-y leading-relaxed"
              maxLength={commentLimit}
              required={!rating}
              disabled={busy}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              aria-describedby={field + "-count " + field + "-privacy"}
            />
            <p
              id={field + "-privacy"}
              className="flex items-start gap-2.5 text-muted text-[13px] leading-5 mt-3"
            >
              <LockKeyhole aria-hidden className="mt-0.5" />
              Your company’s admins can read this comment. Leave out sensitive
              details. No documents or screenshots are attached.
            </p>
          </div>
          {mutation.isError && (
            <p role="alert" className="rounded-md bg-danger/5 text-danger p-3">
              We couldn’t send your feedback. Please try again.
            </p>
          )}
          <div className="flex justify-end gap-2 flex-wrap border-t pt-4">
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
              disabled={busy || (!rating && !comment.trim())}
            >
              {busy ? (
                <LoaderCircle
                  className="motion-safe:animate-spin"
                  aria-hidden
                />
              ) : (
                <Send aria-hidden />
              )}
              {busy ? "Sending…" : rating ? "Send rating" : "Submit feedback"}
            </Button>
          </div>
        </form>
      )}
    </DialogPanel>
  );
}
