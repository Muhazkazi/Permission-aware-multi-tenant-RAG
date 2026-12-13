import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileText, UploadCloud } from "lucide-react";
import { Button, DialogPanel, ErrorState } from "../components/ui";
import { ApiError, documentRequest, type Schema } from "../lib/session";
import { ClassificationChoices, type Level, Status } from "./controls";

function media(file: File) {
  if (/\.docx$/i.test(file.name))
    return "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
  if (/\.pdf$/i.test(file.name)) return "application/pdf";
  if (/\.txt$/i.test(file.name)) return "text/plain";
}

export function validateFile(file: File, limit: number) {
  if (!media(file) || (file.type && media(file) !== file.type))
    return "Choose a DOCX, PDF or TXT file with a matching file type.";
  if (!file.size) return "This file is empty. Choose a different file.";
  if (file.size > limit) return "This file exceeds the upload limit.";
  if (
    file.name.length > 255 ||
    /[:/\\]/.test(file.name) ||
    file.name.trim() !== file.name
  )
    return "Rename the file using up to 255 characters without slashes or colons.";
}

export function FileDrop({
  file,
  limit,
  select,
}: {
  file?: File;
  limit: number;
  select: (file?: File) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState("");
  function choose(files: FileList | null) {
    if (!files?.length) return;
    const message =
      files.length === 1
        ? validateFile(files[0], limit)
        : "Choose one file at a time.";
    setError(message ?? "");
    select(message ? undefined : files[0]);
  }
  return (
    <div>
      <input
        hidden
        type="file"
        ref={input}
        aria-label="Document file"
        accept=".docx,.pdf,.txt,application/pdf,text/plain,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        onChange={(e) => {
          choose(e.target.files);
          e.target.value = "";
        }}
      />
      <button
        type="button"
        className={
          "w-full text-left flex items-center gap-4 rounded-card border border-dashed p-5 hover:bg-bg " +
          (dragging ? "bg-primary/5 border-primary" : "border-control")
        }
        onClick={() => input.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          choose(e.dataTransfer.files);
        }}
      >
        {file ? (
          <FileText className="size-6 text-primary" />
        ) : (
          <UploadCloud className="size-6 text-primary" />
        )}
        <span className="min-w-0 wrap-anywhere">
          <span className="font-medium">
            {file ? file.name : "Drop a file here or choose a file"}
          </span>
          <span className="text-muted text-xs block mt-1">
            {file
              ? "Choose a different file"
              : "DOCX, PDF or TXT up to " +
                (limit >= 1048576
                  ? (limit / 1048576).toLocaleString() + " MB"
                  : limit.toLocaleString() + " bytes")}
          </span>
        </span>
      </button>
      {error && (
        <p className="mt-2 text-danger" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

export function UploadDialog({
  limit,
  close,
  changed,
}: {
  limit: number;
  close: () => void;
  changed: () => void;
}) {
  const [file, setFile] = useState<File>();
  const [level, setLevel] = useState<Level>("confidential");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [uploaded, setUploaded] = useState<Schema["DocumentResponse"]>();
  const status = useQuery({
    queryKey: ["upload", uploaded?.document_id],
    enabled: !!uploaded,
    gcTime: 0,
    queryFn: ({ signal }) =>
      documentRequest<Schema["LifecycleView"]>(
        `/documents/${uploaded!.document_id}/status`,
        { signal },
      ),
    refetchInterval: (q) =>
      !q.state.error &&
      ["queued", "processing"].includes(q.state.data?.status ?? "queued")
        ? 1000
        : false,
  });
  const state = status.data?.status ?? uploaded?.status;
  const done = state === "ready" || state === "failed" || state === "deleted";
  useEffect(() => {
    if (done) changed();
  }, [done, changed]);

  async function upload() {
    if (!file || busy) return;
    setBusy(true);
    setError("");
    try {
      const encoded = /[^ -~]/.test(file.name);
      const result = await documentRequest<Schema["DocumentResponse"]>(
        "/documents/upload",
        {
          method: "POST",
          body: file,
          headers: {
            "Content-Type": media(file)!,
            "X-Filename": encoded ? encodeURIComponent(file.name) : file.name,
            ...(encoded ? { "X-Filename-Encoding": "utf-8" } : {}),
            "X-Classification": level,
          },
        },
      );
      setUploaded(result);
      setFile(undefined);
      changed();
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 413
          ? "This file exceeds the upload limit."
          : "We couldn’t upload this file.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <DialogPanel title="Upload document" onDismiss={close} busy={busy}>
      {uploaded && state ? (
        <div className="stack">
          <p className="wrap-anywhere font-medium">{uploaded.name}</p>
          {status.isError ? (
            <ErrorState
              message="We couldn’t check processing status."
              retry={() => status.refetch()}
            />
          ) : (
            <div role="status" className="stack gap-2">
              <Status status={state} />
              <p className="text-muted">
                {state === "ready"
                  ? "Your document is ready for Ask."
                  : state === "failed"
                    ? "We couldn’t process this file. Check that it contains readable text and upload it again."
                    : state === "deleted"
                      ? "This document was deleted."
                      : "You can close this dialog. Processing will continue in the background."}
              </p>
            </div>
          )}
          <div className="flex justify-end gap-3">
            {state === "failed" && (
              <Button variant="outline" onClick={() => setUploaded(undefined)}>
                Choose another file
              </Button>
            )}
            <Button onClick={close}>{done ? "Done" : "Close dialog"}</Button>
          </div>
        </div>
      ) : (
        <fieldset disabled={busy} className="stack min-w-0">
          <FileDrop
            file={file}
            select={(value) => {
              setFile(value);
              setError("");
            }}
            limit={limit}
          />
          <ClassificationChoices value={level} onChange={setLevel} />
          {error && <ErrorState message={error} retry={upload} />}
          <div className="flex justify-end gap-3">
            <Button variant="outline" onClick={close}>
              Cancel
            </Button>
            <Button onClick={upload} disabled={!file || busy}>
              {busy ? "Uploading…" : "Upload"}
            </Button>
          </div>
        </fieldset>
      )}
    </DialogPanel>
  );
}
