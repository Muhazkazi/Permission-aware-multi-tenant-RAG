import { useContext, useState } from "react";
import { Mail, ShieldCheck } from "lucide-react";
import { Appearance, Masthead, PageHeader } from "./components/layout";
import {
  Badge,
  Button,
  Dialog,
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
