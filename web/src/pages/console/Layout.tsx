import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import skyline from "../../assets/skyline.png";
import { api, ApiError, post, type App, type Me } from "../../api";
import { Avatar, Icon, Mark, type IconName } from "../../ui";
import { useInfo } from "../../info";

interface Console {
  me: Me;
  reload: () => Promise<void>;
  replaceApp: (a: App) => void;
  removeApp: (id: string) => void;
}
const ConsoleContext = createContext<Console | null>(null);
export const useConsole = () => useContext(ConsoleContext)!;

const nav: [string, string, IconName][] = [
  ["/console", "Home", "home"],
  ["/console/apps", "Apps", "apps"],
  ["/console/stacks", "Stacks", "server"],
  ["/console/logs", "Logs", "logs"],
  ["/console/usage", "Usage", "usage"],
  ["/console/docs", "Docs", "docs"],
];

// On phones the first four sit in the bottom bar; the rest live under More
const PHONE_BAR = 4;

export default function ConsoleLayout() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const sheet = useRef<HTMLDialogElement>(null);
  const closeSheet = () => sheet.current?.open && sheet.current.close();
  useEffect(() => { closeSheet(); window.scrollTo({ top: 0 }); }, [pathname]);
  const inMore = nav.slice(PHONE_BAR).some(([to]) => pathname.startsWith(to));
  const { services } = useInfo();
  const [picture, setPicture] = useState<string | null>(null);
  useEffect(() => {
    if (!services.compute) return;
    api<{ avatar: string | null }>("/api/compute/github/me").then((g) => setPicture(g.avatar)).catch(() => {});
  }, [services.compute]);
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState("");

  const reload = useCallback(async () => {
    try {
      setMe(await api<Me>("/api/me"));
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) navigate("/sign-in", { replace: true });
      else setError((e as Error).message);
    }
  }, [navigate]);
  useEffect(() => { reload(); }, [reload]);

  const replaceApp = (a: App) =>
    setMe((m) => m && { ...m, apps: m.apps.some((x) => x.id === a.id) ? m.apps.map((x) => (x.id === a.id ? a : x)) : [...m.apps, a] });

  const removeApp = (id: string) => setMe((m) => m && { ...m, apps: m.apps.filter((x) => x.id !== id) });

  const signOut = async () => {
    await post("/api/logout").catch(() => {});
    navigate("/sign-in");
  };

  // Where the Ghana skyline sits while we choose: ?skyline=main|side|both|off, remembered in this browser
  const [params] = useSearchParams();
  const asked = params.get("skyline");
  let place = asked;
  try {
    if (asked) localStorage.setItem("kit-skyline", asked);
    else place = localStorage.getItem("kit-skyline");
  } catch { /* storage can be off; the default still works */ }
  if (!place || !["main", "side", "both", "off"].includes(place)) place = "main";
  const art = { "--skyline": `url(${skyline})` } as React.CSSProperties;

  return (
    <div className="console" data-skyline={place} style={art}>
      <aside className="side">
        <Link to="/console" className="brand"><Mark /> shared toolkit</Link>
        <div className="who" title={me ? `Signed in as ${me.email}` : undefined}>
          <Avatar src={picture} name={me?.email ?? " "} />
          <span className="who-email"><span className="sr">Signed in as </span>{me?.email ?? "…"}</span>
        </div>
        <nav aria-label="Console">
          {nav.map(([to, label, icon]) => (
            <NavLink key={to} to={to} end={to === "/console"} className="side-link"><Icon name={icon} />{label}</NavLink>
          ))}
        </nav>
        <button type="button" className="side-link side-out" onClick={signOut}><Icon name="out" />Sign out</button>
        <div className="skyline skyline-side" aria-hidden="true" />
      </aside>
      <header className="topbar">
        <Link to="/console" className="brand"><Mark /> shared toolkit</Link>
        <button type="button" className="topbar-me" onClick={() => sheet.current?.showModal()}
          aria-label={me ? `Account, signed in as ${me.email}` : "Account"}>
          <Avatar src={picture} name={me?.email ?? " "} size={32} />
        </button>
      </header>
      <main className="main">
        {error && <p className="error" role="alert">{error}</p>}
        {me ? (
          <ConsoleContext.Provider value={{ me, reload, replaceApp, removeApp }}><Outlet /></ConsoleContext.Provider>
        ) : !error && <p className="muted">Loading…</p>}
        <div className="skyline skyline-main" aria-hidden="true" />
      </main>
      <nav className="bottom-nav" aria-label="Console">
        {nav.slice(0, PHONE_BAR).map(([to, label, icon]) => (
          <NavLink key={to} to={to} end={to === "/console"} className="bottom-link"><Icon name={icon} size={22} /><span>{label}</span></NavLink>
        ))}
        <button type="button" className={`bottom-link${inMore ? " active" : ""}`} aria-haspopup="dialog"
          onClick={() => sheet.current?.showModal()}><Icon name="more" size={22} /><span>More</span></button>
      </nav>
      <dialog ref={sheet} className="sheet" aria-label="More"
        onClick={(e) => { if (e.target === e.currentTarget) closeSheet(); }}>
        <div className="sheet-body">
          <span className="sheet-grip" aria-hidden="true" />
          <div className="who">
            <Avatar src={picture} name={me?.email ?? " "} />
            <span className="who-email"><span className="sr">Signed in as </span>{me?.email ?? "…"}</span>
          </div>
          <nav aria-label="More pages">
            {nav.slice(PHONE_BAR).map(([to, label, icon]) => (
              <NavLink key={to} to={to} className="side-link"><Icon name={icon} size={20} />{label}</NavLink>
            ))}
          </nav>
          <button type="button" className="side-link" onClick={signOut}><Icon name="out" size={20} />Sign out</button>
          <button type="button" className="btn btn-secondary sheet-close" onClick={closeSheet}>Close</button>
        </div>
      </dialog>
    </div>
  );
}
