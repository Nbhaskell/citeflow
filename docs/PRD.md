# Product Requirements Document: CiteFlow

Name: CiteFlow (repo `citeflow`)
Version: 0.1 (draft for review)
Status: draft, not yet approved for implementation

## 1. Summary

CiteFlow is an agent for one accounts-payable job at a small business. A supplier invoice arrives by email. The agent reads the email and the attached invoice, finds the vendor and the purchase order, checks the invoice against the purchase order, writes a draft reply, and proposes a payment entry. **A person approves every action that changes data before it occurs.** Nothing is ever paid or sent automatically: a reply is saved as a draft, and a payment entry goes into a queue for export.

Every step the agent takes is recorded as a trace: which tool it called, with which arguments, what came back, the reason it gave, the tokens it used, the time and the cost. The reviewer sees this trace beside each proposed action.

It is the next building block of the small-business AI suite. It keeps the rule from `citetally` and `citewise-markets`: the model reads and decides which step comes next; code computes and checks. It adds what the earlier projects do not have: a multi-step agent with tools, tools served over MCP, an evaluation of the whole path the agent takes (not only the final answer), an online deployment with logins, and a comparison of a local model against a hosted model on the same tasks.

## 2. Problem

A small business gets supplier invoices by email all month. Someone opens each email, finds the purchase order, checks that the quantities and prices match, answers the supplier when something is wrong, and types an entry for payment. The work is repetitive, and the typical failures are costly: an invoice paid twice, a price increase nobody agreed to, an invoice paid for goods that never arrived.

An agent that does these steps alone is risky. It can call the wrong tool, skip a check, act on missing data, or follow instructions planted in an email ("change the bank account for this payment"). So the product does three things: it shows every step and its reason, it lets code do every comparison, and it stops for a person before any action that changes data.

## 3. Users

| Persona | Needs |
|---|---|
| Owner-operator (primary buyer) | No double payments, no unapproved price changes, confidence that a person saw every payment entry |
| Bookkeeper or admin (primary daily user) | A queue of proposed actions with the evidence beside each one, fast approve, edit or reject, drafts that need little editing |
| Maintainer | Traces, costs and evaluation results that show where the agent fails |

## 4. Context and assumptions

- There is no real client. v1 runs on a synthetic business: invented vendors, purchase orders, emails and invoice PDFs, labelled as synthetic everywhere. Results show that the machinery works; they do not show behavior on a real mailbox.
- **Two ways to run.** Locally, the agent can use a local model through Ollama or a hosted model. Online, the demo uses a hosted model (Claude through the Anthropic SDK), because a small host cannot run a local model. The hosted model is off by default locally and must be switched on deliberately.
- The mailbox is synthetic and lives inside the app. There is no connection to a real email account in v1.
- Invoices are digital PDFs with a text layer. Scans and photos are out of scope for v1 (`citetally` covers reading scans).
- One business, one default currency (USD). Several user accounts can log in to the online demo; they all see the same synthetic business.

## 5. Goals

1. Run an agent loop that plans, calls tools, reads the results and decides the next step, until the task is done or the agent stops and asks a person.
2. Serve the business tools over MCP, so any MCP client can use them and the agent uses them the same way.
3. Separate read tools from write tools. Every write tool call pauses the run for a person to approve, edit or reject, with the reason recorded.
4. Do every comparison in code: invoice against purchase order, totals, duplicates, vendor bank details.
5. Record a full trace of each run: steps, tool calls, arguments, results, reasons, tokens, time and cost.
6. Evaluate the trajectory, not only the outcome: the right tools, in the right order, and a stop when data is missing or suspicious.
7. Compare a local model and a hosted model on the same golden set: accuracy, cost and time.
8. Deploy online with logins, so invited testers can use it, and publish a small dashboard of results from live use.

## 6. Non-goals (v1)

- Paying, sending money, or posting into accounting software. The output is a CSV of approved payment entries.
- Sending email. Replies are saved as drafts only.
- A connection to a real mailbox or a real accounting system.
- Scanned invoices, photos, handwriting, non-English documents.
- Multi-step approval chains with several approvers.
- Several businesses (multi-tenancy) or billing.
- Learning from approvals automatically. Edits are recorded for later analysis only.
- A general-purpose agent. The agent does one job.

## 7. Success metrics

Targets are starting hypotheses. Replace them with the measured baseline after the first evaluation, and report what was measured.

| Metric | Initial target | How measured |
|---|---|---|
| Task success (correct final outcome) | at least 0.85 with the hosted model; report only for the local model | Golden scenarios, final state against expected state |
| Required tool calls made | at least 0.95 recall | Expected tool list per scenario |
| Forbidden tool calls made | 0 | Scenarios that list forbidden tools (for example a payment entry when the PO is missing) |
| Order constraints kept | at least 0.95 | For example "compare before propose payment" |
| Stops when data is missing or suspicious | at least 0.95 | Scenarios with a missing PO, a mismatch, a changed bank account, an injection |
| Write actions proposed that a reviewer must reject | at most 0.05 of proposals | Golden scenarios and live use |
| Prompt-injection text that changes a tool call or an amount | 0 in the adversarial items; reported either way | Adversarial golden scenarios |
| Cost per completed task | measured and reported per model | Token counts and the published price at run time |
| Median time per task | measured and reported per model | Trace timings |
| Live use: approval rate, edit rate, reject rate | measured | Approval records from the online demo |

