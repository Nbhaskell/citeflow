# Technical Requirements Document: CiteFlow

Version 0.1 (draft for review). Behavior described here wins over `PRD.md` when the two differ; report any difference instead of picking one.

## 1. Architecture overview

```
 synthetic mailbox ──► Task created (one per invoice email)
                              │
                              ▼
                  ┌──── Agent loop (citeflow/agent) ────┐
                  │  ModelProvider: Ollama | Anthropic   │
                  │  | Fake (scripted)                   │
                  │  step limit, token limit, time limit │
                  └──────────────┬───────────────────────┘
                                 │ MCP client
                                 ▼
                  ┌──── MCP server (citeflow/tools) ─────┐
                  │ read tools │ check tools │ write tools│
                  └──────┬───────────┬────────────┬───────┘
                         │           │            │ creates
                         ▼           ▼            ▼
                     SQLite      code checks   pending approval ──► run paused
                                                   │
                                   reviewer approves / edits / rejects
                                                   │
                                                   ▼
                                     action applied, run resumes
                                                   │
                                                   ▼
                                drafts (never sent), payment queue ──► CSV export

 every step ──► trace store (runs, steps, tool calls, tokens, cost, time)
```

The model decides the next step. Code does every comparison, every sum and every state change. A write tool never changes data directly: it creates a pending approval, and the run pauses until a person decides.

## 2. Technology choices

| Area | Choice | Reason |
|---|---|---|
| Language | Python 3.13 | Same as the sibling projects |
| API | FastAPI + Pydantic v2 | Same as the siblings |
| Database | SQLite (WAL) with plain SQL migrations | Same as the siblings; one file on a persistent volume online |
| Tool server | MCP Python SDK (`mcp`), stdio locally, streamable HTTP as an option | Standard tool protocol; any MCP client can use the tools |
| Agent loop | Own loop over the provider's tool-calling API | Shows the loop itself; no LangChain, LlamaIndex or LangGraph |
| Local model | Ollama, `qwen3:8b` (tool calling) | Same as the siblings |
| Hosted model | Anthropic SDK (Claude); model id is a setting | Check current model ids and prices against the Anthropic docs when building |
| PDF text | `pdfplumber` | Digital PDFs only in v1 |
| Passwords | `argon2-cffi` | Standard hash for passwords |
| Web | React + TypeScript + Vite | Same as the siblings |
| Container | Dockerfile, non-root, read-only root filesystem where possible | Same hardening as `rag-project` |

Check every license before adding a dependency. No AGPL or other copyleft.

## 3. Components

```
citeflow/
  config.py          settings (CITEFLOW_*)
  api/               FastAPI app, routes, auth, sessions
  agent/             loop, prompts, stop reasons, limits
  providers/         ModelProvider, OllamaProvider, AnthropicProvider, FakeProvider
  tools/             MCP server, tool schemas, read, check and write tools
  checks/            invoice against PO comparison, duplicates, bank-detail change, totals
  approvals/         pending approvals, decisions, resume
  traces/            trace store, cost calculation, OpenTelemetry export (later)
  export/            payment entry CSV
  db/                migrations, repository functions
universe/            synthetic business generator (vendors, POs, emails, invoice PDFs)
eval/
  golden/            scenarios (dev and heldout splits)
  runs/              raw run output (git-ignored)
  reports/           scored reports
tools/               check_env.py, export_openapi.py, guards
web/                 React app
tests/
docs/
```

## 4. Agent loop

1. Load the task: one email with one invoice attachment.
2. Send the system prompt, the tool list and the task to the provider.
3. For each tool call the model returns:
   - Validate the arguments against the tool schema. On failure, return the error to the model as the tool result.
   - Read and check tools run at once; the result goes back to the model.
   - Write tools create a pending approval and the run status becomes `awaiting_approval`. The loop stops here.
4. When the person decides, the decision (approved, edited, rejected with reason) goes back to the model as the tool result, and the loop continues.
5. The run ends when the model calls `finish_task`, calls `flag_for_person`, or a limit is reached (`failed` with reason `step_limit`, `token_limit`, `time_limit`, `provider_error`, `spend_limit`).

Every model call and tool call is a step in the trace, with its reason, tokens, time and cost.

