import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { post, type Stack } from "../../api";
import { Banner, Card, Field, Icon, PageHead, Toggle } from "../../ui";
import { useConsole } from "./Layout";
import { KINDS, useGroups } from "./compute";

const NAME = /^[a-z][a-z0-9-]{1,22}[a-z0-9]$/;

export default function NewStack() {
  const { me } = useConsole();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const { groups } = useGroups();
  const mine = groups?.groups.filter((g) => g.stacks.length < g.max_stacks || groups.admin) ?? [];
  const [group, setGroup] = useState(params.get("group") ?? "");
  const [name, setName] = useState("");
  const [kind, setKind] = useState<Stack["kind"]>("web");
  const [repo, setRepo] = useState("");
  const [repoTouched, setRepoTouched] = useState(false);
  const [fresh, setFresh] = useState(true);
  const [database, setDatabase] = useState(false);
  const [appId, setAppId] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => { if (!group && mine[0]) setGroup(mine[0].prefix); }, [group, mine]);
  const g = groups?.groups.find((x) => x.prefix === group);
  const owner = groups?.repo_owner ?? "ASU-MICS-2028";
  // the repo follows the name until someone types their own
  useEffect(() => { if (!repoTouched && g) setRepo(name ? `${owner}/${g.prefix}-${name}` : ""); }, [name, g, owner, repoTouched]);

  const nameOk = NAME.test(name);
  const canMake = !!groups?.can_make_repos && g?.source === "github";
  const makeRepo = canMake && fresh;
  const base = g && name ? `${g.code}-${name}` : "code-name";
  const domain = groups?.domain ?? "asumics.online";

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const s = await post<Stack>("/api/compute/stacks", { group, name, kind, repo: makeRepo ? "" : repo, database, toolkit_app_id: appId || null });
      navigate(`/console/stacks/${s.id}`);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  };

  return (
    <>
      <PageHead title="New stack" crumb={<><Link to="/console/stacks">Stacks</Link><Icon name="next" size={12} />New</>} />
      {groups && mine.length === 0 && <Banner tone="warn" title="No room for a new stack">Each group can have two. Delete one first.</Banner>}
      <form className="wizard" onSubmit={submit}>
        <Card className="stack">
          <h3 className="row"><Icon name="users" />Group and name</h3>
          {(groups?.groups.length ?? 0) > 1 && (
            <Field label="Group">
              <select value={group} onChange={(e) => setGroup(e.target.value)}>
                {groups!.groups.map((x) => <option key={x.prefix} value={x.prefix}>{x.prefix}</option>)}
              </select>
            </Field>
          )}
          <Field label="Name" hint={name && !nameOk ? "3 to 24 lowercase letters, digits and dashes, starting with a letter" : "Lowercase, like ayamra or loan-api"}>
            <input required className="mono" autoComplete="off" spellCheck={false} maxLength={24} value={name}
              aria-invalid={name !== "" && !nameOk} onChange={(e) => setName(e.target.value.toLowerCase().replace(/[\s_]+/g, "-").replace(/[^a-z0-9-]/g, ""))} />
          </Field>
          <div className="facts" aria-label="Addresses" aria-live="polite">
            <span className="fact"><Icon name="globe" size={14} /><span className="mono">{base}-dev.{domain}</span></span>
            <span className="fact"><Icon name="globe" size={14} /><span className="mono">{base}-staging.{domain}</span></span>
            <span className="fact"><Icon name="globe" size={14} /><span className="mono">{base}.{domain}</span></span>
          </div>
        </Card>

        <Card className="stack">
          <h3 className="row"><Icon name="compose" />What it runs</h3>
          <div className="pick-grid" role="group" aria-label="Kind">
            {(Object.keys(KINDS) as Stack["kind"][]).map((k) => (
              <button type="button" key={k} className="pick" aria-pressed={kind === k} onClick={() => setKind(k)}>
                <span className="pick-top"><span className="icon-tile"><Icon name={KINDS[k].icon} /></span><span className="tick">{kind === k && <Icon name="check" size={13} />}</span></span>
                <strong>{KINDS[k].label}</strong>
                <small>{KINDS[k].text}</small>
                <small className="row"><Icon name="memory" size={13} />{groups?.kinds[k].memory ?? (k === "model" ? 1024 : 512)} MB to start</small>
              </button>
            ))}
          </div>
        </Card>

        <Card className="stack">
          <h3 className="row"><Icon name="branch" />Repository</h3>
          {canMake && (
            <div className="pick-grid" role="group" aria-label="Repository">
              <button type="button" className="pick" aria-pressed={fresh} onClick={() => setFresh(true)}>
                <span className="pick-top"><span className="icon-tile"><Icon name="plus" /></span><span className="tick">{fresh && <Icon name="check" size={13} />}</span></span>
                <strong>Make a new repo</strong>
                <small className="mono">{owner}/{g!.prefix}-{name || "name"}</small>
                <small>Private, with dev, staging and main. Your team can push.</small>
              </button>
              <button type="button" className="pick" aria-pressed={!fresh} onClick={() => setFresh(false)}>
                <span className="pick-top"><span className="icon-tile"><Icon name="chain" /></span><span className="tick">{!fresh && <Icon name="check" size={13} />}</span></span>
                <strong>Use a repo you have</strong>
                <small>It needs dev, staging and main branches.</small>
              </button>
            </div>
          )}
          {!canMake && groups?.github.ready && g?.source !== "github" && (
            <p className="muted small note"><Icon name="clock" size={14} />New repos are made for GitHub teams. This group isn't one, so connect a repo with dev, staging and main branches.</p>
          )}
          {!makeRepo && (
            <Field label="GitHub repo" hint="owner/name or a github.com link. Class repos can be private">
              <input required className="mono" autoComplete="off" spellCheck={false} value={repo} placeholder={`${owner}/group-project`}
                onChange={(e) => { setRepoTouched(true); setRepo(e.target.value); }} />
            </Field>
          )}
        </Card>

        <Card className="icon-list">
          <div className="icon-row">
            <span className="icon-tile"><Icon name="database" /></span>
            <span className="row-text">Postgres database<small>One per environment, as DATABASE_URL. Uses 256 MB each.</small></span>
            <Toggle label="Postgres database" checked={database} onChange={setDatabase} />
          </div>
          <label className="icon-row">
            <span className="icon-tile"><Icon name="chain" /></span>
            <span className="row-text">Toolkit app<small>Sets TOOLKIT_APP_ID and its secret, for SMS, storage, email and payments.</small></span>
            <select className="select-sm" value={appId} onChange={(e) => setAppId(e.target.value)} aria-label="Toolkit app">
              <option value="">None</option>
              {me.apps.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select>
          </label>
        </Card>

        {error && <p className="error" role="alert"><Icon name="alert" />{error}</p>}
        <div className="wizard-nav">
          <Link to="/console/stacks" className="btn btn-secondary">Cancel</Link>
          <button className="btn btn-primary" disabled={busy || !nameOk || (!makeRepo && !repo) || !group} aria-busy={busy}>
            <Icon name={busy ? "spin" : "deploy"} />{busy ? "Setting up…" : "Create and deploy dev"}
          </button>
        </div>
      </form>
    </>
  );
}
