import { useContext, useState } from "react";
import { Mail, ShieldCheck } from "lucide-react";
import { Appearance, Masthead, PageHeader } from "./components/layout";
import { AccountStatus, AdminTable, Stepper } from "./admin/shared";
import { RateAnswer } from "./feedback";
import { Answer, QuestionBox } from "./ask";
import {
  ClassificationChoices,
  Status,
  type Level,
  type Row,
} from "./documents/controls";
import { FileDrop } from "./documents/upload";
import { DocumentDetails } from "./documents/details";
import { ImpactSummary } from "./documents/confirm";
import { DocumentList } from "./documents";
import {
  Badge,
  Button,
  Dialog,
  DialogPanel,
  Drawer,
  EmptyState,
  ErrorState,
  Field,
  Pagination,
  Select,
  Skeleton,
  Table,
  Tabs,
  Toast,
} from "./components/ui";

function Samples({ dark }: { dark: boolean }) {
  const [page, setPage] = useState(1);
  const [toast, setToast] = useState(false);
  const [retry, setRetry] = useState(false);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [file, setFile] = useState<File>();
  const [level, setLevel] = useState<Level>("confidential");
  const [details, setDetails] = useState(false);
  const example: Row = {
    document_id: "sample",
    name: "Travel policy.pdf",
    owner: "alex@example.test",
    classification: level,
    status: "ready",
    can_read: true,
    can_manage: true,
    content_type: "application/pdf",
    created_at: "2026-01-02T12:00:00",
    updated_at: "2026-02-03T12:00:00",
  };
  const theme = dark ? "Dark" : "Light";
  return (
    <section
      data-theme={theme.toLowerCase()}
      aria-label={theme + " theme"}
      className="min-w-0 rounded-card border p-5 sm:p-8 bg-surface! flex flex-col gap-6"
    >
      <h2>{theme} theme</h2>
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={() => setToast(true)}>Show toast</Button>
        <Button variant="outline" onClick={() => setPage(1)}>
          Reset
        </Button>
        <Button disabled>Disabled</Button>
        <Button disabled>
          <span className="skeleton h-2 w-8" />
          Please wait…
        </Button>
        {toast && <Toast onClose={() => setToast(false)}>Changes saved</Toast>}
      </div>
      <Field
        label="Work email"
        icon={Mail}
        placeholder="you@company.com"
        hint="Use your company email."
      />
      <Field
        label="Password"
        type="password"
        error="Use at least 12 characters."
      />
      <Field label="Company slug" disabled defaultValue="acme" />
      <label className="inline-flex items-center gap-2">
        <input className="factor" type="checkbox" defaultChecked />
        Use two-factor authentication
      </label>
      <label className="grid gap-2 font-medium">
        Classification
        <Select defaultValue="Internal">
          <option>Public</option>
          <option>Internal</option>
          <option>Confidential</option>
        </Select>
      </label>
      <div className="flex flex-wrap gap-2">
        <Badge level="Public" />
        <Badge level="Internal" />
        <Badge level="Confidential" />
      </div>
      <Tabs
        label="Examples"
        items={{
          Table: (
            <Table>
              <thead>
                <tr>
                  <th>Reference</th>
                  <th>Classification</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td className="font-mono">ID-0{page}</td>
                  <td>
                    <Badge
                      level={
                        page === 1
                          ? "Public"
                          : page === 2
                            ? "Internal"
                            : "Confidential"
                      }
                    />
                  </td>
                </tr>
              </tbody>
            </Table>
          ),
          Typography: (
            <div className="grid gap-2">
              <span className="text-title font-semibold">Page title</span>
              <h2>Section title</h2>
              <h3>Subheading</h3>
              <p>Body text</p>
              <small className="text-xs text-muted">Supporting text</small>
            </div>
          ),
        }}
      />
      <Pagination page={page} pages={3} onChange={setPage} />
      <div className="flex gap-3">
        <Dialog title="Confirm changes" trigger="Open dialog">
          Review your changes before saving.
        </Dialog>
        <Drawer title="Details" trigger="Open drawer">
          Review your account details.
        </Drawer>
      </div>
      <h3>Loading</h3>
      <Skeleton />
      <EmptyState title="No invitations">
        <p className="text-muted">
          Ask your administrator to send an invitation.
        </p>
      </EmptyState>
      {retry ? (
        <button className="link self-start" onClick={() => setRetry(false)}>
          Show error
        </button>
      ) : (
        <ErrorState
          message="The connection was interrupted."
          retry={() => setRetry(true)}
        />
      )}
      <p className="flex gap-2 items-center text-success">
        <ShieldCheck />
        Account verified
      </p>
      <h3>Ask and citations</h3>
      <QuestionBox
        draft={draft}
        setDraft={setDraft}
        showExamples={!busy}
        stage={busy ? "searching" : undefined}
        submit={() => setBusy(true)}
        cancel={() => setBusy(false)}
      />
      <Answer
        passages={[
          {
            number: 1,
            filename: "Travel policy.pdf",
            classification: "internal",
            quote: "Submit expense reports within 30 days of travel.",
          },
        ]}
      />
      <RateAnswer requestId="sample" />
      <Answer passages={[]} />
      <h3>Administration</h3>
      <AdminTable
        head={["Person", "Status"]}
        rows={[
          {
            id: "sample-active",
            cells: ["alex@example.test", <AccountStatus active />],
          },
          {
            id: "sample-inactive",
            cells: ["lee@example.test", <AccountStatus active={false} />],
          },
        ]}
        empty="No people"
        help="Invite someone to join."
      />
      <Stepper
        page={page - 1}
        next={page < 3}
        setPage={(n) => setPage(n + 1)}
      />
      <h3>Documents</h3>
      <div className="flex flex-wrap gap-4">
        <Status status="queued" />
        <Status status="processing" />
        <Status status="ready" />
        <Status status="failed" />
      </div>
      <FileDrop file={file} select={setFile} limit={5 * 1024 * 1024} />
      <ClassificationChoices value={level} onChange={setLevel} />
      <DocumentList
        items={[example]}
        options={{
          sort: "updated",
          direction: "desc",
          search: "",
          limit: 10,
          offset: 0,
        }}
        sort={() => {}}
        open={() => setDetails(true)}
      />
      {details && (
        <DialogPanel
          title="Document details"
          drawer="right"
          onDismiss={() => setDetails(false)}
        >
          <DocumentDetails row={example} />
        </DialogPanel>
      )}
      <Dialog title="Remove grant" trigger="Preview access change">
        <ImpactSummary impact={{ gained: 0, lost: 3 }} />
      </Dialog>
    </section>
  );
}
export default function Design() {
  const { dark } = useContext(Appearance);
  return (
    <>
      <Masthead />
      <main className="region">
        <PageHeader
          title="Design system"
          description="Shared components, typography and interaction states."
        />
        <div className="grid gap-6 lg:grid-cols-2">
          <Samples dark={dark} />
          <Samples dark={!dark} />
        </div>
      </main>
    </>
  );
}
