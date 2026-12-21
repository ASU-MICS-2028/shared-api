import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { type Capacity, type Group, type Stack } from "../../api";
import { useInfo } from "../../info";
import { Avatar, Bar, Banner, Card, Chip, Icon, PageHead, useToast } from "../../ui";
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

// One line per stack, for scanning many groups at once
function StackRow({ s }: { s: Stack }) {
  const k = KINDS[s.kind];
  const failed = s.steps.some((st) => st.state === "failed");
  return (
    <Link to={`/console/stacks/${s.id}`} className="stack-row">
      <span className="row stack-row-name">
        <span className="icon-tile"><Icon name={k.icon} /></span>
        <span><span className="app-name">{s.name}</span><br /><span className="mono muted small">{s.code}-{s.name}</span></span>
      </span>
      <Chip icon={k.icon}>{k.label}</Chip>
      <span className="stack-row-envs">
        {failed
          ? <span className="error"><Icon name="alert" />Setup stopped</span>
          : s.envs.map((e) => <span key={e.env} className="row small"><strong>{ENV_LABEL[e.env]}</strong><EnvStatus env={e} /></span>)}
      </span>
      <Icon name="next" />
    </Link>
  );
}

type View = "grid" | "list";

function GroupSection({ g, view }: { g: Group; view: View }) {
  const left = g.max_stacks - g.stacks.length;
  return (
    <section className="stack" aria-labelledby={`g-${g.prefix}`}>
      <div className="group-head">
        <span className="row">
          <h2 id={`g-${g.prefix}`}>{g.prefix}</h2>
          <span className="people row">
            {g.people.slice(0, 6).map((p) => (
              <Avatar key={p.login ?? p.email!} src={p.avatar} name={p.login ?? p.email!} size={28} faded={!p.linked}
                tip={p.linked ? (p.login ?? p.email!) : `${p.login}, not linked yet`} />
            ))}
            {g.people.length > 6 && (
              <span className="people-more tip" tabIndex={0}
                data-tip={g.people.slice(6).map((p) => p.linked ? (p.login ?? p.email) : `${p.login} (not linked)`).join(", ")}>
                +{g.people.length - 6}
              </span>
            )}
            <span className="sr">{g.members.length} linked members: {g.members.join(", ")}</span>
          </span>
          {!g.mine && <Chip icon="shield">Admin view</Chip>}
          {g.source === "github" && <Chip icon="source">GitHub team</Chip>}
        </span>
        <span className="muted small">{g.stacks.length} of {g.max_stacks} stacks</span>
      </div>
      {view === "grid" ? (
        <div className="grid3">
          {g.stacks.map((s) => <StackCard key={s.id} s={s} />)}
          {left > 0 && (
            <Link to={`/console/stacks/new?group=${g.prefix}`} className="new-card">
              <span className="new-card-icon"><Icon name="plus" size={20} /></span>New stack
              <span className="muted small">{left} left</span>
            </Link>
          )}
        </div>
      ) : (
        <div className="card stack-list">
          {g.stacks.map((s) => <StackRow key={s.id} s={s} />)}
          {left > 0 && (
            <Link to={`/console/stacks/new?group=${g.prefix}`} className="stack-row stack-row-new">
              <span className="row"><span className="new-card-icon"><Icon name="plus" size={16} /></span>New stack</span>
              <span className="muted small">{left} left</span>
            </Link>
          )}
        </div>
      )}
    </section>
  );
}

function LinkGitHub({ login }: { login: string | null }) {
  if (login) return null;  // linked: the toast said so once, and the sidebar shows their picture
  return (
    <Banner tone="info" icon="source" title="Link GitHub to see your group"
      action={<a className="btn btn-primary" href="/api/github/link"><Icon name="source" />Link GitHub</a>}>
      Groups come from the class's GitHub teams. GitHub tells us your username once; we keep nothing else.
    </Banner>
  );
}

export default function Stacks() {
  const { services } = useInfo();
  const { groups, error } = useGroups();
  const [params, setParams] = useSearchParams();
  const toast = useToast();
  // grid or list, remembered in this browser
  const [view, setView] = useState<View>(() => {
    try { return localStorage.getItem("kit-stacks-view") === "list" ? "list" : "grid"; } catch { return "grid"; }
  });
  const pick = (v: View) => { setView(v); try { localStorage.setItem("kit-stacks-view", v); } catch { /* fine */ } };
  useEffect(() => {
    const linked = params.get("linked"), failed = params.get("link_error");
    if (linked) toast(`Linked to GitHub as ${linked}`);
    if (failed) toast(failed, "err");
    if (linked || failed) setParams({}, { replace: true });
  }, [params, setParams, toast]);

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
      <PageHead title="Stacks" sub={<span><Icon name="branch" size={14} />dev, staging and main, each at its own address</span>}
        actions={
          <div className="seg" role="group" aria-label="Show stacks as">
            <button type="button" aria-pressed={view === "grid"} onClick={() => pick("grid")}><Icon name="grid" size={15} />Grid</button>
            <button type="button" aria-pressed={view === "list"} onClick={() => pick("list")}><Icon name="list" size={15} />List</button>
          </div>
        } />
      {error && <Banner tone="err" title="Couldn't load your stacks">{error.message}</Banner>}
      {!groups ? <p className="muted">Loading…</p> : (
        <>
          {groups.github.can_link && <LinkGitHub login={groups.github.login} />}
          <div className="grid2"><CapacityCard c={groups.capacity} /></div>
          {groups.groups.length === 0 ? (
            <Card className="empty">
              <span className="icon-tile"><Icon name="users" size={26} /></span>
              <h2>You aren't in a group yet</h2>
              <p className="muted">{groups.github.can_link && !groups.github.login
                ? "Stacks belong to groups, which come from GitHub teams. Link GitHub above to find yours."
                : "Stacks belong to groups. Ask a system admin to add you to your team on GitHub."}</p>
            </Card>
          ) : groups.groups.map((g) => <GroupSection key={g.prefix} g={g} view={view} />)}
        </>
      )}
    </>
  );
}
