import { useEffect, useRef, type ReactNode } from "react";

import { api, type User } from "../api/client";
import { hrefFor, useRoute, type Route } from "../lib/router";
import { useApi } from "../lib/useApi";
import Banner from "../ui/Banner";

const NAV: { route: Route; label: string }[] = [
  { route: { name: "tasks" }, label: "Tasks" },
  { route: { name: "exports" }, label: "Exports" },
  { route: { name: "metrics" }, label: "Metrics" },
];

const TITLE: Record<Route["name"], string> = {
  tasks: "Tasks",
  task: "Task",
  exports: "Exports",
  metrics: "Metrics",
  notfound: "Not found",
};

/** The frame around every screen: the name, the places to go, the hosted-model notice, the
 * demo-data label and the logged-in user. */
export default function Shell({
  user,
  onLogout,
  children,
}: {
  user: User;
  onLogout: () => void;
  children: ReactNode;
}) {
  const route = useRoute();
  const { last: status, load } = useApi(
    "status",
    (signal) => api.status(signal),
    {
      poll: true,
      pollMs: 30_000,
    },
  );
  const main = useRef<HTMLElement>(null);
  const first = useRef(true);
  const active = route.name === "task" ? "tasks" : route.name;

  useEffect(() => {
    document.title = `${TITLE[route.name]} – CiteFlow`;
    if (first.current) {
      first.current = false;
      return;
    }
    main.current?.focus(); // after moving to another screen, keyboard users start at its top
  }, [route.name]);

  return (
    <>
      <a className="skip" href="#main" onClick={() => main.current?.focus()}>
        Skip to the content
      </a>
      {status?.allow_hosted && status.provider === "anthropic" && (
        <Banner tone="warn">
          Hosted model on: email and invoice text is sent to Anthropic.
        </Banner>
      )}
      {load.kind === "error" && status && (
        <Banner tone="block">
          Lost contact with CiteFlow. What you see may be out of date.
        </Banner>
      )}
      <header className="masthead">
        <a className="brand" href={hrefFor({ name: "tasks" })}>
          <span className="brand-mark" aria-hidden="true" />
          CiteFlow
        </a>
        <span className="chip chip-warn">Demo data</span>
        <nav aria-label="Main">
          <ul>
            {NAV.map(({ route: target, label }) => (
              <li key={target.name}>
                <a
                  href={hrefFor(target)}
                  aria-current={active === target.name ? "page" : undefined}
                >
                  {label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <span className="who">
          {user.username}
          <button
            type="button"
            className="link-button"
            onClick={() => {
              void api.logout().finally(onLogout);
            }}
          >
            Log out
          </button>
        </span>
      </header>
      <main id="main" ref={main} tabIndex={-1}>
        {children}
      </main>
      <footer className="demo-footer">
        Demo data. All vendors, purchase orders, emails and invoices are
        invented.
      </footer>
    </>
  );
}
