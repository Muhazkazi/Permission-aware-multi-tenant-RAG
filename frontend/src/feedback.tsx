import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  CircleCheck,
  MessageSquarePlus,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import { Link } from "react-router-dom";
import { Button, DialogPanel, Select, Toast } from "./components/ui";
import { ApiError, identity, sendFeedback, type Schema } from "./lib/session";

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
          className="stack text-ink"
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
            <label className="grid gap-2 font-medium">
              Feedback type
              <Select
                value={kind}
                disabled={busy}
                onChange={(e) => setKind(e.target.value as typeof kind)}
              >
                <option value="product">Product feedback</option>
                <option value="bug">Bug report</option>
              </Select>
            </label>
          )}
          <div>
            <label className="grid gap-2 font-medium">
              {rating ? "Comment (optional)" : "Comment"}
              <textarea
                autoComplete="off"
                className="control py-2 h-28 resize-y font-normal"
                maxLength={2000}
                required={!rating}
                disabled={busy}
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                aria-describedby="feedback-privacy"
              />
            </label>
            <p id="feedback-privacy" className="text-muted mt-2">
              Your company’s admins can read this comment. Leave out sensitive
              details. No documents or screenshots are attached.
            </p>
          </div>
          {mutation.isError && (
            <p role="alert" className="text-danger">
              We couldn’t send your feedback. Please try again.
            </p>
          )}
          <div className="flex justify-end gap-2">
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
              {busy ? "Sending…" : rating ? "Send rating" : "Submit feedback"}
            </Button>
          </div>
        </form>
      )}
    </DialogPanel>
  );
}
