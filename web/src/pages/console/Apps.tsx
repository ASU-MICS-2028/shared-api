import { useState } from "react";
import { ButtonLink, Icon, PageHead, type IconName } from "../../ui";
import { useConsole } from "./Layout";
import { AppCard, FEATURES, NewAppCard, has, useUsage } from "./shared";

type Filter = "all" | (typeof FEATURES)[number][0];

export default function Apps() {
  const { me } = useConsole();
  const usage = useUsage();
  const [filter, setFilter] = useState<Filter>("all");
  const byId = new Map(usage?.apps.map((a) => [a.id, a]));
  const shown = me.apps.filter((a) => filter === "all" || has(a, filter));
  const left = me.max_apps - me.apps.length;
  const filters: [Filter, string, IconName][] = [["all", "All", "apps"], ...FEATURES];

  return (
    <>
      <PageHead title="Apps" sub={`${me.apps.length} of ${me.max_apps}`}
        actions={left > 0 && <ButtonLink to="/console/apps/new" kind="primary" icon="plus">New app</ButtonLink>} />
      <div className="tabs" role="tablist" aria-label="Filter by service">
        {filters.map(([f, label, icon]) => {
          const count = f === "all" ? me.apps.length : me.apps.filter((a) => has(a, f)).length;
          return (
            <button key={f} role="tab" aria-selected={filter === f} className={`tab ${filter === f ? "on" : ""}`} onClick={() => setFilter(f)}>
              <Icon name={icon} />{label}<span className="count">{count}</span>
            </button>
          );
        })}
      </div>
      <div className="grid3">
        {shown.map((a) => <AppCard key={a.id} app={a} usage={byId.get(a.id)} />)}
        {filter === "all" && left > 0 && <NewAppCard left={left} />}
      </div>
      {shown.length === 0 && filter !== "all" && <p className="muted">None of your apps use this yet.</p>}
    </>
  );
}
