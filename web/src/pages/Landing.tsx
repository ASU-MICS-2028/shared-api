import { Link } from "react-router-dom";
import { agentPrompt, bytes } from "../api";
import { useInfo } from "../info";
import { CopyButton, Icon, Simulator, type IconName } from "../ui";
import { PublicPage } from "./Public";

export default function Landing() {
  const { service_code, limits } = useInfo();
  const caps: [IconName, string, string][] = [
    ["phone", "USSD", `Your own menu on ${service_code}. We pass each step to your backend and show your reply.`],
    ["sms", "SMS", `Send to any Ghana number, up to 459 characters, ${limits.sms_daily} a day per app.`],
    ["box", "Storage", `${bytes(limits.storage_bytes)} per app, ${bytes(limits.file_bytes)} per file, shared with 15-minute links.`],
    ["mail", "Email", `HTML email from your own @asumics.online address, ${limits.email_daily} recipients a day.`],
  ];
  return (
    <PublicPage>
      <section className="hero" id="simulator">
        <div className="hero-copy">
          <span className="chip chip-neutral">For ASU-MICS-2028 class projects</span>
          <h1>One toolkit.<br /><em>Every project.</em></h1>
          <p className="lede">USSD, SMS, file storage and email for your class app, behind one app ID and secret. No gateway contracts, no servers to run.</p>
          <div className="actions">
            <Link to="/sign-in" className="btn btn-primary btn-lg">Sign in with your class email</Link>
            <Link to="/docs" className="btn btn-secondary btn-lg">Read the docs</Link>
          </div>
          <p className="muted small">Sign-in uses a one-time code. No password.</p>
        </div>
        <Simulator caption="Live demo · try it" serviceCode={service_code} />
      </section>

      <section className="caps" aria-label="What's in the toolkit">
        {caps.map(([icon, title, text]) => (
          <div className="card cap" key={title}>
            <span className="cap-icon"><Icon name={icon} size={20} /></span>
            <h2>{title}</h2>
            <p>{text}</p>
          </div>
        ))}
      </section>

      <section className="how">
        <div>
          <h2>Live in three steps</h2>
          <ol className="steps">
            <li><span className="mono">01</span><h3>Sign in</h3><p>Your class email and a code we send you.</p></li>
            <li><span className="mono">02</span><h3>Create an app</h3><p>Pick what it uses. Get an app ID and secret.</p></li>
            <li><span className="mono">03</span><h3>Build</h3><p>Paste the agent prompt into your AI tool, or follow the docs.</p></li>
          </ol>
          <CopyButton text={agentPrompt} label="Agent prompt">Copy agent prompt</CopyButton>
        </div>
        <pre className="code">{`# Send an SMS from your backend
curl -X POST \\
  https://kit.asumics.online/api/apps/$APP_ID/sms \\
  -H "X-App-Secret: $APP_SECRET" \\
  -d '{"to":"0241234567","message":"Your booking is confirmed."}'`}</pre>
      </section>
    </PublicPage>
  );
}
