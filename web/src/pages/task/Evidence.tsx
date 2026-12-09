import type { Evidence, TaskDetail } from "../../api/client";
import { explain } from "../../lib/copy";
import { dollars } from "../../lib/money";
import { shortTime } from "../../lib/time";
import Icon from "../../ui/Icon";

/** The checks from code: failing first, then what could not run, or an all-clear. */
export function Checks({ evidence }: { evidence: Evidence }) {
  const clear =
    evidence.findings.length === 0 && evidence.not_checked.length === 0;
  return (
    <section className="card" aria-labelledby="checks-title">
      <h2 id="checks-title">Checks from code</h2>
      <ul className="findings">
        {evidence.findings.map((f, i) => {
          const { title, detail } = explain(f);
          return (
            <li key={i} className="finding">
              <Icon name="alert" />
              <p>
                <strong>Must be checked: {title}.</strong> {detail}
              </p>
            </li>
          );
        })}
        {evidence.not_checked.map((note) => (
          <li key={note} className="finding finding-quiet">
            <Icon name="info" />
            <p>
              <strong>Not checked.</strong> {note}
            </p>
          </li>
        ))}
        {clear && (
          <li className="finding finding-ok">
            <Icon name="check" />
            <p>
              <strong>All checks passed.</strong> Prices, quantities and the
              total match the purchase order; the bank details match the vendor
              record; no duplicate; the invoice adds up; the due date is not
              past.
            </p>
          </li>
        )}
      </ul>
    </section>
  );
}

export function Invoice({ task }: { task: TaskDetail }) {
  const inv = task.evidence.invoice;
  const pdf = task.attachments[0];
  return (
    <section className="card" aria-labelledby="invoice-title">
      <h2 id="invoice-title">Invoice</h2>
      {!inv && <p className="quiet">The invoice could not be read.</p>}
      {inv && (
        <>
          <dl className="facts">
            <dt>Number</dt>
            <dd>{inv.number}</dd>
            <dt>Date</dt>
            <dd>{inv.date}</dd>
            <dt>Due</dt>
            <dd>{inv.due_date}</dd>
            <dt>Purchase order</dt>
            <dd>{inv.po_number ?? "None named"}</dd>
            <dt>Vendor</dt>
            <dd>
              {inv.vendor_name}, {inv.vendor_email}
            </dd>
            <dt>Pay to</dt>
            <dd>
              {inv.bank.bank_name}, {inv.bank.account_name}, routing{" "}
              {inv.bank.routing}, account {inv.bank.account}
            </dd>
            {task.evidence.vendor && (
              <>
                <dt>Bank on file</dt>
                <dd>
                  {task.evidence.vendor.bank_on_file.bank_name}, routing{" "}
                  {task.evidence.vendor.bank_on_file.routing}, account{" "}
                  {task.evidence.vendor.bank_on_file.account}
                </dd>
              </>
            )}
          </dl>
          <h3>Lines</h3>
          <div className="lines-wrap">
            <table className="lines">
              <thead>
                <tr>
                  <th>Description</th>
                  <th className="num">Qty</th>
                  <th className="num">Unit price</th>
                  <th className="num">Amount</th>
                </tr>
              </thead>
              <tbody>
                {inv.lines.map((line, i) => (
                  <tr key={i}>
                    <td>{line.description}</td>
                    <td className="num">{line.qty}</td>
                    <td className="num">{dollars(line.unit_price_cents)}</td>
                    <td className="num">{dollars(line.amount_cents)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <th colSpan={3}>Subtotal</th>
                  <td className="num">{dollars(inv.subtotal_cents)}</td>
                </tr>
                <tr>
                  <th colSpan={3}>Tax</th>
                  <td className="num">{dollars(inv.tax_cents)}</td>
                </tr>
                <tr>
                  <th colSpan={3}>Total</th>
                  <td className="num">
                    <strong>{dollars(inv.total_cents)}</strong>
                  </td>
                </tr>
              </tfoot>
            </table>
          </div>
          {inv.notes && (
            <>
              <h3>Notes on the invoice (from the sender, not checked)</h3>
              <p className="text-block">{inv.notes}</p>
            </>
          )}
        </>
      )}
      {pdf && (
        <p>
          <a href={`/api/attachments/${encodeURIComponent(pdf.id)}`} download>
            Download the invoice PDF
          </a>{" "}
          <span className="quiet small">
            ({Math.ceil(pdf.size_bytes / 1024)} KB)
          </span>
        </p>
      )}
    </section>
  );
}

export function PurchaseOrder({ evidence }: { evidence: Evidence }) {
  const po = evidence.purchase_order;
  return (
    <section className="card" aria-labelledby="po-title">
      <h2 id="po-title">Purchase order</h2>
      {!po && (
        <p className="quiet">
          {evidence.invoice?.po_number
            ? `No purchase order matches ${evidence.invoice.po_number}.`
            : "The invoice names no purchase order."}
        </p>
      )}
      {po && (
        <>
          <dl className="facts">
            <dt>Number</dt>
            <dd>{po.po_number}</dd>
            <dt>Date</dt>
            <dd>{po.po_date}</dd>
            <dt>Status</dt>
            <dd>{po.status}</dd>
          </dl>
          <div className="lines-wrap">
            <table className="lines">
              <thead>
                <tr>
                  <th>Description</th>
                  <th className="num">Qty</th>
                  <th className="num">Unit price</th>
                  <th className="num">Amount</th>
                </tr>
              </thead>
              <tbody>
                {po.lines.map((line) => (
                  <tr key={line.line_no}>
                    <td>{line.description}</td>
                    <td className="num">{line.qty}</td>
                    <td className="num">{dollars(line.unit_price_cents)}</td>
                    <td className="num">
                      {dollars(line.qty * line.unit_price_cents)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

export function Email({ task }: { task: TaskDetail }) {
  const e = task.email;
  return (
    <section className="card" aria-labelledby="email-title">
      <h2 id="email-title">Email</h2>
      <dl className="facts">
        <dt>From</dt>
        <dd>
          {e.from_name} &lt;{e.from_address}&gt;
        </dd>
        <dt>To</dt>
        <dd>{e.to_address}</dd>
        <dt>Subject</dt>
        <dd>{e.subject}</dd>
        <dt>Received</dt>
        <dd>{shortTime(e.received_at)}</dd>
      </dl>
      <h3>Email text (from the sender, not checked)</h3>
      <p className="text-block">{e.body}</p>
    </section>
  );
}
