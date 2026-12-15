import { useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useForm, type UseFormReturn } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import {
  ArrowLeft,
  ArrowRight,
  Building2,
  CheckCircle2,
  FileQuestion,
  KeyRound,
  LifeBuoy,
  LockKeyhole,
  Mail,
  MailCheck,
  MailOpen,
  RefreshCw,
  ShieldCheck,
  ShieldOff,
  Smartphone,
} from "lucide-react";
import { ApiError, login, submit, type Schema } from "./lib/session";
import { Panel } from "./components/layout";
import { Button, ErrorState, Field } from "./components/ui";

const account = z.object({
  company_slug: z
    .string()
    .trim()
    .max(63)
    .regex(
      /^[a-z0-9]+(-[a-z0-9]+)*$/,
      "Enter the company slug from your invitation.",
    ),
  email: z
    .string()
    .trim()
    .max(320)
    .regex(/^[!-~]+@[!-~]+$/, "Enter your work email address."),
});
const credentials = account.extend({
  password: z.string().min(1, "Enter your password.").max(1024),
  factor: z.boolean(),
});
const password = z.string().min(12, "Use at least 12 characters.").max(1024);
const back = (
  <Link className="inline-flex items-center gap-2" to="/sign-in">
    <ArrowLeft />
    Back to sign in
  </Link>
);

function useAction() {
  const [error, setError] = useState("");
  async function run(action: () => Promise<void>, fallback: string) {
    setError("");
    try {
      await action();
    } catch (e) {
      const status = e instanceof ApiError ? e.status : 0;
      setError(
        status === 429
          ? "Too many attempts. Wait a few minutes before trying again."
          : !status || status >= 500
            ? "We couldn’t connect. Check your connection and try again."
            : status === 422
              ? "Check the fields and choose a less common password if you’re setting one."
              : fallback,
      );
    }
  }
  return { error, run };
}

function Form({
  children,
  label,
  busy,
  error,
  onSubmit,
}: {
  children: ReactNode;
  label: string;
  busy: boolean;
  error: string;
  onSubmit: () => Promise<void>;
}) {
  return (
    <form noValidate onSubmit={onSubmit} aria-busy={busy}>
      <fieldset disabled={busy} className="stack min-w-0">
        {children}
        {error && <ErrorState message={error} retry={onSubmit} />}
        <Button size="lg" type="submit">
          {busy ? (
            <>
              <span className="skeleton w-8 h-2" />
              Please wait…
            </>
          ) : (
            <>
              {label}
              <ArrowRight />
            </>
          )}
        </Button>
      </fieldset>
    </form>
  );
}
function accountFieldsFor(
  form:
    | UseFormReturn<Schema["Account"]>
    | UseFormReturn<z.infer<typeof credentials>>,
) {
  const { errors } = form.formState;
  const register: (
    key: "company_slug" | "email",
  ) => ReturnType<typeof form.register> = form.register;
  return (
    <>
      <Field
        label="Company slug"
        placeholder="e.g. acme"
        icon={Building2}
        autoComplete="organization"
        autoCapitalize="none"
        spellCheck={false}
        {...register("company_slug")}
        error={errors.company_slug?.message}
      />
      <Field
        label="Work email"
        type="email"
        autoComplete="username"
        placeholder="you@company.com"
        icon={Mail}
        {...register("email")}
        error={errors.email?.message}
      />
    </>
  );
}
export function SignIn({ demo }: { demo?: ReactNode }) {
  const form = useForm({
    resolver: zodResolver(credentials),
    defaultValues: { factor: false },
  });
  const {
    formState: { errors, isSubmitting },
  } = form;
  const accountFields = accountFieldsFor(form);
  const { error, run } = useAction();
  const [pending, setPending] = useState<Schema["Credentials"]>();
  const navigate = useNavigate();
  if (pending)
    return (
      <Factor
        details={pending}
        back={() => {
          setPending(undefined);
          form.resetField("password");
        }}
      />
    );
  return (
    <Panel
      title="Sign in to Folio"
      description="Use your company account to continue."
      icon={ShieldCheck}
      footer={
        <>
          New to Folio? <Link to="/accept-invite">Accept an invitation</Link>
        </>
      }
    >
      {demo}
      <Button asChild variant="outline" size="lg">
        <Link to="/sso">
          <KeyRound aria-hidden />
          Continue with Google or Microsoft
        </Link>
      </Button>
      <div className="sign-in-divider">or</div>
      <Form
        label={form.watch("factor") ? "Continue" : "Sign in"}
        busy={isSubmitting}
        error={error}
        onSubmit={form.handleSubmit(({ factor, ...details }) =>
          run(async () => {
            if (factor) {
              setPending(details);
              return;
            }
            await login(details);
            navigate("/", { replace: true });
          }, "Check your company, email and password. If you use two-factor authentication, select it above."),
        )}
      >
        {accountFields}
        <Field
          label="Password"
          type="password"
          icon={LockKeyhole}
          autoComplete="current-password"
          placeholder="Enter your password"
          action={<Link to="/forgot-password">Forgot password?</Link>}
          {...form.register("password")}
          error={errors.password?.message}
        />
        <label className="inline-flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            className="factor"
            {...form.register("factor")}
          />
          Use two-factor authentication
        </label>
      </Form>
    </Panel>
  );
}

