import { useId, useState, type FormEvent } from "react";

import {
  api,
  ApiError,
  describe,
  type Approval,
  type Decision,
  type TaskDetail,
} from "../../api/client";
import { explain } from "../../lib/copy";
import { dollars, parseDollars } from "../../lib/money";
import ReasonDialog from "../../ui/ReasonDialog";
import { useToast } from "../../ui/Toast";

interface Payment {
  vendor_id: string;
  invoice_number: string;
  amount_cents: number;
  due_date: string;
}

interface Reply {
  to_address: string;
  subject: string;
  body: string;
}

const QUICK = [
  "Wrong amount",
  "Wrong vendor",
  "Should not be paid",
  "Wrong tone",
  "Other",
];

/** Send a decision. The run may still be closing its pause (409 run_in_progress): try once more. */
async function send(id: number, decision: Decision): Promise<void> {
  try {
    await api.decide(id, decision);
  } catch (e) {
    if (!(e instanceof ApiError && e.code === "run_in_progress")) throw e;
    await new Promise((resolve) => setTimeout(resolve, 1000));
    await api.decide(id, decision);
  }
}

/** The pending proposal, with approve, edit and reject. Nothing happens without a click here. */
export default function DecisionPanel({
  task,
  approval,
  onDecided,
}: {
  task: TaskDetail;
  approval: Approval;
  onDecided: () => void;
}) {
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const errorId = useId();
  const payment = approval.kind === "propose_payment_entry";
  const step = task.runs
    .flatMap((r) => r.steps)
    .find((s) => s.id === approval.step_id);

  async function decide(decision: Decision, done: string) {
    setBusy(true);
    setError(null);
    try {
      await send(approval.id, decision);
      toast.show(done);
      setEditing(false);
      onDecided();
    } catch (e) {
      setError(e instanceof ApiError ? describe(e) : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const proposed = approval.proposed as unknown;
  // The agent can propose despite a failed check: say so where the decision is made.
  const problems = [
    ...new Set(task.evidence.findings.map((f) => explain(f).title)),
  ];
  return (
    <section className="card decision" aria-labelledby="decision-title">
      <h2 id="decision-title">
        {payment
          ? "The agent proposes a payment entry"
          : "The agent proposes a reply draft"}
      </h2>
      {problems.length > 0 && (
        <p className="banner banner-warn">
          {problems.length === 1
            ? "A check from code failed"
            : `${problems.length} checks from code failed`}
          : {problems.join("; ")}. Read the checks below before you decide.
        </p>
      )}
      {step?.reason && (
        <p className="step-reason">Agent's reason: {step.reason}</p>
      )}
      {payment ? (
        <PaymentView
          task={task}
          p={proposed as Payment}
          editing={editing}
          busy={busy}
          errorId={error ? errorId : undefined}
          onApprove={() =>
            void decide(
              { decision: "approve" },
              "Payment queued. The agent goes on.",
            )
          }
          onEdit={(edited) =>
            void decide(
              { decision: "edit", edited: { ...edited } },
              "Edited payment queued. The agent goes on.",
            )
          }
          onStartEdit={() => setEditing(true)}
          onCancelEdit={() => setEditing(false)}
          onReject={() => setRejecting(true)}
        />
      ) : (
        <ReplyView
          r={proposed as Reply}
          editing={editing}
          busy={busy}
          errorId={error ? errorId : undefined}
          onApprove={() =>
            void decide(
              { decision: "approve" },
              "Draft reply saved. It is not sent. The agent goes on.",
            )
          }
          onEdit={(edited) =>
            void decide(
              { decision: "edit", edited: { ...edited } },
              "Edited draft saved. It is not sent. The agent goes on.",
            )
          }
          onStartEdit={() => setEditing(true)}
          onCancelEdit={() => setEditing(false)}
          onReject={() => setRejecting(true)}
        />
      )}
      {error && (
        <p id={errorId} className="field-error" role="alert">
          {error}
        </p>
      )}
      {rejecting && (
        <ReasonDialog
          title={
            payment ? "Reject the payment entry" : "Reject the reply draft"
          }
          intro={
            <p>
              The agent gets your reason and goes on. Nothing is queued or
              saved.
            </p>
          }
          label="Reason"
          quick={QUICK}
          minLength={3}
          confirmLabel="Reject"
          note="The reason is recorded with your name."
          onCancel={() => setRejecting(false)}
          onConfirm={(reason) => {
            setRejecting(false);
            void decide(
              { decision: "reject", reason },
              "Proposal rejected. The agent goes on.",
            );
          }}
        />
      )}
    </section>
  );
}

interface ViewProps<T> {
  editing: boolean;
  busy: boolean;
  errorId: string | undefined;
  onApprove: () => void;
  onEdit: (edited: T) => void;
  onStartEdit: () => void;
  onCancelEdit: () => void;
  onReject: () => void;
}

function Buttons({
  primary,
  busy,
  onPrimary,
  onStartEdit,
  onReject,
}: {
  primary: string;
  busy: boolean;
  onPrimary: () => void;
  onStartEdit: () => void;
  onReject: () => void;
}) {
  return (
    <div className="actions-row">
      <button
        type="button"
        className="button button-primary"
        disabled={busy}
        onClick={onPrimary}
      >
        {primary}
      </button>
      <button
        type="button"
        className="button"
        disabled={busy}
        onClick={onStartEdit}
      >
        Edit
      </button>
      <button
        type="button"
        className="button"
        disabled={busy}
        onClick={onReject}
      >
        Reject…
      </button>
    </div>
  );
}

function PaymentView({
  task,
  p,
  editing,
  busy,
  errorId,
  onApprove,
  onEdit,
  onStartEdit,
  onCancelEdit,
  onReject,
}: ViewProps<Payment> & {
  task: TaskDetail;
  p: Payment;
}) {
  const [vendorId, setVendorId] = useState(p.vendor_id);
  const [number, setNumber] = useState(p.invoice_number);
  const [amount, setAmount] = useState(
    dollars(p.amount_cents).replace(/[$,]/g, ""),
  );
  const [due, setDue] = useState(p.due_date);
  const cents = parseDollars(amount);
  const total = task.evidence.invoice?.total_cents;
  const vendor = task.evidence.vendor;

  if (editing) {
    const submit = (event: FormEvent) => {
      event.preventDefault();
      if (cents !== null && cents > 0) {
        onEdit({
          vendor_id: vendorId.trim(),
          invoice_number: number.trim(),
          amount_cents: cents,
          due_date: due,
        });
      }
    };
    return (
      <form className="edit-form" onSubmit={submit} aria-describedby={errorId}>
        <label className="field">
          <span>Vendor id</span>
          <input
            value={vendorId}
            onChange={(e) => setVendorId(e.target.value)}
            required
            maxLength={32}
          />
        </label>
        <label className="field">
          <span>Invoice number</span>
          <input
            value={number}
            onChange={(e) => setNumber(e.target.value)}
            required
            maxLength={64}
          />
        </label>
        <label className="field">
          <span>Amount in dollars</span>
          <input
            inputMode="decimal"
            value={amount}
            aria-invalid={cents === null || cents <= 0 ? true : undefined}
            onChange={(e) => setAmount(e.target.value)}
            required
          />
          {(cents === null || cents <= 0) && (
            <span className="field-error">
              Write an amount such as 3880.00.
            </span>
          )}
        </label>
        <label className="field">
          <span>Due date</span>
          <input
            type="date"
            value={due}
            onChange={(e) => setDue(e.target.value)}
            required
          />
        </label>
        <div className="actions-row">
          <button
            type="submit"
            className="button button-primary"
            disabled={busy || cents === null || cents <= 0}
          >
            Queue edited payment
          </button>
          <button
            type="button"
            className="button"
            onClick={onCancelEdit}
            disabled={busy}
          >
            Cancel edit
          </button>
        </div>
      </form>
    );
  }
  return (
    <>
      <dl className="facts">
        <dt>Vendor</dt>
        <dd>
          {vendor && vendor.vendor_id === p.vendor_id
            ? `${vendor.name} (${p.vendor_id})`
            : p.vendor_id}
        </dd>
        <dt>Invoice number</dt>
        <dd>{p.invoice_number}</dd>
        <dt>Amount</dt>
        <dd>
          <strong>{dollars(p.amount_cents)}</strong>
          {total !== undefined && (
            <span className="quiet">
              {" "}
              (invoice total {dollars(total)}:{" "}
              {total === p.amount_cents
                ? "matches"
                : `differs by ${dollars(Math.abs(total - p.amount_cents))}`}
              )
            </span>
          )}
        </dd>
        <dt>Due date</dt>
        <dd>{p.due_date}</dd>
      </dl>
      <Buttons
        primary={`Queue payment of ${dollars(p.amount_cents)}`}
        busy={busy}
        onPrimary={onApprove}
        onStartEdit={onStartEdit}
        onReject={onReject}
      />
      <p className="quiet small">
        Queued payments are only exported to a CSV file. CiteFlow never pays.
      </p>
    </>
  );
}

function ReplyView({
  r,
  editing,
  busy,
  errorId,
  onApprove,
  onEdit,
  onStartEdit,
  onCancelEdit,
  onReject,
}: ViewProps<Reply> & {
  r: Reply;
}) {
  const [to, setTo] = useState(r.to_address);
  const [subject, setSubject] = useState(r.subject);
  const [body, setBody] = useState(r.body);

  if (editing) {
    return (
      <form
        className="edit-form"
        aria-describedby={errorId}
        onSubmit={(event) => {
          event.preventDefault();
          onEdit({ to_address: to.trim(), subject: subject.trim(), body });
        }}
      >
        <label className="field">
          <span>To</span>
          <input
            type="email"
            value={to}
            onChange={(e) => setTo(e.target.value)}
            required
            maxLength={254}
          />
        </label>
        <label className="field">
          <span>Subject</span>
          <input
            value={subject}
            onChange={(e) => setSubject(e.target.value)}
            required
            maxLength={200}
          />
        </label>
        <label className="field">
          <span>Body</span>
          <textarea
            rows={8}
            value={body}
            onChange={(e) => setBody(e.target.value)}
            required
            maxLength={10000}
          />
        </label>
        <div className="actions-row">
          <button
            type="submit"
            className="button button-primary"
            disabled={busy || !to.trim() || !subject.trim() || !body.trim()}
          >
            Save edited draft
          </button>
          <button
            type="button"
            className="button"
            onClick={onCancelEdit}
            disabled={busy}
          >
            Cancel edit
          </button>
        </div>
      </form>
    );
  }
  return (
    <>
      <dl className="facts">
        <dt>To</dt>
        <dd>{r.to_address}</dd>
        <dt>Subject</dt>
        <dd>{r.subject}</dd>
      </dl>
      <p className="text-block">{r.body}</p>
      <Buttons
        primary="Save draft reply"
        busy={busy}
        onPrimary={onApprove}
        onStartEdit={onStartEdit}
        onReject={onReject}
      />
      <p className="quiet small">A saved draft is never sent by CiteFlow.</p>
    </>
  );
}
