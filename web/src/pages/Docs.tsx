import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { agentPrompt, bytes } from "../api";
import { useInfo } from "../info";
import { CopyButton, Icon, type IconName } from "../ui";
import { PublicPage } from "./Public";

const sections: [string, string, IconName][] = [
  ["start", "Start", "quick"],
  ["ussd", "USSD", "ussd"],
  ["verify", "Verify requests", "shield"],
  ["sms", "SMS", "sms"],
  ["storage", "Storage", "storage"],
  ["email", "Email", "email"],
];
const H = ({ icon, children }: { icon: IconName; children: string }) => <h2><span className="icon-tile"><Icon name={icon} /></span>{children}</h2>;

function Codes({ rows }: { rows: [string, string][] }) {
  return (
    <table className="doc-table">
      <thead><tr><th style={{ width: "18%" }}>Status</th><th>Means</th></tr></thead>
      <tbody>{rows.map(([c, m]) => <tr key={c}><td><code>{c}</code></td><td>{m}</td></tr>)}</tbody>
    </table>
  );
}

export default function Docs() {
  return <PublicPage><DocsContent /></PublicPage>;
}

// The same docs inside the console, so signed-in members keep their sidebar
export function ConsoleDocs() {
  return <DocsContent inConsole />;
}

function DocsContent({ inConsole = false }: { inConsole?: boolean }) {
  const { limits, service_code } = useInfo();
  const { hash } = useLocation();
  useEffect(() => { if (hash) document.getElementById(hash.slice(1))?.scrollIntoView(); }, [hash]);
  // marks the section being read in the contents on the right
  const [current, setCurrent] = useState(sections[0][0]);
  useEffect(() => {
    const seen = new Map<string, boolean>();
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e) => seen.set(e.target.id, e.isIntersecting));
      const first = sections.find(([id]) => seen.get(id));
      if (first) setCurrent(first[0]);
    }, { rootMargin: "-10% 0px -60% 0px" });
    sections.forEach(([id]) => { const el = document.getElementById(id); if (el) io.observe(el); });
    return () => io.disconnect();
  }, []);
  const storage = bytes(limits.storage_bytes), file = bytes(limits.file_bytes);

  return (
      <div className={inConsole ? "docs docs-in-console" : "docs"}>
        <nav className="docs-nav" aria-label="Docs">
          {sections.map(([id, label, icon]) => (
            <a key={id} href={`#${id}`} aria-current={current === id ? "location" : undefined}><Icon name={icon} />{label}</a>
          ))}
        </nav>

        <article className="docs-body">
          <section id="start">
            <h1>Docs</h1>
            <p>Every call goes from your backend, with your app ID in the path and your secret in <code>X-App-Secret</code>. The agent prompt holds this whole page for your AI coding tool.</p>
            <div className="actions">
              <CopyButton text={agentPrompt} label="Agent prompt">Agent prompt</CopyButton>
              <a className="btn btn-secondary" href="/agent.md"><Icon name="file" />agent.md</a>
              {inConsole
                ? <Link className="btn btn-primary" to="/console/apps"><Icon name="apps" />Your apps</Link>
                : <Link className="btn btn-primary" to="/sign-in">Sign in</Link>}
            </div>
          </section>

          <section id="ussd">
            <H icon="ussd">USSD</H>
            <div className="facts"><span className="fact"><Icon name="clock" size={14} />Reply in 4 s</span><span className="fact"><Icon name="hash" size={14} />160 characters</span><span className="fact"><Icon name="globe" size={14} />Public https</span></div>
            <p>When someone picks your app on <code>{service_code}</code>, we <code>POST</code> JSON to your URL for each screen. <code>path</code> is everything typed since your app was chosen, <code>[]</code> on your first screen.</p>
            <pre className="code">{`{ "session_id": "nalo:8f2c…", "phone": "233201234567", "network": "MTN",
  "input": "2", "path": ["1", "2"], "simulated": false }`}</pre>
            <p>Reply within <strong>4 seconds</strong>, in under <strong>160 characters</strong>:</p>
            <pre className="code">{`{ "message": "1. Brakes\\n2. Battery", "end": false }`}</pre>
            <p>Your URL must be public https. <code>simulated: true</code> means the phone number may be made up, so do nothing real for it. Keeping an existing Africa's Talking or Nalo endpoint? Pick its format on your app.</p>
          </section>

          <section id="verify">
            <H icon="shield">Verify requests</H>
            <p><code>X-USSD-Signature</code> is the hex HMAC-SHA256 of <code>X-USSD-Timestamp + "." + raw body</code>, made with your secret. Reject the request if it doesn't match or is more than 5 minutes old.</p>
            <pre className="code">{`def is_from_gateway(secret, timestamp, signature, raw_body):
    if abs(time.time() - int(timestamp)) > 300:
        return False
    expected = hmac.new(secret, timestamp.encode() + b"." + raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)`}</pre>
          </section>

          <section id="sms">
            <H icon="sms">SMS</H>
            <div className="facts"><span className="fact"><Icon name="gauge" size={14} />{limits.sms_daily} a day per app</span><span className="fact"><Icon name="hash" size={14} />459 characters</span><span className="fact"><Icon name="globe" size={14} />Ghana numbers</span></div>
            <p>Switch SMS on for your app; it doesn't need a menu number. Ghana numbers only, up to 459 characters, and {limits.sms_daily} SMS per app per day.</p>
            <pre className="code">{`POST https://kit.asumics.online/api/apps/<app_id>/sms
X-App-Secret: <your secret>

{ "to": "0241234567", "message": "Your booking is confirmed." }`}</pre>
            <p>You get back <code>{`{"sent": true, "job_id": "…", "remaining_today": ${limits.sms_daily - 1}}`}</code>.</p>
            <Codes rows={[
              ["403", "SMS isn't switched on for your app."],
              ["422", "Not a Ghana number, or the message is empty or too long."],
              ["429", `You've sent today's ${limits.sms_daily}. It resets at midnight UTC.`],
              ["502", "The SMS provider rejected it. It doesn't count towards your limit."],
            ]} />
            <p>Call it from your backend only, never from a browser or app, so the secret stays private. Don't send SMS for <code>simulated</code> sessions.</p>
          </section>

          <section id="storage">
            <H icon="storage">Storage</H>
            <div className="facts"><span className="fact"><Icon name="storage" size={14} />{storage} per app</span><span className="fact"><Icon name="file" size={14} />{file} a file</span><span className="fact"><Icon name="chain" size={14} />15-minute links</span></div>
            <p>Switch Storage on for your app. It gets its own private space, up to {storage}, with files up to {file}. Call these from your backend with <code>X-App-Secret</code>:</p>
            <pre className="code">{`PUT    /api/apps/<app_id>/files/receipts/r1.pdf   (the file is the request body)
GET    /api/apps/<app_id>/files                    (list, with space used)
GET    /api/apps/<app_id>/files/receipts/r1.pdf   (a download link)
DELETE /api/apps/<app_id>/files/receipts/r1.pdf`}</pre>
            <p>Set <code>Content-Type</code> on upload. The download link works for 15 minutes, so you can hand it straight to a browser or app. Uploading to a name that exists replaces the file. Names use letters, digits, <code>.</code> <code>_</code> <code>-</code>, and <code>/</code> for folders.</p>
            <Codes rows={[
              ["403", "Storage isn't switched on for your app."],
              ["413", `The file is over ${file}.`],
              ["507", `It would take you over your ${storage}.`],
            ]} />
          </section>

          <section id="email">
            <H icon="email">Email</H>
            <div className="facts"><span className="fact"><Icon name="gauge" size={14} />{limits.email_daily} recipients a day</span><span className="fact"><Icon name="inbox" size={14} />10 per email</span><span className="fact"><Icon name="email" size={14} />@asumics.online</span></div>
            <p>Switch Email on for your app, then send HTML email from any address ending in <code>@asumics.online</code>, with your own sender name. Up to 10 recipients per email and {limits.email_daily} recipients per app per day.</p>
            <pre className="code">{`POST https://kit.asumics.online/api/apps/<app_id>/email
X-App-Secret: <your secret>

{
  "to": "ama@example.com",
  "subject": "Your receipt for order 1042",
  "html": "<p>Thanks, Ama. We have your order.</p>",
  "text": "Thanks, Ama. We have your order.",
  "from_name": "AutoCare",
  "from_email": "receipts@asumics.online"
}`}</pre>
            <p><code>to</code> can be one address or a list. <code>text</code>, <code>from_name</code> and <code>from_email</code> are optional: without them the email comes from your app's name at <code>no-reply@asumics.online</code>. Retrying after a timeout? Send an <code>Idempotency-Key</code> header (say, your order ID) and a repeat won't send a second email.</p>
            <Codes rows={[
              ["403", "Email isn't switched on for your app."],
              ["422", "A bad address, a sender outside @asumics.online, or the provider refused it (the message says why)."],
              ["429", `You've used today's ${limits.email_daily} recipients. It resets at midnight UTC.`],
              ["502", "The email provider failed. It doesn't count towards your limit."],
            ]} />
          </section>
        </article>
      </div>
  );
}
