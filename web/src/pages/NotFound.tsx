import { Link, useLocation } from "react-router-dom";
import { Icon, Mark } from "../ui";

export default function NotFound() {
  const { pathname } = useLocation();
  return (
    <div className="lost">
      <div className="card">
        <Mark size={28} />
        <h1>Nothing lives at <span className="mono">{pathname}</span></h1>
        <p className="muted">The address may be mistyped, or the page has moved.</p>
        <div className="actions">
          <Link to="/console" className="btn btn-primary"><Icon name="home" />Go to your console</Link>
          <Link to="/docs" className="btn btn-secondary"><Icon name="docs" />Docs</Link>
        </div>
      </div>
    </div>
  );
}
