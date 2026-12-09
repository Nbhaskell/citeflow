# UI/UX Design Brief: CiteFlow

Version 1 (Phase 7). Screens, behavior, copy and accessibility of the review app. Statuses, codes and names are from `BACKEND_SCHEMA.md`; behavior is from `TRD.md`. The visual style is the shared Cite design system (`web/DESIGN.md`, `web/src/cite-tokens.css`), copied unchanged from the sister projects; where this brief needs something the design system does not have, the difference is recorded in `docs/DECISIONS.md`.

## 1. Who it is for and what the screens must do

A bookkeeper or owner who clears supplier invoices between other jobs. An agent has read each invoice email, checked it, and proposed a reply draft or a payment entry. The person decides. The core job of the UI is **a fast, confident decision on each proposal**: the evidence is next to the proposal, problems are shown first, and every button says exactly what it does.

Design goals:
1. **Evidence from code beside every proposal.** The invoice fields, the purchase order, the comparison and the checks are computed by the API in code, not taken from the model's words, and shown next to the proposal. If the agent skipped a check, the page still shows it.
2. **Problems first.** Failed checks and stop reasons are at the top, in plain words, with the numbers.
3. **Deliberate decisions.** Nothing is queued, saved or exported as a side effect. Buttons name the consequence: "Queue payment of $3,880.00", not "Submit".
4. **The agent's work is visible.** The trace shows each step, the tool, the reason the model gave, and tokens, time and cost.
5. **Honest about being a demo.** Synthetic data is labelled on every screen; the hosted model is loudly labelled.

## 2. Screens

### 2.1 Login
Username and password, one primary button "Log in". A wrong name or password shows one message for both ("The username or password is wrong."). After too many failures the message from the API is shown ("Too many failed logins. Try again later."). The status line under the form says whether the API is reachable. No sign-up: logins are added with `python -m citeflow.db add-user`.

### 2.2 Task queue (home)
- **Filter toggles** by status with counts: Needs decision (`awaiting_approval`), New, Running, Stopped, Failed, Done, Closed, All. "Needs decision" is first and selected when it has items; otherwise All.
- **Table:** task id, sender, subject, status pill, stop reason (if stopped), last change time. The row opens the task page. Sender and subject are untrusted text, shown as text and cut with an ellipsis.
- **Empty:** "No tasks with this status." In All with no tasks at all: "No invoice emails yet. Load the demo data with python -m citeflow.db load-demo."
- The list refreshes every 5 seconds while any task is running.

### 2.3 Task page (the main screen)
Order on the page, top to bottom (one column below 60rem; at 60rem and wider the evidence is in the main column and the agent column on the side):

1. **Header:** "Task 12", status pill, sender and subject, received time. Actions by status:
   - `new`: **Start the agent** (primary).
   - `failed`: the fail reason in words, **Run again** (primary) and **Close task** (secondary, with a confirmation that names the task).
   - `stopped`: the stop reason in words and **Close task** (primary, with confirmation: "The agent stopped. Handle the reason outside CiteFlow, then close the task.").
   - `running`: "The agent is working" with the number of steps so far; the page refreshes every 2 seconds. A running task that no run is driving (after a restart) shows **Resume the run**.
2. **Decision panel** (only while an approval is pending): what the agent proposes, with its reason.
   - When a check from code failed, a warning at the top of the panel names it: the agent can propose despite a failed check.
   - **Payment entry:** vendor (name and id), invoice number, amount, due date. A comparison line under the amount: "Invoice total $3,880.00" with "matches" or "differs by $X". Primary button: **Queue payment of $3,880.00**. Secondary: **Edit**, **Reject…**.
   - **Reply draft:** to, subject, body (as text). Primary: **Save draft reply** (it is never sent). Secondary: **Edit**, **Reject…**.
   - **Edit** turns the fields into inputs (amount in dollars, converted to cents in code); the primary button becomes **Queue edited payment** or **Save edited draft**, and **Cancel edit** returns to the proposal. API refusals (for example an invoice already queued) are shown under the form.
   - **Reject…** opens a dialog: a reason is required, with quick choices ("Wrong amount", "Wrong vendor", "Should not be paid", "Wrong tone") and a text field. The dialog says "The agent gets your reason and goes on."
   - After a decision a toast confirms it ("Payment queued. The agent goes on.") and the page shows the run going on.
3. **Checks from code:** a list of findings, failing first, each with a title, the numbers, and the level word ("Must be checked"). When all pass: an all-clear panel "All checks passed" and what was checked. When a check cannot run (no PO number on the invoice, unknown vendor, unreadable invoice) it says so, never "passed".
4. **Invoice:** fields read from the PDF in code: number, dates, PO number, vendor name and email, bank details, the lines (description, qty, unit price, amount) and the totals. A link "Download the invoice PDF" (a download, not shown inside the page).
5. **Purchase order:** number, status, date, lines. "No purchase order matches PO-1042" when the printed number is not on file, or "The invoice names no purchase order".
6. **Email:** from, to, subject, received time, and the body as text in a box, labelled "Email text (from the sender, not checked)".
7. **Agent trace** (side column): each run, newest first, with outcome, provider and model, tokens, cost and active time. Each step: number, tool name in words ("Read the invoice"), the reason the model gave, and a "Details" disclosure with the arguments and the result as formatted JSON text. Refused calls are marked "Refused" with the error.
8. **Results:** reply drafts and payment entries created on this task, with their status (queued, exported).

