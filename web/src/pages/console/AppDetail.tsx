import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, NavLink, useParams } from "react-router-dom";
import { agentPrompt, api, bytes, patch, post, when, type Activity, type App, type Format } from "../../api";
import { useInfo } from "../../info";
import { Banner, Bar, Card, Chip, CopyButton, Field, PageHead, Simulator, Toggle, useToast } from "../../ui";
import { useConsole } from "./Layout";
import { formats } from "./NewApp";
import { appStatus } from "./shared";

const TABS = [["", "Overview"], ["ussd", "USSD"], ["sms", "SMS"], ["storage", "Storage"], ["email", "Email"]];

export default function AppDetail() {
  const { id = "", tab = "" } = useParams();
  const { me, replaceApp } = useConsole();
  const app = me.apps.find((a) => a.id === id);
  const [activity, setActivity] = useState<Activity | null>(null);
  useEffect(() => { if (app) api<Activity>(`/api/apps/${id}/activity`).then(setActivity).catch(() => {}); }, [id, tab, app]);

  if (!app) {
    return <><PageHead title="App not found" crumb={<Link to="/console/apps">Apps</Link>} />
      <p className="muted">You have no app with the ID <code>{id}</code>.</p></>;
  }
  const save = async (changes: Partial<App>) => replaceApp(await patch<App>(`/api/apps/${app.id}`, changes));

  return (
    <>
      <PageHead crumb={<><Link to="/console/apps">Apps</Link> / {app.name}</>}
        title={<span className="row">{app.name} {appStatus(app)}</span>}
        sub={<span className="mono">{app.id}</span>}
        actions={<CopyButton text={agentPrompt} label="Agent prompt">Copy agent prompt</CopyButton>} />
      <nav className="tabs" aria-label="App sections">
        {TABS.map(([t, label]) => (
          <NavLink key={t} end to={`/console/apps/${app.id}${t ? "/" + t : ""}`} className={() => `tab ${tab === t ? "on" : ""}`}>{label}</NavLink>
        ))}
      </nav>
      {tab === "" && <Overview app={app} save={save} activity={activity} />}
      {tab === "ussd" && <Ussd app={app} save={save} />}
      {tab === "sms" && <Service app={app} save={save} kind="sms" activity={activity} />}
      {tab === "storage" && <Service app={app} save={save} kind="storage" activity={activity} />}
      {tab === "email" && <Service app={app} save={save} kind="email" activity={activity} />}
    </>
  );
}

type Save = (changes: Partial<App>) => Promise<void>;

