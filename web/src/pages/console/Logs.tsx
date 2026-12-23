import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type LogEntry, type Logs } from "../../api";
import { Ago, Card, Chip, Icon, PageHead, Toggle, type IconName } from "../../ui";
import { useConsole } from "./Layout";

const KINDS: ["" | LogEntry["kind"], string, IconName][] = [
  ["", "All", "logs"], ["ussd", "USSD", "ussd"], ["sms", "SMS", "sms"], ["email", "Email", "email"], ["files", "Storage", "storage"], ["payments", "Payments", "payments"],
];
const ICON: Record<LogEntry["kind"], IconName> = { ussd: "ussd", sms: "sms", email: "email", files: "storage", payments: "payments" };

function Status({ e, slow }: { e: LogEntry; slow: number }) {
  if (e.status === 0) return <Chip tone="err" icon="alert">No reply</Chip>;
  if (e.status >= 500) return <Chip tone="err" icon="alert">{e.status}</Chip>;
  if (e.status >= 400) return <Chip tone="warn" icon="alert">{e.status}</Chip>;
  if (e.ms >= slow) return <Chip tone="warn" icon="clock">{e.status} slow</Chip>;
  return <Chip tone="ok" icon="check">{e.status}</Chip>;
}

const key = (e: LogEntry) => `${e.at}|${e.app_id}|${e.kind}|${e.path}|${e.status}|${e.ms}`;

export default function LogsPage() {
  const { me } = useConsole();
  const [params, setParams] = useSearchParams();
  const app = params.get("app") ?? "";
  const kind = params.get("kind") ?? "";
  const problems = params.get("problems") === "1";
  const [live, setLive] = useState(true);
  const [logs, setLogs] = useState<Logs | null>(null);
  const [fresh, setFresh] = useState<Set<string>>(new Set());
  const seen = useRef<Set<string> | null>(null);

  const set = (k: string, v: string) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v); else next.delete(k);
    setParams(next, { replace: true });
  };

  useEffect(() => {
    seen.current = null;
    let stop = false;
    const load = async () => {
      const q = new URLSearchParams({ ...(app && { app }), ...(kind && { kind }), ...(problems && { problems: "true" }) });
      try {
        const l = await api<Logs>(`/api/logs?${q}`);
        if (stop) return;
        const keys = l.entries.map(key);
        // rows that arrived since the last look get a short highlight
        setFresh(seen.current ? new Set(keys.filter((k) => !seen.current!.has(k))) : new Set());
        seen.current = new Set(keys);
        setLogs(l);
      } catch { /* keep the last good view */ }
    };
    load();
    const t = live ? setInterval(load, 8000) : undefined;
    return () => { stop = true; clearInterval(t); };
  }, [app, kind, problems, live]);

  const entries = logs?.entries ?? [];
  const failing = entries.filter((e) => e.status === 0 || e.status >= 400).length;

  return (
    <>
      <PageHead title="Logs"
        sub={<><span><Icon name="history" size={14} />Last {logs?.days ?? 14} days</span>
          {logs && <span className={failing ? "warn-text" : "ok-text"}><Icon name={failing ? "alert" : "ok"} size={14} />{failing} failed of {entries.length}</span>}</>}
        actions={<label className="row small"><span className="row"><span className={live ? "live-dot" : "live-dot off"} aria-hidden="true" />Live</span>
          <Toggle label="Refresh every 8 seconds" checked={live} onChange={setLive} /></label>} />

      <div className="toolbar" role="group" aria-label="Filters">
        <div className="seg" role="group" aria-label="Kind">
          {KINDS.map(([k, label, icon]) => (
            <button key={k} type="button" aria-pressed={kind === k} onClick={() => set("kind", k)}><Icon name={icon} size={15} />{label}</button>
          ))}
        </div>
        <label className="row">
          <span className="sr">App</span>
          <select className="select-sm" value={app} onChange={(e) => set("app", e.target.value)}>
            <option value="">Every app</option>
            {me.apps.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
        </label>
        <span className="grow" />
        <label className="row small"><Icon name="filter" />Problems only
          <Toggle label="Problems only" checked={problems} onChange={(v) => set("problems", v ? "1" : "")} /></label>
      </div>

      {!logs ? <p className="muted">Loading…</p> : entries.length === 0 ? (
        <Card className="empty">
          <span className="icon-tile"><Icon name={problems ? "ok" : "logs"} size={26} /></span>
          <h2>{problems ? "Nothing failed" : "Nothing logged yet"}</h2>
          <p className="muted">{problems
            ? `No failed or slow calls in the last ${logs.days} days.`
            : "USSD callbacks and calls from your backend show up here as they happen."}</p>
          {!problems && me.apps[0] && <Link className="btn btn-secondary" to={`/console/apps/${me.apps[0].id}/ussd`}><Icon name="dial" />Dial an app in the simulator</Link>}
        </Card>
      ) : (
        <div className="table-wrap">
          <table className="table table-cards table-log">
            <thead><tr><th>When</th><th>App</th><th>Call</th><th>Result</th><th className="num">Time</th><th>What happened</th></tr></thead>
            <tbody>
              {entries.map((e) => {
                const k = key(e);
                return (
                  <tr key={k} className={fresh.has(k) ? "flash" : undefined}>
                    <td data-label="When" className="cell-when"><Ago at={e.at} /></td>
                    <td data-label="App" className="cell-app"><Link to={`/console/apps/${e.app_id}`}>{e.app}</Link></td>
                    <td data-label="Call" className="cell-call"><span className="row"><Icon name={ICON[e.kind]} size={15} /><span className="mono">{e.method} {e.path}</span></span></td>
                    <td data-label="Result" className="cell-result"><Status e={e} slow={logs.slow_ms} /></td>
                    <td data-label="Time" className={`num ${e.ms >= logs.slow_ms ? "slow" : ""}`}>{e.ms < 1000 ? `${e.ms} ms` : `${(e.ms / 1000).toFixed(1)} s`}</td>
                    <td data-label="What happened" className="cell-note">{e.note}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
