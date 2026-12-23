import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  ArrowLeft, ArrowRight, BookOpen, ChartLine, Check, CircleAlert, CircleCheck, Clock, Code, Compass, Copy, Download,
  ExternalLink, Eye, EyeOff, FileText, Gauge, Globe, HardDrive, Hash, Inbox, KeyRound, Layers, LayoutGrid, Link2, LogOut,
  Mail, MessageSquare, Phone, PhoneOff, Plus, RotateCw, Save, Search, Send, ShieldCheck, Smartphone, Zap,
  ScrollText, Trash2, Server, Play, Square, RefreshCw, Rocket, Timer, Users, GitBranch, Cpu, Database, TriangleAlert,
  LoaderCircle, MemoryStick, ListFilter, Box, Brain, History, X, Pause, Wrench, Activity, Grid2x2, List, CreditCard,
  type LucideIcon,
  Ellipsis,
} from "lucide-react";
import { post, when } from "./api";

// One icon family (Lucide), stroke matched to the text beside it.
const icons = {
  home: LayoutGrid, apps: Layers, usage: ChartLine, docs: BookOpen, ussd: Smartphone, sms: MessageSquare,
  storage: HardDrive, email: Mail, plus: Plus, copy: Copy, check: Check, alert: CircleAlert, ok: CircleCheck,
  out: LogOut, search: Search, show: Eye, hide: EyeOff, rotate: RotateCw, save: Save, key: KeyRound, hash: Hash,
  next: ArrowRight, back: ArrowLeft, shield: ShieldCheck, clock: Clock, file: FileText, link: ExternalLink, source: Code,
  dial: Phone, hang: PhoneOff, send: Send, gauge: Gauge, quick: Zap, inbox: Inbox, globe: Globe, chain: Link2,
  download: Download, lost: Compass, logs: ScrollText, trash: Trash2, server: Server, play: Play, stop: Square,
  refresh: RefreshCw, deploy: Rocket, timer: Timer, users: Users, branch: GitBranch, cpu: Cpu, database: Database,
  warn: TriangleAlert, spin: LoaderCircle, memory: MemoryStick, filter: ListFilter, web: Globe, compose: Box,
  model: Brain, history: History, grid: Grid2x2, list: List, close: X, pause: Pause, fix: Wrench, live: Activity,
  more: Ellipsis, payments: CreditCard,
} satisfies Record<string, LucideIcon>;
export type IconName = keyof typeof icons;

export function Icon({ name, size = 16, label }: { name: IconName; size?: number; label?: string }) {
  const I = icons[name];
  return <I size={size} strokeWidth={1.9} className={name === "spin" ? "spin" : undefined}
    aria-hidden={label ? undefined : true} aria-label={label} role={label ? "img" : undefined} />;
}

// The toolkit's mark: the six-armed asterisk from the original site, drawn so it renders the same everywhere.
export function Mark({ size = 20 }: { size?: number }) {
  return (
    <svg className="mark-icon" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      <path d="M12 3v18M4.2 7.5l15.6 9M4.2 16.5l15.6-9" stroke="currentColor" strokeWidth="2.8" strokeLinecap="round" />
    </svg>
  );
}

// The one highlight idea: a phrase set like text on a phone's USSD screen.
export function Screen({ children }: { children: ReactNode }) {
  return <span className="screen-mark">{children}</span>;
}

// ---------- basics ----------
type Tone = "ok" | "warn" | "err" | "neutral" | "info";

export function Chip({ tone = "neutral", icon, children }: { tone?: Tone; icon?: IconName; children: ReactNode }) {
  return <span className={`chip chip-${tone}`}>{icon && <Icon name={icon} size={13} />}{children}</span>;
}

export function Card({ children, className = "", ...rest }: { children: ReactNode; className?: string } & React.HTMLAttributes<HTMLDivElement>) {
  return <div className={`card ${className}`} {...rest}>{children}</div>;
}

export function Banner({ tone = "warn", title, children, action, icon }: { tone?: Tone; title: string; children?: ReactNode; action?: ReactNode; icon?: IconName }) {
  return (
    <div className={`banner banner-${tone}`} role={tone === "err" ? "alert" : "status"}>
      <Icon name={icon ?? (tone === "ok" ? "ok" : "alert")} size={18} />
      <div className="banner-text"><strong>{title}</strong>{children && <p>{children}</p>}</div>
      {action}
    </div>
  );
}

export function Bar({ value, max, tone }: { value: number; max: number; tone?: "accent" | "danger" | "plain" }) {
  const pct = max > 0 ? Math.min(100, (value / max) * 100) : 0;
  const t = tone === "plain" ? undefined : tone ?? (pct >= 90 ? "danger" : undefined);
  return (
    <div className="bar" role="meter" aria-valuemin={0} aria-valuemax={max} aria-valuenow={value}>
      <div className={`bar-fill ${t ? "bar-" + t : ""}`} style={{ width: `${pct}%` }} />
    </div>
  );
}

export function Toggle({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled}
      className={`toggle ${checked ? "on" : ""}`} onClick={() => onChange(!checked)}>
      <span className="toggle-track"><span /></span>
    </button>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      {children}
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  );
}

