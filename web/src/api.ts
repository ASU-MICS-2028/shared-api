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
  payments: boolean;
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
  services: { sms: boolean; storage: boolean; email: boolean; payments: boolean; sign_in: boolean; compute: boolean };
  payments_live: boolean;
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
  payments: { reference: string; amount: number; status: "pending" | "paid" | "failed"; livemode: boolean; at: string }[];
}

export interface LogEntry {
  app_id: string;
  app: string;
  kind: "ussd" | "sms" | "email" | "files" | "payments";
  method: string;
  path: string;
  status: number;
  ms: number;
  note: string | null;
  at: string;
}

export interface Logs {
  days: number;
  slow_ms: number;
  entries: LogEntry[];
}

// ---------- compute ----------
export type EnvName = "dev" | "staging" | "production";
export type EnvStatus = "not deployed" | "building" | "running" | "failed" | "crashed" | "stopped";
export type StepState = "waiting" | "running" | "done" | "failed";

export interface Env {
  env: EnvName;
  branch: string;
  address: string;
  url: string;
  memory_mb: number;
  status: EnvStatus;
  problem: string | null;
  deployed_at: string | null;
  stopped_at: string | null;
  database: boolean;
  lease_until: string | null;
  days_left: number | null;
  grace: boolean;
}

export interface Stack {
  id: string;
  group: string;
  code: string;
  name: string;
  kind: "web" | "compose" | "model";
  repo: string;
  database: boolean;
  toolkit_app_id: string | null;
  created_by: string;
  created_at: string;
  limits: { memory_max_mb: number; admin_max_mb: number };
  steps: { n: number; name: string; state: StepState; message: string | null; at: string | null }[];
  envs: Env[];
}

export interface Capacity {
  used_mb: number;
  limit_mb: number;
  server_mb: number;
  building: number;
}

export interface Group {
  prefix: string;
  code: string;
  members: string[];
  mine: boolean;
  stacks: Stack[];
  max_stacks: number;
  source: "github" | "config";
  unlinked: string[];
  people: Person[];
}

export interface Person {
  email: string | null;
  login: string | null;
  avatar: string | null;
  linked: boolean;
}

export interface Groups {
  groups: Group[];
  capacity: Capacity;
  admin: boolean;
  repo_owner: string;
  can_make_repos: boolean;
  kinds: Record<Stack["kind"], { memory: number; max: number }>;
  domain: string;
  github: { ready: boolean; can_link: boolean; login: string | null; avatar: string | null };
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
  const data = res.status === 204 ? {} : await res.json().catch(() => ({}));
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

export const del = (path: string) => api<void>(path, { method: "DELETE" });

export function bytes(n: number): string {
  if (n >= 1_000_000) return `${+(n / 1_000_000).toFixed(1)} MB`;
  if (n >= 1_000) return `${Math.round(n / 1_000)} KB`;
  return `${n} B`;
}

export function until(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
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
