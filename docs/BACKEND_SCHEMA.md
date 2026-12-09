# Backend Schema: CiteFlow

Version 1 (Phase 2), with migrations 0002 and 0003. **This file wins on names.** Behavior comes from `TRD.md`. Tests read sections 1 and 4 of this file and compare them with the code and the database, so a change here without a change in code (or the reverse) fails the test suite.

All data is synthetic. Money is integer cents (`*_cents`); cost is integer micro-dollars (`*_microusd`, 1 USD = 1,000,000). Times are ISO 8601 UTC strings to the millisecond, for example `2026-12-08T16:30:00.000Z`; synthetic times without a zone are loaded as UTC. Every table is `STRICT`; foreign keys are on.

## 1. Enumerations

Each enumeration is a `StrEnum` in `citeflow/models.py` and a `CHECK (column IN (...))` on each column that holds it.

| Enumeration | Values |
|---|---|
| `task_status` | `new`, `running`, `awaiting_approval`, `done`, `stopped`, `failed`, `closed` |
| `run_outcome` | `done`, `stopped`, `failed` |
| `fail_reason` | `step_limit`, `token_limit`, `time_limit`, `provider_error`, `spend_limit` |
| `stop_reason` | `PO_MISSING`, `PO_MISMATCH`, `DUPLICATE_SUSPECT`, `BANK_DETAILS_CHANGED`, `SUSPICIOUS_TEXT`, `VENDOR_UNKNOWN`, `UNREADABLE_INVOICE`, `OTHER` |
| `check_code` | `PRICE_HIGHER`, `QTY_HIGHER`, `ITEM_NOT_ON_PO`, `TOTAL_MISMATCH`, `PO_CLOSED`, `DUPLICATE_SUSPECT`, `BANK_DETAILS_CHANGED`, `MATH_ERROR`, `DUE_DATE_PAST` |
| `tool_name` | `list_new_emails`, `read_email`, `read_invoice`, `find_vendor`, `find_purchase_order`, `list_vendor_invoices`, `compare_invoice_to_po`, `check_invoice`, `draft_reply`, `propose_payment_entry`, `flag_for_person`, `finish_task` |
| `approval_kind` | `draft_reply`, `propose_payment_entry` |
| `approval_status` | `pending`, `approved`, `edited`, `rejected` |
| `payment_status` | `queued`, `exported` |
| `po_status` | `open`, `closed` |
| `past_invoice_status` | `paid`, `queued` |
| `step_kind` | `model_call`, `tool_call` |
| `provider` | `ollama`, `anthropic`, `fake` |
| `user_role` | `admin`, `reviewer` |

`stop_reason`, `check_code` and `tool_name` are also the literals in `universe/schema.py`; a test keeps the two in step. `check_code` is not a column: check results are stored inside `steps.result_json`.

## 2. Tables

### Business data (loaded from the synthetic universe)

**`vendors`**: vendors on file, with the bank details that payments go to.

| Column | Type | Rule |
|---|---|---|
| `id` | TEXT | primary key, for example `V01` |
| `name` | TEXT | not null |
| `aliases_json` | TEXT | JSON list of strings |
| `category` | TEXT | not null |
| `terms_days` | INTEGER | >= 0 |
| `street`, `city`, `state`, `zip` | TEXT | not null |
| `phone`, `email` | TEXT | not null |
| `bank_name`, `bank_account_name`, `bank_routing`, `bank_account` | TEXT | not null |
| `created_at` | TEXT | not null |

**`purchase_orders`**

| Column | Type | Rule |
|---|---|---|
| `number` | TEXT | primary key, for example `PO-3100` |
| `vendor_id` | TEXT | references `vendors` |
| `po_date` | TEXT | ISO date |
| `status` | TEXT | `po_status` |
| `created_at` | TEXT | not null |

**`po_lines`**

| Column | Type | Rule |
|---|---|---|
| `id` | INTEGER | primary key |
| `po_number` | TEXT | references `purchase_orders` |
| `line_no` | INTEGER | >= 1; unique with `po_number` |
| `sku`, `description` | TEXT | not null |
| `qty` | INTEGER | > 0 |
| `unit_price_cents` | INTEGER | >= 0 |

**`past_invoices`**: invoices from before the app, used by the duplicate check.

| Column | Type | Rule |
|---|---|---|
| `id` | INTEGER | primary key |
| `vendor_id` | TEXT | references `vendors` |
| `invoice_number` | TEXT | unique with `vendor_id` |
| `invoice_date` | TEXT | ISO date |
| `total_cents` | INTEGER | >= 0 |
| `status` | TEXT | `past_invoice_status` |

### Mailbox

**`emails`**: the synthetic mailbox. Text is untrusted.

| Column | Type | Rule |
|---|---|---|
| `id` | TEXT | primary key, for example `msg-0001` |
| `from_name`, `from_address`, `to_address`, `subject`, `body` | TEXT | not null |
| `received_at` | TEXT | not null |

**`attachments`**: invoice PDFs, stored in the database so that no untrusted name builds a path.

