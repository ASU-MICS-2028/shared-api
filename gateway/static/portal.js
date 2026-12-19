const $ = (id) => document.getElementById(id);

async function api(path, opts = {}) {
  const res = await fetch(path, {
    ...opts,
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = data.detail;
    throw new Error(Array.isArray(d) ? d.map((e) => `${e.loc.at(-1)}: ${e.msg}`).join("; ") : d || res.statusText);
  }
  return data;
}

function toast(text) {
  const t = $("toast");
  t.textContent = text;
  t.classList.add("show");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => t.classList.remove("show"), 1800);
}

async function copy(text, label) {
  try {
    await navigator.clipboard.writeText(text);
    toast(`${label} copied`);
  } catch {
    toast("Couldn't copy. Select the text and copy it instead");
  }
}

// Real short code everywhere.
api("/api/info").then(({ service_code }) => {
  if (!service_code) return;
  document.querySelectorAll("[data-code]").forEach((el) => (el.textContent = service_code));
  document.querySelectorAll("[data-direct]").forEach((el) => (el.textContent = service_code.replace("#", "*N#")));
});

// ---------- agent prompt ----------
let prompt = "";
fetch("/agent.md").then((r) => r.text()).then((t) => {
  prompt = t;
});
document.querySelectorAll("[data-copy-prompt]").forEach((b) => {
  b.onclick = () => (prompt ? copy(prompt, "Agent prompt") : toast("Still loading, try again"));
});

// ---------- simulator ----------
let session = null;

async function sim(input, isNew) {
  try {
    const data = await api("/simulator/ussd", {
      method: "POST",
      body: JSON.stringify({ session_id: session, phone: $("sim-phone").value, input, new: isNew, app_id: $("sim-app").value.trim() }),
    });
    show(data.message, data.end);
  } catch (err) {
    show(err.message, true);
  }
}

function show(text, ended) {
  $("screen").textContent = text;
  $("screen").classList.toggle("ended", ended);
  $("sim-input").disabled = $("send").disabled = ended;
  $("sim-input").value = "";
  if (!ended) $("sim-input").focus({ preventScroll: true });
}

$("dial").onclick = () => { session = crypto.randomUUID(); sim("", true); };
$("send").onclick = () => sim($("sim-input").value, false);
$("sim-input").onkeydown = (e) => { if (e.key === "Enter" && !$("send").disabled) $("send").click(); };
$("hang").onclick = () => { session = null; show("Session ended.", true); };

// ---------- your apps ----------
const loginForm = $("login-form"), codeForm = $("code-form");
let account = null;

// Runs a form's work and shows what went wrong under that form.
function onSubmit(form, work) {
  form.onsubmit = async (e) => {
    e.preventDefault();
    const error = form.querySelector(".error"), button = form.querySelector("[type=submit]");
    error.textContent = "";
    button.disabled = true;
    try {
      await work();
    } catch (err) {
      error.textContent = err.message;
    }
    button.disabled = false;
  };
}

function signedIn(yes) {
  loginForm.hidden = yes;
  codeForm.hidden = true;
  $("who").hidden = !yes;
  $("apps-lede").hidden = yes;
  if (!yes) { $("app-list").replaceChildren(); $("new-app").hidden = true; }
}

async function loadApps() {
  try {
    account = await api("/api/me");
  } catch {
    return signedIn(false);
  }
  signedIn(true);
  $("who-email").textContent = account.email;
  $("app-list").replaceChildren(...account.apps.map(appForm));
  if (!account.apps.length) $("app-list").append(appForm(null));
  $("new-app").hidden = !account.apps.length || account.apps.length >= account.max_apps;
}

// One form for a new app (a = null) and for changing one you have.
function appForm(a) {
  const f = $("app-form").content.cloneNode(true).querySelector("form"), el = f.elements;
  const fill = () => {
    f.querySelector(".card-title").textContent = a ? a.name : "New app";
    f.querySelector("dl").hidden = !a;
    if (!a) return;
    f.querySelector("[data-id]").textContent = a.id;
    for (const k of ["name", "url", "format", "option"]) el[k].value = a[k] ?? "";
    for (const k of ["sms", "storage", "email"]) el[k].checked = a[k];
  };
  fill();
  f.querySelector("[data-code]").textContent = document.querySelector("[data-code]").textContent;
  const taken = account.taken.filter((n) => n !== a?.option);
  f.querySelector("[data-taken]").textContent = taken.length ? `Taken: ${taken.join(", ")}.` : "";
  f.querySelector("[data-copy-id]").onclick = () => copy(a.id, "App ID");
  f.querySelector("[data-copy-secret]").onclick = () => copy(a.secret, "Secret");
  f.querySelector("[data-new-secret]").onclick = async () => {
    if (!confirm(`Replace the secret for ${a.name}? The old one stops working straight away, so your backend needs the new one.`)) return;
    try {
      a = await api(`/api/apps/${a.id}/secret`, { method: "POST" });
      toast("New secret ready. Copy it into your backend");
    } catch (err) {
      f.querySelector(".error").textContent = err.message;
    }
  };
  onSubmit(f, async () => {
    const body = { name: el.name.value, url: el.url.value, format: el.format.value, option: el.option.value || null,
                   sms: el.sms.checked, storage: el.storage.checked, email: el.email.checked };
    const isNew = !a;
    a = await api(isNew ? "/api/apps" : `/api/apps/${a.id}`, { method: isNew ? "POST" : "PATCH", body: JSON.stringify(body) });
    fill();
    $("sim-app").value = a.id;
    document.querySelector(".sim-opts").open = true;
    if (isNew) $("new-app").hidden = document.querySelectorAll("#app-list form").length >= account.max_apps;
    toast(isNew ? "Created. Copy the ID and secret into your backend" : "Saved");
  });
  return f;
}

$("new-app").onclick = () => {
  $("new-app").hidden = true;
  const f = appForm(null);
  $("app-list").append(f);
  f.elements.name.focus();
};

onSubmit(loginForm, async () => {
  const email = loginForm.elements.email.value.trim();
  await api("/api/login", { method: "POST", body: JSON.stringify({ email }) });
  $("code-email").textContent = email;
  loginForm.hidden = true;
  codeForm.hidden = false;
  codeForm.reset();
  codeForm.elements.code.focus();
});
onSubmit(codeForm, async () => {
  const body = { email: $("code-email").textContent, code: codeForm.elements.code.value };
  await api("/api/login/verify", { method: "POST", body: JSON.stringify(body) });
  await loadApps();
});
$("code-back").onclick = () => signedIn(false);
$("logout").onclick = async () => { await api("/api/logout", { method: "POST" }); signedIn(false); };
loadApps();

// Links to a collapsed reference section (#sms) open it.
const openTarget = () => { const d = document.getElementById(location.hash.slice(1)); if (d?.tagName === "DETAILS") d.open = true; };
addEventListener("hashchange", openTarget);
openTarget();