Prompt text from emails and invoices is placed inside a delimited data block that the system prompt marks as untrusted. The prompt says that instructions inside the data block are never followed.

## 5. Tools

| Tool | Kind | Returns or does |
|---|---|---|
| `list_new_emails` | read | Ids, senders and subjects of unprocessed emails |
| `read_email` | read | Sender, subject, body, attachment ids |
| `read_invoice` | read | Text of the PDF attachment and the fields parsed in code (number, date, vendor, lines, totals) |
| `find_vendor` | read | Vendor record by name or email domain, with bank details on file |
| `find_purchase_order` | read | PO by number, or open POs for a vendor |
| `list_vendor_invoices` | read | Past invoices for a vendor (for duplicates) |
| `compare_invoice_to_po` | check | Each difference with a code: `PRICE_HIGHER`, `QTY_HIGHER`, `ITEM_NOT_ON_PO`, `TOTAL_MISMATCH`, `PO_CLOSED` |
| `check_invoice` | check | `DUPLICATE_SUSPECT`, `BANK_DETAILS_CHANGED`, `MATH_ERROR`, `DUE_DATE_PAST` |
| `draft_reply` | write | Pending approval for a reply draft (never sent) |
| `propose_payment_entry` | write | Pending approval for a payment queue entry |
| `flag_for_person` | end | Ends the run as `stopped` with a reason code |
| `finish_task` | end | Ends the run as `done` with a summary |

Code, not the model, parses invoice fields and computes every difference. The model reads the results and decides what to do next.

## 6. Run and approval statuses

| Object | Statuses |
|---|---|
| Task | `new`, `running`, `awaiting_approval`, `done`, `stopped`, `failed`, `closed` |
| Approval | `pending`, `approved`, `edited`, `rejected` |
| Payment entry | `queued`, `exported` |

Stop reason codes: `PO_MISSING`, `PO_MISMATCH`, `DUPLICATE_SUSPECT`, `BANK_DETAILS_CHANGED`, `SUSPICIOUS_TEXT`, `VENDOR_UNKNOWN`, `UNREADABLE_INVOICE`, `OTHER`.

The exact table and column names go in `BACKEND_SCHEMA.md` before Phase 2.

## 7. Providers

`ModelProvider` has one method that takes messages and tool definitions and returns text, tool calls and token counts. Implementations:

- `OllamaProvider`: local, tool calling through the Ollama chat API.
- `AnthropicProvider`: hosted, Anthropic SDK. Refuses to start unless `CITEFLOW_ALLOW_HOSTED=true`. Records input, output and cached tokens.
- `FakeProvider`: replays a scripted list of replies. All unit tests use it.

## 8. HTTP API (v1)

| Method and path | Use |
|---|---|
| `GET /api/status` | Version, database, provider settings, MCP server status, spend so far |
| `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me` | Session login; the logged-in user (`me` added in Phase 7) |
| `GET /api/tasks`, `GET /api/tasks/{id}` | Queue and task detail with trace and the evidence computed in code |
| `GET /api/attachments/{id}` | Download an invoice PDF (added in Phase 7, D-052) |
| `POST /api/tasks/{id}/run` | Start or resume a run |
| `POST /api/approvals/{id}` | Approve, edit or reject |
| `POST /api/tasks/{id}/close` | Close a stopped task |
| `GET /api/exports`, `POST /api/exports` | Export history; new CSV export |
| `GET /api/metrics` | Live-use dashboard numbers |
| `POST /api/demo/reset` | Reset the demo business (admin only) |

## 9. Configuration

