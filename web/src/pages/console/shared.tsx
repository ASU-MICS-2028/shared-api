import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type App, type Usage } from "../../api";
import { useInfo } from "../../info";
import { Chip, Icon } from "../../ui";

export function useUsage() {
  const [usage, setUsage] = useState<Usage | null>(null);
  useEffect(() => { api<Usage>("/api/usage").then(setUsage).catch(() => {}); }, []);
  return usage;
}

export function features(a: App): string[] {
  return [a.url && "USSD", a.sms && "SMS", a.storage && "Storage", a.email && "Email"].filter(Boolean) as string[];
}

export function appStatus(a: App) {
  if (a.option !== null) return <Chip tone="ok">On the menu · {a.option}</Chip>;
  if (a.url) return <Chip tone="neutral">Sandbox</Chip>;
  return <Chip tone="neutral">No USSD</Chip>;
}

export function AppCard({ app, line }: { app: App; line?: string }) {
  const { service_code } = useInfo();
  const tags = features(app);
  return (
    <Link to={`/console/apps/${app.id}`} className="card app-card">
      <div className="row-between">
        <span className="app-name">{app.name}</span>
        {appStatus(app)}
      </div>
      <span className="mono muted small">{app.id}{app.option !== null && ` · ${service_code.replace("#", `*${app.option}#`)}`}</span>
      <div className="tags">{tags.length ? tags.map((t) => <span className="tag" key={t}>{t}</span>) : <span className="muted small">Nothing switched on yet</span>}</div>
      {line && <span className="muted small">{line}</span>}
    </Link>
  );
}

export function NewAppCard({ left }: { left: number }) {
  return (
    <Link to="/console/apps/new" className="new-card">
      <span className="new-card-icon"><Icon name="plus" size={18} /></span>
      <strong>New app</strong>
      <span className="muted small">{left} of your apps left</span>
    </Link>
  );
}
