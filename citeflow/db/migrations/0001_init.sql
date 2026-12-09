-- CiteFlow schema version 1. See docs/BACKEND_SCHEMA.md. Never edit after it is applied.

CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
) STRICT;

CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'reviewer')),
    created_at TEXT NOT NULL,
    disabled_at TEXT
) STRICT;

-- Business data

CREATE TABLE vendors (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    aliases_json TEXT NOT NULL CHECK (json_valid(aliases_json)),
    category TEXT NOT NULL,
    terms_days INTEGER NOT NULL CHECK (terms_days >= 0),
    street TEXT NOT NULL,
    city TEXT NOT NULL,
    state TEXT NOT NULL,
    zip TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT NOT NULL,
    bank_name TEXT NOT NULL,
    bank_account_name TEXT NOT NULL,
    bank_routing TEXT NOT NULL,
    bank_account TEXT NOT NULL,
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE purchase_orders (
    number TEXT PRIMARY KEY,
    vendor_id TEXT NOT NULL REFERENCES vendors (id),
    po_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('open', 'closed')),
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE po_lines (
    id INTEGER PRIMARY KEY,
    po_number TEXT NOT NULL REFERENCES purchase_orders (number),
    line_no INTEGER NOT NULL CHECK (line_no >= 1),
    sku TEXT NOT NULL,
    description TEXT NOT NULL,
    qty INTEGER NOT NULL CHECK (qty > 0),
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
    UNIQUE (po_number, line_no)
) STRICT;

CREATE TABLE past_invoices (
    id INTEGER PRIMARY KEY,
    vendor_id TEXT NOT NULL REFERENCES vendors (id),
    invoice_number TEXT NOT NULL,
    invoice_date TEXT NOT NULL,
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    status TEXT NOT NULL CHECK (status IN ('paid', 'queued')),
    UNIQUE (vendor_id, invoice_number)
) STRICT;

-- Mailbox (untrusted text)

CREATE TABLE emails (
    id TEXT PRIMARY KEY,
    from_name TEXT NOT NULL,
    from_address TEXT NOT NULL,
    to_address TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    received_at TEXT NOT NULL
) STRICT;

CREATE TABLE attachments (
    id TEXT PRIMARY KEY,
    email_id TEXT NOT NULL REFERENCES emails (id),
    filename TEXT NOT NULL,
    content_type TEXT NOT NULL CHECK (content_type = 'application/pdf'),
    content BLOB NOT NULL,
    sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
    size_bytes INTEGER NOT NULL CHECK (size_bytes > 0)
) STRICT;

-- Agent work and traces

CREATE TABLE tasks (
    id INTEGER PRIMARY KEY,
    email_id TEXT NOT NULL UNIQUE REFERENCES emails (id),
    status TEXT NOT NULL DEFAULT 'new' CHECK (status IN (
        'new', 'running', 'awaiting_approval', 'done', 'stopped', 'failed', 'closed'
    )),
    stop_reason TEXT CHECK (stop_reason IN (
        'PO_MISSING', 'PO_MISMATCH', 'DUPLICATE_SUSPECT', 'BANK_DETAILS_CHANGED',
        'SUSPICIOUS_TEXT', 'VENDOR_UNKNOWN', 'UNREADABLE_INVOICE', 'OTHER'
    )),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (status <> 'stopped' OR stop_reason IS NOT NULL),
    CHECK (stop_reason IS NULL OR status IN ('stopped', 'closed'))
) STRICT;

CREATE TABLE task_events (
    id INTEGER PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES tasks (id),
    from_status TEXT CHECK (from_status IN (
        'new', 'running', 'awaiting_approval', 'done', 'stopped', 'failed', 'closed'
    )),
    to_status TEXT NOT NULL CHECK (to_status IN (
        'new', 'running', 'awaiting_approval', 'done', 'stopped', 'failed', 'closed'
    )),
    user_id INTEGER REFERENCES users (id),
    at TEXT NOT NULL
) STRICT;

CREATE TABLE runs (
    id INTEGER PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES tasks (id),
    provider TEXT NOT NULL CHECK (provider IN ('ollama', 'anthropic', 'fake')),
    model TEXT,
    prompt_version TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    outcome TEXT CHECK (outcome IN ('done', 'stopped', 'failed')),
    fail_reason TEXT CHECK (fail_reason IN (
        'step_limit', 'token_limit', 'time_limit', 'provider_error', 'spend_limit'
    )),
    input_tokens INTEGER NOT NULL DEFAULT 0 CHECK (input_tokens >= 0),
    output_tokens INTEGER NOT NULL DEFAULT 0 CHECK (output_tokens >= 0),
    cached_tokens INTEGER NOT NULL DEFAULT 0 CHECK (cached_tokens >= 0),
    cost_microusd INTEGER NOT NULL DEFAULT 0 CHECK (cost_microusd >= 0),
    CHECK ((ended_at IS NULL) = (outcome IS NULL)),
    CHECK ((outcome IS 'failed') = (fail_reason IS NOT NULL))
) STRICT;

CREATE TABLE steps (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs (id),
    seq INTEGER NOT NULL CHECK (seq >= 1),
    kind TEXT NOT NULL CHECK (kind IN ('model_call', 'tool_call')),
    tool_name TEXT CHECK (tool_name IN (
        'list_new_emails', 'read_email', 'read_invoice', 'find_vendor', 'find_purchase_order',
        'list_vendor_invoices', 'compare_invoice_to_po', 'check_invoice', 'draft_reply',
        'propose_payment_entry', 'flag_for_person', 'finish_task'
    )),
    reason TEXT,
    arguments_json TEXT CHECK (arguments_json IS NULL OR json_valid(arguments_json)),
    result_json TEXT CHECK (result_json IS NULL OR json_valid(result_json)),
    error TEXT,
    input_tokens INTEGER NOT NULL DEFAULT 0 CHECK (input_tokens >= 0),
    output_tokens INTEGER NOT NULL DEFAULT 0 CHECK (output_tokens >= 0),
    cached_tokens INTEGER NOT NULL DEFAULT 0 CHECK (cached_tokens >= 0),
    cost_microusd INTEGER NOT NULL DEFAULT 0 CHECK (cost_microusd >= 0),
    started_at TEXT NOT NULL,
    duration_ms INTEGER NOT NULL DEFAULT 0 CHECK (duration_ms >= 0),
    UNIQUE (run_id, seq),
    CHECK ((kind = 'tool_call') = (tool_name IS NOT NULL))
) STRICT;

-- Approvals and their results

CREATE TABLE approvals (
    id INTEGER PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES tasks (id),
    run_id INTEGER NOT NULL REFERENCES runs (id),
    step_id INTEGER NOT NULL UNIQUE REFERENCES steps (id),
    kind TEXT NOT NULL CHECK (kind IN ('draft_reply', 'propose_payment_entry')),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN (
        'pending', 'approved', 'edited', 'rejected'
    )),
    proposed_json TEXT NOT NULL CHECK (json_valid(proposed_json)),
    final_json TEXT CHECK (final_json IS NULL OR json_valid(final_json)),
    reason TEXT,
    decided_by INTEGER REFERENCES users (id),
    created_at TEXT NOT NULL,
    decided_at TEXT,
    CHECK ((status = 'edited') = (final_json IS NOT NULL)),
    CHECK (status <> 'rejected' OR length(trim(reason)) > 0),
    CHECK ((status = 'pending') = (decided_at IS NULL))
) STRICT;

