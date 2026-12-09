import { useState } from "react";

import { api, ApiError, describe, type TaskDetail } from "../api/client";
import { FAIL_REASON, STOP_REASON, TOOL, taskStatus } from "../lib/copy";
import { dollars } from "../lib/money";
import { hrefFor } from "../lib/router";
import { shortTime } from "../lib/time";
import { useApi } from "../lib/useApi";
import Dialog from "../ui/Dialog";
import EmptyState from "../ui/EmptyState";
import Skeleton from "../ui/Skeleton";
import { useToast } from "../ui/Toast";
import DecisionPanel from "./task/DecisionPanel";
import { Checks, Email, Invoice, PurchaseOrder } from "./task/Evidence";
import Trace from "./task/Trace";

const busy = (t: TaskDetail) => t.running_now || t.status === "running";

/** One task: what the agent proposes, the evidence from code, the email and the trace. */
export default function Task({ id }: { id: number }) {
  const { load, reload } = useApi(
    `task:${id}`,
    (signal) => api.task(id, signal),
    {
      pollMs: 2000,
      pollWhen: busy,
    },
  );
  if (load.kind === "loading")
    return <Skeleton rows={6} label="Loading the task" />;
  if (load.kind === "error") {
    return (
      <EmptyState
        role="alert"
        title={
          load.error.status === 404
            ? "No task with that number"
            : "The task could not be loaded"
        }
        actions={
          load.error.status === 404 ? (
            <a className="button" href={hrefFor({ name: "tasks" })}>
              Go to the task queue
            </a>
          ) : (
            <button type="button" className="button" onClick={reload}>
              Try again
            </button>
          )
        }
      >
        {describe(load.error)}
      </EmptyState>
    );
  }
  const task = load.data;
  const pending = task.approvals.find((a) => a.status === "pending");
  return (
    <>
      <Header task={task} reload={reload} />
      <div className="task-grid">
        <div className="task-main">
          {pending && (
            <DecisionPanel
              key={pending.id}
              task={task}
              approval={pending}
              onDecided={reload}
            />
          )}
          <Checks evidence={task.evidence} />
          <Invoice task={task} />
          <PurchaseOrder evidence={task.evidence} />
          <Email task={task} />
          <Results task={task} />
        </div>
        <div className="task-side">
          <Trace task={task} />
        </div>
      </div>
    </>
  );
}

function Header({ task, reload }: { task: TaskDetail; reload: () => void }) {
  const toast = useToast();
  const [closing, setClosing] = useState(false);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const status = taskStatus(task.status);
  const lastRun = task.runs.at(-1);
  const steps = lastRun?.steps.length ?? 0;
  const lastStep = lastRun?.steps.at(-1)?.tool_name ?? null;

  async function act(fn: () => Promise<unknown>, done: string) {
    setWorking(true);
    setError(null);
    try {
      await fn();
      toast.show(done);
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? describe(e) : "Something went wrong.");
    } finally {
      setWorking(false);
    }
  }
  const run = (label: string) => (
    <button
      type="button"
      className="button button-primary"
      disabled={working}
      onClick={() => void act(() => api.run(task.id), "The agent started.")}
    >
      {label}
    </button>
  );
  const close = (primary: boolean) => (
    <button
      type="button"
      className={`button${primary ? " button-primary" : ""}`}
      disabled={working}
      onClick={() => setClosing(true)}
    >
      Close task
    </button>
  );

  return (
    <header className="task-head">
      <p className="small">
        <a href={hrefFor({ name: "tasks" })}>Tasks</a>
      </p>
      <h1>
        Task {task.id}{" "}
        <span className={`chip chip-${status.tone}`}>{status.label}</span>
      </h1>
      <p>
        {task.email.from_name}: {task.email.subject}
        <span className="quiet">
          {" "}
          · received {shortTime(task.email.received_at)}
        </span>
      </p>
      {task.status === "stopped" && (
        <p className="banner banner-warn">
          The agent stopped:{" "}
          {STOP_REASON[task.stop_reason ?? ""] ?? task.stop_reason}. Handle the
          reason outside CiteFlow, then close the task.
        </p>
      )}
      {task.status === "failed" && (
        <p className="banner banner-block">
          The run failed.{" "}
          {FAIL_REASON[lastRun?.fail_reason ?? ""] ?? lastRun?.fail_reason}
        </p>
      )}
      {task.running_now && <Working steps={steps} last={lastStep} />}
      {task.status === "running" && !task.running_now && (
        <p role="status">The run is not being driven (the API restarted).</p>
      )}
      <div className="actions-row">
        {task.status === "new" && run("Start the agent")}
        {task.status === "failed" && run("Run again")}
        {task.status === "failed" && close(false)}
        {task.status === "stopped" && close(true)}
        {task.status === "running" &&
          !task.running_now &&
          run("Resume the run")}
      </div>
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
      {closing && (
        <Dialog
          title={`Close task ${task.id}?`}
          onClose={() => setClosing(false)}
        >
          <p>
            Closing records that the task was handled outside CiteFlow. It
            cannot be run again.
          </p>
          <div className="dialog-actions">
            <button
              type="button"
              className="button"
              onClick={() => setClosing(false)}
            >
              Cancel
            </button>
            <button
              type="button"
              className="button button-primary"
              onClick={() => {
                setClosing(false);
                void act(() => api.close(task.id), `Task ${task.id} closed.`);
              }}
            >
              Close task {task.id}
            </button>
          </div>
        </Dialog>
      )}
    </header>
  );
}

/** A panel that cannot be missed while a run goes on. Only its first sentence is announced. */
function Working({ steps, last }: { steps: number; last: string | null }) {
  return (
    <div className="working">
      <div className="progress progress-wide" aria-hidden="true" />
      <p>
        <strong role="status">The agent is working.</strong>{" "}
        {steps === 0
          ? "It is reading the email."
          : `${steps} ${steps === 1 ? "step" : "steps"} so far${last ? `; last: ${TOOL[last] ?? last}` : ""}.`}{" "}
        <span className="quiet">
          With the local model a run takes a few minutes. This page updates by
          itself.
        </span>
      </p>
    </div>
  );
}

function Results({ task }: { task: TaskDetail }) {
  if (task.reply_drafts.length === 0 && task.payment_entries.length === 0)
    return null;
  return (
    <section className="card" aria-labelledby="results-title">
      <h2 id="results-title">Results</h2>
      <ul>
        {task.payment_entries.map((p) => (
          <li key={`p${p.id}`}>
            Payment entry {p.id}: {dollars(p.amount_cents)} for invoice{" "}
            {p.invoice_number}, due {p.due_date},{" "}
            {p.status === "queued"
              ? "queued for export"
              : `exported (export ${p.export_id})`}
            .
          </li>
        ))}
        {task.reply_drafts.map((d) => (
          <li key={`d${d.id}`}>
            Draft reply {d.id} to {d.to_address}: “{d.subject}” (saved, not
            sent).
          </li>
        ))}
      </ul>
    </section>
  );
}
