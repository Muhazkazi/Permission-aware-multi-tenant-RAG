import { RateAnswer } from "./feedback";
import { useEffect, useId, useRef, useState } from "react";
import {
  ArrowUp,
  ArrowUpRight,
  IdCard,
  FileText,
  House,
  Receipt,
  SearchX,
  Square,
} from "lucide-react";
import { PageHeader } from "./components/layout";
import { Badge, Button, Drawer, ErrorState, Skeleton } from "./components/ui";
import { ask, type Schema } from "./lib/session";

const examples = [
  [IdCard, "What is the visitor policy?"],
  [Receipt, "How do I submit an expense report?"],
  [House, "What is our remote work policy?"],
] as const;

type Stage = "searching" | "generating";
export function QuestionBox({
  draft,
  setDraft,
  stage,
  showExamples,
  submit,
  cancel,
}: {
  draft: string;
  setDraft: (value: string) => void;
  stage?: Stage;
  showExamples: boolean;
  submit: (question: string) => void;
  cancel: () => void;
}) {
  const input = useRef<HTMLTextAreaElement>(null);
  const hint = useId();
  const question = draft.trim();
  return (
    <>
      <form
        className="rounded-panel shadow-card border border-control bg-surface p-5 has-[textarea:focus]:outline-2 has-[textarea:focus]:outline-primary has-[textarea:focus]:outline-offset-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (!stage && question) {
            input.current?.focus();
            submit(question);
          }
        }}
      >
        <textarea
          ref={input}
          aria-label="Your question"
          aria-describedby={hint}
          autoComplete="off"
          placeholder="Ask a question about your documents…"
          rows={3}
          maxLength={4096}
          className="block w-full min-h-20 resize-y text-base leading-6 placeholder:text-muted outline-none"
          value={draft}
          readOnly={!!stage}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (
              event.key === "Enter" &&
              !event.shiftKey &&
              !event.nativeEvent.isComposing
            ) {
              event.preventDefault();
              if (!event.repeat) event.currentTarget.form?.requestSubmit();
            }
          }}
        />
        <div className="flex items-center justify-between gap-3 mt-3">
          {stage ? (
            <span role="status" id={hint}>
              {stage === "searching"
                ? "Searching your documents…"
                : "Preparing your answer…"}
            </span>
          ) : (
            <span className="text-muted text-xs" id={hint}>
              Enter to send{" "}
              <span aria-hidden className="hidden sm:inline">
                ·{" "}
              </span>
              <span className="block sm:inline">
                Shift+Enter for a new line
              </span>
            </span>
          )}
          {stage ? (
            <Button
              key="cancel"
              type="button"
              variant="outline"
              onClick={() => {
                cancel();
                input.current?.focus();
              }}
            >
              <Square /> Cancel
            </Button>
          ) : (
            <Button key="ask" type="submit" disabled={!question}>
              <ArrowUp /> Ask
            </Button>
          )}
        </div>
      </form>
      {showExamples && !draft && (
        <section className="mt-8 grid gap-3 lg:grid-cols-3">
          <h2 className="text-sm font-medium tracking-normal text-muted col-span-full">
            Example questions
          </h2>
          {examples.map(([Icon, text]) => (
            <Button
              className="floating-card rounded-card w-full py-4 px-4 text-left justify-start gap-3 text-ink font-normal lg:flex-col lg:items-start lg:justify-start lg:relative"
              variant="ghost"
              key={text}
              onClick={() => {
                setDraft(text);
                input.current?.focus();
              }}
            >
              <Icon className="size-5 text-primary" />
              {text}
              <ArrowUpRight className="ml-auto text-muted lg:absolute lg:right-4 lg:top-4" />
            </Button>
          ))}
        </section>
      )}
    </>
  );
}

const levels = {
  public: "Public",
  internal: "Internal",
  confidential: "Confidential",
} as const;

type Evidence = {
  claim?: string | null;
  number: number;
  filename: string;
  classification: Schema["Classification"];
  quote: string;
};

