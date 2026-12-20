import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { post } from "./api";

// ---------- icons (stroke icons, 24px grid) ----------
const paths = {
  home: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  apps: "M12 2 2 7l10 5 10-5-10-5ZM2 17l10 5 10-5M2 12l10 5 10-5",
  usage: "M3 3v18h18M7 15l4-4 3 3 5-6",
  docs: "M4 4h12l4 4v12H4zM8 12h8M8 16h6",
  phone: "M8 2h8a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2ZM11 18h2",
  sms: "M4 5h16v11H9l-5 4z",
  box: "M3 7l9-4 9 4v10l-9 4-9-4zM3 7l9 4 9-4M12 11v10",
  mail: "M3 5h18v14H3zM3 7l9 6 9-6",
  plus: "M12 5v14M5 12h14",
  copy: "M8 8h12v12H8zM4 16V4h12",
  check: "m5 12 5 5 9-10",
  alert: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM12 8v5M12 16h.01",
  out: "M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10",
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM20 20l-3.5-3.5",
};
export type IconName = keyof typeof paths;

export function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={paths[name]} />
    </svg>
  );
}

export function Mark({ size = 20 }: { size?: number }) {
  return (
    <svg className="mark-icon" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      <path d="M12 3v18M4.2 7.5l15.6 9M4.2 16.5l15.6-9" stroke="currentColor" strokeWidth="2.8" strokeLinecap="round" />
    </svg>
  );
}

// ---------- basics ----------
type Tone = "ok" | "warn" | "err" | "neutral" | "info";

export function Chip({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`chip chip-${tone}`}>{children}</span>;
}

export function Card({ children, className = "", ...rest }: { children: ReactNode; className?: string } & React.HTMLAttributes<HTMLDivElement>) {
  return <div className={`card ${className}`} {...rest}>{children}</div>;
}

export function Banner({ tone = "warn", title, children, action }: { tone?: Tone; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className={`banner banner-${tone}`} role={tone === "err" ? "alert" : "status"}>
      <Icon name="alert" size={18} />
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
      <span />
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

export function ButtonLink({ to, children, kind = "secondary" }: { to: string; children: ReactNode; kind?: "primary" | "secondary" | "dark" }) {
  return <Link to={to} className={`btn btn-${kind}`}>{children}</Link>;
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
      <div className={`toast ${text ? "show" : ""}`} role="status" aria-live="polite">{text}</div>
    </ToastContext.Provider>
  );
}

export function CopyButton({ text, label, children }: { text: string | (() => Promise<string>); label: string; children?: ReactNode }) {
  const toast = useToast();
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(typeof text === "string" ? text : await text());
      toast(`${label} copied`);
    } catch {
      toast("Couldn't copy. Select the text and copy it instead");
    }
  };
  return (
    <button type="button" className="btn btn-secondary" onClick={copy}>
      <Icon name="copy" size={14} />{children ?? "Copy"}
    </button>
  );
}

// ---------- USSD simulator ----------
export function Simulator({ appId, caption, serviceCode }: { appId?: string; caption?: string; serviceCode?: string }) {
  const [screen, setScreen] = useState("Press Dial to try it.");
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
      <input id="sim-reply" ref={input} className="phone-reply" inputMode="numeric" autoComplete="off" placeholder="Reply…"
        value={reply} disabled={ended} onChange={(e) => setReply(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !ended) send(reply, false); }} />
      <div className="phone-keys">
        <button type="button" className="key key-go" onClick={() => { session.current = crypto.randomUUID(); send("", true); }}>Dial</button>
        <button type="button" className="key" disabled={ended} onClick={() => send(reply, false)}>Send</button>
        <button type="button" className="key key-end" onClick={() => { session.current = null; setScreen("Session ended."); setEnded(true); }}>End</button>
      </div>
      {appId !== undefined && (
        <label className="phone-number">Phone number
          <input value={phone} inputMode="tel" onChange={(e) => setPhone(e.target.value)} />
        </label>
      )}
    </div>
  );
}
