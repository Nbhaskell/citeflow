import type { Run, TaskDetail } from "../../api/client";
import { FAIL_REASON, TOOL } from "../../lib/copy";
import { dollars } from "../../lib/money";
import { duration, shortTime } from "../../lib/time";

function usd(microusd: number): string {
  // 1 cent = 10,000 micro-dollars; round up so a tiny cost never shows as $0.00
  return microusd === 0 ? "$0.00" : dollars(Math.ceil(microusd / 10_000));
}

function outcome(run: Run): string {
  if (run.outcome === null) return "In progress or waiting";
  if (run.outcome === "failed")
    return `Failed: ${FAIL_REASON[run.fail_reason ?? ""] ?? run.fail_reason}`;
  return run.outcome === "done"
    ? "Done"
    : run.outcome === "stopped"
      ? "Stopped"
      : run.outcome;
}

/** Each run, newest first, with every step, the reason the model gave, and the details. */
export default function Trace({ task }: { task: TaskDetail }) {
  const runs = [...task.runs].reverse();
  return (
    <section className="card" aria-labelledby="trace-title">
      <h2 id="trace-title">Agent trace</h2>
      {runs.length === 0 && (
        <p className="quiet">The agent has not run on this task yet.</p>
      )}
      {runs.map((run) => {
        const active = run.steps.reduce((sum, s) => sum + s.duration_ms, 0);
        return (
          <article key={run.id}>
            <h3>
              Run {run.id}: {outcome(run)}
            </h3>
            <p className="quiet small">
              {run.provider}
              {run.model ? ` ${run.model}` : ""}, started{" "}
              {shortTime(run.started_at)}.{" "}
              {run.input_tokens + run.output_tokens} tokens, {duration(active)}{" "}
              active, cost {usd(run.cost_microusd)}.
            </p>
            <ol className="steps">
              {run.steps.map((step) => (
                <li key={step.id}>
                  <strong>
                    {step.seq}.{" "}
                    {step.tool_name
                      ? (TOOL[step.tool_name] ?? step.tool_name)
                      : step.kind === "model_call"
                        ? "Model turn"
                        : step.kind}
                  </strong>
                  {step.error && (
                    <span className="chip chip-block">Refused</span>
                  )}
                  {step.reason && (
                    <p className="step-reason clamp">{step.reason}</p>
                  )}
                  {step.error && <p className="step-reason">{step.error}</p>}
                  <details>
                    <summary>Details</summary>
                    <p className="quiet small">
                      {duration(step.duration_ms)},{" "}
                      {step.input_tokens + step.output_tokens} tokens
                    </p>
                    <pre className="text-block json">
                      {JSON.stringify(
                        {
                          reason: step.reason,
                          arguments: step.arguments,
                          result: step.result,
                        },
                        null,
                        2,
                      )}
                    </pre>
                  </details>
                </li>
              ))}
            </ol>
          </article>
        );
      })}
    </section>
  );
}