export function ButtonLink({ to, children, kind = "secondary", icon }: { to: string; children: ReactNode; kind?: "primary" | "secondary" | "dark"; icon?: IconName }) {
  return <Link to={to} className={`btn btn-${kind}`}>{icon && <Icon name={icon} />}{children}</Link>;
}

// A stat with an icon: the number is the anchor, the label is short.
export function Stat({ icon, label, value, of, children }: { icon: IconName; label: string; value: ReactNode; of?: ReactNode; children?: ReactNode }) {
  return (
    <Card className="stat">
      <span className="stat-label"><span className="stat-icon"><Icon name={icon} /></span>{label}</span>
      <span className="stat-value">{value}{of !== undefined && <small> / {of}</small>}</span>
      {children}
    </Card>
  );
}

export function PageHead({ title, sub, crumb, actions }: { title: ReactNode; sub?: ReactNode; crumb?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="page-head">
      {crumb && <div className="crumb">{crumb}</div>}
      <div className="page-head-row">
        <div>
          <h1>{title}</h1>
          {sub && <p className="sub">{sub}</p>}
        </div>
        {actions && <div className="actions">{actions}</div>}
      </div>
    </header>
  );
}

// ---------- toast and copy ----------
type ToastFn = (text: string, tone?: "ok" | "err") => void;
const ToastContext = createContext<ToastFn>(() => {});
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ text: string; tone: "ok" | "err" }>({ text: "", tone: "ok" });
  const timer = useRef<number>();
  const show: ToastFn = (text, tone = "ok") => {
    setToast({ text, tone });
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setToast((t) => ({ ...t, text: "" })), tone === "err" ? 5000 : 2200);
  };
  return (
    <ToastContext.Provider value={show}>
      {children}
      <div className={`toast toast-${toast.tone} ${toast.text ? "show" : ""}`} role={toast.tone === "err" ? "alert" : "status"} aria-live="polite">
        <Icon name={toast.tone === "err" ? "alert" : "check"} />{toast.text}
      </div>
    </ToastContext.Provider>
  );
}

// A button that runs something slow: it shows progress, keeps its width and can't be pressed twice.
// Errors go to a red toast with the server's own words.
export function Action({ run, children, busy: busyText, icon, kind = "secondary", done, disabled, title, ask }: {
  run: () => Promise<unknown>; children: ReactNode; busy: string; icon?: IconName; kind?: "primary" | "secondary" | "danger" | "dark";
  done?: string; disabled?: boolean; title?: string; ask?: () => Promise<boolean>;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLButtonElement>(null);
  const click = async () => {
    if (ask && !(await ask())) return;
    if (ref.current) ref.current.style.minWidth = `${ref.current.offsetWidth}px`;
    setBusy(true);
    try {
      await run();
      if (done) toast(done);
    } catch (e) {
      toast((e as Error).message, "err");
    } finally {
      setBusy(false);
    }
  };
  return (
    <button ref={ref} type="button" className={`btn btn-${kind}`} onClick={click} disabled={busy || disabled} aria-busy={busy} title={title}>
      <Icon name={busy ? "spin" : icon ?? "check"} />{busy ? busyText : children}
    </button>
  );
}

// Asks before something that can't be undone. With `type`, the person types that word first.
interface ConfirmOpts { title: string; body?: ReactNode; confirm: string; type?: string; icon?: IconName }
const ConfirmContext = createContext<(o: ConfirmOpts) => Promise<boolean>>(async () => false);
export const useConfirm = () => useContext(ConfirmContext);

export function ConfirmProvider({ children }: { children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const resolve = useRef<(v: boolean) => void>(() => {});
  const [opts, setOpts] = useState<ConfirmOpts | null>(null);
  const [typed, setTyped] = useState("");
  const ask = (o: ConfirmOpts) => new Promise<boolean>((res) => {
    resolve.current = res;
    setTyped("");
    setOpts(o);
    requestAnimationFrame(() => dialog.current?.showModal());
  });
  const close = (v: boolean) => {
    dialog.current?.close();
    resolve.current(v);
  };
  const ready = !opts?.type || typed.trim() === opts.type;
  return (
    <ConfirmContext.Provider value={ask}>
      {children}
      <dialog ref={dialog} className="dialog" onCancel={(e) => { e.preventDefault(); close(false); }}
        onClick={(e) => { if (e.target === dialog.current) close(false); }} aria-labelledby="dialog-title">
        {opts && (
          <form method="dialog" className="dialog-body" onSubmit={(e) => { e.preventDefault(); if (ready) close(true); }}>
            <span className="dialog-icon"><Icon name={opts.icon ?? "trash"} size={20} /></span>
            <h2 id="dialog-title">{opts.title}</h2>
            {opts.body && <div className="muted">{opts.body}</div>}
            {opts.type && (
              <Field label={`Type ${opts.type} to confirm`}>
                <input className="mono" autoComplete="off" spellCheck={false} value={typed} autoFocus onChange={(e) => setTyped(e.target.value)} />
              </Field>
            )}
            <div className="row dialog-actions">
              <button type="button" className="btn btn-secondary" onClick={() => close(false)} autoFocus={!opts.type}>Keep it</button>
              <button type="submit" className="btn btn-danger-solid" disabled={!ready}><Icon name={opts.icon ?? "trash"} />{opts.confirm}</button>
            </div>
          </form>
        )}
      </dialog>
    </ConfirmContext.Provider>
  );
}

// "3 min ago" that stays true while the page is open.
export function Ago({ at }: { at: string }) {
  const [, tick] = useState(0);
  useEffect(() => { const t = setInterval(() => tick((n) => n + 1), 30_000); return () => clearInterval(t); }, []);
  return <time dateTime={at} title={new Date(at.includes("+") || at.endsWith("Z") ? at : at + "Z").toLocaleString("en-GB")}>{when(at)}</time>;
}

export function CopyButton({ text, label, children, iconOnly }: { text: string | (() => Promise<string>); label: string; children?: ReactNode; iconOnly?: boolean }) {
  const toast = useToast();
  const [copied, setCopied] = useState(false);
  const timer = useRef<number>();
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(typeof text === "string" ? text : await text());
      toast(`${label} copied`);
      setCopied(true);
      clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setCopied(false), 1600);
    } catch {
      toast("Couldn't copy. Select the text and copy it instead", "err");
    }
  };
  const icon = <span className={`swap ${copied ? "swapped" : ""}`}><Icon name="copy" /><Icon name="check" /></span>;
  if (iconOnly) {
    return <button type="button" className="btn btn-secondary btn-icon" onClick={copy} aria-label={`Copy ${label.toLowerCase()}`} title={`Copy ${label.toLowerCase()}`}>{icon}</button>;
  }
  return <button type="button" className="btn btn-secondary" onClick={copy}>{icon}{copied ? "Copied" : children ?? "Copy"}</button>;
}

