import { useState } from "react";

import { api, ApiError, describe } from "../api/client";
import { dollars } from "../lib/money";
import { shortTime } from "../lib/time";
import { useApi } from "../lib/useApi";
import EmptyState from "../ui/EmptyState";
import Skeleton from "../ui/Skeleton";
import { useToast } from "../ui/Toast";

/** Save a file the browser already has, with a fixed name (no document text in it). */
function save(file: Blob, name: string) {
  const url = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000); // some browsers start the download later
}

/** Queued payment entries leave CiteFlow only here, as a CSV file. */
export default function Exports() {
  const toast = useToast();
  const metrics = useApi("metrics", (signal) => api.metrics(signal));
  const history = useApi("exports", (signal) => api.exports(signal));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const failed =
    metrics.load.kind === "error"
      ? metrics.load.error
      : history.load.kind === "error"
        ? history.load.error
        : null;

  if (failed) {
    return (
      <EmptyState
        role="alert"
        title="The exports could not be loaded"
        actions={
          <button
            type="button"
            className="button"
            onClick={() => {
              metrics.reload();
              history.reload();
            }}
          >
            Try again
          </button>
        }
      >
        {describe(failed)}
      </EmptyState>
    );
  }
  if (metrics.load.kind !== "ready" || history.load.kind !== "ready") {
    return <Skeleton rows={4} label="Loading the exports" />;
  }
  const queued = metrics.load.data.payment_entries_by_status.queued ?? 0;
  const rows = [...history.load.data].reverse();

  async function exportNow() {
    setBusy(true);
    setError(null);
    try {
      const { file, name, entries } = await api.createExport();
      save(file, name);
      toast.show(
        `Exported ${entries} payment ${entries === 1 ? "entry" : "entries"} to ${name}.`,
      );
      metrics.reload();
      history.reload();
    } catch (e) {
      setError(e instanceof ApiError ? describe(e) : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h1>Exports</h1>
      <section className="card stack" aria-labelledby="ready-title">
        <h2 id="ready-title">
          {queued === 0
            ? "No payment entries are waiting"
            : `Ready to export: ${queued} payment ${queued === 1 ? "entry" : "entries"}`}
        </h2>
        {queued === 0 ? (
          <p className="quiet">Approved payments appear here.</p>
        ) : (
          <div>
            <button
              type="button"
              className="button button-primary"
              disabled={busy}
              onClick={() => void exportNow()}
            >
              Export {queued} payment {queued === 1 ? "entry" : "entries"} to
              CSV
            </button>
          </div>
        )}
        <p className="quiet small">
          CiteFlow never pays anything. Import this file into the accounting
          software. Exported entries are not exported again.
        </p>
        {error && (
          <p className="field-error" role="alert">
            {error}
          </p>
        )}
      </section>
      <h2>History</h2>
      {rows.length === 0 ? (
        <p className="quiet">No exports yet.</p>
      ) : (
        <div className="table-wrap">
          <table className="queue">
            <thead>
              <tr>
                <th>Export</th>
                <th>Date</th>
                <th className="num">Entries</th>
                <th className="num">Total</th>
                <th>File hash</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((x) => (
                <tr key={x.id}>
                  <td data-label="Export">{x.id}</td>
                  <td data-label="Date">{shortTime(x.created_at)}</td>
                  <td data-label="Entries" className="num">
                    {x.entry_count}
                  </td>
                  <td data-label="Total" className="num">
                    {dollars(x.total_cents)}
                  </td>
                  <td data-label="File hash">
                    <code title={x.sha256}>{x.sha256.slice(0, 12)}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
