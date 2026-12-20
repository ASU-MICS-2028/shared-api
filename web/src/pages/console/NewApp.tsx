import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { agentPrompt, bytes, post, type App, type Format } from "../../api";
import { useInfo } from "../../info";
import { Banner, Card, CopyButton, Field, Icon, PageHead, Toggle } from "../../ui";
import { useConsole } from "./Layout";

const STEPS = ["Name", "Features", "USSD", "Done"];

function Steps({ at }: { at: number }) {
  return (
    <ol className="wizard-steps" aria-label="Steps">
      {STEPS.map((s, i) => (
        <li key={s} className={i < at ? "done" : i === at ? "now" : ""} aria-current={i === at ? "step" : undefined}>
          <span className="step-dot">{i < at ? <Icon name="check" size={12} /> : i + 1}</span>{s}
        </li>
      ))}
    </ol>
  );
}

export const formats: [Format, string][] = [
  ["gateway", "Toolkit format (new endpoint)"],
  ["africastalking", "Africa's Talking (existing endpoint)"],
  ["nalo", "Nalo (existing endpoint)"],
];

export default function NewApp() {
  const { me, replaceApp } = useConsole();
  const { limits, service_code } = useInfo();
  const navigate = useNavigate();
  const [step, setStep] = useState(0);
  const [name, setName] = useState("");
  const [on, setOn] = useState({ sms: false, storage: false, email: false });
  const [url, setUrl] = useState("");
  const [format, setFormat] = useState<Format>("gateway");
  const [option, setOption] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [made, setMade] = useState<App | null>(null);

  if (me.apps.length >= me.max_apps && !made) {
    return (
      <>
        <PageHead title="New app" crumb={<Link to="/console/apps">Apps</Link>} />
        <Banner tone="warn" title={`You have ${me.max_apps} of ${me.max_apps} apps`}>
          Each person can have {me.max_apps}. Change one you already have instead.
        </Banner>
      </>
    );
  }

  const create = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const a = await post<App>("/api/apps", { name, url, format, option: option || null, ...on });
      replaceApp(a);
      setMade(a);
      setStep(3);
    } catch (err) {
      setError((err as Error).message);
    }
    setBusy(false);
  };

  const services: [keyof typeof on, string, string][] = [
    ["sms", "SMS", `Ghana numbers, ${limits.sms_daily} a day`],
    ["storage", "File storage", `${bytes(limits.storage_bytes)}, ${bytes(limits.file_bytes)} per file`],
    ["email", "Email", `From @asumics.online, ${limits.email_daily} recipients a day`],
  ];

  return (
    <>
      <PageHead title="New app" crumb={<Link to="/console/apps">Apps</Link>} />
      <Steps at={step} />

      {step === 0 && (
        <form className="card wizard" onSubmit={(e) => { e.preventDefault(); setStep(1); }}>
          <Field label="App name" hint="This is what people see on the USSD menu, so keep it short.">
            <input required minLength={2} maxLength={24} autoFocus placeholder="Air Quality Watch" value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <div className="wizard-nav"><Link to="/console/apps" className="btn btn-secondary">Cancel</Link><button className="btn btn-primary">Continue</button></div>
        </form>
      )}

      {step === 1 && (
        <div className="card wizard">
          <h2>What does {name} use?</h2>
          <p className="muted">You can change these any time.</p>
          {services.map(([k, label, hint]) => (
            <div className="kv" key={k}>
              <div><strong>{label}</strong><p className="muted small">{hint}</p></div>
              <Toggle label={label} checked={on[k]} onChange={(v) => setOn({ ...on, [k]: v })} />
            </div>
          ))}
          <div className="wizard-nav"><button className="btn btn-secondary" onClick={() => setStep(0)}>Back</button><button className="btn btn-primary" onClick={() => setStep(2)}>Continue</button></div>
        </div>
      )}

      {step === 2 && (
        <form className="card wizard" onSubmit={create}>
          <h2>USSD</h2>
          <p className="muted">Leave this empty if {name} doesn't need a USSD menu.</p>
          <Field label="Endpoint URL" hint="A public https address on your backend. We POST each screen to it.">
            <input type="url" maxLength={300} placeholder="https://your-backend.com/ussd" value={url} onChange={(e) => setUrl(e.target.value)} />
          </Field>
          <Field label="Format">
            <select value={format} onChange={(e) => setFormat(e.target.value as Format)}>
              {formats.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </Field>
          <Field label="Menu number" hint={<>Empty means simulator only. Test there first. {me.taken.length > 0 && `Taken: ${me.taken.join(", ")}.`}</>}>
            <input type="number" min={0} max={99} step={1} placeholder="Empty = simulator only" value={option} disabled={!url} onChange={(e) => setOption(e.target.value)} />
          </Field>
          {option && <p className="muted small">People will be able to dial it directly on <span className="mono">{service_code.replace("#", `*${option}#`)}</span>.</p>}
          {error && <p className="error" role="alert">{error}</p>}
          <div className="wizard-nav"><button type="button" className="btn btn-secondary" onClick={() => setStep(1)}>Back</button><button className="btn btn-primary" disabled={busy}>Create app</button></div>
        </form>
      )}

      {step === 3 && made && (
        <div className="stack wizard">
          <Card className="stack">
            <div className="row"><span className="ok-dot"><Icon name="check" size={16} /></span><div><h2>{made.name} is ready</h2><p className="muted small">Put the ID and secret in your backend's settings.</p></div></div>
            <Field label="App ID"><div className="copy-field"><code>{made.id}</code><CopyButton text={made.id} label="App ID" /></div></Field>
            <Field label="Secret"><div className="copy-field"><code>{made.secret}</code><CopyButton text={made.secret} label="Secret" /></div></Field>
            <Banner tone="warn" title="Keep the secret on your server">
              Send it in the X-App-Secret header from your backend, never from a browser or mobile app. You can see it again on the app's page.
            </Banner>
          </Card>
          <Card className="row-between">
            <div><h3>Next: hand it to your AI tool</h3><p className="muted small">The agent prompt has the whole API.</p></div>
            <CopyButton text={agentPrompt} label="Agent prompt">Copy agent prompt</CopyButton>
          </Card>
          <div className="wizard-nav"><button className="btn btn-primary" onClick={() => navigate(`/console/apps/${made.id}`)}>Go to app</button></div>
        </div>
      )}
    </>
  );
}
