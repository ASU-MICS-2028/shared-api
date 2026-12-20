import type { ReactNode } from "react";
import { Link, NavLink } from "react-router-dom";
import { Mark } from "../ui";

export function PublicHeader() {
  return (
    <header className="pub-header">
      <Link to="/" className="brand"><Mark /> shared toolkit</Link>
      <nav aria-label="Site">
        <NavLink to="/docs">Docs</NavLink>
        <a href="https://github.com/ASU-MICS-2028/shared-api">GitHub</a>
        <Link to="/sign-in" className="btn btn-primary">Sign in</Link>
      </nav>
    </header>
  );
}

export function PublicFooter() {
  return (
    <footer className="pub-footer">
      <span>shared toolkit · asumics.online</span>
      <nav aria-label="Footer">
        <a href="https://github.com/ASU-MICS-2028/shared-api">Source</a>
        <a href="https://github.com/ASU-MICS-2028/shared-api/issues">Report a problem</a>
      </nav>
    </footer>
  );
}

export function PublicPage({ children }: { children: ReactNode }) {
  return (
    <div className="pub">
      <PublicHeader />
      <main>{children}</main>
      <PublicFooter />
    </div>
  );
}
