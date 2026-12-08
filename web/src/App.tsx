import { useEffect, useState } from "react";
import type { components } from "./api/schema";

type Status = components["schemas"]["Status"];
type State = { kind: "loading" } | { kind: "ok"; status: Status } | { kind: "error"; message: string };

const NOT_REPORTED = "not reported yet";

function shown(value: string | boolean | null): string {
  if (value === null) return NOT_REPORTED;
  if (typeof value === "boolean") return value ? "yes" : "no";
  return value;
}

export default function App() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    let active = true;
    fetch("/api/status")
      .then(async (response) => {
        if (!response.ok) throw new Error(`The API answered with an error (${response.status}).`);
        return (await response.json()) as Status;
      })
      .then((status) => active && setState({ kind: "ok", status }))
      .catch((error: unknown) => {
        const message =
          error instanceof TypeError
            ? "The API is not reachable. Start it with python -m citeflow."
            : error instanceof Error
              ? error.message
              : "Unknown error.";
        if (active) setState({ kind: "error", message });
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <main>
      <h1>CiteFlow</h1>
      <p>
        <strong>Demo data. All vendors, purchase orders, emails and invoices are invented.</strong>
      </p>
      {state.kind === "loading" && <p>Checking the API…</p>}
      {state.kind === "error" && <p role="alert">{state.message}</p>}
      {state.kind === "ok" && (
        <>
          {state.status.allow_hosted && (
            <p>
              <strong>Hosted model on.</strong> Email and invoice text is sent to a third-party
              model provider.
            </p>
          )}
          <h2>API status</h2>
          <dl>
            <dt>Version</dt>
            <dd>{state.status.version}</dd>
            <dt>Provider</dt>
            <dd>{state.status.provider}</dd>
            <dt>Model</dt>
            <dd>{shown(state.status.model)}</dd>
            <dt>Model reachable</dt>
            <dd>{shown(state.status.model_reachable)}</dd>
            <dt>Database</dt>
            <dd>{shown(state.status.database)}</dd>
            <dt>MCP server</dt>
            <dd>{shown(state.status.mcp_server)}</dd>
            <dt>Hosted spend today (USD)</dt>
            <dd>{shown(state.status.spend_usd_today)}</dd>
          </dl>
        </>
      )}
    </main>
  );
}
