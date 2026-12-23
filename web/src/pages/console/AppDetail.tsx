import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, NavLink, useNavigate, useParams } from "react-router-dom";
import { agentPrompt, api, bytes, del, patch, post, when, type Activity, type App, type Format } from "../../api";
import { useInfo } from "../../info";
import { Action, Banner, Bar, ButtonLink, Card, Chip, CopyButton, Field, Icon, PageHead, Simulator, Stat, Toggle, useConfirm, useToast, type IconName } from "../../ui";
import { useConsole } from "./Layout";
import { formats } from "./NewApp";
import { appStatus } from "./shared";

const TABS: [string, string, IconName][] = [["", "Overview", "home"], ["ussd", "USSD", "ussd"], ["sms", "SMS", "sms"], ["storage", "Storage", "storage"], ["email", "Email", "email"], ["payments", "Payments", "payments"]];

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
      <PageHead crumb={<><Link to="/console/apps">Apps</Link><Icon name="next" size={12} />{app.name}</>}
        title={<span className="row">{app.name} {appStatus(app)}</span>}
        sub={<span className="mono">{app.id}</span>}
        actions={<><ButtonLink to={`/console/logs?app=${app.id}`} icon="logs">Logs</ButtonLink>
          <CopyButton text={agentPrompt} label="Agent prompt">Agent prompt</CopyButton></>} />
      <nav className="tabs" aria-label="App sections">
        {TABS.map(([t, label, icon]) => (
          <NavLink key={t} end to={`/console/apps/${app.id}${t ? "/" + t : ""}`} className={() => `tab ${tab === t ? "on" : ""}`}>
            <Icon name={icon} />{label}
            {t && t !== "ussd" && <span className={`count`}>{app[t as "sms" | "storage" | "email" | "payments"] ? "on" : "off"}</span>}
          </NavLink>
        ))}
      </nav>
      {tab === "" && <Overview app={app} save={save} activity={activity} />}
      {tab === "ussd" && <Ussd app={app} save={save} />}
      {tab === "sms" && <Service app={app} save={save} kind="sms" activity={activity} />}
      {tab === "storage" && <Service app={app} save={save} kind="storage" activity={activity} />}
      {tab === "email" && <Service app={app} save={save} kind="email" activity={activity} />}
      {tab === "payments" && <Service app={app} save={save} kind="payments" activity={activity} />}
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

const Err = ({ error }: { error: string }) => (error ? <p className="error" role="alert"><Icon name="alert" />{error}</p> : null);

