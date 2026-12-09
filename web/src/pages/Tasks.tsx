import { api, describe } from "../api/client";
import { TASK_STATUS, STOP_REASON, taskStatus } from "../lib/copy";
import { hrefFor } from "../lib/router";
import { shortTime } from "../lib/time";
import { useApi } from "../lib/useApi";
import EmptyState from "../ui/EmptyState";
import Skeleton from "../ui/Skeleton";

const FILTERS = [
  "awaiting_approval",
  "new",
  "running",
  "stopped",
  "failed",
  "done",
  "closed",
];

/** The task queue with status filters. Sender and subject are untrusted text, shown as text. */
export default function Tasks({ status }: { status?: string }) {
  const { load, reload } = useApi(
    `tasks:${status ?? "all"}`,
    (signal) => api.tasks(status, signal),
    {
      pollMs: 5000,
      pollWhen: (tasks) => tasks.some((t) => t.status === "running"),
    },
  );
  const last = load.kind === "ready" ? load.data : undefined; // never another filter's rows
  return (
    <>
      <h1>Tasks</h1>
      <nav className="filters" aria-label="Filter by status">
        <a
          className="filter-chip"
          href={hrefFor({ name: "tasks" })}
          aria-current={!status ? "page" : undefined}
        >
          All
        </a>
        {FILTERS.map((code) => (
          <a
            key={code}
            className="filter-chip"
            href={hrefFor({ name: "tasks", status: code })}
            aria-current={status === code ? "page" : undefined}
          >
            {TASK_STATUS[code].label}
          </a>
        ))}
      </nav>
      {load.kind === "loading" && <Skeleton rows={5} label="Loading tasks" />}
      {load.kind === "error" && (
        <EmptyState
          role="alert"
          title="The tasks could not be loaded"
          actions={
            <button type="button" className="button" onClick={reload}>
              Try again
            </button>
          }
        >
          {describe(load.error)}
        </EmptyState>
      )}
      {last && last.length === 0 && (
        <EmptyState title="No tasks with this status.">
          {!status &&
            "No invoice emails yet. Load the demo data with python -m citeflow.db load-demo."}
        </EmptyState>
      )}
      {last && last.length > 0 && (
        <div className="table-wrap">
          <table className="queue">
            <thead>
              <tr>
                <th>Task</th>
                <th>From</th>
                <th>Subject</th>
                <th>Status</th>
                <th>Changed</th>
              </tr>
            </thead>
            <tbody>
              {last.map((t) => {
                const s = taskStatus(t.status);
                return (
                  <tr key={t.id}>
                    <td data-label="Task">
                      <a href={hrefFor({ name: "task", id: t.id })}>
                        Task {t.id}
                      </a>
                    </td>
                    <td data-label="From">
                      <span className="clip" title={t.from_name}>
                        {t.from_name}
                      </span>
                    </td>
                    <td data-label="Subject">
                      <span className="clip" title={t.subject}>
                        {t.subject}
                      </span>
                    </td>
                    <td data-label="Status">
                      <span className={`chip chip-${s.tone}`}>{s.label}</span>
                      {t.status === "running" && (
                        <span
                          className="progress progress-inline"
                          aria-hidden="true"
                        />
                      )}
                      {t.stop_reason && (
                        <span className="row-note">
                          {STOP_REASON[t.stop_reason] ?? t.stop_reason}
                        </span>
                      )}
                    </td>
                    <td data-label="Changed">{shortTime(t.updated_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