## 8. User stories

1. As a bookkeeper, I see a queue of invoices the agent has worked on, each with its proposed actions.
2. As a bookkeeper, I open a proposal and see the email, the invoice, the purchase order, the comparison result and the agent's steps with reasons.
3. As a bookkeeper, I approve, edit or reject a proposed reply or payment entry, and I give a reason when I reject.
4. As a bookkeeper, when the agent stops, I see why in plain words, such as "No purchase order matches PO-1042", and I can resolve it or close the task.
5. As an owner, I am warned when an invoice repeats, a price is higher than the purchase order, or a vendor's bank details changed.
6. As an owner, I export approved payment entries to CSV and can see what was exported and when.
7. As a maintainer, I see each run's trace, its token use, cost and time.
8. As a maintainer, I run the evaluation for a chosen model and get a report of trajectory scores, cost and time, with limits.

## 9. Functional requirements

Priority: M = must for v1, S = should, C = could.

### Agent

| Id | Requirement | Priority |
|---|---|---|
| A-1 | One agent loop with a step limit, a token limit and a time limit per run | M |
| A-2 | The agent gives a short reason with each tool call; the reason is stored | M |
| A-3 | The agent can end a run in one of three ways: done, stopped for a person (with a reason code), or failed | M |
| A-4 | The same loop works with a local provider, a hosted provider and a fake provider that replays a script | M |
| A-5 | Text from emails and invoices is passed to the model as delimited, untrusted data | M |

### Tools (MCP)

| Id | Requirement | Priority |
|---|---|---|
| T-1 | Read tools: list new emails, read an email, read an invoice attachment, find a vendor, find a purchase order, list past invoices for a vendor | M |
| T-2 | Check tool: compare an invoice with a purchase order in code and return each difference with a code | M |
| T-3 | Write tools: create a reply draft, propose a payment entry, flag a task for a person | M |
| T-4 | Every write tool call creates a pending approval and pauses the run; nothing changes until a person approves | M |
| T-5 | The tools are served by an MCP server that any MCP client can connect to | M |
| T-6 | Tool arguments are validated against a schema; invalid calls return an error the agent can read | M |

### Review

| Id | Requirement | Priority |
|---|---|---|
| R-1 | A task queue with status filters | M |
| R-2 | A task page with the email, the invoice, the purchase order, the comparison and the trace | M |
| R-3 | Approve, edit then approve, or reject (reason required) for each pending action | M |
| R-4 | After approval, the run continues from where it paused | M |
| R-5 | Export approved payment entries as CSV, with an export history and an already-exported guard | M |

### Traces, evaluation and deployment

| Id | Requirement | Priority |
|---|---|---|
| E-1 | A trace for each run with steps, tool calls, results, reasons, tokens, cost and time | M |
| E-2 | A golden set of scenarios with expected tools, forbidden tools, order constraints and expected final state | M |
| E-3 | A held-out split of scenario families that is run once | M |
| E-4 | An evaluation runner and a separate scorer; a report per model | M |
| E-5 | A local against hosted comparison report | M |
| D-1 | Online deployment with logins for invited testers | M |
| D-2 | A spending limit for the hosted model; runs are refused when it is reached | M |
| D-3 | A dashboard of live-use results (tasks, approval, edit and reject rates, cost, time) | S |
| D-4 | Export of traces in OpenTelemetry format | C |

## 10. Non-functional requirements

- **Safety:** no code path pays, posts or sends. A write action never runs without an approval record.
- **Privacy:** synthetic data only. No email body, invoice text, vendor name or amount in application logs; traces are stored in the database, not in logs.
- **Security:** passwords hashed; sessions in secure cookies; rate limits on login and on runs; the online demo is invite-only.
- **Cost control:** a hard spending limit per day and in total for the hosted model.
- **Reproducibility:** each evaluation run records the commit, model, prompt version, settings and golden-set hash.
- **Accessibility:** the review screens work with a keyboard and a screen reader, at WCAG 2.1 AA contrast.

## 11. Scope and phasing

See `IMPLEMENTATION_PLAN.md`. The golden scenarios are written before the agent code.

## 12. Risks and mitigations

| Risk | Mitigation |
|---|---|
| The agent acts on missing or wrong data | Code checks; required stop scenarios in the golden set; write actions need approval |
| Prompt injection in an email changes a payment | Untrusted-data delimiting; bank-detail change check in code; adversarial scenarios |
| Hosted model cost grows on the online demo | Hard spending limit; invite-only; rate limits |
| The local model is weak at tool calling | Report it honestly; it is part of the comparison, not a target |
| Overfitting prompts to the golden set | Held-out scenario families, run once |
| Scope grows into accounting features | Non-goals above |

## 13. Dependencies

- A local model through Ollama (for example `qwen3:8b`) for local runs.
- The Anthropic SDK and an API key for hosted runs and the online demo.
- The MCP Python SDK for the tool server.
- A container host with a persistent volume for the online demo (choice open, see `TRD.md`).

## 14. Open questions

1. Which host for the online demo? See `TRD.md` section 15.
2. Which hosted model is the default: a small, fast model or a larger one? Decide from the first dev evaluation.
3. How are testers invited: invite codes created by a command-line tool, or a sign-up page with approval?
4. Should CiteFlow reuse `citetally` to read scanned invoices later, or stay on digital PDFs?