// ---------- USSD simulator ----------
export function Simulator({ appId, caption, serviceCode }: { appId?: string; caption?: string; serviceCode?: string }) {
  const [screen, setScreen] = useState("Press Dial to start.");
  const [ended, setEnded] = useState(true);
  const [reply, setReply] = useState("");
  const [phone, setPhone] = useState("233200000000");
  const session = useRef<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const send = async (text: string, isNew: boolean) => {
    try {
      const d = await post<{ message: string; end: boolean }>("/simulator/ussd",
        { session_id: session.current, phone, input: text, new: isNew, app_id: appId || "" });
      setScreen(d.message);
      setEnded(d.end);
    } catch (e) {
      setScreen((e as Error).message);
      setEnded(true);
    }
    setReply("");
  };
  useEffect(() => { if (!ended) input.current?.focus({ preventScroll: true }); }, [ended, screen]);

  return (
    <div className="phone" role="group" aria-label="USSD simulator">
      {caption && <p className="phone-caption">{caption}</p>}
      <div className={`phone-screen ${ended ? "ended" : ""}`} role="status" aria-live="polite">
        <span className="mono phone-code">{serviceCode || "*920*260#"}</span>
        <span className="phone-text">{screen}</span>
      </div>
      <label className="sr" htmlFor="sim-reply">Reply</label>
      <input id="sim-reply" ref={input} className="phone-reply" inputMode="numeric" autoComplete="off" placeholder="1"
        value={reply} disabled={ended} onChange={(e) => setReply(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !ended) send(reply, false); }} />
      <div className="phone-keys">
        <button type="button" className="key key-go" onClick={() => { session.current = crypto.randomUUID(); send("", true); }}><Icon name="dial" />Dial</button>
        <button type="button" className="key" disabled={ended} onClick={() => send(reply, false)}><Icon name="send" />Send</button>
        <button type="button" className="key key-end" onClick={() => { session.current = null; setScreen("Session ended."); setEnded(true); }}><Icon name="hang" />End</button>
      </div>
      {appId !== undefined && (
        <label className="phone-number">Calling from
          <input value={phone} inputMode="tel" autoComplete="off" onChange={(e) => setPhone(e.target.value)} />
        </label>
      )}
    </div>
  );
}


// A GitHub picture when there is one, the first letter otherwise (or if the picture won't load).
export function Avatar({ src, name, size = 32, faded = false, tip }: {
  src?: string | null; name: string; size?: number; faded?: boolean; tip?: string;
}) {
  const [broken, setBroken] = useState(false);
  const style = { width: size, height: size };
  // with a tip it can be focused, so keyboard users get the same label as a hover
  const a11y = tip ? { tabIndex: 0, role: "img", "aria-label": tip, "data-tip": tip } : { "aria-hidden": true };
  return (
    <span className={`avatar ${faded ? "avatar-faded" : ""} ${tip ? "tip" : ""}`} style={style} {...a11y}>
      {src && !broken
        ? <img src={src} alt="" width={size} height={size} loading="lazy" referrerPolicy="no-referrer" onError={() => setBroken(true)} />
        : name.charAt(0)}
    </span>
  );
}