export function Answer({ passages }: { passages: Evidence[] }) {
  if (!passages.length)
    return (
      <div className="flex items-start gap-3">
        <SearchX className="size-5 text-muted mt-1" aria-hidden />
        <div>
          <p className="text-base leading-7">
            No information found in documents you can access
          </p>
          <p className="mt-1 text-muted">
            Try a different keyword or a more specific question.
          </p>
        </div>
      </div>
    );
  return (
    <div className="stack">
      {passages.map(
        ({ number, quote, claim, classification, filename }, index) => (
          <div className="min-w-0" key={index}>
            <p className="text-base leading-7 whitespace-pre-wrap wrap-anywhere mb-3">
              {claim ?? quote}
            </p>
            <Drawer
              side="right"
              title={"Source " + number}
              trigger={
                <>
                  <span className="sr-only">Source {number}, </span>
                  <span
                    aria-hidden
                    className="grid place-items-center size-5 shrink-0 text-xs bg-primary text-on-primary rounded-md"
                  >
                    {number}
                  </span>
                  <FileText className="text-muted" />
                  <span className="truncate">{filename}</span>
                </>
              }
            >
              <div className="border-y py-5 stack gap-3 items-start">
                <h3 className="wrap-anywhere max-w-full">{filename}</h3>
                <Badge level={levels[classification]} />
              </div>
              <h3 className="text-muted text-sm mt-6 mb-3 font-medium">
                Quoted passage
              </h3>
              <blockquote className="text-base leading-7 whitespace-pre-wrap wrap-anywhere">
                <mark className="bg-primary/10 text-ink box-decoration-clone py-1">
                  {quote}
                </mark>
              </blockquote>
            </Drawer>
          </div>
        ),
      )}
    </div>
  );
}

function evidence(result: Schema["RagResponse"]): Evidence[] {
  return result.passages.map(({ chunk_id, quote, claim }) => {
    const index = result.citations.findIndex(
      (source) => source.chunk_id === chunk_id,
    );
    const source = result.citations[index];
    if (
      !source ||
      typeof source.filename !== "string" ||
      !Object.hasOwn(levels, source.classification) ||
      !quote.trim()
    )
      throw new Error("Invalid citation");
    return {
      number: index + 1,
      filename: source.filename,
      classification: source.classification,
      claim,
      quote,
    };
  });
}

type Turn = { requestId: string; question: string; passages: Evidence[] };

export function Ask() {
  const [draft, setDraft] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [stage, setStage] = useState<Stage>();
  const [failed, setFailed] = useState<string>();
  const current = useRef<AbortController | null>(null);
  useEffect(() => () => current.current?.abort(), []);

  function cancel() {
    current.current?.abort();
    current.current = null;
    setStage(undefined);
  }

  async function submit(question: string) {
    if (current.current) return;
    const controller = new AbortController();
    current.current = controller;
    setFailed(undefined);
    setStage("searching");
    // Repeating a question replaces its earlier evidence, even after revocation.
    setTurns((old) => old.filter((turn) => turn.question !== question));
    try {
      const result = await ask(question, controller.signal, () => {
        if (!controller.signal.aborted) setStage("generating");
      });
      if (controller.signal.aborted) return;
      const passages = evidence(result);
      setDraft("");
      setTurns((old) => [
        { question, passages, requestId: result.request_id },
        ...old,
      ]);
    } catch {
      if (!controller.signal.aborted) setFailed(question);
    } finally {
      if (current.current === controller) {
        current.current = null;
        setStage(undefined);
      }
    }
  }

  return (
    <div className="reading mx-auto">
      <PageHeader
        title="Ask"
        description="Find answers in documents you can access."
      />
      <QuestionBox
        draft={draft}
        setDraft={(value) => {
          setFailed(undefined);
          setDraft(value);
        }}
        submit={submit}
        cancel={cancel}
        stage={stage}
        showExamples={!turns.length && !stage && !failed}
      />
      <div className="mt-8" aria-live="polite">
        {stage && <Skeleton label="Waiting for an answer" />}
        {failed && (
          <ErrorState
            message="We couldn’t get an answer."
            retry={() => submit(failed)}
          />
        )}
        {turns.map(({ question, passages, requestId }) => (
          <article className="floating-card p-5 sm:p-6 mb-5" key={requestId}>
            <h2 className="whitespace-pre-wrap wrap-anywhere mb-4">
              {question}
            </h2>
            <Answer passages={passages} />
            <RateAnswer requestId={requestId} />
          </article>
        ))}
      </div>
    </div>
  );
}
