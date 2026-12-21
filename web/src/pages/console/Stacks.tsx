import { Link } from "react-router-dom";
import { type Capacity, type Group, type Stack } from "../../api";
import { useInfo } from "../../info";
import { Bar, Banner, Card, Chip, Icon, PageHead } from "../../ui";
import { ENV_LABEL, EnvStatus, KINDS, useGroups } from "./compute";

export function CapacityCard({ c }: { c: Capacity }) {
  const gb = (mb: number) => `${+(mb / 1024).toFixed(1)} GB`;
  const full = c.used_mb >= c.limit_mb;
  return (
    <Card className="stat">
      <span className="stat-label"><span className="stat-icon"><Icon name="memory" /></span>Server memory handed out</span>
      <span className="stat-value">{gb(c.used_mb)}<small> / {gb(c.limit_mb)}</small></span>
      <Bar value={c.used_mb} max={c.limit_mb} />
      <span className="muted small row">
        {full ? <><Icon name="alert" size={14} />Full. New stacks open when someone stops one.</>
          : <><Icon name="server" size={14} />{gb(c.server_mb)} server, the rest runs Coolify and the kit.</>}
        {c.building > 0 && <><Icon name="spin" size={14} />A build is running</>}
      </span>
    </Card>
  );
}

function StackCard({ s }: { s: Stack }) {
  const k = KINDS[s.kind];
  return (
    <Link to={`/console/stacks/${s.id}`} className="card stack-card">
      <div className="row-between">
        <span className="row"><span className="icon-tile"><Icon name={k.icon} /></span><span className="app-name">{s.name}</span></span>
        <Chip icon={k.icon}>{k.label}</Chip>
      </div>
      <span className="mono muted small">{s.code}-{s.name}</span>
      <div className="env-pills">
        {s.envs.map((e) => <span key={e.env} className="row small"><strong>{ENV_LABEL[e.env]}</strong><EnvStatus env={e} /></span>)}
      </div>
      {s.steps.some((st) => st.state === "failed") && <span className="error"><Icon name="alert" />Setup stopped. Open to fix it</span>}
    </Link>
  );
}

function GroupSection({ g }: { g: Group }) {
  const left = g.max_stacks - g.stacks.length;
  return (
    <section className="stack" aria-labelledby={`g-${g.prefix}`}>
      <div className="group-head">
        <span className="row">
          <h2 id={`g-${g.prefix}`}>{g.prefix}</h2>
          <span className="people" title={g.members.join(", ")}>
            {g.members.slice(0, 5).map((m) => <span key={m} className="avatar" aria-hidden="true">{m.charAt(0)}</span>)}
            <span className="sr">{g.members.length} members: {g.members.join(", ")}</span>
          </span>
          {!g.mine && <Chip icon="shield">Admin view</Chip>}
        </span>
        <span className="muted small">{g.stacks.length} of {g.max_stacks} stacks</span>
      </div>
      <div className="grid3">
        {g.stacks.map((s) => <StackCard key={s.id} s={s} />)}
        {left > 0 && (
          <Link to={`/console/stacks/new?group=${g.prefix}`} className="new-card">
            <span className="new-card-icon"><Icon name="plus" size={20} /></span>New stack
            <span className="muted small">{left} left</span>
          </Link>
        )}
      </div>
    </section>
  );
}

export default function Stacks() {
  const { services } = useInfo();
  const { groups, error } = useGroups();

  if (!services.compute || error?.status === 503) {
    return (
      <>
        <PageHead title="Stacks" />
        <Card className="empty">
          <span className="icon-tile"><Icon name="server" size={26} /></span>
          <h2>Compute isn't switched on yet</h2>
          <p className="muted">Stacks run your group's project on the class server, with dev, staging and production. A system admin turns it on.</p>
        </Card>
      </>
    );
  }
  return (
    <>
      <PageHead title="Stacks" sub={<span><Icon name="branch" size={14} />dev, staging and main, each at its own address</span>} />
      {error && <Banner tone="err" title="Couldn't load your stacks">{error.message}</Banner>}
      {!groups ? <p className="muted">Loading…</p> : (
        <>
          <div className="grid2"><CapacityCard c={groups.capacity} /></div>
          {groups.groups.length === 0 ? (
            <Card className="empty">
              <span className="icon-tile"><Icon name="users" size={26} /></span>
              <h2>You aren't in a group yet</h2>
              <p className="muted">Stacks belong to groups. Ask a system admin to add you to yours.</p>
            </Card>
          ) : groups.groups.map((g) => <GroupSection key={g.prefix} g={g} />)}
        </>
      )}
    </>
  );
}
