import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { post } from "../api";
import { useInfo } from "../info";
import { Banner, Field, Icon, Mark } from "../ui";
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
                <p className="sub">Anyone on the class list can sign in.</p>
              </div>
              {!services.sign_in && <Banner tone="warn" title="Sign-in isn't set up on the gateway yet" />}
              <Field label="Class email">
                <input type="email" required maxLength={254} autoComplete="email" autoFocus
                  value={email} onChange={(e) => setEmail(e.target.value)} />
              </Field>
              <button className="btn btn-primary btn-lg" disabled={busy}><Icon name="email" />{busy ? "Sending…" : "Email me a code"}</button>
              {error && <p className="error" role="alert"><Icon name="alert" />{error}</p>}
              <p className="muted small note"><Icon name="clock" />The code works for 10 minutes.</p>
            </form>
          ) : (
            <form onSubmit={verify} className="stack">
              <div>
                <h1>Check your email</h1>
                <p className="sub">If <strong>{email}</strong> is on the class list, a code is on its way. Check spam too.</p>
              </div>
              <Field label="Code">
                <input className="code-input mono" required inputMode="numeric" autoComplete="one-time-code" maxLength={10} autoFocus
                  value={code} onChange={(e) => setCode(e.target.value)} />
              </Field>
              <button className="btn btn-primary btn-lg" disabled={busy}><Icon name="key" />{busy ? "Checking…" : "Sign in"}</button>
              {error && <p className="error" role="alert"><Icon name="alert" />{error}</p>}
              <button type="button" className="link" onClick={() => { setStep("email"); setError(""); }}>
                <Icon name="back" />Different email, or a new code
              </button>
            </form>
          )}
        </div>
      </div>
    </PublicPage>
  );
}