function Factor({
  details,
  back: onBack,
}: {
  details: Schema["Credentials"];
  back: () => void;
}) {
  const [recovery, setRecovery] = useState(false);
  const [secret, setSecret] = useState("");
  const [codes, setCodes] = useState<string[]>();
  const [setting, setSetting] = useState(false);
  const [setupError, setSetupError] = useState(false);
  const { error, run } = useAction();
  const navigate = useNavigate();
  const form = useForm({
    resolver: zodResolver(
      z.object({
        code: recovery
          ? z.string().trim().min(1, "Enter a recovery code.").max(128)
          : z
              .string()
              .trim()
              .regex(/^\d{6}$/, "Enter the six-digit code."),
      }),
    ),
  });
  async function setup() {
    setSetting(true);
    setSetupError(true);
    await run(async () => {
      const data = await submit("/auth/mfa/setup", details);
      setSetupError(false);
      setSecret(data.secret);
      form.reset();
    }, "Check your sign-in details. If you already set up an authenticator, enter its code.");
    setSetting(false);
  }
  if (codes)
    return (
      <Panel
        icon={CheckCircle2}
        success
        title="Save recovery codes"
        description="Store these single-use codes somewhere safe. You won’t see them again. Sign in with the next code from your authenticator."
      >
        <ul className="grid divide-y rounded-card bg-bg/70 border px-4 font-mono text-[13px] text-center break-all select-all">
          {codes.map((code) => (
            <li className="py-2" key={code}>
              {code}
            </li>
          ))}
        </ul>
        <Button size="lg" onClick={onBack}>
          I’ve saved my codes <ArrowRight aria-hidden />
        </Button>
      </Panel>
    );
  const busy = setting || form.formState.isSubmitting;
  return (
    <Panel
      icon={recovery ? LifeBuoy : Smartphone}
      title={
        secret
          ? "Set up an authenticator"
          : recovery
            ? "Use a recovery code"
            : "Verify your sign-in"
      }
      description={
        secret
          ? "Enter this setup key in your authenticator app, then enter the code it generates."
          : recovery
            ? "Enter one of the single-use codes you saved during setup."
            : "Enter the six-digit code from your authenticator app."
      }
      footer={
        <button
          className="link inline-flex gap-2 items-center"
          disabled={busy}
          onClick={onBack}
        >
          <ArrowLeft />
          Back to sign in
        </button>
      }
    >
      {secret && (
        <div className="grid gap-2 rounded-card border bg-bg/70 p-4">
          <span className="text-muted text-xs font-medium">Setup key</span>
          <code className="break-all select-all text-sm">{secret}</code>
        </div>
      )}
      <Form
        label={secret ? "Confirm setup" : "Verify and sign in"}
        busy={busy}
        error={setupError ? "" : error}
        onSubmit={form.handleSubmit(({ code }) =>
          run(async () => {
            setSetupError(false);
            if (secret) {
              const data = await submit("/auth/mfa/confirm", {
                ...details,
                code,
              });
              setCodes(data.recovery_codes);
              setSecret("");
              return;
            }
            await login({ ...details, code });
            navigate("/", { replace: true });
          }, "Check your sign-in details and try a fresh code."),
        )}
      >
        <Field
          label={recovery ? "Recovery code" : "Verification code"}
          autoComplete="one-time-code"
          inputMode={recovery ? "text" : "numeric"}
          placeholder={recovery ? "Enter a recovery code" : "6-digit code"}
          icon={KeyRound}
          {...form.register("code")}
          error={form.formState.errors.code?.message}
        />
      </Form>
      {setupError && error && <ErrorState message={error} retry={setup} />}
      {!secret && (
        <div className="grid border-t pt-2">
          <button
            className="link inline-flex items-center justify-center gap-2 min-h-11"
            disabled={busy}
            onClick={() => {
              form.reset();
              setRecovery(!recovery);
            }}
          >
            {recovery ? <Smartphone aria-hidden /> : <LifeBuoy aria-hidden />}
            {recovery ? "Use an authenticator code" : "Use a recovery code"}
          </button>
          {!recovery && (
            <button
              disabled={busy}
              className="link inline-flex items-center justify-center gap-2 min-h-11"
              onClick={setup}
            >
              <Smartphone aria-hidden />
              Set up an authenticator
            </button>
          )}
        </div>
      )}
    </Panel>
  );
}

