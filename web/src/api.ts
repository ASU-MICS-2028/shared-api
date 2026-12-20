// Calls to the gateway. Every error carries the gateway's own message, which is written for people.

export type Format = "gateway" | "africastalking" | "nalo";

export interface App {
  id: string;
  name: string;
  url: string;
  format: Format;
  option: string | null;
  secret: string;
  sms: boolean;
  storage: boolean;
  email: boolean;
}

export interface Me {
  email: string;
  apps: App[];
  taken: string[];
  max_apps: number;
}

export interface Limits {
  sms_daily: number;
  email_daily: number;
  storage_bytes: number;
  file_bytes: number;
}

export interface Info {
  service_code: string;
  menu: string;
  limits: Limits;
  services: { sms: boolean; storage: boolean; email: boolean; sign_in: boolean };
  max_apps: number;
}

export interface AppUsage {
  sms_today: number;
  emails_today: number;
  files: number;
  storage_bytes: number;
}

export interface Usage {
  limits: Limits;
  days: string[];
  apps: (AppUsage & { id: string; name: string; sms_daily: number[]; email_daily: number[] })[];
}

export interface StoredFile {
  name: string;
  size: number;
  content_type: string;
  created_at: string;
}

export interface Activity {
  usage: AppUsage;
  limits: Limits;
  sms: { to: string; ok: boolean; at: string }[];
  emails: { recipients: number; ok: boolean; at: string }[];
  files: StoredFile[];
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

export async function api<T>(path: string, opts: RequestInit = {}): Promise<T> {
  const res = await fetch(path, {
    ...opts,
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = data.detail;
    const message = Array.isArray(d)
      ? d.map((e: { loc: string[]; msg: string }) => `${e.loc.at(-1)}: ${e.msg}`).join("; ")
      : d || res.statusText;
    throw new ApiError(message, res.status);
  }
  return data as T;
}

export const post = <T>(path: string, body?: unknown) =>
  api<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

export const patch = <T>(path: string, body: unknown) =>
  api<T>(path, { method: "PATCH", body: JSON.stringify(body) });

export function bytes(n: number): string {
  if (n >= 1_000_000) return `${+(n / 1_000_000).toFixed(1)} MB`;
  if (n >= 1_000) return `${Math.round(n / 1_000)} KB`;
  return `${n} B`;
}

export function when(iso: string): string {
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z");
  const mins = Math.round((Date.now() - d.getTime()) / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  if (mins < 60 * 24) return `${Math.round(mins / 60)} h ago`;
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

let promptCache: Promise<string> | null = null;
export const agentPrompt = () => (promptCache ??= fetch("/agent.md").then((r) => r.text()));
