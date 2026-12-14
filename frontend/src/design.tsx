import { Fragment, useContext, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import {
  Bell,
  Blocks,
  Files,
  LayoutGrid,
  Mail,
  Menu,
  MessageSquareText,
  Moon,
  MousePointer2,
  Palette,
  PanelRight,
  RotateCcw,
  ShieldCheck,
  Sun,
  Table2,
  Tags,
  TextCursorInput,
  Type,
  Users,
  type LucideIcon,
} from "lucide-react";
import { Appearance, AppShell, useTitle } from "./components/layout";
import { Sheets } from "./design-art";
import { cn } from "./lib/utils";
import { AccountStatus, AdminTable, Stepper } from "./admin/shared";
import { RateAnswer, SendFeedback } from "./feedback";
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
  BentoGrid,
  FloatingCard,
  StatTile,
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

function Samples() {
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
  return (
    <BentoGrid>
      <Foundations />
      <SampleCard
        title="Buttons & overlays"
        id="actions"
        icon={MousePointer2}
        className="lg:col-span-7"
      >
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={() => setToast(true)}>
            <Bell />
            Show toast
          </Button>
          <Button variant="outline" onClick={() => setPage(1)}>
            <RotateCcw />
            Reset
          </Button>
          <Button disabled>Disabled</Button>
          <Button disabled>
            <span className="skeleton h-2 w-6" />
            Please wait…
          </Button>
          {toast && (
            <Toast onClose={() => setToast(false)}>Changes saved</Toast>
          )}
        </div>
        <div className="flex flex-wrap gap-3 mt-4">
          <Dialog title="Confirm changes" trigger="Open dialog">
            Review your changes before saving.
          </Dialog>
          <Drawer
            side="right"
            title="Details"
            trigger={
              <>
                <PanelRight /> Open drawer
              </>
            }
          >
            Review your account details.
          </Drawer>
          <Dialog title="Remove grant" trigger="Preview access change">
            <ImpactSummary impact={{ gained: 0, lost: 3 }} />
            <div className="mt-5 flex flex-wrap items-center gap-3">
              <Button
                variant="danger"
                onClick={(event) =>
                  event.currentTarget.closest("dialog")?.close()
                }
              >
                Remove grant
              </Button>
              <Button
                variant="link"
                onClick={(event) =>
                  event.currentTarget.closest("dialog")?.close()
                }
              >
                Cancel
              </Button>
            </div>
          </Dialog>
        </div>
      </SampleCard>
      <SampleCard
        title="Badges & status"
        id="badges"
        icon={Tags}
        className="lg:col-span-5"
      >
        <div className="flex flex-wrap gap-2">
          <Badge level="Public" />
          <Badge level="Internal" />
          <Badge level="Confidential" />
        </div>
        <div className="flex flex-wrap gap-4 mt-5 pt-4 border-t text-sm">
          <Status status="queued" />
          <Status status="processing" />
          <Status status="ready" />
          <Status status="failed" />
        </div>
      </SampleCard>
      <SampleCard
        title="Form fields"
        id="forms"
        icon={TextCursorInput}
        className="lg:col-span-7"
      >
        <div className="stack">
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
        </div>
      </SampleCard>
      <SampleCard
        title="Feedback states"
        id="states"
        icon={Bell}
        className="lg:col-span-5"
      >
        <div className="stack">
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
        </div>
      </SampleCard>
      <SampleCard
        title="Data display"
        id="data"
        icon={Table2}
        className="lg:col-span-7"
      >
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
      </SampleCard>
      <div className="col-span-full lg:col-span-5 grid gap-3 grid-cols-2">
        <StatTile
          label="Palette colors"
          value={palette.length}
          icon={Palette}
        />
        <StatTile
          label="Library sections"
          value={sections.length}
          icon={LayoutGrid}
        />
      </div>
      <SampleCard title="Ask and citations" id="ask" icon={MessageSquareText}>
        <div className="stack">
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
        </div>
      </SampleCard>
      <SampleCard title="Administration" id="administration" icon={Users}>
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
      </SampleCard>
      <SampleCard title="Documents" id="documents" icon={Files}>
        <div className="stack">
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
        </div>
      </SampleCard>
    </BentoGrid>
  );
}
const sections = [
  ["overview", "Overview", LayoutGrid],
  ["actions", "Buttons & overlays", MousePointer2],
  ["badges", "Badges & status", Tags],
  ["forms", "Form fields", TextCursorInput],
  ["states", "Feedback states", Bell],
  ["data", "Data display", Table2],
  ["ask", "Ask & citations", MessageSquareText],
  ["administration", "Administration", Users],
  ["documents", "Documents", Files],
] as const;

function Index() {
  const { hash } = useLocation();
  return (
    <nav aria-label="Component library">
      {sections.map(([id, label, Icon], i) => (
        <Fragment key={id}>
          {(i === 0 || i === 6) && (
            <p className={i ? "eyebrow mx-3 mt-7 mb-2" : "eyebrow mx-3 mb-2"}>
              {i ? "Patterns" : "Library"}
            </p>
          )}
          <a
            href={"#" + id}
            className="nav-item"
            aria-current={
              (hash || "#overview") === "#" + id ? "location" : undefined
            }
            onClick={(event) => event.currentTarget.closest("dialog")?.close()}
          >
            <Icon aria-hidden />
            {label}
          </a>
        </Fragment>
      ))}
    </nav>
  );
}

function ThemePicker() {
  const { dark, toggle } = useContext(Appearance);
  return (
    <div
      role="group"
      aria-label="Theme"
      className="flex gap-1 rounded-xl border p-1 bg-bg"
    >
      {(
        [
          ["Light", Sun],
          ["Dark", Moon],
        ] as const
      ).map(([name, Icon]) => (
        <button
          key={name}
          aria-label={"Use " + name.toLowerCase() + " theme"}
          aria-pressed={dark === (name === "Dark")}
          onClick={() => {
            if (dark !== (name === "Dark")) toggle();
          }}
          className="flex items-center gap-2 rounded-lg px-3 h-9 font-medium text-muted aria-pressed:bg-raised aria-pressed:text-ink"
        >
          <Icon aria-hidden />
          <span className="hidden sm:inline">{name}</span>
        </button>
      ))}
    </div>
  );
}

function SampleCard({
  id,
  title,
  icon: Icon,
  children,
  className,
}: {
  id?: string;
  title: string;
  icon: LucideIcon;
  children: ReactNode;
  className?: string;
}) {
  return (
    <FloatingCard
      id={id}
      className={cn("col-span-full scroll-mt-6 p-5 sm:p-6", className)}
    >
      <h2 className="mb-5 flex gap-2.5 items-center text-lg">
        <Icon aria-hidden className="size-5 text-primary" />
        {title}
      </h2>
      {children}
    </FloatingCard>
  );
}

const palette = [
  ["Accent", "bg-[var(--violet-500)]"],
  ["Success", "bg-[var(--teal-500)]"],
  ["Warning", "bg-[var(--amber-500)]"],
  ["Danger", "bg-[var(--red-500)]"],
  ["Neutral", "bg-[var(--slate-400)]"],
];

function Foundations() {
  return (
    <>
      <SampleCard
        title="Color palette"
        icon={Palette}
        className="lg:col-span-7"
      >
        <div className="grid grid-cols-3 min-[370px]:grid-cols-5 gap-2 sm:gap-3">
          {palette.map(([label, color]) => (
            <div key={label} className="min-w-0">
              <div
                className={cn(
                  "flex h-16 sm:h-20 items-end overflow-hidden rounded-md",
                  color,
                )}
              >
                <span className="h-1/4 flex-1 bg-white/40" />
                <span className="h-1/4 flex-1 bg-white/20" />
                <span className="h-1/4 flex-1 bg-black/15" />
                <span className="h-1/4 flex-1 bg-black/30" />
              </div>
              <p className="mt-2 text-xs font-medium text-muted">{label}</p>
            </div>
          ))}
        </div>
      </SampleCard>
      <SampleCard title="Typography" icon={Type} className="lg:col-span-5">
        <div className="grid grid-cols-[auto_1fr] gap-x-5 gap-y-4 items-center">
          <span aria-hidden className="text-4xl font-semibold tracking-tight">
            Aa
          </span>
          <div>
            <p className="font-semibold">Inter Variable</p>
            <p className="text-muted text-xs mt-1">Headings and body text</p>
          </div>
          <span aria-hidden className="font-mono text-3xl text-primary">
            Aa
          </span>
          <div>
            <p className="font-mono">JetBrains Mono</p>
            <p className="text-muted text-xs mt-1">Identifiers and code</p>
          </div>
        </div>
      </SampleCard>
    </>
  );
}

export default function Design() {
  useTitle("Design system");
  return (
    <AppShell
      navigation={<Index />}
      toolbar={
        <>
          <div className="md:hidden">
            <Drawer icon title="Navigation" trigger={<Menu />}>
              <Index />
            </Drawer>
          </div>
          <Blocks className="hidden md:block text-primary size-5" aria-hidden />
          <span className="font-medium truncate mr-auto">
            Component library
          </span>
          <SendFeedback />
          <ThemePicker />
        </>
      }
    >
      <div
        id="overview"
        className="relative flex items-center min-h-36 sm:min-h-48 -mt-5 mb-4 scroll-mt-32"
      >
        <div className="absolute inset-y-0 left-0 -right-5 sm:right-0 overflow-hidden">
          <Sheets />
        </div>
        <div className="relative w-[70%] sm:w-[58%]">
          <h1 tabIndex={-1} className="text-display outline-none">
            Design system
          </h1>
          <p className="text-muted mt-3 sm:text-base text-pretty">
            Try Folio’s components and switch between light and dark themes.
          </p>
        </div>
      </div>
      <Samples />
    </AppShell>
  );
}