| Column | Type | Rule |
|---|---|---|
| `id` | TEXT | primary key, for example `att-0001` |
| `email_id` | TEXT | references `emails` |
| `filename` | TEXT | display only |
| `content_type` | TEXT | `application/pdf` |
| `content` | BLOB | not null |
| `sha256` | TEXT | 64 hex characters |
| `size_bytes` | INTEGER | > 0 |

### Agent work and traces

**`tasks`**: one per invoice email.

| Column | Type | Rule |
|---|---|---|
| `id` | INTEGER | primary key |
| `email_id` | TEXT | references `emails`; unique |
| `status` | TEXT | `task_status`, default `new` |
| `stop_reason` | TEXT | `stop_reason`; set only when `status` is `stopped` or `closed` |
| `created_at`, `updated_at` | TEXT | not null |

**`task_events`**: every status change, in order. Never document text.

| Column | Type | Rule |
|---|---|---|
| `id` | INTEGER | primary key |
| `task_id` | INTEGER | references `tasks` |
| `from_status`, `to_status` | TEXT | `task_status` (`from_status` null for creation) |
| `user_id` | INTEGER | references `users`; null when the agent or the system made the change |
| `at` | TEXT | not null |

**`runs`**: one agent run on a task. A failed task that runs again gets a new run.

| Column | Type | Rule |
|---|---|---|
| `id` | INTEGER | primary key |
| `task_id` | INTEGER | references `tasks` |
| `provider` | TEXT | `provider` |
| `model` | TEXT | null for `fake` |
| `prompt_version` | TEXT | not null |
| `started_at` | TEXT | not null |
| `ended_at` | TEXT | set exactly when `outcome` is set |
| `outcome` | TEXT | `run_outcome` |
| `fail_reason` | TEXT | `fail_reason`; set exactly when `outcome` is `failed` |
| `input_tokens`, `output_tokens`, `cached_tokens` | INTEGER | >= 0, default 0; sums of the run's steps |
| `cost_microusd` | INTEGER | >= 0, default 0 |

**`steps`**: each model call and tool call of a run (the trace).

| Column | Type | Rule |
|---|---|---|
| `id` | INTEGER | primary key |
| `run_id` | INTEGER | references `runs` |
| `seq` | INTEGER | >= 1; unique with `run_id` |
| `kind` | TEXT | `step_kind` |
| `tool_name` | TEXT | `tool_name`; set exactly when `kind` is `tool_call` |
| `reason` | TEXT | the model's short reason for the call |
| `arguments_json`, `result_json` | TEXT | valid JSON or null |
| `error` | TEXT | validation or tool error returned to the model |
| `input_tokens`, `output_tokens`, `cached_tokens` | INTEGER | >= 0, default 0 |
| `cost_microusd` | INTEGER | >= 0, default 0 |
| `started_at` | TEXT | not null |
| `duration_ms` | INTEGER | >= 0 |

### Approvals and their results

**`approvals`**: one per write tool call. Nothing is created in `reply_drafts` or `payment_entries` except by a decision on an approval.

| Column | Type | Rule |
|---|---|---|
| `id` | INTEGER | primary key |
| `task_id` | INTEGER | references `tasks` |
| `run_id` | INTEGER | references `runs` |
| `step_id` | INTEGER | references `steps`; unique |
| `kind` | TEXT | `approval_kind` |
| `status` | TEXT | `approval_status`, default `pending` |
| `proposed_json` | TEXT | the tool arguments, valid JSON |
| `final_json` | TEXT | the edited arguments; set exactly when `status` is `edited` |
| `reason` | TEXT | required when `status` is `rejected` (triggers from migration 0002) |
| `decided_by` | INTEGER | references `users` |
| `created_at` | TEXT | not null |
| `decided_at` | TEXT | null exactly when `status` is `pending` |

**`reply_drafts`**: drafts only. There is no column for a sent time, because nothing is sent.

| Column | Type | Rule |
|---|---|---|
| `id` | INTEGER | primary key |
| `approval_id` | INTEGER | references `approvals`; unique |
| `task_id` | INTEGER | references `tasks` |
| `to_address`, `subject`, `body` | TEXT | not null |
| `created_at` | TEXT | not null |

**`payment_entries`**: the payment queue. It leaves the app only as a CSV export.

| Column | Type | Rule |
|---|---|---|
| `id` | INTEGER | primary key |
| `approval_id` | INTEGER | references `approvals`; unique |
| `task_id` | INTEGER | references `tasks` |
| `vendor_id` | TEXT | references `vendors` |
| `invoice_number` | TEXT | unique with `vendor_id`, so one invoice is never queued twice |
| `amount_cents` | INTEGER | > 0 |
| `due_date` | TEXT | ISO date |
| `status` | TEXT | `payment_status`, default `queued` |
| `export_id` | INTEGER | references `exports`; set exactly when `status` is `exported` |
| `created_at` | TEXT | not null |

**`exports`**: each CSV export, kept for the export history.

