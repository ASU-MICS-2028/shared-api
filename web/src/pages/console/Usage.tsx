import { Link } from "react-router-dom";
import { bytes } from "../../api";
import { Bar, Card, PageHead } from "../../ui";
import { useUsage } from "./shared";

function Chart({ title, days, values, note, dark }: { title: string; days: string[]; values: number[]; note: string; dark?: boolean }) {
  const max = Math.max(1, ...values);
  const total = values.reduce((a, b) => a + b, 0);
  return (
    <Card className="stack">
      <div className="row-between"><h3>{title}</h3><span className="muted small">{total} this week · {note}</span></div>
      <div className="chart" role="img" aria-label={`${title}: ${days.map((d, i) => `${d} ${values[i]}`).join(", ")}`}>
        {values.map((v, i) => (
          <div className="chart-col" key={days[i]}>
            <span className="chart-n">{v}</span>
            <div className={`chart-bar ${dark ? "dark" : ""}`} style={{ height: `${(v / max) * 140}px` }} />
            <span className="chart-day">{new Date(days[i] + "T00:00:00Z").toLocaleDateString("en-GB", { weekday: "short", timeZone: "UTC" })}</span>
          </div>
        ))}
      </div>
    </Card>
  );
}

export default function UsagePage() {
  const usage = useUsage();
  if (!usage) return <p className="muted">Loading…</p>;
  const { limits, days, apps } = usage;
  const sumDay = (k: "sms_daily" | "email_daily") => days.map((_, i) => apps.reduce((n, a) => n + a[k][i], 0));

  return (
    <>
      <PageHead title="Usage" sub="Your apps, the last 7 days. Limits reset at midnight UTC." />
      <div className="grid2">
        <Chart title="SMS sent" days={days} values={sumDay("sms_daily")} note={`limit ${limits.sms_daily} per app per day`} />
        <Chart title="Email recipients" days={days} values={sumDay("email_daily")} note={`limit ${limits.email_daily} per app per day`} dark />
      </div>
      <h2>By app</h2>
      {apps.length === 0 ? <Card><p className="muted">No apps yet. <Link to="/console/apps/new">Create one</Link>.</p></Card> : (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>App</th><th>SMS today</th><th>Email recipients today</th><th>Storage</th></tr></thead>
            <tbody>
              {apps.map((a) => (
                <tr key={a.id}>
                  <td><Link to={`/console/apps/${a.id}`}>{a.name}</Link></td>
                  <td><div className="cell-meter">{a.sms_today} / {limits.sms_daily}<Bar value={a.sms_today} max={limits.sms_daily} tone="accent" /></div></td>
                  <td><div className="cell-meter">{a.emails_today} / {limits.email_daily}<Bar value={a.emails_today} max={limits.email_daily} /></div></td>
                  <td><div className="cell-meter">{bytes(a.storage_bytes)} / {bytes(limits.storage_bytes)}<Bar value={a.storage_bytes} max={limits.storage_bytes} /></div></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Card><p className="muted small">Refused sends (a provider error, or a wrong number) never count towards your limits.</p></Card>
    </>
  );
}
