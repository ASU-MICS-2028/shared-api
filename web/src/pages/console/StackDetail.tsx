import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError, del, patch, post, until, type Capacity, type Env, type Stack } from "../../api";
import { Action, Ago, Banner, Bar, Card, Chip, CopyButton, Icon, PageHead, useConfirm, useToast } from "../../ui";
import { ENV_LABEL, EnvStatus, KINDS, LEASE_DAYS, PROBLEMS, WHEN_IT_BREAKS } from "./compute";
import { CapacityCard } from "./Stacks";

type Full = Stack & { capacity: Capacity };

export default function StackDetail() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const confirm = useConfirm();
  const toast = useToast();
  const [stack, setStack] = useState<Full | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  const load = useCallback(async () => {
    try {
      setStack(await api<Full>(`/api/compute/stacks/${id}`));
      setError(null);
    } catch (e) {
      setError(e as ApiError);
    }
  }, [id]);
  useEffect(() => { load(); }, [load]);

  // Poll while something is moving: a setup step or a build.
  const moving = stack && (stack.steps.some((s) => s.state === "running" || (s.state === "waiting" && !stack.steps.some((x) => x.state === "failed")))
    || stack.envs.some((e) => e.status === "building"));
  useEffect(() => {
    if (!moving) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [moving, load]);

  if (error?.status === 404) {
    return <><PageHead title="Stack not found" crumb={<Link to="/console/stacks">Stacks</Link>} />
      <p className="muted">None of your groups has a stack with the ID <code>{id}</code>.</p></>;
  }
  if (!stack) return error ? <Banner tone="err" title="Couldn't load the stack">{error.message}</Banner> : <p className="muted">Loading…</p>;

  const k = KINDS[stack.kind];
  const setupDone = stack.steps.every((s) => s.state === "done");
  const act = (path: string, body?: unknown) => async () => {
    await post<Stack>(`/api/compute/stacks/${id}/${path}`, body);
    await load();  // the server memory meter moves too
  };
  const rerun = async () => {
    await post(`/api/compute/stacks/${id}/setup`);
    await load();
  };
  const askRemove = () => confirm({
    title: `Delete ${stack.name}?`, confirm: "Delete stack", type: stack.name,
    body: <>All three environments{stack.database ? " and their databases" : ""} go from the server. Your repo stays on GitHub.</>,
  });
  const remove = async () => {
    await del(`/api/compute/stacks/${id}`);
    toast(`${stack.name} deleted`);
    navigate("/console/stacks");
  };
  const repoUrl = stack.repo.startsWith("http") ? stack.repo : `https://github.com/${stack.repo}`;

  return (
    <>
      <PageHead crumb={<><Link to="/console/stacks">Stacks</Link><Icon name="next" size={12} />{stack.group}<Icon name="next" size={12} />{stack.name}</>}
        title={<span className="row">{stack.name} <Chip icon={k.icon}>{k.label}</Chip>{stack.database && <Chip icon="database">Postgres</Chip>}</span>}
        sub={<><a href={repoUrl} target="_blank" rel="noreferrer" className="row"><Icon name="branch" size={14} /><span className="mono">{stack.repo}</span></a>
          <span><Icon name="users" size={14} />Made by {stack.created_by.split("@")[0]} <Ago at={stack.created_at} /></span></>} />

      {!setupDone && <Setup stack={stack} rerun={rerun} />}

      <div className="envs">
        {stack.envs.map((e) => <EnvCard key={e.env} e={e} stack={stack} act={act} building={stack.capacity.building > 0}
          setStack={(s) => setStack({ ...s, capacity: stack.capacity })} />)}
      </div>

      <div className="grid2">
        <CapacityCard c={stack.capacity} />
        <Card className="stack">
          <h3 className="row"><Icon name="key" />Settings on every environment</h3>
          <div className="facts">
            {["TOOLKIT_URL", "SECRET_KEY", "PORT", ...(stack.toolkit_app_id ? ["TOOLKIT_APP_ID", "TOOLKIT_APP_SECRET"] : []),
              ...(stack.database ? ["DATABASE_URL"] : []), ...(stack.kind === "model" ? ["HF_HOME", "OMP_NUM_THREADS"] : [])]
              .map((n) => <span key={n} className="fact mono">{n}</span>)}
          </div>
          <p className="muted small note"><Icon name="shield" size={14} />Values stay on the server. Each environment has its own SECRET_KEY.</p>
        </Card>
      </div>

      <section className="stack" aria-labelledby="breaks">
        <h2 id="breaks">When it breaks</h2>
        <div className="fixes">
          {WHEN_IT_BREAKS.map(([icon, title, text]) => (
            <div className="fix card" key={title}><span className="icon-tile"><Icon name={icon} /></span><div><strong>{title}</strong><p>{text}</p></div></div>
          ))}
        </div>
      </section>

      <Card className="danger-zone row-between">
        <span className="row"><span className="icon-tile"><Icon name="trash" /></span>
          <span><strong>Delete this stack</strong><br /><span className="muted small">Frees one of your group's two stack slots.</span></span></span>
        <Action kind="danger" icon="trash" busy="Deleting…" ask={askRemove} run={remove}>Delete stack</Action>
      </Card>
    </>
  );
}