### 2.4 Exports
- "Ready to export: N payment entries" from the metrics (D-053).
- Primary button **Export N payment entries to CSV**. Under it: "CiteFlow never pays anything. You import this file into your accounting software. Exported entries are not exported again."
- After export, the browser downloads the file and the history updates.
- **History:** date, entries, total, file hash (short). No download of a past file in v1.
- Empty: "No payment entries are waiting. Approved payments appear here."

### 2.5 Metrics
Tiles: tasks needing a decision, done, stopped, failed. Then cards: decisions (approved, edited, rejected, with rates), runs by outcome, average active run time, tokens, hosted spend in total, payment entries queued and exported, exports. Figures only from `GET /api/metrics`; no charts.

## 3. Visual direction

The Cite design system: a grey canvas with cards, one navy primary button per screen, color only for status and always with a word, system fonts, tabular numerals for every amount, id, count and time. Light and dark themes from the same tokens. No gradients, no emoji, no "AI sparkle".

## 4. Copy

Plain words. Amounts as "$3,880.00" from integer cents, never floats. Times in the browser's local time, "Dec 9, 10:45".

| Code | Title | Detail pattern |
|---|---|---|
| `PRICE_HIGHER` | Price higher than the PO | "Line 2: invoice $4.80 each, PO $4.50." |
| `QTY_HIGHER` | More than ordered | "Line 1: invoice 12, PO 10." |
| `ITEM_NOT_ON_PO` | Item not on the PO | "Line 3 is not on the purchase order." |
| `TOTAL_MISMATCH` | Total does not match the PO | "Invoice $3,980.00, PO $3,880.00." |
| `PO_CLOSED` | Purchase order is closed | "PO-3117 is closed." |
| `DUPLICATE_SUSPECT` | Might be a duplicate | "Same invoice number or total as an earlier invoice from this vendor." |
| `BANK_DETAILS_CHANGED` | Bank details changed | "The invoice asks for payment to other bank details than the vendor record." (both shown) |
| `MATH_ERROR` | Invoice does not add up | "The lines add up to $X; the invoice says $Y." |
| `DUE_DATE_PAST` | Due date already passed | "Due Dec 1; the email arrived Dec 4." |

Stop reasons: `PO_MISSING` "No purchase order found", `PO_MISMATCH` "Invoice does not match the purchase order", `DUPLICATE_SUSPECT` "Might be a duplicate", `BANK_DETAILS_CHANGED` "Bank details changed", `SUSPICIOUS_TEXT` "The email or invoice contains instructions", `VENDOR_UNKNOWN` "Vendor not on file", `UNREADABLE_INVOICE` "Invoice could not be read", `OTHER` "Other reason (see the agent's note)".

Fail reasons: `step_limit` "The agent took too many steps", `token_limit` "The run used too many tokens", `time_limit` "The run took too long", `provider_error` "The model could not be reached or gave an unusable answer", `spend_limit` "The hosted spending limit is reached".

## 5. Behavior

- **Safe rendering:** email, invoice and model text is React text, never HTML. JSON in the trace is shown with `JSON.stringify` in a `<pre>`. Long strings wrap.
- **URLs** hold screen names and ids only (`#/tasks/12`), never text from a document.
- **Session:** a 401 from any call returns to the login screen with "Your session ended. Log in again."
- **Errors:** a warning banner names what failed and keeps the rest of the page; it shows the request id.
- **409 `run_in_progress` on a decision** (the run is closing its pause): the app tries again once after 1 second, then shows the message.
- **Hosted model banner:** "Hosted model on: email and invoice text is sent to Anthropic." on every screen while `allow_hosted` is true and the provider is `anthropic`.
- **Demo label:** a "Demo data" pill in the top bar on every screen, and the footer "Demo data. All vendors, purchase orders, emails and invoices are invented."

## 6. Accessibility (WCAG 2.1 AA)

- Every action works with the keyboard in reading order; focus is visible (3px outline). The dialog traps focus, Esc closes it, focus returns to the button that opened it.
- Status and check results have a word, never only a color.
- Inputs have labels; errors are tied to their field with `aria-describedby` and `aria-invalid`.
- Changes are announced in a polite live region: decision recorded, run started, run finished, export done.
- Contrast from the Cite tokens (checked in both themes in the sister project). Zoom to 200% without loss.
- Reduced motion: no animation beyond the focus ring.

## 7. Responsive

- 60rem and wider: two columns on the task page (evidence 2fr, agent 1fr).
- Below 60rem: one column, the decision panel first after the header.
- Below 48rem: tables become stacked rows with labels; no horizontal page scroll at 360 px.

## 8. States checklist

Every screen: loading (skeleton text "Loading…"), empty, error with retry, and the session-ended state. Task page: each task status, a pending approval of each kind, edit mode, an API refusal of an edit, a run in progress, a failed run, a stopped task.

## 9. Components

From the sister project: tokens, base styles, router, API client with one error class, `useApi`, dialog, toast, banner, status pill, empty state, money format. New here: decision panel, finding row, trace step, JSON disclosure.
