import { useState } from "react";
import { ButtonLink, Icon, PageHead } from "../../ui";
import { useConsole } from "./Layout";
import { AppCard, NewAppCard, features, useUsage } from "./shared";

const filters = ["All", "USSD", "SMS", "Storage", "Email"];

export default function Apps() {
  const { me } = useConsole();
  const usage = useUsage();
  const [filter, setFilter] = useState("All");
  const byId = new Map(usage?.apps.map((a) => [a.id, a]));
  const shown = me.apps.filter((a) => filter === "All" || features(a).includes(filter));
  const left = me.max_apps - me.apps.length;

  return (
    <>
      <PageHead title="Apps" sub={`${me.apps.length} of ${me.max_apps} apps`}
        actions={left > 0 && <ButtonLink to="/console/apps/new" kind="primary"><Icon name="plus" size={14} />New app</ButtonLink>} />
      <div className="tabs" role="tablist" aria-label="Filter apps">
        {filters.map((f) => {
          const count = f === "All" ? me.apps.length : me.apps.filter((a) => features(a).includes(f)).length;
          return (
            <button key={f} role="tab" aria-selected={filter === f} className={`tab ${filter === f ? "on" : ""}`} onClick={() => setFilter(f)}>
              {f} {count}
            </button>
          );
        })}
      </div>
      <div className="grid3">
        {shown.map((a) => {
          const u = byId.get(a.id);
          return <AppCard key={a.id} app={a} line={u && `${u.sms_today} SMS today · ${u.emails_today} emails · ${u.files} files`} />;
        })}
        {filter === "All" && left > 0 && <NewAppCard left={left} />}
      </div>
      {shown.length === 0 && filter !== "All" && <p className="muted">None of your apps use {filter} yet.</p>}
    </>
  );
}