function Setup({ stack, rerun }: { stack: Stack; rerun: () => Promise<void> }) {
  const failed = stack.steps.find((s) => s.state === "failed");
  const done = stack.steps.filter((s) => s.state === "done").length;
  return (
    <Card className="stack" aria-live="polite">
      <div className="row-between">
        <h3 className="row"><Icon name={failed ? "alert" : "spin"} />{failed ? `Setup stopped at ${failed.name.toLowerCase()}` : "Setting up"}</h3>
        <span className="muted small">{done} of {stack.steps.length}</span>
      </div>
      <Bar value={done} max={stack.steps.length} tone={failed ? "danger" : undefined} />
      <ol className="steps">
        {stack.steps.map((s) => (
          <li key={s.n} className={`step step-${s.state}`}>
            <span className="step-mark">{s.state === "done" ? <Icon name="check" size={14} /> : s.state === "running" ? <Icon name="spin" size={14} />
              : s.state === "failed" ? <Icon name="close" size={14} /> : s.n}</span>
            <span className="step-text"><strong>{s.name}</strong>{s.message && <small>{s.message}</small>}</span>
            {s.at && s.state !== "waiting" && <span className="muted small"><Ago at={s.at} /></span>}
          </li>
        ))}
      </ol>
      {failed && (
        <div className="row">
          <Action kind="primary" icon="refresh" busy="Starting…" run={rerun}>Run setup again</Action>
          <span className="muted small">Steps that worked are kept.</span>
        </div>
      )}
    </Card>
  );
}

function EnvCard({ e, stack, act, setStack, building }: {
  e: Env; stack: Stack; act: (path: string, body?: unknown) => () => Promise<void>; setStack: (s: Stack) => void; building: boolean;
}) {
  const p = e.problem ? PROBLEMS[e.problem] : null;
  const base = `envs/${e.env}`;
  const sizes = [256, 512, 768, 1024, 1536, 2048].filter((n) => n <= stack.limits.memory_max_mb);
  const toast = useToast();
  const changeMemory = async (mb: number) => {
    try {
      setStack(await patch<Stack>(`/api/compute/stacks/${stack.id}/${base}`, { memory_mb: mb }));
      toast(e.status === "not deployed" ? `${ENV_LABEL[e.env]} memory set to ${mb} MB` : `${mb} MB from the next deploy`);
    } catch (err) {
      toast((err as Error).message, "err");
    }
  };
  const ready = stack.steps.slice(0, 5).every((s) => s.state === "done");

  return (
    <Card className="env">
      <div className="env-head">
        <span className="env-name">{ENV_LABEL[e.env]}</span>
        <EnvStatus env={e} />
      </div>
      <div className="env-facts">
        {e.status === "running"
          ? <a href={e.url} target="_blank" rel="noreferrer"><Icon name="globe" size={14} /><span className="mono">{e.address}</span><Icon name="link" size={13} /></a>
          : <span><Icon name="globe" size={14} /><span className="mono">{e.address}</span></span>}
        <span><Icon name="branch" size={14} /><span><span className="mono">{e.branch}</span>{e.deployed_at && <>, deployed <Ago at={e.deployed_at} /></>}</span></span>
        <label><Icon name="memory" size={14} /><span className="sr">Memory</span>
          <select className="select-sm" value={e.memory_mb} onChange={(ev) => changeMemory(Number(ev.target.value))}>
            {[...new Set([...sizes, e.memory_mb])].sort((a, b) => a - b).map((n) => <option key={n} value={n}>{n} MB</option>)}
          </select>
          {e.database && <span className="row"><Icon name="database" size={14} />+256 MB</span>}
        </label>
      </div>

      {p && (
        <div className="hint" role="alert">
          <strong><Icon name={p.icon} />{p.title}</strong>
          <p>{p.fix(e, stack)}</p>
        </div>
      )}

      {e.days_left !== null && (
        <div className="lease">
          <span className={`small row ${e.grace ? "warn-text" : "muted"}`}>
            <Icon name="timer" size={14} />
            {e.grace ? "Lease over. Stops 3 weeks after it ended" : `Runs until ${until(e.lease_until!)}, ${Math.ceil(e.days_left)} days`}
          </span>
          <Bar value={e.days_left} max={LEASE_DAYS[e.env]} tone={e.days_left < 2 ? "danger" : "plain"} />
        </div>
      )}

      <div className="actions">
        {e.status !== "building" && (
          <Action icon="deploy" busy="Starting build…"
            run={act(`${base}/deploy`)} done={`${ENV_LABEL[e.env]} is building`} disabled={!ready || building}
            title={!ready ? "Finish setup first" : building ? "One build at a time on the server. This opens when it finishes" : `Build ${e.branch} and run it`}>Deploy</Action>
        )}
        {(e.status === "running" || e.status === "crashed") && (
          <Action icon="timer" busy="Renewing…" run={act(`${base}/keep`)} done={`${ENV_LABEL[e.env]} kept for ${LEASE_DAYS[e.env]} more days`}>Keep running</Action>
        )}
        {(e.status === "running" || e.status === "crashed" || e.status === "failed") && (
          <Action icon="stop" busy="Stopping…" run={act(`${base}/stop`)} done={`${ENV_LABEL[e.env]} stopped. Its memory is free`}>Stop</Action>
        )}
        {e.status === "stopped" && (
          <Action icon="play" busy="Starting…" run={act(`${base}/start`)} done={`${ENV_LABEL[e.env]} started`}>Start</Action>
        )}
        {e.status === "running" && <CopyButton text={e.url} label="Address" iconOnly />}
      </div>
    </Card>
  );
}