function useSaver(save: Save) {
  const toast = useToast();
  const [error, setError] = useState("");
  const run = async (changes: Partial<App>, done = "Saved") => {
    setError("");
    try {
      await save(changes);
      toast(done);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return { run, error };
}

function Overview({ app, save, activity }: { app: App; save: Save; activity: Activity | null }) {
  const { replaceApp } = useConsole();
  const { limits } = useInfo();
  const toast = useToast();
  const { run, error } = useSaver(save);
  const [shown, setShown] = useState(false);
  const [name, setName] = useState(app.name);
  const u = activity?.usage;

  const rotate = async () => {
    if (!confirm(`Replace the secret for ${app.name}? The old one stops working at once, so your backend needs the new one.`)) return;
    replaceApp(await post<App>(`/api/apps/${app.id}/secret`));
    setShown(true);
    toast("New secret ready. Copy it into your backend");
  };

  return (
    <div className="stack">
      <div className="grid-fixed3">
        <Card className="stack">
          <h3>Credentials</h3>
          <Field label="App ID"><div className="copy-field"><code>{app.id}</code><CopyButton text={app.id} label="App ID" /></div></Field>
          <Field label="Secret · send it from your server only">
            <div className="copy-field"><code>{shown ? app.secret : "••••••••••••••••"}</code></div>
          </Field>
          <div className="row">
            <button type="button" className="btn btn-secondary" onClick={() => setShown(!shown)}>{shown ? "Hide" : "Show"}</button>
            <CopyButton text={app.secret} label="Secret" />
            <button type="button" className="btn btn-danger" onClick={rotate}>Rotate</button>
          </div>
          <p className="muted small">Rotating stops the old secret at once.</p>
        </Card>
        <Card className="stack">
          <h3>Features</h3>
          {([["sms", "SMS"], ["storage", "Storage"], ["email", "Email"]] as const).map(([k, label]) => (
            <div className="kv" key={k}><span>{label}</span>
              <Toggle label={label} checked={app[k]} onChange={(v) => run({ [k]: v }, `${label} ${v ? "on" : "off"}`)} /></div>
          ))}
          <div className="kv"><span>USSD</span><Link to={`/console/apps/${app.id}/ussd`}>{app.url ? "Set up" : "Add an endpoint"}</Link></div>
          {error && <p className="error" role="alert">{error}</p>}
        </Card>
        <form className="card stack" onSubmit={(e: FormEvent) => { e.preventDefault(); run({ name }); }}>
          <h3>Name</h3>
          <Field label="App name" hint="Shown on the USSD menu.">
            <input required minLength={2} maxLength={24} value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <button className="btn btn-secondary" disabled={name.trim() === app.name}>Save name</button>
        </form>
      </div>
      <div className="grid-fixed3">
        <Card className="stat"><span className="stat-label">SMS today</span><span className="stat-value">{u?.sms_today ?? "–"}<small> / {limits.sms_daily}</small></span><Bar value={u?.sms_today ?? 0} max={limits.sms_daily} tone="accent" /></Card>
        <Card className="stat"><span className="stat-label">Email recipients today</span><span className="stat-value">{u?.emails_today ?? "–"}<small> / {limits.email_daily}</small></span><Bar value={u?.emails_today ?? 0} max={limits.email_daily} /></Card>
        <Card className="stat"><span className="stat-label">Storage</span><span className="stat-value">{bytes(u?.storage_bytes ?? 0)}<small> / {bytes(limits.storage_bytes)}</small></span><Bar value={u?.storage_bytes ?? 0} max={limits.storage_bytes} /></Card>
      </div>
    </div>
  );
}

function Ussd({ app, save }: { app: App; save: Save }) {
  const { me } = useConsole();
  const { service_code } = useInfo();
  const { run, error } = useSaver(save);
  const [url, setUrl] = useState(app.url);
  const [format, setFormat] = useState<Format>(app.format);
  const [option, setOption] = useState(app.option ?? "");
  const taken = me.taken.filter((n) => n !== app.option);

  return (
    <div className="split">
      <form className="card stack" onSubmit={(e) => { e.preventDefault(); run({ url, format, option: option === "" ? null : String(option) }); }}>
        <h3>Endpoint</h3>
        <Field label="Endpoint URL" hint="Public https. Reply within 4 seconds, in under 160 characters.">
          <input type="url" className="mono" maxLength={300} placeholder="https://your-backend.com/ussd" value={url} onChange={(e) => setUrl(e.target.value)} />
        </Field>
        <Field label="Format">
          <select value={format} onChange={(e) => setFormat(e.target.value as Format)}>
            {formats.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </Field>
        <Field label="Menu number" hint={<>Empty keeps it a sandbox app you test in the simulator. {taken.length > 0 && `Taken: ${taken.join(", ")}.`}</>}>
          <input type="number" min={0} max={99} step={1} placeholder="Empty = simulator only" value={option} onChange={(e) => setOption(e.target.value)} />
        </Field>
        {app.option !== null && <Banner tone="ok" title={`Live as ${app.option}. ${app.name}`}>Anyone can dial <span className="mono">{service_code}</span> and pick it, or dial <span className="mono">{service_code.replace("#", `*${app.option}#`)}</span> straight in.</Banner>}
        {error && <p className="error" role="alert">{error}</p>}
        <div className="row"><button className="btn btn-primary">Save</button></div>
      </form>
      <div className="side-col stack">
        <Simulator appId={app.id} caption={`Simulator · ${app.id}`} serviceCode={service_code} />
        <p className="muted small">With your app ID, Dial goes straight to your app, even without a menu number. Its requests are marked <code>simulated: true</code>.</p>
      </div>
    </div>
  );
}

const KIND = {
  sms: { label: "SMS", doc: "/docs#sms", text: "Send to Ghana numbers from your backend." },
  storage: { label: "Storage", doc: "/docs#storage", text: "A private space for your app's files." },
  email: { label: "Email", doc: "/docs#email", text: "Send HTML email from an @asumics.online address." },
} as const;

function Service({ app, save, kind, activity }: { app: App; save: Save; kind: keyof typeof KIND; activity: Activity | null }) {
  const { limits, services } = useInfo();
  const { run, error } = useSaver(save);
  const k = KIND[kind];
  const u = activity?.usage;

  if (!app[kind]) {
    return (
      <Card className="empty">
        <h2>{k.label} is off for {app.name}</h2>
        <p className="muted">{k.text}</p>
        <div className="row"><button className="btn btn-primary" onClick={() => run({ [kind]: true }, `${k.label} on`)}>Turn on {k.label}</button>
          <Link className="btn btn-secondary" to={k.doc}>Read the docs</Link></div>
        {error && <p className="error" role="alert">{error}</p>}
      </Card>
    );
  }

  let meter: ReactNode, table: ReactNode;
  if (kind === "sms") {
    meter = <Meter label="SMS sent today" value={u?.sms_today ?? 0} max={limits.sms_daily} />;
    table = <Log empty="No SMS sent yet." head={["When", "To", "Result"]}
      rows={(activity?.sms ?? []).map((s) => [when(s.at), <span className="mono">{s.to}</span>, s.ok ? <Chip tone="ok">Sent</Chip> : <Chip tone="err">Refused, not counted</Chip>])} />;
  } else if (kind === "email") {
    meter = <Meter label="Email recipients today" value={u?.emails_today ?? 0} max={limits.email_daily} />;
    table = <Log empty="No email sent yet." head={["When", "Recipients", "Result"]}
      rows={(activity?.emails ?? []).map((m) => [when(m.at), String(m.recipients), m.ok ? <Chip tone="ok">Sent</Chip> : <Chip tone="err">Refused, not counted</Chip>])} />;
  } else {
    meter = <Meter label="Storage used" value={u?.storage_bytes ?? 0} max={limits.storage_bytes} fmt={bytes} />;
    table = <Log empty="No files yet. Upload from your backend with PUT /api/apps/<id>/files/<name>." head={["Name", "Size", "Type", "Uploaded"]}
      rows={(activity?.files ?? []).map((f) => [<span className="mono">{f.name}</span>, bytes(f.size), f.content_type, when(f.created_at)])} />;
  }

  return (
    <div className="stack">
      {!services[kind] && <Banner tone="warn" title={`${k.label} isn't set up on the gateway yet`}>Calls answer 503 until it is.</Banner>}
      <div className="split">
        {meter}
        <Card className="stack">
          <div className="kv"><span><strong>{k.label}</strong> is on</span><Toggle label={k.label} checked onChange={() => run({ [kind]: false }, `${k.label} off`)} /></div>
          <p className="muted small">{k.text} {kind === "storage" ? `Files can be up to ${bytes(limits.file_bytes)} each.` : "Limits reset at midnight UTC. Refused sends don't count."}</p>
          <Link to={k.doc}>How to call it</Link>
          {error && <p className="error" role="alert">{error}</p>}
        </Card>
      </div>
      {table}
    </div>
  );
}

function Meter({ label, value, max, fmt = String }: { label: string; value: number; max: number; fmt?: (n: number) => string }) {
  return (
    <Card className="stat">
      <span className="stat-label">{label}</span>
      <span className="stat-value">{fmt(value)}<small> / {fmt(max)}</small></span>
      <Bar value={value} max={max} tone="accent" />
    </Card>
  );
}

function Log({ head, rows, empty }: { head: string[]; rows: ReactNode[][]; empty: string }) {
  if (!rows.length) return <Card><p className="muted">{empty}</p></Card>;
  return (
    <div className="table-wrap">
      <table className="table">
        <thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}
