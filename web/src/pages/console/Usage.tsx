import { Link } from "react-router-dom";
import { bytes } from "../../api";
import { Bar, Card, Icon, PageHead, type IconName } from "../../ui";
import { useUsage } from "./shared";

function Chart({ title, icon, days, values, limit, soft }: { title: string; icon: IconName; days: string[]; values: number[]; limit: string; soft?: boolean }) {
  const max = Math.max(1, ...values);
  const total = values.reduce((a, b) => a + b, 0);
  return (
    <Card className="stack">
      <div className="row-between">
        <h3 className="row"><span className="stat-icon"><Icon name={icon} /></span>{title}</h3>
        <span className="muted small">{total} this week</span>
      </div>
      <div className="chart" role="img" aria-label={`${title}: ${days.map((d, i) => `${d} ${values[i]}`).join(", ")}`}>
        {values.map((v, i) => (
          <div className="chart-col" key={days[i]}>
            <span className="chart-n">{v}</span>
            <div className={`chart-bar ${soft ? "soft" : ""}`} style={{ height: `${(v / max) * 140}px` }} />
            <span className="chart-day">{new Date(days[i] + "T00:00:00Z").toLocaleDateString("en-GB", { weekday: "short", timeZone: "UTC" })}</span>
          </div>
        ))}
      </div>
      <span className="muted small note"><Icon name="gauge" size={14} />{limit}</span>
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
      <PageHead title="Usage" sub={<span><Icon name="clock" size={14} />Last 7 days. Limits reset at midnight UTC.</span>} />
      <div className="grid2">
        <Chart title="SMS" icon="sms" days={days} values={sumDay("sms_daily")} limit={`${limits.sms_daily} per app a day`} />
        <Chart title="Email recipients" icon="email" days={days} values={sumDay("email_daily")} limit={`${limits.email_daily} per app a day`} soft />
      </div>
      <h2>By app</h2>
      {apps.length === 0 ? <Card className="row"><Icon name="apps" size={20} />No apps yet. <Link to="/console/apps/new">Create one</Link></Card> : (
        <div className="table-wrap">
          <table className="table table-cards">
            <thead><tr><th>App</th><th><span className="row"><Icon name="sms" size={14} />SMS today</span></th><th><span className="row"><Icon name="email" size={14} />Emails today</span></th><th><span className="row"><Icon name="storage" size={14} />Stored</span></th></tr></thead>
            <tbody>
              {apps.map((a) => (
                <tr key={a.id}>
                  <td data-label="App" className="cell-app"><Link to={`/console/apps/${a.id}`}>{a.name}</Link></td>
                  <td data-label="SMS today"><div className="cell-meter">{a.sms_today} / {limits.sms_daily}<Bar value={a.sms_today} max={limits.sms_daily} /></div></td>
                  <td data-label="Emails today"><div className="cell-meter">{a.emails_today} / {limits.email_daily}<Bar value={a.emails_today} max={limits.email_daily} /></div></td>
                  <td data-label="Stored"><div className="cell-meter">{bytes(a.storage_bytes)} / {bytes(limits.storage_bytes)}<Bar value={a.storage_bytes} max={limits.storage_bytes} /></div></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="muted small note"><Icon name="shield" size={14} />Refused sends never count towards a limit.</p>
    </>
  );
}