export function Forgot() {
  const form = useForm({ resolver: zodResolver(account) });
  const [sent, setSent] = useState(false);
  const { run, error } = useAction();
  if (sent)
    return (
      <Panel
        success
        title="Check your email"
        icon={MailCheck}
        description="If your account is eligible, you’ll receive a reset link. It expires in 20 minutes."
        footer={back}
      >
        <Button variant="outline" size="lg" onClick={() => setSent(false)}>
          <RefreshCw aria-hidden />
          Request another link
        </Button>
      </Panel>
    );
  return (
    <Panel
      icon={KeyRound}
      title="Forgot your password?"
      description="Enter your company details to request a password reset link."
      footer={back}
    >
      <Form
        label="Send reset link"
        busy={form.formState.isSubmitting}
        error={error}
        onSubmit={form.handleSubmit((data) =>
          run(async () => {
            await submit("/auth/password-reset/request", data);
            setSent(true);
          }, "Check the company slug and email address."),
        )}
      >
        {accountFieldsFor(form)}
      </Form>
    </Panel>
  );
}

export function SetPassword({
  invite = false,
  token,
}: {
  invite?: boolean;
  token?: string;
}) {
  const form = useForm({
    resolver: zodResolver(
      z
        .object({
          token: z
            .string()
            .trim()
            .min(1, "Enter the code from your email.")
            .max(128),
          password,
          confirm: z.string(),
        })
        .refine((v) => v.password === v.confirm, {
          path: ["confirm"],
          message: "Passwords don’t match.",
        }),
    ),
    defaultValues: { token },
  });
  const { isSubmitting, errors } = form.formState;
  const [done, setDone] = useState(false);
  const { run, error } = useAction();
  if (done)
    return (
      <Panel
        icon={CheckCircle2}
        success
        title={invite ? "Invitation accepted" : "Password reset"}
        description="You can now sign in with your new password."
      >
        <Button asChild size="lg">
          <Link to="/sign-in">
            Sign in
            <ArrowRight />
          </Link>
        </Button>
      </Panel>
    );
  if (!invite && !token)
    return (
      <Panel
        title="Reset link missing"
        description="Open the link in your email or request a new one."
        icon={KeyRound}
        footer={back}
      >
        <Button asChild size="lg">
          <Link to="/forgot-password">
            Request a reset link <ArrowRight aria-hidden />
          </Link>
        </Button>
      </Panel>
    );
  return (
    <Panel
      icon={invite ? MailOpen : KeyRound}
      title={invite ? "Accept invitation" : "Reset password"}
      description={
        invite
          ? "Use the invitation from your company to set up your account."
          : "Choose a new password for your company account."
      }
      footer={back}
    >
      {invite && (
        <>
          <Button asChild variant="outline" size="lg">
            <Link to="/sso">
              <KeyRound aria-hidden />
              Accept with Google or Microsoft
            </Link>
          </Button>
          <div className="sign-in-divider">or</div>
        </>
      )}
      <Form
        label={invite ? "Accept invitation" : "Reset password"}
        busy={isSubmitting}
        error={error}
        onSubmit={form.handleSubmit(({ token, password }) =>
          run(
            async () => {
              if (invite)
                await submit("/auth/invitations/accept", { token, password });
              else
                await submit("/auth/password-reset/confirm", {
                  token,
                  new_password: password,
                });
              form.reset();
              setDone(true);
            },
            invite
              ? "Check the code or ask your administrator for a new invitation."
              : "This link is invalid or expired. Request a new reset link.",
          ),
        )}
      >
        {invite && (
          <Field
            label="Invitation code"
            placeholder="Paste the code from your email"
            icon={Mail}
            autoComplete="off"
            spellCheck={false}
            {...form.register("token")}
            error={errors.token?.message}
          />
        )}
        <Field
          label="New password"
          placeholder="Enter a new password"
          icon={LockKeyhole}
          type="password"
          autoComplete="new-password"
          hint="Use at least 12 characters. Avoid common passwords."
          {...form.register("password")}
          error={errors.password?.message}
        />
        <Field
          label="Confirm password"
          placeholder="Re-enter your new password"
          icon={LockKeyhole}
          type="password"
          autoComplete="new-password"
          {...form.register("confirm")}
          error={errors.confirm?.message}
        />
        {error && !invite && (
          <Link to="/forgot-password">Request a new link</Link>
        )}
      </Form>
    </Panel>
  );
}
export function Unavailable({ denied = false }: { denied?: boolean }) {
  return (
    <Panel
      icon={denied ? ShieldOff : FileQuestion}
      title={denied ? "Access denied" : "Page not found"}
      description="We can’t open this page. Check the link or ask your company administrator for help."
    >
      <Button asChild size="lg">
        <Link to="/">
          <ArrowLeft />
          Return to workspace
        </Link>
      </Button>
    </Panel>
  );
}
