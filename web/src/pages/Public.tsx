import type { ReactNode } from "react";
import { Link, NavLink } from "react-router-dom";
import { Icon, Mark } from "../ui";

const repo = "https://github.com/ASU-MICS-2028/shared-api";

export function PublicHeader() {
  return (
    <header className="pub-header">
      <Link to="/" className="brand"><Mark /> shared toolkit</Link>
      <nav aria-label="Site">
        <NavLink to="/docs" className="nav-link"><Icon name="docs" />Docs</NavLink>
        <a href={repo} className="nav-link"><Icon name="source" />Source</a>
        <Link to="/sign-in" className="btn btn-primary">Sign in</Link>
      </nav>
    </header>
  );
}

export function PublicFooter() {
  return (
    <footer className="pub-footer">
      <span>Run by the ASU-MICS-2028 class at asumics.online</span>
      <nav aria-label="Footer">
        <a href={repo} className="nav-link"><Icon name="source" />Source</a>
        <a href={`${repo}/issues`} className="nav-link"><Icon name="alert" />Report a problem</a>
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
