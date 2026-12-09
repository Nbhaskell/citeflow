import type { ReactNode } from "react";

import { api, describe } from "../api/client";
import { taskStatus } from "../lib/copy";
import { duration } from "../lib/time";
import { useApi } from "../lib/useApi";
import EmptyState from "../ui/EmptyState";
import Skeleton from "../ui/Skeleton";

function Counts({
  title,
  counts,
  label,
}: {
  title: string;
  counts: Record<string, number>;
  label?: (k: string) => string;
}) {
  const entries = Object.entries(counts);
  return (
    <section className="card" aria-label={title}>
      <h2>{title}</h2>
      {entries.length === 0 ? (
        <p className="quiet">None yet.</p>
      ) : (
        <dl className="facts">
          {entries.map(([k, n]) => (
            <Row
              key={k}
              name={label ? label(k) : k[0].toUpperCase() + k.slice(1)}
            >
              {n}
            </Row>
          ))}
        </dl>
      )}
    </section>
  );
}

function Row({ name, children }: { name: string; children: ReactNode }) {
  return (
    <>
      <dt>{name}</dt>
      <dd>{children}</dd>
    </>
  );
}

/** Figures from GET /api/metrics only. */
export default function Metrics() {
  const { load, reload } = useApi("metrics", (signal) => api.metrics(signal));
  if (load.kind === "loading")
    return <Skeleton rows={4} label="Loading the metrics" />;
  if (load.kind === "error") {
    return (
      <EmptyState
        role="alert"
        title="The metrics could not be loaded"
        actions={
          <button type="button" className="button" onClick={reload}>
            Try again
          </button>
        }
      >
        {describe(load.error)}
      </EmptyState>
    );
  }
  const m = load.data;
  const decided = Object.entries(m.decisions_by_status).filter(
    ([k]) => k !== "pending",
  );
  const total = decided.reduce((sum, [, n]) => sum + n, 0);
  return (
    <>
      <h1>Metrics</h1>
      <div className="metric-grid">
        <Counts
          title="Tasks"
          counts={m.tasks_by_status}
          label={(k) => taskStatus(k).label}
        />
        <section className="card" aria-label="Decisions">
          <h2>Decisions</h2>
          <dl className="facts">
            <Row name="Waiting">{m.pending_approvals}</Row>
            {decided.map(([k, n]) => (
              <Row key={k} name={k[0].toUpperCase() + k.slice(1)}>
                {n} ({Math.round((100 * n) / total)}%)
              </Row>
            ))}
          </dl>
        </section>
        <Counts title="Runs by outcome" counts={m.runs_by_outcome} />
        <section className="card" aria-label="Cost and time">
          <h2>Cost and time</h2>
          <dl className="facts">
            <Row name="Average active run time">
              {m.average_run_active_ms === null
                ? "No runs yet"
                : duration(m.average_run_active_ms)}
            </Row>
            <Row name="Input tokens">{m.input_tokens.toLocaleString()}</Row>
            <Row name="Output tokens">{m.output_tokens.toLocaleString()}</Row>
            <Row name="Hosted spend in total">${m.hosted_spend_usd_total}</Row>
          </dl>
        </section>
        <Counts title="Payment entries" counts={m.payment_entries_by_status} />
        <section className="card" aria-label="Exports">
          <h2>Exports</h2>
          <p>
            {m.exports} CSV {m.exports === 1 ? "file" : "files"}.
          </p>
        </section>
      </div>
    </>
  );
}
