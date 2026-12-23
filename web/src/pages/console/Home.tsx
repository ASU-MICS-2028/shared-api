import { Link } from "react-router-dom";
import { agentPrompt, bytes } from "../../api";
import { useInfo } from "../../info";
import { Bar, Banner, ButtonLink, Card, CopyButton, Icon, PageHead, Stat, type IconName } from "../../ui";
import { useConsole } from "./Layout";
import { useGroups } from "./compute";
import { AppCard, NewAppCard, useUsage } from "./shared";

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

export default function Home() {
  const { me } = useConsole();
  const { limits, services } = useInfo();
  const usage = useUsage();
  const { groups, error: groupsError } = useGroups();
  const mine = groups?.groups.filter((g) => g.mine) ?? [];
  const stackCount = mine.reduce((t, g) => t + g.stacks.length, 0);
  const raw = me.email.split("@")[0].split(/[._]/)[0];
  const name = raw.charAt(0).toUpperCase() + raw.slice(1);
  const sum = (k: "sms_today" | "emails_today" | "storage_bytes") => usage?.apps.reduce((n, a) => n + a[k], 0) ?? 0;
  const byId = new Map(usage?.apps.map((a) => [a.id, a]));
  const n = me.apps.length;
  const first = me.apps[0] ? `/console/apps/${me.apps[0].id}` : "/console/apps/new";

  const steps: [string, boolean, string][] = [
    ["Create an app", n > 0, "/console/apps/new"],
    ["Switch on a service", me.apps.some((a) => a.url || a.sms || a.storage || a.email || a.payments), first],
    ["Dial it in the simulator", me.apps.some((a) => a.url), `${first}/ussd`],
    ["Take a menu number", me.apps.some((a) => a.option !== null), `${first}/ussd`],
  ];
  const svc: [keyof typeof services, string, IconName][] = [["sms", "SMS", "sms"], ["storage", "Storage", "storage"], ["email", "Email", "email"], ["payments", "Payments", "payments"]];
  const down = svc.filter(([k]) => !services[k]).map(([, l]) => l);

  return (
    <>
      <PageHead title={`${greeting()}, ${name}`}
        actions={<><CopyButton text={agentPrompt} label="Agent prompt">Agent prompt</CopyButton>
          {n < me.max_apps && <ButtonLink to="/console/apps/new" kind="primary" icon="plus">New app</ButtonLink>}</>} />

      {down.length > 0 && (
        <Banner tone="warn" title={`${down.join(" and ")} ${down.length > 1 ? "aren't" : "isn't"} set up on the gateway yet`}>
          Calls answer 503 until it is.
        </Banner>
      )}

      <div className="grid4">
        {!groupsError && (
          <Link to="/console/stacks" className="stat-link" aria-label={groups ? `Groups: ${mine.length}. Open stacks` : "Groups"}>
            <Stat icon="users" label="Groups" value={groups ? mine.length : "…"}>
              <span className="muted small">
                {!groups ? "Loading" : mine.length === 0 ? "Link GitHub to join your teams"
                  : `${stackCount} ${stackCount === 1 ? "stack" : "stacks"} across them`}
              </span>
            </Stat>
          </Link>
        )}
        <Stat icon="apps" label="Apps" value={n} of={me.max_apps}><Bar value={n} max={me.max_apps} /></Stat>
        <Stat icon="sms" label="SMS today" value={sum("sms_today")}><span className="muted small">{limits.sms_daily} per app</span></Stat>
        <Stat icon="email" label="Emails today" value={sum("emails_today")}><span className="muted small">{limits.email_daily} per app</span></Stat>
        <Stat icon="storage" label="Stored" value={bytes(sum("storage_bytes"))}><span className="muted small">{bytes(limits.storage_bytes)} per app</span></Stat>
      </div>

      <div className="split">
        <section className="stack" aria-labelledby="apps-h">
          <div className="row-between"><h2 id="apps-h">Your apps</h2>{n > 0 && <Link to="/console/apps" className="link">All apps<Icon name="next" size={14} /></Link>}</div>
          <div className="grid3">
            {me.apps.slice(0, 5).map((a) => <AppCard key={a.id} app={a} usage={byId.get(a.id)} />)}
            {n < me.max_apps && <NewAppCard left={me.max_apps - n} />}
          </div>
        </section>
        <aside className="stack side-col">
          <h2>Getting live</h2>
          <Card className="checklist">
            {steps.map(([label, done, to]) => (
              <Link key={label} to={to} className={`check-row ${done ? "done" : ""}`}>
                <span className="check-dot">{done && <Icon name="check" size={13} />}</span>{label}
                <span className="sr">{done ? " (done)" : ""}</span>
              </Link>
            ))}
          </Card>
          <h2>Services</h2>
          <Card className="icon-list">
            {svc.map(([k, label, icon]) => (
              <div className="icon-row" key={k}>
                <span className="icon-tile"><Icon name={icon} /></span>
                <span className="row-text">{label}</span>
                <span className={services[k] ? "ok-text" : "warn-text"} title={services[k] ? "Working" : "Not set up"}>
                  <Icon name={services[k] ? "ok" : "alert"} size={18} label={services[k] ? "Working" : "Not set up"} />
                </span>
              </div>
            ))}
          </Card>
        </aside>
      </div>
    </>
  );
}
