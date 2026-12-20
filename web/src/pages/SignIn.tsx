import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { post } from "../api";
import { useInfo } from "../info";
import { Banner, Field, Mark } from "../ui";
import { PublicPage } from "./Public";

export default function SignIn() {
  const { services } = useInfo();
  const navigate = useNavigate();
  const [step, setStep] = useState<"email" | "code">("email");
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const run = (work: () => Promise<void>) => async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      await work();
    } catch (err) {
      setError((err as Error).message);
    }
    setBusy(false);
  };

  const askForCode = run(async () => {
    await post("/api/login", { email: email.trim() });
    setCode("");
    setStep("code");
  });
  const verify = run(async () => {
    await post("/api/login/verify", { email: email.trim(), code });
    navigate("/console");
  });

  return (
    <PublicPage>
      <div className="centre">
        <div className="card sign-card">
          <Mark size={28} />
          {step === "email" ? (
            <form onSubmit={askForCode} className="stack">
              <div>
                <h1>Sign in to the toolkit</h1>
                <p className="sub">Everyone on the class list has access.</p>
              </div>
              {!services.sign_in && <Banner tone="warn" title="Sign-in isn't set up on the gateway yet" />}
              <Field label="Class email">
                <input type="email" required maxLength={254} autoComplete="email" autoFocus
                  value={email} onChange={(e) => setEmail(e.target.value)} />
              </Field>
              <button className="btn btn-primary btn-lg" disabled={busy}>Send me a code</button>
              {error && <p className="error" role="alert">{error}</p>}
              <p className="muted small">We email a 6-digit code that works for 10 minutes. Check your spam folder too.</p>
            </form>
          ) : (
            <form onSubmit={verify} className="stack">
              <div>
                <h1>Check your email</h1>
                <p className="sub">If <strong>{email}</strong> is on the class list, a 6-digit code is on its way.</p>
              </div>
              <Field label="Code">
                <input className="code-input mono" required inputMode="numeric" autoComplete="one-time-code" maxLength={10} autoFocus
                  value={code} onChange={(e) => setCode(e.target.value)} />
              </Field>
              <button className="btn btn-primary btn-lg" disabled={busy}>Verify and continue</button>
              {error && <p className="error" role="alert">{error}</p>}
              <button type="button" className="link" onClick={() => { setStep("email"); setError(""); }}>
                Use a different email, or ask for another code
              </button>
            </form>
          )}
        </div>
      </div>
    </PublicPage>
  );
}
