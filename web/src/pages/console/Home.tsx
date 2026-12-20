import { Link } from "react-router-dom";
import { agentPrompt, bytes } from "../../api";
import { useInfo } from "../../info";
import { Bar, Banner, ButtonLink, Card, CopyButton, Icon, PageHead } from "../../ui";
import { useConsole } from "./Layout";
import { AppCard, NewAppCard, useUsage } from "./shared";

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

export default function Home() {
  const { me } = useConsole();
  const { limits, services } = useInfo();
  const usage = useUsage();
  const name = me.email.split("@")[0].split(/[._]/)[0];
  const sum = (k: "sms_today" | "emails_today" | "storage_bytes") => usage?.apps.reduce((n, a) => n + a[k], 0) ?? 0;
  const byId = new Map(usage?.apps.map((a) => [a.id, a]));
  const n = me.apps.length;

  const steps: [string, boolean, string][] = [
    ["Create your first app", n > 0, "/console/apps/new"],
    ["Add a USSD endpoint or switch on a service", me.apps.some((a) => a.url || a.sms || a.storage || a.email), me.apps[0] ? `/console/apps/${me.apps[0].id}` : "/console/apps/new"],
    ["Test it in the simulator", me.apps.some((a) => a.url), me.apps[0] ? `/console/apps/${me.apps[0].id}/ussd` : "/console/apps/new"],
    ["Take a menu number so anyone can dial it", me.apps.some((a) => a.option !== null), me.apps[0] ? `/console/apps/${me.apps[0].id}/ussd` : "/console/apps/new"],
  ];
  const names = { sms: "SMS", storage: "Storage", email: "Email" } as const;
  const down = (["sms", "storage", "email"] as const).filter((k) => !services[k]).map((k) => names[k]);

  return (
    <>
      <PageHead title={`${greeting()}, ${name.charAt(0).toUpperCase() + name.slice(1)}`}
        sub={`${n} of ${me.max_apps} apps`}
        actions={<><CopyButton text={agentPrompt} label="Agent prompt">Copy agent prompt</CopyButton>
          {n < me.max_apps && <ButtonLink to="/console/apps/new" kind="primary"><Icon name="plus" size={14} />New app</ButtonLink>}</>} />

      {down.length > 0 && (
        <Banner tone="warn" title={`${down.join(" and ")} ${down.length > 1 ? "aren't" : "isn't"} set up on the gateway yet`}>
          Calls for {down.length > 1 ? "these" : "it"} answer 503 until the gateway's settings are filled in.
        </Banner>
      )}

      <div className="grid4">
        <Card className="stat"><span className="stat-label">Apps</span><span className="stat-value">{n}<small> / {me.max_apps}</small></span><Bar value={n} max={me.max_apps} tone="accent" /></Card>
        <Card className="stat"><span className="stat-label">SMS sent today</span><span className="stat-value">{sum("sms_today")}</span><span className="muted small">{limits.sms_daily} per app per day</span></Card>
        <Card className="stat"><span className="stat-label">Email recipients today</span><span className="stat-value">{sum("emails_today")}</span><span className="muted small">{limits.email_daily} per app per day</span></Card>
        <Card className="stat"><span className="stat-label">Files stored</span><span className="stat-value">{bytes(sum("storage_bytes"))}</span><span className="muted small">{bytes(limits.storage_bytes)} per app</span></Card>
      </div>

      <div className="split">
        <section className="stack">
          <div className="row-between"><h2>Your apps</h2>{n > 0 && <Link to="/console/apps">View all</Link>}</div>
          <div className="grid3">
            {me.apps.slice(0, 5).map((a) => {
              const u = byId.get(a.id);
              return <AppCard key={a.id} app={a} line={u && `${u.sms_today} SMS today · ${u.files} files`} />;
            })}
            {n < me.max_apps && <NewAppCard left={me.max_apps - n} />}
          </div>
        </section>
        <aside className="stack side-col">
          <h2>Quick start</h2>
          <Card className="checklist">
            {steps.map(([label, done, to]) => (
              <Link key={label} to={to} className={`check-row ${done ? "done" : ""}`}>
                <span className="check-dot">{done && <Icon name="check" size={12} />}</span>{label}
              </Link>
            ))}
          </Card>
          <h2>Services</h2>
          <Card className="kv-list">
            {(["sms", "storage", "email"] as const).map((k) => (
              <div className="kv" key={k}><span className="cap-word">{k === "sms" ? "SMS" : k}</span>
                <span className={services[k] ? "ok-text" : "warn-text"}>● {services[k] ? "Working" : "Not set up"}</span></div>
            ))}
          </Card>
        </aside>
      </div>
    </>
  );
}
