import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { agentPrompt, bytes, post, type App, type Format } from "../../api";
import { useInfo } from "../../info";
import { Banner, Card, CopyButton, Field, Icon, PageHead, type IconName } from "../../ui";
import { useConsole } from "./Layout";

const STEPS: [string, IconName][] = [["Name", "file"], ["Services", "apps"], ["USSD", "ussd"], ["Keys", "key"]];

function Steps({ at }: { at: number }) {
  return (
    <ol className="wizard-steps" aria-label="Steps">
      {STEPS.map(([s, icon], i) => (
        <li key={s} className={i < at ? "done" : i === at ? "now" : ""} aria-current={i === at ? "step" : undefined}>
          <span className="step-dot">{i < at ? <Icon name="check" size={14} /> : <Icon name={icon} size={15} />}</span>{s}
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
  const [on, setOn] = useState({ sms: false, storage: false, email: false, payments: false });
  const [url, setUrl] = useState("");
  const [format, setFormat] = useState<Format>("gateway");
  const [option, setOption] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [made, setMade] = useState<App | null>(null);
  const crumb = <><Link to="/console/apps">Apps</Link><Icon name="next" size={12} />New</>;

  if (me.apps.length >= me.max_apps && !made) {
    return (
      <>
        <PageHead title="New app" crumb={crumb} />
        <Banner tone="warn" title={`You have ${me.max_apps} of ${me.max_apps} apps`}>Change one you already have instead.</Banner>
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

  const services: [keyof typeof on, string, string, IconName][] = [
    ["sms", "SMS", `${limits.sms_daily} a day, Ghana numbers`, "sms"],
    ["storage", "Storage", `${bytes(limits.storage_bytes)}, ${bytes(limits.file_bytes)} a file`, "storage"],
    ["email", "Email", `${limits.email_daily} recipients a day`, "email"],
    ["payments", "Payments", "Mobile Money and card, in cedis", "payments"],
  ];

  return (
    <>
      <PageHead title="New app" crumb={crumb} />
      <Steps at={step} />

      {step === 0 && (
        <form className="card wizard" onSubmit={(e) => { e.preventDefault(); setStep(1); }}>
          <Field label="App name" hint="Shown on the USSD menu.">
            <input required minLength={2} maxLength={24} autoFocus placeholder="Air Quality Watch" value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <div className="wizard-nav">
            <Link to="/console/apps" className="btn btn-secondary">Cancel</Link>
            <button className="btn btn-primary">Next<Icon name="next" /></button>
          </div>
        </form>
      )}

      {step === 1 && (
        <div className="card wizard">
          <h2>What does {name} use?</h2>
          <div className="pick-grid">
            {services.map(([k, label, hint, icon]) => (
              <button key={k} type="button" className="pick" aria-pressed={on[k]} onClick={() => setOn({ ...on, [k]: !on[k] })}>
                <span className="pick-top"><span className="icon-tile"><Icon name={icon} size={20} /></span><span className="tick">{on[k] && <Icon name="check" size={13} />}</span></span>
                <strong>{label}</strong>
                <small>{hint}</small>
              </button>
            ))}
          </div>
          <p className="muted small">Change these any time.</p>
          <div className="wizard-nav">
            <button className="btn btn-secondary" onClick={() => setStep(0)}><Icon name="back" />Back</button>
            <button className="btn btn-primary" onClick={() => setStep(2)}>Next<Icon name="next" /></button>
          </div>
        </div>
      )}

      {step === 2 && (
        <form className="card wizard" onSubmit={create}>
          <h2>USSD <span className="muted small">optional</span></h2>
          <Field label="Endpoint URL" hint="Public https. We POST each screen to it.">
            <input type="url" className="mono" maxLength={300} placeholder="https://your-backend.com/ussd" value={url} onChange={(e) => setUrl(e.target.value)} />
          </Field>
          <Field label="Format">
            <select value={format} onChange={(e) => setFormat(e.target.value as Format)}>
              {formats.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </Field>
          <Field label="Menu number" hint={<>Empty means simulator only. {me.taken.length > 0 && `Taken: ${me.taken.join(", ")}.`}</>}>
            <input type="number" min={0} max={99} step={1} inputMode="numeric" value={option} disabled={!url} onChange={(e) => setOption(e.target.value)} />
          </Field>
          {option && <p className="muted small note"><Icon name="dial" />Direct dial: <span className="mono">{service_code.replace("#", `*${option}#`)}</span></p>}
          {error && <p className="error" role="alert"><Icon name="alert" />{error}</p>}
          <div className="wizard-nav">
            <button type="button" className="btn btn-secondary" onClick={() => setStep(1)}><Icon name="back" />Back</button>
            <button className="btn btn-primary" disabled={busy}><Icon name="check" />{busy ? "Creating…" : "Create app"}</button>
          </div>
        </form>
      )}

      {step === 3 && made && (
        <div className="stack wizard">
          <Card className="stack">
            <div className="row"><span className="ok-dot"><Icon name="check" size={20} /></span><h2>{made.name} is ready</h2></div>
            <Field label="App ID"><div className="copy-field"><code>{made.id}</code><CopyButton text={made.id} label="App ID" iconOnly /></div></Field>
            <Field label="Secret"><div className="copy-field"><code>{made.secret}</code><CopyButton text={made.secret} label="Secret" iconOnly /></div></Field>
            <Banner tone="warn" title="Keep the secret on your server">Send it as X-App-Secret from your backend only.</Banner>
          </Card>
          <div className="wizard-nav">
            <CopyButton text={agentPrompt} label="Agent prompt">Agent prompt</CopyButton>
            <button className="btn btn-primary" onClick={() => navigate(`/console/apps/${made.id}`)}>Open {made.name}<Icon name="next" /></button>
          </div>
        </div>
      )}
    </>
  );
}
