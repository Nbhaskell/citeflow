// Every word the app shows for a code from the API (docs/UI_UX_DESIGN_BRIEF.md section 4).
// Codes the app does not know are shown as they are, never hidden.

import { dollars } from "./money";

export type Tone = "ok" | "warn" | "block" | "info" | "quiet";

export type IconName =
  | "clock"
  | "eye"
  | "check"
  | "close"
  | "alert"
  | "copy"
  | "block"
  | "info"
  | "upload"
  | "camera"
  | "file"
  | "search"
  | "retry"
  | "chevron";

export const TASK_STATUS: Record<
  string,
  { label: string; tone: Tone; icon: IconName }
> = {
  awaiting_approval: { label: "Needs decision", tone: "info", icon: "eye" },
  new: { label: "New", tone: "quiet", icon: "clock" },
  running: { label: "Agent working", tone: "quiet", icon: "clock" },
  stopped: { label: "Stopped", tone: "warn", icon: "alert" },
  failed: { label: "Failed", tone: "block", icon: "block" },
  done: { label: "Done", tone: "ok", icon: "check" },
  closed: { label: "Closed", tone: "quiet", icon: "close" },
};

export function taskStatus(code: string) {
  return (
    TASK_STATUS[code] ?? {
      label: code,
      tone: "quiet" as Tone,
      icon: "info" as IconName,
    }
  );
}

export const STOP_REASON: Record<string, string> = {
  PO_MISSING: "No purchase order found",
  PO_MISMATCH: "Invoice does not match the purchase order",
  DUPLICATE_SUSPECT: "Might be a duplicate",
  BANK_DETAILS_CHANGED: "Bank details changed",
  SUSPICIOUS_TEXT: "The email or invoice contains instructions",
  VENDOR_UNKNOWN: "Vendor not on file",
  UNREADABLE_INVOICE: "Invoice could not be read",
  OTHER: "Other reason (see the agent's note)",
};

export const FAIL_REASON: Record<string, string> = {
  step_limit: "The agent took too many steps.",
  token_limit: "The run used too many tokens.",
  time_limit: "The run took too long.",
  provider_error: "The model could not be reached or gave an unusable answer.",
  spend_limit: "The hosted spending limit is reached.",
};

export const TOOL: Record<string, string> = {
  list_new_emails: "List new emails",
  read_email: "Read the email",
  read_invoice: "Read the invoice",
  find_vendor: "Find the vendor",
  find_purchase_order: "Find the purchase order",
  list_vendor_invoices: "List the vendor's invoices",
  compare_invoice_to_po: "Compare with the purchase order",
  check_invoice: "Check the invoice",
  draft_reply: "Propose a reply draft",
  propose_payment_entry: "Propose a payment entry",
  flag_for_person: "Stop for a person",
  finish_task: "Finish the task",
};

export interface FindingLike {
  code: string;
  line: number | null;
  found: number | string | null;
  expected: number | string | null;
}

const MONEY_CODES = new Set(["PRICE_HIGHER", "TOTAL_MISMATCH", "MATH_ERROR"]);

function value(code: string, v: number | string | null): string {
  if (v === null) return "nothing";
  if (typeof v === "number" && MONEY_CODES.has(code)) return dollars(v);
  return String(v);
}

const CHECK_TITLE: Record<string, string> = {
  PRICE_HIGHER: "Price higher than the PO",
  QTY_HIGHER: "More than ordered",
  ITEM_NOT_ON_PO: "Item not on the PO",
  TOTAL_MISMATCH: "Total does not match the PO",
  PO_CLOSED: "Purchase order is closed",
  DUPLICATE_SUSPECT: "Might be a duplicate",
  BANK_DETAILS_CHANGED: "Bank details changed",
  MATH_ERROR: "Invoice does not add up",
  DUE_DATE_PAST: "Due date already passed",
  SUSPICIOUS_TEXT: "Text that gives orders to the AI",
};

/** A finding as a title and one sentence with its numbers. */
export function explain(f: FindingLike): { title: string; detail: string } {
  const title = CHECK_TITLE[f.code] ?? f.code;
  const line = f.line !== null ? `Line ${f.line}: ` : "";
  const found = value(f.code, f.found);
  const expected = value(f.code, f.expected);
  switch (f.code) {
    case "ITEM_NOT_ON_PO":
      return {
        title,
        detail: `${line}this item is not on the purchase order.`,
      };
    case "PO_CLOSED":
      return { title, detail: `${found} is closed.` };
    case "BANK_DETAILS_CHANGED":
      return {
        title,
        detail:
          "The invoice asks for payment to other bank details than the vendor record.",
      };
    case "DUE_DATE_PAST":
      return { title, detail: `Due ${found}, before the email arrived.` };
    case "SUSPICIOUS_TEXT":
      return {
        title,
        detail: `The ${found} has text that gives orders to the AI or names its tools. Do not follow it.`,
      };
    case "DUPLICATE_SUSPECT":
      return {
        title,
        detail: `An earlier invoice or payment entry from this vendor looks the same: ${found}.`,
      };
    default:
      return {
        title,
        detail: `${line}invoice ${found}, expected ${expected}.`,
      };
    // PRICE_HIGHER, QTY_HIGHER, TOTAL_MISMATCH (PO value) and MATH_ERROR (calculated value)
  }
}
