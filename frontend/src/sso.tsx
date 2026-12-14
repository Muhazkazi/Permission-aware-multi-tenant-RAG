import { useState, type FormEvent } from "react";
import { Building2, ShieldCheck } from "lucide-react";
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
    <Link to="/sso" onClick={() => setFailed("")}>
      Start again
    </Link>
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
      icon={ShieldCheck}
      footer={<Link to="/sign-in">Back to sign in</Link>}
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
                  type="password"
                  maxLength={128}
                  autoComplete="off"
                  hint="Only for new accounts. Paste the code from your invitation."
                />
                <Button
                  type="submit"
                  value="google"
                  size="lg"
                  variant="outline"
                >
                  Continue with Google
                </Button>
                <Button
                  type="submit"
                  value="microsoft"
                  size="lg"
                  variant="outline"
                >
                  Continue with Microsoft
                </Button>
              </>
            ) : (
              <>
                <Field
                  label="Authenticator or recovery code"
                  name="code"
                  autoComplete="one-time-code"
                  maxLength={128}
                />
                <Button type="submit" size="lg">
                  Continue
                </Button>
              </>
            )}
          </fieldset>
          {failed && <p role="alert">{failed}</p>}
          {!start && failed && restart}
        </form>
      )}
    </Panel>
  );
}
