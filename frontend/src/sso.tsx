import { useState, type FormEvent } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Building2,
  CircleAlert,
  KeyRound,
  LoaderCircle,
  Mail,
  RefreshCw,
  ShieldCheck,
  Smartphone,
} from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { Panel } from "./components/layout";
import { Button, Field } from "./components/ui";
import { ApiError, finishSSO, submit, type Schema } from "./lib/session";

const origins = {
  google: "https://accounts.google.com",
  microsoft: "https://login.microsoftonline.com",
};

async function authorize(
  form: FormData,
  provider: Schema["SSOStart"]["provider"],
) {
  const { url } = await submit("/auth/sso/start", {
    company_slug: String(form.get("company")).trim(),
    provider,
    invitation: String(form.get("invitation")).trim() || undefined,
  });
  if (new URL(url).origin !== origins[provider]) throw new Error();
  window.location.assign(url);
}

export function CompanySignIn({
  step,
}: {
  step: "start" | "finish" | "error";
}) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState("");
  const navigate = useNavigate();
  const start = step === "start";
  const denied = step === "error";
  const restart = (
    <Button asChild size="lg">
      <Link to="/sso" onClick={() => setFailed("")}>
        <RefreshCw aria-hidden />
        Start again
      </Link>
    </Button>
  );

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setFailed("");
    const form = new FormData(event.currentTarget);
    try {
      if (start) {
        const button = (event.nativeEvent as SubmitEvent).submitter;
        const provider =
          button?.getAttribute("value") === "microsoft"
            ? "microsoft"
            : "google";
        await authorize(form, provider);
      } else {
        await finishSSO(String(form.get("code")).trim() || undefined);
        navigate("/", { replace: true });
      }
    } catch (error) {
      setBusy(false);
      setFailed(
        error instanceof ApiError && error.status === 429
          ? "Too many attempts. Wait a few minutes and start again."
          : start
            ? "Check your company slug and whether your company uses this provider."
            : "Sign-in failed. Check your access, invitation or two-factor code and start again.",
      );
    }
  }

  return (
    <Panel
      title={
        denied
          ? "Sign-in failed"
          : start
            ? "Company sign-in"
            : "Complete sign-in"
      }
      description={
        denied
          ? "The sign-in request expired or could not be verified."
          : start
            ? "Enter your company slug and choose your work account."
            : "If you use two-factor authentication in Folio, enter your code. Otherwise, leave this field blank."
      }
      icon={denied ? CircleAlert : start ? ShieldCheck : Smartphone}
      footer={
        <Link className="inline-flex items-center gap-2" to="/sign-in">
          <ArrowLeft aria-hidden />
          Back to sign in
        </Link>
      }
    >
      {denied ? (
        restart
      ) : (
        <form key={step} onSubmit={signIn} aria-busy={busy} className="stack">
          <fieldset
            disabled={busy || (!start && !!failed)}
            className="stack min-w-0"
          >
            {start ? (
              <>
                <Field
                  label="Company slug"
                  name="company"
                  placeholder="e.g. acme"
                  icon={Building2}
                  autoComplete="organization"
                  autoCapitalize="none"
                  spellCheck={false}
                  maxLength={63}
                  pattern="[a-z0-9]+(-[a-z0-9]+)*"
                  required
                />
                <Field
                  label="Invitation code (optional)"
                  name="invitation"
                  icon={Mail}
                  placeholder="Invitation code"
                  type="password"
                  maxLength={128}
                  autoComplete="off"
                  hint="Only for new accounts. Paste the code from your invitation."
                />
                <div className="sign-in-divider">Work account</div>
                <Button
                  type="submit"
                  value="google"
                  size="lg"
                  variant="outline"
                >
                  Continue with Google
                  <ArrowRight aria-hidden />
                </Button>
                <Button
                  type="submit"
                  value="microsoft"
                  size="lg"
                  variant="outline"
                >
                  Continue with Microsoft
                  <ArrowRight aria-hidden />
                </Button>
              </>
            ) : (
              <>
                <Field
                  label="Authenticator or recovery code"
                  name="code"
                  icon={KeyRound}
                  placeholder="Enter your code if required"
                  autoComplete="one-time-code"
                  maxLength={128}
                />
                <Button type="submit" size="lg">
                  Continue
                  <ArrowRight aria-hidden />
                </Button>
              </>
            )}
          </fieldset>
          {busy && (
            <p
              className="flex gap-2 items-center justify-center text-muted"
              role="status"
            >
              <LoaderCircle aria-hidden className="motion-safe:animate-spin" />
              Please wait…
            </p>
          )}
          {failed && (
            <p role="alert" className="flex items-start gap-2 text-danger">
              <CircleAlert aria-hidden className="mt-0.5" />
              {failed}
            </p>
          )}
          {!start && failed && restart}
        </form>
      )}
    </Panel>
  );
}
