import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, bytes, type App, type Usage } from "../../api";
import { useInfo } from "../../info";
import { Chip, Icon, type IconName } from "../../ui";

export function useUsage() {
  const [usage, setUsage] = useState<Usage | null>(null);
  useEffect(() => { api<Usage>("/api/usage").then(setUsage).catch(() => {}); }, []);
  return usage;
}

export const FEATURES: [keyof Pick<App, "sms" | "storage" | "email" | "payments"> | "ussd", string, IconName][] = [
  ["ussd", "USSD", "ussd"], ["sms", "SMS", "sms"], ["storage", "Storage", "storage"], ["email", "Email", "email"],
  ["payments", "Payments", "payments"],
];

export function has(a: App, f: (typeof FEATURES)[number][0]) {
  return f === "ussd" ? Boolean(a.url) : a[f];
}

export function features(a: App): string[] {
  return FEATURES.filter(([k]) => has(a, k)).map(([, label]) => label);
}

// Five icons, one per service: filled when it's on, dashed when it's off.
export function FeatureIcons({ app }: { app: App }) {
  return (
    <div className="feature-icons" role="list" aria-label="Services">
      {FEATURES.map(([k, label, icon]) => {
        const on = has(app, k);
        return (
          <span key={k} role="listitem" className={`feature-icon ${on ? "" : "off"}`} title={`${label} ${on ? "on" : "off"}`}>
            <Icon name={icon} size={16} /><span className="sr">{label} {on ? "on" : "off"}</span>
          </span>
        );
      })}
    </div>
  );
}

export function appStatus(a: App) {
  if (a.option !== null) return <Chip tone="ok" icon="dial">Menu {a.option}</Chip>;
  if (a.url) return <Chip tone="neutral" icon="ussd">Sandbox</Chip>;
  return null;
}

export function AppCard({ app, usage }: { app: App; usage?: { sms_today: number; emails_today: number; storage_bytes: number } }) {
  const { service_code } = useInfo();
  return (
    <Link to={`/console/apps/${app.id}`} className="card app-card">
      <div className="row-between">
        <span className="app-name">{app.name}</span>
        {appStatus(app)}
      </div>
      <span className="mono muted small">{app.option !== null ? service_code.replace("#", `*${app.option}#`) : app.id}</span>
      <FeatureIcons app={app} />
      {usage && (
        <div className="app-meta" aria-label="Today">
          <span title="SMS today"><Icon name="sms" size={14} />{usage.sms_today}</span>
          <span title="Email recipients today"><Icon name="email" size={14} />{usage.emails_today}</span>
          <span title="Storage used"><Icon name="storage" size={14} />{bytes(usage.storage_bytes)}</span>
        </div>
      )}
    </Link>
  );
}

export function NewAppCard({ left }: { left: number }) {
  return (
    <Link to="/console/apps/new" className="new-card">
      <span className="new-card-icon"><Icon name="plus" size={20} /></span>
      New app
      <span className="muted small">{left} left</span>
    </Link>
  );
}