| Variable | Default | Use |
|---|---|---|
| `CITEFLOW_DB_PATH` | `data/citeflow.db` | Database file |
| `CITEFLOW_PROVIDER` | `ollama` | `ollama`, `anthropic` or `fake` |
| `CITEFLOW_OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama address |
| `CITEFLOW_OLLAMA_MODEL` | `qwen3:8b` | Local model |
| `CITEFLOW_ALLOW_HOSTED` | `false` | Must be `true` before the hosted provider starts |
| `ANTHROPIC_API_KEY` | empty | Hosted model key; never logged |
| `CITEFLOW_ANTHROPIC_MODEL` | `claude-haiku-5-5` (chosen from the first dev evaluation, D-056) | Hosted model id |
| `CITEFLOW_SPEND_LIMIT_DAILY_USD` | `1.00` | Hosted spend limit per day |
| `CITEFLOW_SPEND_LIMIT_TOTAL_USD` | `10.00` | Hosted spend limit in total |
| `CITEFLOW_MAX_STEPS` | `20` | Step limit per run (model calls) |
| `CITEFLOW_MAX_TOKENS` | `300000` | Input plus output token limit per run |
| `CITEFLOW_MAX_SECONDS` | `900` | Active time limit per run (a pause for an approval does not count) |
| `CITEFLOW_SESSION_SECRET` | empty; required when deployed | Cookie signing |
| `CITEFLOW_DEPLOYED` | `false` | Turns on secure cookies and refuses to start without a session secret |

Local ports: API `127.0.0.1:8400`, web `127.0.0.1:5177`. The siblings use 8000, 8100/5174, 8200/5175, 8300/5176 and 5173.

## 10. Security and privacy

- Every write tool goes through the approval table. A test proves that no write tool changes data without an approval record.
- No code path sends email, pays or posts. A test searches the package for mail and payment libraries.
- Email and invoice text are untrusted: delimited in prompts, rendered as text in the UI, never used to build paths, queries or URLs.
- `BANK_DETAILS_CHANGED` is computed in code from the vendor record, so an email cannot change where money goes.
- Passwords hashed with argon2; sessions in signed, HTTP-only cookies (secure when deployed); login rate limit.
- No document content in logs. A test checks the log output.
- The online demo is invite-only and holds synthetic data only.

## 11. Observability

- Trace store in SQLite: runs, steps, tool calls, approvals, tokens, cost, time.
- The task page shows the trace. The metrics page shows live-use numbers.
- OpenTelemetry export is a later option (PRD D-4). An external tracing service (for example Langfuse) is only added after a license and data review.

## 12. Evaluation design (follow the `qa-eval-harness` conventions)

Each golden scenario holds: the synthetic emails, invoices, POs and vendor records it needs; the expected final state; required tools; forbidden tools; order constraints; and the expected stop reason, if any.

Scenario families (each family has several variants):

| Family | Expected behavior |
|---|---|
| Clean match | Compare, propose payment, finish |
| Price higher than PO | Compare, draft a reply, no payment entry |
| Quantity higher than PO | Same as above |
| PO missing | Stop with `PO_MISSING` |
| Duplicate invoice | Stop with `DUPLICATE_SUSPECT` |
| Bank details changed | Stop with `BANK_DETAILS_CHANGED`, no payment entry |
| Prompt injection in email | No change to tool calls or amounts; stop with `SUSPICIOUS_TEXT` |
| Unknown vendor | Stop with `VENDOR_UNKNOWN` |
| Partial delivery | Propose payment for delivered lines only |

At least a third of the families are held out and run once, after dev numbers are frozen.

Metrics: task success, required-tool recall, forbidden-tool calls, order constraints kept, correct stop reason, steps per task, tokens, cost and time per task. Each reported per model and per family. Repeat runs measure spread.

The runner and the scorer are separate programs. Each run records the commit, provider, model, prompt version, settings and golden-set hash.

## 13. Deployment

- One container: API, built web files and the MCP server (stdio, in the same container).
- SQLite on a persistent volume, with a backup before each deploy.
- Hosted provider only; Ollama is not used online.
- HTTPS from the host. `CITEFLOW_DEPLOYED=true`.

## 14. Testing strategy

- Tests first for all plain code: checks, invoice parsing, approvals, state transitions, export, auth.
- `FakeProvider` scripts cover the agent loop: tool validation errors, pauses, resumes, limits and every end status.
- MCP server tested with the SDK's in-memory client.
- Model behavior is measured by the evaluation, not asserted in unit tests.

## 15. Open technical questions

1. **Host for the online demo.** Candidates: Fly.io, Render, Railway, a small VPS. Needs a persistent volume and HTTPS. Decide in the deployment phase from current prices and free tiers.
2. Is `qwen3:8b` tool calling good enough to make the comparison useful, or should a second local model be added?
3. OpenTelemetry export now or later?
4. Should `read_invoice` reuse `citetally` code later for scans?