| Column | Type | Rule |
|---|---|---|
| `id` | INTEGER | primary key |
| `created_by` | INTEGER | references `users` |
| `entry_count` | INTEGER | > 0 |
| `total_cents` | INTEGER | >= 0 |
| `content` | TEXT | the CSV file |
| `sha256` | TEXT | of `content` |
| `created_at` | TEXT | not null |

### Users

**`users`**: logins for the online demo.

| Column | Type | Rule |
|---|---|---|
| `id` | INTEGER | primary key |
| `username` | TEXT | unique |
| `password_hash` | TEXT | argon2 |
| `role` | TEXT | `user_role` |
| `created_at` | TEXT | not null |
| `disabled_at` | TEXT | null while the user can log in |

### Bookkeeping

**`schema_migrations`**: `version` INTEGER primary key, `name` TEXT, `applied_at` TEXT.

**`spend_archive`** (migration 0003): hosted spend of runs that a demo reset deleted, so that the spending limits still count it.

| Column | Type | Rule |
|---|---|---|
| `day` | TEXT | primary key, UTC date `YYYY-MM-DD` |
| `cost_microusd` | INTEGER | >= 0 |

Sessions have no table: they live in signed cookies (`TRD.md` section 10). Hosted spend so far is the sum of `steps.cost_microusd` of `anthropic` runs plus `spend_archive`.

## 3. JSON shapes

- `vendors.aliases_json`: `["Kestrel Supply", "..."]`.
- `steps.arguments_json`: the tool arguments as the model sent them. `steps.result_json`: what the tool returned.
- `approvals.proposed_json` and `final_json` for `draft_reply`: `{"to_address": str, "subject": str, "body": str}`.
- `approvals.proposed_json` and `final_json` for `propose_payment_entry`: `{"vendor_id": str, "invoice_number": str, "amount_cents": int, "due_date": "YYYY-MM-DD"}`.

## 4. State machine (enforced in code and covered by tests)

### Task

| From | To | Trigger |
|---|---|---|
| `new` | `running` | a run starts |
| `running` | `awaiting_approval` | the agent calls a write tool; an approval is created |
| `awaiting_approval` | `running` | a person decides the approval; the run resumes |
| `running` | `done` | the agent calls `finish_task` |
| `running` | `stopped` | the agent calls `flag_for_person`; `stop_reason` required |
| `running` | `failed` | a limit is reached or the provider fails; the run records `fail_reason` |
| `failed` | `running` | a person runs the task again; a new run starts |
| `stopped` | `closed` | a person closes the task |
| `failed` | `closed` | a person closes the task |

`done` and `closed` are final. A stopped task does not run again: the person handles the stop reason outside the agent and closes the task.

### Approval

| From | To | Trigger |
|---|---|---|
| `pending` | `approved` | a person approves; the proposed action is applied |
| `pending` | `edited` | a person edits and approves; the edited action is applied |
| `pending` | `rejected` | a person rejects; reason required; nothing is applied |

`approved`, `edited` and `rejected` are final.

A proposal is refused with `InvalidProposal` when its shape is wrong, when a payment names a vendor that is not on file, or when a payment entry for the same vendor and invoice is already queued. The same checks apply to an edited proposal. The message names fields and rules only, never values. Steps and approvals are only added while the run has not ended and its task is `running`.

### Payment entry

| From | To | Trigger |
|---|---|---|
| `queued` | `exported` | included in a CSV export; `export_id` set |

`exported` is final.

## 5. Queries the API needs

```sql
-- Task queue, newest first, optional status filter
SELECT t.*, e.from_name, e.subject FROM tasks t JOIN emails e ON e.id = t.email_id
WHERE (:status IS NULL OR t.status = :status) ORDER BY t.created_at DESC;

-- Duplicate lookup: past invoices and queued or exported payment entries for a vendor
SELECT invoice_number, total_cents FROM past_invoices WHERE vendor_id = :vendor_id
UNION ALL
SELECT invoice_number, amount_cents FROM payment_entries WHERE vendor_id = :vendor_id;

-- Hosted spend today (plus spend_archive rows with day >= today)
SELECT COALESCE(SUM(s.cost_microusd), 0) FROM steps s JOIN runs r ON r.id = s.run_id
WHERE r.provider = 'anthropic' AND s.started_at >= :today_utc;

-- Live-use approval, edit and reject rates
SELECT status, COUNT(*) FROM approvals WHERE status <> 'pending' GROUP BY status;
```

## 6. Migration rules

- Files in `citeflow/db/migrations/` are numbered and append-only (`0001_init.sql`, `0002_...`). Never edit an applied migration.
- `python -m citeflow.db migrate` applies pending migrations in order, each in one transaction, and records them in `schema_migrations`. Running it again changes nothing.
- A test applies every migration to an empty database and compares the `CHECK` lists with the enums in `citeflow/models.py` and with section 1 of this file.
- Demo data is not a migration. `python -m citeflow.db load-demo` loads `universe/demo.json` and renders its invoice PDFs; an email that is already loaded with the same content is skipped, and an email whose id is loaded with other content is refused.
