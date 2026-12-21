import { useCallback, useEffect, useState } from "react";
import { api, ApiError, type Env, type Groups, type Stack } from "../../api";
import { Icon, type IconName } from "../../ui";

export function useGroups() {
  const [groups, setGroups] = useState<Groups | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const load = useCallback(async () => {
    try {
      setGroups(await api<Groups>("/api/compute/groups"));
      setError(null);
    } catch (e) {
      setError(e as ApiError);
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  return { groups, error, reload: load };
}

export const KINDS: Record<Stack["kind"], { label: string; icon: IconName; text: string }> = {
  web: { label: "Web app", icon: "web", text: "A site or API built from your repo. Node, Python, Go and more." },
  compose: { label: "Compose", icon: "compose", text: "Several containers from docker-compose.yml. Set mem_limit, no published ports." },
  model: { label: "Model", icon: "model", text: "An ML model behind an API, from your Dockerfile. 1 CPU, models cached in /models." },
};

export const ENV_LABEL: Record<Env["env"], string> = { dev: "Dev", staging: "Staging", production: "Production" };

export function EnvStatus({ env }: { env: Env }) {
  const words: Record<Env["status"], string> = {
    "not deployed": "Not deployed", building: "Building", running: env.grace ? "Running, lease over" : "Running",
    failed: "Build failed", crashed: "Stopped by itself", stopped: "Stopped",
  };
  return (
    <span className={`status status-${env.status.replace(" ", "-")}`} role="status">
      {env.status === "building" ? <Icon name="spin" size={14} /> : <span className="status-dot" aria-hidden="true" />}
      {words[env.status]}
    </span>
  );
}

// What a problem means and what to do about it, in the order people meet them.
export const PROBLEMS: Record<string, { title: string; fix: (e: Env, s: Stack) => string; icon: IconName }> = {
  build: { icon: "fix", title: "The build failed",
    fix: (e) => `Run the same build on your machine from the ${e.branch} branch. Check the branch exists and the build command works.` },
  memory: { icon: "memory", title: "Killed for memory (exit 137)",
    fix: (e, s) => `It used more than its ${e.memory_mb} MB. Raise memory below, up to ${s.limits.memory_max_mb} MB, or load less at start.` },
  crashed: { icon: "alert", title: "It started, then stopped",
    fix: () => "Your app must listen on 0.0.0.0 at the PORT setting. Run it locally with the same settings to see the error." },
  hf_auth: { icon: "key", title: "Hugging Face said 401",
    fix: () => "The model is gated or private. Add HF_TOKEN in your settings and accept the model's terms on Hugging Face." },
  hf_missing: { icon: "search", title: "Hugging Face said 404",
    fix: () => "The model name is wrong or was moved. Copy the exact name from its Hugging Face page." },
  gone: { icon: "refresh", title: "Coolify has no app for this environment",
    fix: () => "Run setup again. It makes whatever is missing and keeps the rest." },
};

export const WHEN_IT_BREAKS: [IconName, string, string][] = [
  ["fix", "Build failed", "Build the same branch on your machine first. dev, staging and main must all exist."],
  ["globe", "503 at your address", "Still starting, or not listening on 0.0.0.0 at PORT. Wait a minute, then check the port."],
  ["memory", "Exit 137", "Out of memory. Raise it on the environment, or load less when it starts."],
  ["shield", "Cloudflare 526 or 1000", "A certificate or DNS problem on our side. Tell a system admin with the address."],
  ["model", "First request is slow", "Models download into /models once, then load from there. Ask again after a minute."],
  ["key", "Hugging Face 401 or 404", "401 needs HF_TOKEN and the model's terms accepted. 404 means the name is wrong."],
];

export const LEASE_DAYS: Record<Env["env"], number> = { dev: 7, staging: 7, production: 30 };