function Overview({ app, save, activity }: { app: App; save: Save; activity: Activity | null }) {
  const { me, replaceApp, removeApp } = useConsole();
  const { limits } = useInfo();
  const toast = useToast();
  const confirm = useConfirm();
  const navigate = useNavigate();
  const { run, error } = useSaver(save);
  const [shown, setShown] = useState(false);
  const [name, setName] = useState(app.name);
  const u = activity?.usage;

  const askRotate = () => confirm({ title: `Replace the secret for ${app.name}?`, icon: "rotate", confirm: "Rotate secret",
    body: "The old secret stops working at once. Put the new one in your backend straight after." });
  const rotate = async () => {
    replaceApp(await post<App>(`/api/apps/${app.id}/secret`));
    setShown(true);
    toast("New secret ready. Put it in your backend");
  };

  const askRemove = () => confirm({
    title: `Delete ${app.name}?`, confirm: "Delete app", type: app.name,
    body: <>Its {app.option !== null ? `menu number ${app.option}, ` : ""}keys, stored files and history go for good. Calls with its secret answer 404.</>,
  });
  const remove = async () => {
    await del(`/api/apps/${app.id}`);
    removeApp(app.id);
    toast(`${app.name} deleted`);
    navigate("/console/apps");
  };

  const services: ["sms" | "storage" | "email" | "payments", string, IconName][] = [["sms", "SMS", "sms"], ["storage", "Storage", "storage"], ["email", "Email", "email"], ["payments", "Payments", "payments"]];

  return (
    <div className="stack">
      <div className="grid-fixed3">
        <Card className="stack">
          <h3 className="row"><Icon name="key" />Keys</h3>
          <Field label="App ID"><div className="copy-field"><code>{app.id}</code><CopyButton text={app.id} label="App ID" iconOnly /></div></Field>
          <Field label="Secret">
            <div className="copy-field">
              <code>{shown ? app.secret : "••••••••••••••••"}</code>
              <button type="button" className="btn btn-secondary btn-icon" onClick={() => setShown(!shown)} aria-label={shown ? "Hide secret" : "Show secret"} title={shown ? "Hide" : "Show"}>
                <Icon name={shown ? "hide" : "show"} />
              </button>
              <CopyButton text={app.secret} label="Secret" iconOnly />
            </div>
          </Field>
          <div className="row">
            <Action kind="danger" icon="rotate" busy="Rotating…" ask={askRotate} run={rotate}>Rotate secret</Action>
          </div>
          <p className="muted small note"><Icon name="shield" size={14} />Server-side only. Rotating stops the old one at once.</p>
        </Card>
        <Card className="stack">
          <h3 className="row"><Icon name="apps" />Services</h3>
          <div className="icon-list">
            {services.map(([k, label, icon]) => (
              <div className="icon-row" key={k}>
                <span className="icon-tile"><Icon name={icon} /></span>
                <span className="row-text">{label}</span>
                <Toggle label={label} checked={app[k]} onChange={(v) => run({ [k]: v }, `${label} ${v ? "on" : "off"}`)} />
              </div>
            ))}
            <Link className="icon-row" to={`/console/apps/${app.id}/ussd`}>
              <span className="icon-tile"><Icon name="ussd" /></span>
              <span className="row-text">USSD<small>{app.url ? (app.option !== null ? `Menu ${app.option}` : "Sandbox") : "No endpoint yet"}</small></span>
              <Icon name="next" />
            </Link>
          </div>
          <Err error={error} />
        </Card>
        <form className="card stack" onSubmit={(e: FormEvent) => { e.preventDefault(); run({ name }); }}>
          <h3 className="row"><Icon name="file" />Name</h3>
          <Field label="App name" hint="Shown on the USSD menu.">
            <input required minLength={2} maxLength={24} value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <div className="row"><button className="btn btn-secondary" disabled={name.trim() === app.name}><Icon name="save" />Save</button></div>
        </form>
      </div>
      <div className="grid-fixed3">
        <Stat icon="sms" label="SMS today" value={u?.sms_today ?? "–"} of={limits.sms_daily}><Bar value={u?.sms_today ?? 0} max={limits.sms_daily} /></Stat>
        <Stat icon="email" label="Emails today" value={u?.emails_today ?? "–"} of={limits.email_daily}><Bar value={u?.emails_today ?? 0} max={limits.email_daily} /></Stat>
        <Stat icon="storage" label="Stored" value={bytes(u?.storage_bytes ?? 0)} of={bytes(limits.storage_bytes)}><Bar value={u?.storage_bytes ?? 0} max={limits.storage_bytes} /></Stat>
      </div>
      <Card className="danger-zone row-between">
        <span className="row"><span className="icon-tile"><Icon name="trash" /></span>
          <span><strong>Delete this app</strong><br /><span className="muted small">Frees its menu number and one of your {me.max_apps} app slots.</span></span></span>
        <Action kind="danger" icon="trash" busy="Deleting…" ask={askRemove} run={remove}>Delete app</Action>
      </Card>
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
        {app.option !== null
          ? <Banner tone="ok" title={`Live as menu ${app.option}`}>Direct dial <span className="mono">{service_code.replace("#", `*${app.option}#`)}</span></Banner>
          : <Banner tone="info" title="Sandbox">Only the simulator reaches it until you take a menu number.</Banner>}
        <div className="facts" aria-label="Limits">
          <span className="fact"><Icon name="clock" size={14} />Reply in 4 s</span>
          <span className="fact"><Icon name="hash" size={14} />160 characters</span>
          <span className="fact"><Icon name="shield" size={14} />Public https</span>
        </div>
        <Field label="Endpoint URL">
          <input type="url" className="mono" maxLength={300} placeholder="https://your-backend.com/ussd" value={url} onChange={(e) => setUrl(e.target.value)} />
        </Field>
        <Field label="Format">
          <select value={format} onChange={(e) => setFormat(e.target.value as Format)}>
            {formats.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </Field>
        <Field label="Menu number" hint={taken.length > 0 ? `Taken: ${taken.join(", ")}` : undefined}>
          <input type="number" min={0} max={99} step={1} inputMode="numeric" placeholder="Empty = sandbox" value={option} onChange={(e) => setOption(e.target.value)} />
        </Field>
        <Err error={error} />
        <div className="row"><button className="btn btn-primary"><Icon name="save" />Save</button>
          <Link to="/console/docs#ussd" className="link"><Icon name="docs" size={14} />Request format</Link></div>
      </form>
      <div className="side-col stack">
        <Simulator appId={app.id} caption={`Dials ${app.name} directly`} serviceCode={service_code} />
      </div>
    </div>
  );
}

const KIND = {
  sms: { label: "SMS", doc: "/console/docs#sms", icon: "sms", text: "Send to Ghana numbers from your backend." },
  storage: { label: "Storage", doc: "/console/docs#storage", icon: "storage", text: "A private space for your app's files." },
  email: { label: "Email", doc: "/console/docs#email", icon: "email", text: "HTML email from an @asumics.online address." },
  payments: { label: "Payments", doc: "/console/docs#payments", icon: "payments", text: "Take Mobile Money and card payments in cedis." },
} as const;

function Service({ app, save, kind, activity }: { app: App; save: Save; kind: keyof typeof KIND; activity: Activity | null }) {
  const { limits, services, payments_live } = useInfo();
  const { run, error } = useSaver(save);
  const k = KIND[kind];
  const u = activity?.usage;

  if (!app[kind]) {
    return (
      <Card className="empty">
        <span className="icon-tile"><Icon name={k.icon} size={26} /></span>
        <h2>{k.label} is off</h2>
        <p className="muted">{k.text}</p>
        <div className="row"><button className="btn btn-primary" onClick={() => run({ [kind]: true }, `${k.label} on`)}><Icon name="check" />Turn on {k.label}</button>
          <Link className="btn btn-secondary" to={k.doc}><Icon name="docs" />Docs</Link></div>
        <Err error={error} />
      </Card>
    );
  }

  const sent = (ok: boolean) => (ok ? <Chip tone="ok" icon="check">Sent</Chip> : <Chip tone="err" icon="alert">Refused, not counted</Chip>);
  let meter: ReactNode, table: ReactNode;
  if (kind === "sms") {
    meter = <Stat icon="sms" label="Sent today" value={u?.sms_today ?? 0} of={limits.sms_daily}><Bar value={u?.sms_today ?? 0} max={limits.sms_daily} /></Stat>;
    table = <Log icon="inbox" empty="No SMS yet." head={["When", "To", "Result"]}
      rows={(activity?.sms ?? []).map((s) => [when(s.at), <span className="mono">{s.to}</span>, sent(s.ok)])} />;
  } else if (kind === "email") {
    meter = <Stat icon="email" label="Recipients today" value={u?.emails_today ?? 0} of={limits.email_daily}><Bar value={u?.emails_today ?? 0} max={limits.email_daily} /></Stat>;
    table = <Log icon="inbox" empty="No email yet." head={["When", "Recipients", "Result"]}
      rows={(activity?.emails ?? []).map((m) => [when(m.at), String(m.recipients), sent(m.ok)])} />;
  } else if (kind === "payments") {
    const paid = (activity?.payments ?? []).filter((p) => p.status === "paid").length;
    meter = <Stat icon="payments" label="Paid, of the last 20" value={paid} />;
    const tone = { paid: "ok", failed: "err", pending: "neutral" } as const;
    table = <Log icon="payments" empty="No payments yet." head={["When", "Reference", "GHS", "Status"]}
      rows={(activity?.payments ?? []).map((p) => [when(p.at), <span className="mono">{p.reference}</span>, p.amount.toFixed(2),
        <Chip tone={tone[p.status]}>{p.livemode ? p.status : `${p.status} (test)`}</Chip>])} />;
  } else {
    meter = <Stat icon="storage" label="Stored" value={bytes(u?.storage_bytes ?? 0)} of={bytes(limits.storage_bytes)}><Bar value={u?.storage_bytes ?? 0} max={limits.storage_bytes} /></Stat>;
    table = <Log icon="file" empty="No files yet. Upload from your backend." head={["Name", "Size", "Type", "Uploaded"]}
      rows={(activity?.files ?? []).map((f) => [<span className="mono">{f.name}</span>, bytes(f.size), f.content_type, when(f.created_at)])} />;
  }

  return (
    <div className="stack">
      {!services[kind] && <Banner tone="warn" title={`${k.label} isn't set up on the gateway yet`}>Calls answer 503 until it is.</Banner>}
      <div className="split">
        {meter}
        <Card className="icon-list">
          <div className="icon-row">
            <span className="icon-tile"><Icon name={k.icon} /></span>
            <span className="row-text"><strong>{k.label} is on</strong><small>{kind === "storage" ? `${bytes(limits.file_bytes)} a file` : kind === "payments" ? (payments_live ? "Live: real money" : "Test mode: no money moves") : "Resets at midnight UTC"}</small></span>
            <Toggle label={k.label} checked onChange={() => run({ [kind]: false }, `${k.label} off`)} />
          </div>
          <Link to={k.doc} className="icon-row">
            <span className="icon-tile"><Icon name="docs" /></span><span className="row-text">How to call it</span><Icon name="next" />
          </Link>
          <Err error={error} />
        </Card>
      </div>
      {table}
    </div>
  );
}

function Log({ head, rows, empty, icon }: { head: string[]; rows: ReactNode[][]; empty: string; icon: IconName }) {
  if (!rows.length) return <Card className="row muted"><Icon name={icon} size={20} />{empty}</Card>;
  return (
    <div className="table-wrap">
      <table className="table table-cards">
        <thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} data-label={head[j]}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}
