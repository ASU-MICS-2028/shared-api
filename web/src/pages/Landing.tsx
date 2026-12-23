import { Link } from "react-router-dom";
import { agentPrompt, bytes } from "../api";
import { useInfo } from "../info";
import { CopyButton, Icon, Screen, Simulator } from "../ui";
import { PublicPage } from "./Public";

export default function Landing() {
  const { service_code, limits, payments_live } = useInfo();
  return (
    <PublicPage>
      <section className="hero" id="simulator">
        <div className="hero-copy">
          <h1>Give your class project a USSD menu on <Screen>{service_code}</Screen> by tonight.</h1>
          <p className="lede">SMS, file storage, email and payments come with it, behind one app ID and secret.</p>
          <div className="actions">
            <Link to="/sign-in" className="btn btn-primary btn-lg">Sign in with your class email</Link>
            <Link to="/docs" className="btn btn-secondary btn-lg"><Icon name="docs" />Docs</Link>
          </div>
          <p className="muted small">A 6-digit code, no password.</p>
        </div>
        <Simulator caption="Try the live menu" serviceCode={service_code} />
      </section>

      <section className="kit" aria-label="What each app gets">
        <div className="kit-item lead">
          <span className="kit-icon"><Icon name="ussd" size={24} /></span>
          <h2>USSD</h2>
          <p>Your own number on the shared menu. We pass each screen to your backend and show your reply.</p>
        </div>
        <div className="kit-item">
          <span className="kit-icon"><Icon name="sms" size={24} /></span>
          <span className="kit-figure">{limits.sms_daily}<small> SMS a day</small></span>
          <p>To any Ghana number</p>
        </div>
        <div className="kit-item">
          <span className="kit-icon"><Icon name="storage" size={24} /></span>
          <span className="kit-figure">{bytes(limits.storage_bytes)}</span>
          <p>Private files, shared with 15-minute links</p>
        </div>
        <div className="kit-item">
          <span className="kit-icon"><Icon name="email" size={24} /></span>
          <span className="kit-figure">{limits.email_daily}<small> emails a day</small></span>
          <p>From your own @asumics.online address</p>
        </div>
        <div className="kit-item">
          <span className="kit-icon"><Icon name="payments" size={24} /></span>
          <span className="kit-figure">GHS<small> MoMo and card</small></span>
          <p>{payments_live ? "Checkout links, confirmed to your backend" : "Test checkout for now: no money moves"}</p>
        </div>
      </section>

      <section className="how">
        <div>
          <h2>Email, app, code</h2>
          <ol className="flow" aria-label="How to start">
            <li><span className="icon-tile"><Icon name="key" size={20} /></span>Sign in</li>
            <li className="arrow" aria-hidden="true"><Icon name="next" /></li>
            <li><span className="icon-tile"><Icon name="plus" size={20} /></span>Create an app</li>
            <li className="arrow" aria-hidden="true"><Icon name="next" /></li>
            <li><span className="icon-tile"><Icon name="source" size={20} /></span>Paste the prompt</li>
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