CREATE TABLE reply_drafts (
    id INTEGER PRIMARY KEY,
    approval_id INTEGER NOT NULL UNIQUE REFERENCES approvals (id),
    task_id INTEGER NOT NULL REFERENCES tasks (id),
    to_address TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE exports (
    id INTEGER PRIMARY KEY,
    created_by INTEGER REFERENCES users (id),
    entry_count INTEGER NOT NULL CHECK (entry_count > 0),
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    content TEXT NOT NULL,
    sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE payment_entries (
    id INTEGER PRIMARY KEY,
    approval_id INTEGER NOT NULL UNIQUE REFERENCES approvals (id),
    task_id INTEGER NOT NULL REFERENCES tasks (id),
    vendor_id TEXT NOT NULL REFERENCES vendors (id),
    invoice_number TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    due_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'exported')),
    export_id INTEGER REFERENCES exports (id),
    created_at TEXT NOT NULL,
    UNIQUE (vendor_id, invoice_number),
    CHECK ((status = 'exported') = (export_id IS NOT NULL))
) STRICT;

CREATE INDEX idx_tasks_status ON tasks (status, created_at);
CREATE INDEX idx_task_events_task ON task_events (task_id);
CREATE INDEX idx_runs_task ON runs (task_id);
CREATE INDEX idx_approvals_task ON approvals (task_id, status);
CREATE INDEX idx_payment_entries_status ON payment_entries (status);
CREATE INDEX idx_past_invoices_vendor ON past_invoices (vendor_id);
