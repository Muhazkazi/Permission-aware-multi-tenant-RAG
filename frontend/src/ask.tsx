import { RateAnswer } from "./feedback";
import { useEffect, useId, useRef, useState } from "react";
import {
  ArrowUp,
  ArrowUpRight,
  IdCard,
  FileText,
  House,
  Receipt,
  ChevronRight,
  Quote,
  Search,
  TextSearch,
  PenLine,
  Square,
} from "lucide-react";
import { AskMark } from "./ask-mark";
import "./ask.css";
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
        className="ask-composer rounded-panel bg-surface shadow-card md:shadow-float border border-control p-4 sm:p-6"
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
          className="block w-full sm:min-h-24 resize-y text-base sm:text-lg leading-7 placeholder:text-muted outline-none"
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
        <div className="flex items-center justify-between gap-3 mt-3 pt-3 sm:mt-4 sm:pt-4 border-t">
          {stage ? (
            <span
              role="status"
              id={hint}
              className="ask-progress flex items-center gap-2 font-medium text-primary"
            >
              {stage === "searching" ? (
                <TextSearch aria-hidden className="size-5" />
              ) : (
                <PenLine aria-hidden className="size-5" />
              )}
              {stage === "searching"
                ? "Searching your documents…"
                : "Preparing your answer…"}
            </span>
          ) : (
            <span className="text-muted text-xs" id={hint}>
              <kbd>Enter</kbd> to send{" "}
              <span aria-hidden className="hidden sm:inline">
                ·{" "}
              </span>
              <span className="block sm:inline">
                <kbd>Shift</kbd>+<kbd>Enter</kbd> for a new line
              </span>
            </span>
          )}
          {stage ? (
            <Button
              key="cancel"
              className="shrink-0 min-h-11"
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
            <Button
              key="ask"
              type="submit"
              className="min-h-11 px-5 rounded-xl shrink-0"
              disabled={!question}
            >
              Ask <ArrowUp aria-hidden className="size-[18px]" />
            </Button>
          )}
        </div>
      </form>
      {showExamples && !draft && (
        <section className="ask-examples mt-5 sm:mt-9 grid gap-3 sm:gap-4 lg:grid-cols-3">
          <h2 className="text-sm font-semibold tracking-normal text-muted col-span-full">
            Example questions
          </h2>
          {examples.map(([Icon, text]) => (
            <Button
              className="floating-card rounded-card w-full py-3 px-4 sm:p-5 text-left justify-start gap-3 text-ink font-medium lg:flex-col lg:items-start lg:gap-4 lg:relative"
              variant="ghost"
              key={text}
              onClick={() => {
                setDraft(text);
                input.current?.focus();
              }}
            >
              <span className="grid size-9 shrink-0 place-items-center bg-primary/10 text-primary rounded-xl">
                <Icon aria-hidden className="size-[18px]" />
              </span>
              {text}
              <ArrowUpRight className="ml-auto text-muted lg:absolute lg:right-5 lg:top-7" />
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

function Citation({ source }: { source: Evidence }) {
  const { number, filename, classification, quote } = source;
  const label = levels[classification];
  return (
    <div className="ask-citation flex flex-wrap items-center gap-2.5 mt-4">
      <Drawer
        side="right"
        title={"Source " + number}
        trigger={
          <>
            <span className="sr-only">Source {number}, </span>
            <span
              aria-hidden
              className="grid place-items-center size-6 shrink-0 text-xs font-semibold bg-primary text-on-primary rounded-full"
            >
              {number}
            </span>
            <span className="truncate">{filename}</span>
            <ChevronRight aria-hidden className="text-primary" />
          </>
        }
      >
        <div className="flex items-start gap-3 border-y py-6">
          <span className="grid place-items-center shrink-0 size-11 bg-primary/10 text-primary rounded-xl">
            <FileText className="size-5" aria-hidden />
          </span>
          <div className="min-w-0">
            <h3 className="wrap-anywhere mb-2">{filename}</h3>
            <Badge level={label} />
          </div>
        </div>
        <h3 className="flex items-center gap-2 mt-7 mb-4 text-sm font-semibold">
          <Quote aria-hidden className="text-primary" />
          Quoted passage
        </h3>
        <blockquote className="floating-card p-5 text-base leading-8 whitespace-pre-wrap wrap-anywhere">
          <mark className="bg-primary/15 text-ink box-decoration-clone px-1 py-1 rounded-sm">
            {quote}
          </mark>
        </blockquote>
      </Drawer>
      <Badge level={label} />
    </div>
  );
}

export function Answer({ passages }: { passages: Evidence[] }) {
  if (!passages.length)
    return (
      <div className="flex items-start gap-3">
        <span className="grid place-items-center shrink-0 size-11 bg-primary/10 text-primary rounded-xl">
          <Search aria-hidden className="size-5" />
        </span>
        <div>
          <p className="text-base font-semibold">No information found</p>
          <p className="mt-1 text-muted leading-6">
            Try rephrasing your question or adding a specific keyword.
          </p>
        </div>
      </div>
    );
  return (
    <div className="stack">
      {passages.map((source, index) => (
        <div
          className="min-w-0 border-t pt-5 first:border-0 first:pt-0"
          key={index}
        >
          <p className="text-base leading-7 whitespace-pre-wrap wrap-anywhere">
            {source.claim ?? source.quote}
          </p>
          <Citation source={source} />
        </div>
      ))}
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
    <div className="ask-page mx-auto max-w-[820px]">
      <div
        className={
          turns.length
            ? "ask-heading flex items-center gap-3 mb-6"
            : "ask-heading ask-intro text-center mb-7 sm:mb-9 sm:mt-6"
        }
      >
        <AskMark />
        <PageHeader
          title="Ask"
          description="Ask a question and check the sources behind each answer."
        />
      </div>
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
      <div className="mt-6 grid grid-cols-1 gap-5" aria-live="polite">
        {stage && (
          <div className="ask-pending floating-card p-6">
            <Skeleton label="Waiting for an answer" />
          </div>
        )}
        {failed && (
          <div className="floating-card p-5">
            <ErrorState
              message="We couldn’t get an answer."
              retry={() => submit(failed)}
            />
          </div>
        )}
        {turns.map(({ question, passages, requestId }) => (
          <article className="ask-turn floating-card" key={requestId}>
            <h2 className="whitespace-pre-wrap wrap-anywhere text-lg sm:text-xl px-5 py-4 sm:px-7 sm:py-5 border-b">
              {question}
            </h2>
            <div className="px-5 py-5 sm:px-7 sm:py-6">
              <Answer passages={passages} />
            </div>
            <div className="border-t px-5 sm:px-7 pb-3">
              <RateAnswer requestId={requestId} />
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}
