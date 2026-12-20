import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  ArrowLeft, ArrowRight, BookOpen, ChartLine, Check, CircleAlert, CircleCheck, Clock, Code, Compass, Copy, Download,
  ExternalLink, Eye, EyeOff, FileText, Gauge, Globe, HardDrive, Hash, Inbox, KeyRound, Layers, LayoutGrid, Link2, LogOut,
  Mail, MessageSquare, Phone, PhoneOff, Plus, RotateCw, Save, Search, Send, ShieldCheck, Smartphone, Zap,
  type LucideIcon,
} from "lucide-react";
import { post } from "./api";

// One icon family (Lucide), stroke matched to the text beside it.
const icons = {
  home: LayoutGrid, apps: Layers, usage: ChartLine, docs: BookOpen, ussd: Smartphone, sms: MessageSquare,
  storage: HardDrive, email: Mail, plus: Plus, copy: Copy, check: Check, alert: CircleAlert, ok: CircleCheck,
  out: LogOut, search: Search, show: Eye, hide: EyeOff, rotate: RotateCw, save: Save, key: KeyRound, hash: Hash,
  next: ArrowRight, back: ArrowLeft, shield: ShieldCheck, clock: Clock, file: FileText, link: ExternalLink, source: Code,
  dial: Phone, hang: PhoneOff, send: Send, gauge: Gauge, quick: Zap, inbox: Inbox, globe: Globe, chain: Link2,
  download: Download, lost: Compass,
} satisfies Record<string, LucideIcon>;
export type IconName = keyof typeof icons;

export function Icon({ name, size = 16, label }: { name: IconName; size?: number; label?: string }) {
  const I = icons[name];
  return <I size={size} strokeWidth={1.9} aria-hidden={label ? undefined : true} aria-label={label} role={label ? "img" : undefined} />;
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

export function Banner({ tone = "warn", title, children, action }: { tone?: Tone; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className={`banner banner-${tone}`} role={tone === "err" ? "alert" : "status"}>
      <Icon name={tone === "ok" ? "ok" : "alert"} size={18} />
      <div className="banner-text"><strong>{title}</strong>{children && <p>{children}</p>}</div>
      {action}
    </div>
  );
}

export function Bar({ value, max, tone }: { value: number; max: number; tone?: "accent" | "danger" }) {
  const pct = max > 0 ? Math.min(100, (value / max) * 100) : 0;
  const t = tone ?? (pct >= 90 ? "danger" : undefined);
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
const ToastContext = createContext<(text: string) => void>(() => {});
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [text, setText] = useState("");
  const timer = useRef<number>();
  const show = (t: string) => {
    setText(t);
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setText(""), 2000);
  };
  return (
    <ToastContext.Provider value={show}>
      {children}
      <div className={`toast ${text ? "show" : ""}`} role="status" aria-live="polite"><Icon name="check" />{text}</div>
    </ToastContext.Provider>
  );
}

export function CopyButton({ text, label, children, iconOnly }: { text: string | (() => Promise<string>); label: string; children?: ReactNode; iconOnly?: boolean }) {
  const toast = useToast();
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(typeof text === "string" ? text : await text());
      toast(`${label} copied`);
    } catch {
      toast("Couldn't copy. Select the text and copy it instead");
    }
  };
  if (iconOnly) {
    return <button type="button" className="btn btn-secondary btn-icon" onClick={copy} aria-label={`Copy ${label.toLowerCase()}`} title={`Copy ${label.toLowerCase()}`}><Icon name="copy" /></button>;
  }
  return <button type="button" className="btn btn-secondary" onClick={copy}><Icon name="copy" />{children ?? "Copy"}</button>;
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
