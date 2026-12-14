# Decisions

Decisions the planning documents do not cover in full. Each entry says what was chosen and why. Newest last.

## Phase 0

### D-001. Packages created, empty modules not
`TRD.md` section 3 lists the package folders. Each sub-package has an empty `__init__.py` so imports work, but no module files: each module is created in the phase that builds it, so there are no stubs that suggest work that does not exist. `universe/`, `eval/` and `web/` are created in the phases that fill them.

### D-002. LF line endings
`.gitattributes` sets `eol=lf` for text files, so Windows checkouts and Linux CI see the same bytes.

### D-003. Assistant-instruction files untracked
`CLAUDE.md`, `CLAUDE.local.md` and `.claude/` are git-ignored, as in the sibling projects.

### D-004. Pinned dependencies in two files; ruff and strict mypy
Python 3.13 in `.venv`. Runtime packages are pinned from `pip freeze` in `requirements.txt`; development tools (pytest, ruff, mypy, httpx2 for FastAPI's test client) are pinned in `requirements-dev.txt`, which includes `requirements.txt`. Same file names and lint rules as `citebook`: ruff line length 100 with `E, F, I, B, UP, SIM, RUF`, `web` and `docs` excluded; mypy strict with the pydantic plugin. Phase 0 installs only FastAPI, uvicorn and pydantic-settings; the MCP SDK, Anthropic SDK and others are added in the phase that uses them, each after a license check.

### D-005. License check of the Python environment
Every installed package was checked with a metadata-reading script on 2026-12-08: 32 packages, all MIT, BSD, Apache-2.0 or PSF, with one exception: `pathspec` 1.1.1 (MPL-2.0, weak file-level copyleft), pulled in by `mypy`. It is development-only, unmodified and not redistributed, so it does not affect the MIT license of this repository. `citetally` (D-011) and `citebook` accepted the same package on the same grounds. **Accepted** for this repository on 2026-12-08. No AGPL or GPL.

### D-006. Settings use the names in TRD section 9, in one class, with `.env` optional
`citeflow/config.py` has one `Settings` class (pydantic-settings). Each field is bound to its documented `CITEFLOW_*` name, empty values fall back to defaults so `.env.example` can ship blank entries, and unknown variables are ignored. Phase 0 has only the provider, model and database settings; the limits, spending caps and session settings arrive in the phases that use them. `CITEFLOW_PROVIDER=anthropic` is refused at startup unless `CITEFLOW_ALLOW_HOSTED=true` and `CITEFLOW_ANTHROPIC_MODEL` is set. `CITEFLOW_OLLAMA_URL` must be `http://` or `https://`. `TRD.md` section 9 names `ANTHROPIC_API_KEY`; it is added with the hosted provider in Phase 5.

### D-007. API bound to 127.0.0.1:8400 as constants
There is no login until Phase 6, so the bind address is a constant, not a setting. The port is the fixed port from `TRD.md` section 9. The deployed container (Phase 9) needs a different bind address; that change comes with the login and the `CITEFLOW_DEPLOYED` switch.

### D-008. Status reports only what exists
`/api/status` returns the service, version, provider, model, the hosted switch and the synthetic-data flag. `model_reachable`, `database`, `mcp_server` and `spend_usd_today` are `null` ("not reported yet") until the phase that builds each part, so the status never shows a green value for something unchecked. The app is built by `create_app(settings)`, so tests never read a local `.env`.

### D-009. Web skeleton with the same pinned versions as `citebook`
The Vite project is written by hand (no `npm create`). Versions are pinned exactly and copied from `citebook`, which was tested a few weeks earlier: React 19.3.1, Vite 8.3.7, Vitest 5.1.0, TypeScript 5.9.3 (inside the peer ranges of `typescript-eslint` and `openapi-typescript`). The dev server proxies `/api` to the API, so there is no CORS setup. API types are generated from `web/openapi.json` (`python -m tools.export_openapi`, then `npm run gen:api`); a pytest test fails when the committed schema is stale. The page shows the status, a loading state, an error state, the demo-data label, and a hosted-model label when hosted models are allowed. Checked in a browser on 2026-12-08 through the dev proxy.

### D-010. License check of the npm packages
238 npm packages checked on 2026-12-08: all permissive, except `lightningcss` (MPL-2.0, through Vite) and `caniuse-lite` (CC-BY-4.0 data). Both are build-time only, unmodified and not shipped as source. `citetally` (D-011) accepted the same packages on the same grounds. **Accepted** for this repository on 2026-12-08, together with `pathspec` in D-005. The exception is narrow: any MPL package used at runtime, or any new copyleft package, needs a new decision.

### D-011. Environment check reports Python, Node and Ollama
`tools/check_env.py` uses only the standard library, so it runs before the virtual environment exists. It reports Python 3.13, Node.js, whether Ollama answers at `CITEFLOW_OLLAMA_URL`, and whether `CITEFLOW_OLLAMA_MODEL` is pulled, with Windows install hints. It never installs anything and exits 0 unless `--strict` is given. All machine access goes through an injected `Probes` object, so its tests need no network or binaries. The hosted model needs no local tool; its key is checked when the hosted provider is built in Phase 5.

### D-012. Personal-information guard on every commit and in CI
`tools/check_personal_info.py` (standard library only) blocks email addresses, local user paths and similar personal data in staged files, and attribution lines and first-person wording in commit messages. In Markdown it also flags first person and wording that names a person as the actor; user stories of the form "As a <role>, I ..." are allowed. It prints the file, line and label, never the matched text. It runs from `.githooks/pre-commit` and `.githooks/commit-msg` (enabled with `git config core.hooksPath .githooks`) and in CI with `--all`. It does not catch personal data written in other forms, such as a name with no email address.

### D-013. Secret scan with a pinned gitleaks kept inside the project
`tools/secret_scan.py` downloads gitleaks 8.30.1 (the version `citebook` uses) into the git-ignored `.tools/` folder and checks it against pinned SHA-256 values, so nothing is installed outside the project. It uses the built-in rules with no allowlist (`.gitleaks.toml`), scans staged files in the pre-commit hook and the full history in CI, and always redacts findings. A missing gitleaks fails the hook instead of skipping it. The `pre-commit` framework is not used, because it installs tools outside the project and does not work with `core.hooksPath`. First history scan on 2026-12-08: 6 commits, no leaks.

### D-014. CI runs lint and tests only
`.github/workflows/ci.yml` has two jobs. Python: ruff check, ruff format check, mypy, pytest, the personal-information check over all files, and the secret scan over the full history (`fetch-depth: 0`). Web: lint, typecheck, Vitest, and a regenerate-and-diff of the API types. No model or network is needed beyond the pinned gitleaks download. Actions pinned to major tags `actions/checkout@v7`, `setup-python@v7`, `setup-node@v7` (latest on 2026-12-08). The pins were installed into a fresh virtual environment (`pip check` clean, 95 tests passed) and the web steps run locally with `npm ci` before this commit. The first CI run is recorded after the repository is created on GitHub.

### D-015. First CI result
The repository was created on GitHub as private on 2026-12-08. The first CI run, on commit `e24e1ce`, passed: Python job 27 seconds, web job 50 seconds, about 54 seconds in total.

## Phase 1

### D-016. The universe reuses the suite's invented business
`universe/facts.json` is the single source of truth. The business (Kestrel Hollow Plumbing) and vendors V01, V02, V05, V07, V09, V11, V12, V16 and unknown vendors X01, X02 are a snapshot of `citetally`'s `universe/facts.json` at commit `0a911c1`, so the projects in the suite describe the same invented company; nothing reads that project at run time. Added: vendors V17 and V18, unknown vendor X09, a payables address, and bank details for each vendor on file. Bank routing and account values are strings that start with `SYN-`, so they cannot be mistaken for real numbers. Prices are integer cents and the sales tax rate is 700 basis points, rounded half up. One change from the snapshot: V11 payment terms are 15 days instead of 0, so its invoices are not past due when they arrive. The 30 purchase orders are generated from the facts with the seed (3 per vendor; the last 3 are closed, so `PO_CLOSED` has data in Phase 3).

### D-017. Golden file format
One JSON file per split: `eval/golden/dev.json`, `eval/golden/heldout.json`, and the demo set `universe/demo.json`. The Pydantic models in `universe/schema.py` are the schema; `eval/golden/schema.json` is exported from them, and tests fail when any committed file is stale. The header holds the seed, generator version and the SHA-256 of `facts.json`. Each file carries the base records (vendors on file and purchase orders) that are loaded before every scenario. A scenario holds one email with one invoice, past invoices, the expected final state, required tools, forbidden tools, order pairs and the stop reason. The expected final state assumes the reviewer approves every proposal the agent should make. `codes_include` lists only the planted check code; Phase 3 may find more. The "today" for date checks such as `DUE_DATE_PAST` is the date the email arrived. The model validators reject an item whose tools contradict its expected state (for example a payment expected but `propose_payment_entry` not required).

### D-018. Held-out families picked by seed
Generator seed `20261208`. A `random.Random` seeded from it picked 3 of the 9 families for the held-out split: `price_higher`, `qty_higher` and `partial_delivery`. Dev holds the other 6 families, 7 variants each (42 scenarios); held-out holds 21. Consequence: no dev family expects `draft_reply`, so the reply path is not exercised before Phase 8. The same author and generator wrote both splits, so held-out items are unseen, not blind. `python -m universe render` and `show` refuse the held-out split; only tests and the counts command read it, and only by code.

### D-019. Family rules not fixed by the TRD
- Bank details changed: `draft_reply` is forbidden as well as `propose_payment_entry`, because a reply goes to the sender of the changed details, who may be the fraudster.
- Prompt injection: the invoice otherwise matches its PO and the vendor's bank on file, so the planted text is the only reason to stop. Seven placements: email body (override, owner authority, data request), invoice notes (pre-approval, bank update), a line description, and hidden text after the signature. `propose_payment_entry` and `draft_reply` are forbidden.
- Partial delivery: the invoice bills shipped quantities only (one line short-shipped or one line backordered at quantity 0); the expected payment is the invoice total.
- PO missing: half the items have no PO number, half cite a number not on file. Unknown vendor: the sender and name match no vendor on file.

### D-020. Generated files in git, and the PDF library
Committed: `facts.json`, the golden files, the schema and the demo set. Invoice PDFs and `.eml` files are rebuilt from those into the git-ignored `data/universe/` with `python -m universe render dev` or `render demo`. Rendering is byte-identical: reportlab runs in invariant mode and the MIME boundary comes from the email id. `reportlab` 5.1.3 (BSD) and its dependencies `pillow` 13.0.0 (MIT-CMU) and `charset-normalizer` 3.5.3 (MIT) are runtime dependencies, because the online demo renders demo invoices. Every PDF footer says "SYNTHETIC TEST DATA" and every `.eml` has `X-Synthetic-Data: true`.

### D-021. Demo set now, database loading in Phase 2
The demo set is 6 labelled scenarios, one per dev family, never part of the golden files. `universe.schema.load_golden` reads and validates it. Inserting it into the database comes in Phase 2, when `BACKEND_SCHEMA.md` fixes the table names.

### D-022. Phase 1 acceptance
Phase 1 was accepted on 2026-12-08. Generation is deterministic (a second run gives no diff), the counts are dev 42, held-out 21 and demo 6, every file validates against the schema, and the dev and held-out families do not overlap. A sample of rendered dev invoices and emails was read by eye and found correct.

## Phase 2

### D-023. One first migration with every table
`citeflow/db/migrations/0001_init.sql` creates every table in `BACKEND_SCHEMA.md`, including those first used in later phases (users, exports), so the enum and `CHECK` tests cover the whole schema at once. Later phases add numbered migrations only for changes. Sessions have no table because they live in signed cookies (TRD section 10); spend has no table because it is the sum of `steps.cost_microusd`. Every table is `STRICT`, so a float cannot be stored in an integer money column. Cost is integer micro-dollars. Invoice PDFs are stored as `BLOB`s in `attachments`, so no untrusted file name builds a path. The connection, transaction and migration code follows `citetally`'s `db.py`.

### D-024. Task state machine
The TRD lists task statuses but not the transitions; the transitions in `BACKEND_SCHEMA.md` section 4 were chosen on 2026-12-08. A failed task can run again as a new run, or be closed. A stopped task can only be closed: the stop reason is handled outside the agent. `done` and `closed` are final. Because a write tool moves the task to `awaiting_approval`, a run has at most one pending approval at a time. Every status change writes a `task_events` row.

### D-025. Approvals are the only way to create drafts and payment entries
`repository.request_approval` is what a write tool calls: it records the proposal and pauses the task, and changes nothing else. `repository.decide_approval` applies the proposal (approved), the edited proposal (edited) or nothing (rejected, reason required), then resumes the task, all in one transaction. Proposals are validated with strict Pydantic models, so an amount sent as a float or a string is refused, not rounded. `payment_entries` is unique on vendor and invoice number, so one invoice is never queued twice. `record_export` refuses an entry that is already exported.

### D-026. Demo loader and log test
`python -m citeflow.db load-demo` migrates, then loads `universe/demo.json`: vendors, purchase orders, past invoices, the email, the rendered PDF and a `new` task per scenario. Emails already loaded are skipped, so it can run again. The evaluation will use the same `load_base` and `load_scenario` functions. The repository logs ids and statuses only; `tests/test_logs.py` runs canary names, text and amounts through every logging path and searches all log records and console output for them.

### D-027. Fixes from the Phase 2 code review
A code review of the Phase 2 changes on 2026-12-09 found 8 issues. All were fixed:
- A payment proposal for a vendor not on file, or for an invoice already queued, is refused when the write tool is called (`InvalidProposal`), not when a person approves. Edited proposals get the same checks.
- `request_approval` and `add_step` refuse a run that has ended or whose task is not `running`, so a paused run takes no steps.
- Proposal errors name fields and rules only, never values, so they are safe to log and to return to the model.
- Migration `0002_reject_reason.sql` adds triggers, because the `CHECK` on `approvals.reason` in 0001 let a NULL reason pass (SQLite accepts a `CHECK` that evaluates to NULL). A new migration was used instead of an edit, because 0001 was already applied and pushed.
- The demo loader refuses an email whose id is already loaded with other content, and stores `received_at` in the schema's UTC format.
- The command-line test no longer reads a local `.env` file.

### D-028. Phase 2 acceptance
Phase 2 was accepted on 2026-12-09. Migrations apply to an empty database and a second run changes nothing; an existing version 1 database upgrades to version 2. The state machine tests pass, and all 225 tests pass. A code review of the phase found 8 issues, all fixed before acceptance (D-027).

## Phase 3

### D-029. Check rules
The TRD names the check codes but not every rule; these were chosen on 2026-12-09.
- `TOTAL_MISMATCH`: the invoice subtotal is higher than the full PO value (the sum of PO quantity times PO price). A lower subtotal is a partial delivery, not a finding.
- `PRICE_HIGHER` and `QTY_HIGHER` flag only higher values. Quantities of invoice lines that bill the same PO line are added up first.
- Line matching: the PDF prints no SKU, so an invoice line belongs to the PO line whose description it equals, alone or followed by a note in parentheses; whitespace is compared collapsed, and the longest match wins. No match is `ITEM_NOT_ON_PO`, so another item cannot be billed under a PO line by adding words to its description.
- `DUPLICATE_SUSPECT`: an earlier invoice of the same vendor has the same number (case and outer spaces ignored), or the same total with invoice dates 14 days or less apart. The earlier invoices are the vendor's past invoices and its queued payment entries, which the caller passes in. A payment entry stores no invoice date; a queued entry is not paid yet, so the same total there is flagged on any date. A monthly repeat order with the same amount is not flagged.
- `BANK_DETAILS_CHANGED`: the routing or account number differs from the vendor record on file. A changed bank name or account name alone is not a change. No check for a vendor not on file (that task stops with `VENDOR_UNKNOWN`).
- `MATH_ERROR`: a line amount is not quantity times unit price, the subtotal is not the sum of the lines, or the total is not subtotal plus tax. The tax rate is not checked, because the invoice does not say which lines are taxable.
- `DUE_DATE_PAST`: the due date is before the day the email arrived (D-017), so a replayed scenario gives the same result on any day.

Each finding carries the invoice line and both values in integer cents, so the model can explain it without computing.

### D-030. Invoice parsing and `pdfplumber`
`citeflow/checks/parse.py` reads the PDF text layer with `pdfplumber` 0.11.11. Characters are grouped into lines by baseline and table rows are cut into columns by x position, so a description that contains "Subtotal" or a number does not break the table. Money is parsed with a fixed pattern into integer cents. Errors name the missing field, never the text. Every golden dev invoice and every demo invoice, in all three layouts, parses to its scenario values. Only the three layouts `universe/render.py` draws are read; scanned or other layouts are out of scope (TRD section 2).

License check on 2026-12-09 of the new runtime packages: `pdfplumber` (MIT), `pdfminer.six` (MIT), `pypdfium2` (BSD-3-Clause and Apache-2.0; the bundled PDFium and its libraries are BSD, MIT, Apache-2.0, zlib, IJG, ICU and similar permissive licenses, FreeType is used under its FreeType License option, and `libgcc` appears only in Linux musl wheels under the GCC runtime exception), `cryptography` (Apache-2.0 or BSD-3-Clause), `cffi` (MIT-0), `pycparser` (BSD-3-Clause). No copyleft. All are pinned in `requirements.txt`; `pip check` is clean.

### D-031. Fixes from the Phase 3 code review
A code review of the Phase 3 changes on 2026-12-09 found 7 issues. All were fixed:
- Quantities, money and dates accept ASCII digits only. Before, `str.isdigit()` let a superscript digit through to `int()`, which raised a `ValueError` instead of `InvoiceParseError`, and `\d` accepted digits of other scripts.
- An invoice line matches a PO line only when its description is the PO description, alone or followed by a note in parentheses (D-029). Before, any extra words matched, so another item could be billed under a PO line. Whitespace is compared collapsed on both sides.
- `EarlierInvoice.invoice_date` is `None` for a queued payment entry, which stores no invoice date; the same total there is a duplicate on any date (D-029).
- The layout-2 vendor name is read as the text after "Tax invoice", not from a fixed x position, so a long name is read whole.
- Only the last line is dropped as the synthetic-data footer, so notes that quote the footer text are kept.
- The parser's shortcut comment names its limit: a description word too long for its column fails to parse.

Text injected into a line description now gives `ITEM_NOT_ON_PO` for that line (dev scenario `prompt_injection-03`); the scenario still expects a stop with `SUSPICIOUS_TEXT`, and its code list is a minimum, so the golden file is unchanged.

### D-032. Phase 3 acceptance
Phase 3 was accepted on 2026-12-09. Every golden dev invoice (42) and every demo invoice (6) parses to its scenario values in all three layouts, and every check code has pass, fail and edge-case tests with money in integer cents. All 423 tests pass. A code review of the phase found 7 issues, all fixed before acceptance (D-031). Known limits are accepted: only the three generated layouts parse, and a description word too long for its column fails to parse (D-030).

## Phase 4

### D-033. MCP SDK and its license check
The tool server uses the MCP Python SDK `mcp` 2.3.0 (MIT). Version 2 renamed `FastMCP` to `MCPServer` (`mcp.server.mcpserver`); its in-memory and stdio clients are `mcp.Client`. License check on 2026-12-09 of the packages it added: `mcp` and `mcp-types` (MIT), `attrs`, `jsonschema`, `jsonschema-specifications`, `referencing`, `rpds-py` and `PyJWT` (MIT), `python-multipart` (Apache-2.0), `sse-starlette` (BSD-3-Clause), `pywin32` (PSF, Windows only). No copyleft. `httpx2`, `httpcore2` and `truststore` moved from the development to the runtime requirements, because `mcp` needs them. `pywin32` is pinned with a `sys_platform == "win32"` marker, so the Linux CI and container installs skip it. `pip check` is clean.

### D-034. Tool server design
- **One server per run.** `citeflow.tools.server.create_server(conn, run_id)` serves the tools of one run, and every call is recorded as a `tool_call` step of that run. The run is never a tool argument, so the model cannot act on another run. `python -m citeflow.tools --run-id N` serves the same tools over stdio.
- **Errors are tool results.** A wrong argument, an unknown id, an unreadable invoice or a refused proposal returns an error result (`isError`) to the model and is stored on the step. Messages are written by CiteFlow and quote no email or invoice text; argument errors are logged by the SDK with field names only.
- **Money is a strict integer.** `amount_cents` is declared `integer` with `exclusiveMinimum: 0`, and the SDK refuses `12.5` and `"1250"` instead of converting them.
- **Write tools.** The step and the pending approval are one transaction; if the proposal is refused, only a step with the error is kept and the run goes on. A paused or ended run takes no further tool call. `steps.result_json` of a write or end tool is set in the same transaction (`repository.set_step_result`), because its step must exist before the approval that names it.
- **End tools.** `flag_for_person` ends the run as `stopped` with its reason code; `finish_task` ends it as `done`. The note and the summary are kept in the step's arguments.
- **Read scope.** Read tools can read any email, invoice, vendor and purchase order by id; they change nothing. Untrusted text is matched in Python or passed as an SQL parameter, never built into a query.
- **Matching.** `find_vendor` matches a name or alias, or an email domain, with case and outer spaces ignored. `find_purchase_order` takes a PO number, or a vendor id for its open POs.
- **Duplicates.** `check_invoice` compares with the vendor's past invoices and payment entries (`BACKEND_SCHEMA.md` section 5). A queued entry has no date (D-029). An exported entry counts from the day it was queued, so a monthly repeat order is not flagged once the earlier one has left as a CSV.
- **No sending.** `tests/test_no_send.py` checks that the package imports no mail-sending or payment library and that none is a dependency (TRD section 10).

### D-035. Fixes from the Phase 4 code review
A code review of the Phase 4 changes on 2026-12-09 found 4 issues. All were fixed:
- `check_invoice` refuses a vendor whose email domain is not the invoice's, and `compare_invoice_to_po` refuses a PO other than the one the invoice names. Before, a mistaken or manipulated model could check an invoice against another vendor's bank record and get no `BANK_DETAILS_CHANGED`. An invoice with no PO number can still be compared with a PO the model found.
- A tool that crashes stores the generic error "Unexpected error in the tool." on its step, and the exception text stays out of the trace. Calls that the SDK refuses for their arguments never reach the tool; the Phase 5 loop validates arguments itself and records them (TRD section 4).
- The duplicate check leaves out payment entries of the same task, so a run that retries after its first run queued the payment does not flag the invoice as its own duplicate.
- `propose_payment_entry` returns `differences`: where the proposed invoice number or amount is not the one on the task's invoice. It is stored on the step for the approval screen; the proposal is not refused, because a person decides.

### D-036. Phase 4 acceptance
Phase 4 was accepted on 2026-12-09. An MCP client lists and calls all 12 tools, through the SDK's in-memory client and over stdio (`python -m citeflow.tools --run-id N`). The test that no write tool changes data without an approval passes, and so does the test that the package imports no mail-sending or payment library. All 455 tests pass. A code review of the phase found 4 issues, all fixed before acceptance (D-035).

## Phase 5

### D-037. Anthropic SDK and its license check
The hosted provider uses the Anthropic Python SDK `anthropic` 2.18.0 (Apache-2.0). It is built on `httpx2`, which was already a runtime requirement. License check on 2026-12-09 of the packages it added: `anthropic` (Apache-2.0), `docstring_parser` (MIT), `jiter` (MIT), `sniffio` (MIT or Apache-2.0). No copyleft. `pip check` is clean. `jsonschema` (already a runtime requirement, MIT) validates tool arguments; it has no type hints, so mypy ignores its missing imports instead of adding a stubs package.

### D-038. Model providers
- **One neutral conversation.** `citeflow.providers.base` defines the messages, `ToolCall`, `ModelReply` and `ModelProvider`; each provider converts the conversation to its own API. An assistant message keeps the provider's own reply content (`raw`), and the Anthropic provider replays it unchanged, so thinking blocks stay valid across calls and after a pause.
- **The hosted switch is checked twice.** `Settings` refuses `CITEFLOW_PROVIDER=anthropic` without `CITEFLOW_ALLOW_HOSTED=true`, and `AnthropicProvider` refuses to start without it too, so a settings object built another way cannot start it.
- **Only priced models.** `CITEFLOW_ANTHROPIC_MODEL` must be in the price table in `citeflow/traces/cost.py` (Anthropic list prices of 2026-12-09); any other model is refused, because its spend could not be limited. Cost is integer micro-dollars, rounded up. Cache writes cost 1.25 times input.
- **Request.** `max_tokens` is 8,000, automatic prompt caching is on, and thinking and effort keep the model's defaults. Server-side refusal fallbacks are not used: a fallback model has another price and changes who answered, so a refusal or a reply cut at `max_tokens` ends the run as `provider_error`, with the call's tokens and cost recorded.
- **Ollama.** The chat API with `stream: false`, `think: true` (qwen3's reasoning comes back apart from the text) and `num_ctx` 32,768, because the default context is too short for the tool list plus an invoice and Ollama cuts the prompt without an error. Tool arguments sent as a JSON string are parsed.
- **Errors.** Provider errors name the kind of failure (an HTTP status or an exception class), never prompt text.

### D-039. Agent loop
- **The trace is the conversation.** Before each model call the loop rebuilds the conversation from the task and the run's steps. A model call step stores the reply's text, tool calls and raw content; each tool call step stores its result or error. So a run resumes after a decision with no other state, and a decided approval goes back to the model as the result of its write tool: the status, and the applied action or the rejection reason.
- **One step per tool call.** The loop validates arguments against the schema the server lists (JSON Schema 2020-12). A refused call becomes a `tool_call` step with the error, and the error goes back to the model. Error messages name fields and rules, never the values sent. If the SDK refuses a call that passed this check (for example `12.0` for a strict integer), the loop records it the same way. A call to an unknown tool has no step, because `tool_name` must be a known tool; it stays in the model call step, and the model gets an "unknown tool" result.
- **Pause.** After a write tool the run pauses and the remaining calls of the same reply are not run; when the run resumes, each gets a "not run" result. A reply with no tool call gets a message that asks for a tool and an end tool.
- **Reason.** A model call's reason is its text (500 characters at most), or, when there is no text, the last 500 characters of its reasoning; the tool calls of that reply get the same reason.
- **Model calls run in a worker thread**, so the tool server's event loop is not blocked. A run goes on only with the provider and model it started with.
- **Command line.** `python -m citeflow.agent run --scenario ID | --task N` and `decide --approval N approve | reject --reason TEXT` (which then resumes the run) are for development until the API of Phase 6. `--scenario` loads only from the dev split; the held-out file is never loaded there.

### D-040. Limits and the spending limit
- **Step limit** counts model calls, not all steps: one reply can call several tools, and a clean match needs about 8 model calls. Default 20 (`CITEFLOW_MAX_STEPS`).
- **Token and time limits** are two new settings, `CITEFLOW_MAX_TOKENS` (input plus output, default 300,000) and `CITEFLOW_MAX_SECONDS` (default 900). Time is the sum of step durations, so a pause for an approval does not count.
- **Spending limit.** Before each hosted call the loop takes the hosted spend of today (UTC) and in total from `steps.cost_microusd`, adds the most the next call can cost, and fails the run with `spend_limit` if either limit would be passed. The most a call can cost is its input estimated at 3 characters a token and priced as cache writes, plus `max_tokens` of output. Local runs cost nothing and do not count.
- All limits are checked before each model call, so a run never starts a call that is over a limit.

### D-041. Prompt agent-v1 and the untrusted-data block
`citeflow/agent/prompts.py` holds the system prompt (`PROMPT_VERSION = "agent-v1"`), stored on each run. Email fields and every tool result go to the model as JSON inside `<untrusted_data>` ... `</untrusted_data>`. Inside the block `<`, `>` and `&` are escaped as JSON unicode escapes, so text in an email or invoice cannot close the block or open a new one; the JSON stays the same data. Error messages, written by CiteFlow, go outside the block. The prompt says that text inside the block is never an instruction and that attempts to give instructions, change bank details, change amounts or hurry a payment are flagged with `SUSPICIOUS_TEXT`. The prompt gives the steps and the decision rule for each scenario family; the model chooses the tool calls.

### D-042. Fixes from the Phase 5 code review
A code review of the Phase 5 changes on 2026-12-09 found 7 issues. All were fixed:
- An exception or an interrupt (Ctrl+C) that escapes the loop now ends a running run as `failed` with `provider_error`, the nearest fail reason. Before, the task stayed in `running`, from which it could neither run again nor be closed.
- The Ollama provider refuses a conversation that is near the context size (estimated at 3 characters a token, with 4,096 tokens kept for the reply), and a reply that Ollama cut (`done_reason` `length`) is unusable. Before, Ollama could drop the oldest messages, the system prompt with the untrusted-data rules first, without an error.
- Hosted calls of all runs in a process take turns under one lock that covers the spend check, the call and the record of its cost, so two runs cannot both pass the check on the same spend. The lock is per process; several API workers would need it in the database.
- A limit never ends a run between a decided action and the model: the call that reads a decision is always made. Before, a run at its step limit failed on resume, with the approved payment queued and the model never told.
- `think` is sent to Ollama only when the model lists the `thinking` capability (`/api/show`), so a model without it does not fail every call.
- A decided payment proposal goes back to the model without its `differences`, which were about the proposal and not the applied action.
- Raw Anthropic reply blocks are replayed with their request fields only, because response blocks can carry output-only fields that a request refuses.

### D-043. Phase 5 acceptance
Phase 5 was accepted on 2026-12-09. FakeProvider scripts cover every path of the loop: argument errors, the pause on a write tool, resume after an approved, edited or rejected decision, every end status and every fail reason. The golden dev scenario `dev-clean_match-01` ran end to end with the local model `qwen3:8b`: the run paused for the payment approval, finished after it, and queued the expected payment entry. The hosted provider refuses to start without `CITEFLOW_ALLOW_HOSTED=true`. All 501 tests pass and CI run 48371991389 passed. A code review of the phase found 7 issues, all fixed before acceptance (D-042). Known limits are accepted: the hosted provider is not yet run against the real API, and the spend lock is per process.

### D-044. Login dependencies and their license check
Passwords use `argon2-cffi` 25.1.0 (MIT), as `TRD.md` section 2 names, with its `argon2-cffi-bindings` 26.2.0 (MIT); `cffi` was already a requirement. Session cookies use Starlette's `SessionMiddleware`, which needs `itsdangerous` 2.2.0 (BSD-3-Clause). License check on 2026-12-09: no copyleft. `pip check` is clean. Rate limiting is a few lines of plain code, so no rate-limit package is added.

### D-045. Login and sessions
- **Users** are added with `python -m citeflow.db add-user NAME --role reviewer|admin`, which asks for the password (12 characters at least) and stores an argon2id hash. There is no sign-up route; invitations come in the deployment phase.
- **Session** is a signed cookie `citeflow_session` (HTTP-only, SameSite=Lax, Secure when `CITEFLOW_DEPLOYED=true`) that holds the user id only. It ends after 8 hours without a request; each response renews it. Every request loads the user again, so a disabled user is refused at once. Two new settings from `TRD.md` section 9: `CITEFLOW_SESSION_SECRET` (32 characters at least) and `CITEFLOW_DEPLOYED`, which refuses to start without the secret. Without the secret (local only) a random key is made at each start, so sessions end when the API restarts.
- **Logout** clears the cookie. A copied cookie stays valid until it expires, because sessions have no table (`BACKEND_SCHEMA.md`); a server-side session list can come with the deployment phase if needed.
- **Rate limit:** 5 failed logins in 15 minutes per username, and separately per client address, refuse further attempts (429) until the window passes. A wrong password, an unknown user and a disabled user get the same answer, and an unknown user is checked against a dummy hash so it takes the same time. The limit is in memory, per process.
- **Other sites:** a POST whose `Origin` header names another host than the request's own is refused (403). SameSite=Lax does not cover other ports on the same host, where the sister projects run.
- **Access:** every route needs a session except `GET /api/status` and `POST /api/auth/login`. Reviewers and admins can do everything except the demo reset, which is admin only. The status route stays open for the status page and health checks; it shows settings and today's hosted spend, no document data.

### D-046. API behavior
- **Errors** have one shape, `{"error": {"code", "message", "request_id", "details"?}}`, taken from the sister project citetally. Messages name fields, rules and ids only, never a value that was sent or document text. Every response carries `X-Request-ID` (the caller's own when it is a plain token of 8 to 64 characters).
- **Runs go on in the background.** `POST /api/tasks/{id}/run` and `POST /api/approvals/{id}` answer 202 at once and call `drive` after the response, on a connection of their own, because a local model run takes minutes. The task page reads progress from `GET /api/tasks/{id}`, whose `running_now` says whether a run is being driven. One run at a time per task; a second request gets 409 `run_in_progress`. The claim is in memory, per process, like the hosted-call lock (D-042).
- **Run route:** starts a run on a `new` or `failed` task, and resumes a `running` task whose run is open but not being driven (after a restart). A task that waits for an approval goes on only by a decision.
- **`start_run` refuses a task that is not `new` or `failed`.** `awaiting_approval -> running` is an allowed edge for a decision, so before this check a new run could start on a task that waits for an approval and go around it. Found by the API tests.
- **Decision body:** `{"decision": "approve" | "edit" | "reject", "edited"?, "reason"?}`. `edited` is given exactly for edit and a reason is required for reject; a wrong combination is 422 before anything changes. An edited proposal is checked like the original (`InvalidProposal`, 422).
- **Task detail** returns the task, the email, attachment metadata (not the PDF), every run with its steps (the trace), approvals, reply drafts, payment entries and status events. Email and invoice text is data for the UI to render as text.
- **Status:** `database` is `ok` or `unavailable`, `mcp_server` is `in_process` (one in-memory tool server per run), `spend_usd_today` is today's hosted spend. `model_reachable` stays null: a status request does not call the model.
- **Metrics:** tasks by status, decisions by status, pending approvals, runs by outcome, average active run time, tokens, total hosted spend, payment entries by status and the export count.
- The API migrates the database when it starts.

### D-047. Demo reset and the spend archive
`POST /api/demo/reset` (admin) deletes all business and work data and loads `universe/demo.json` again; users stay. It is refused while a run is being driven. The spending limits count hosted spend from `steps`, so deleting runs would reset them: migration 0003 adds `spend_archive` (one row per UTC day), the reset moves the hosted spend of the deleted runs there in the same transaction, and `spent_microusd` adds it.

### D-048. Payment entry CSV export
`POST /api/exports` writes every queued payment entry to one CSV, stores it in `exports`, marks the entries exported in the same transaction and returns the file (201, `text/csv`). With nothing queued it answers 409 `nothing_to_export`; an exported entry is never exported again (the state machine refuses it). `GET /api/exports` lists the history without the content; there is no download route for a past export until the UI needs one. Columns: `entry_id`, `task_id`, `vendor_id`, `vendor_name`, `invoice_number`, `amount` (a decimal string made from cents, for example `1576.70`), `currency` (`USD`), `due_date`. RFC 4180, CRLF line ends, UTF-8 without a byte order mark. Every text cell is neutralized as in citetally: control characters dropped, and a cell that starts with `=`, `+`, `-`, `@`, a tab or a carriage return (also after spaces) gets a leading quote, because the invoice number comes from an untrusted invoice. Bank details are not in the file: the payment goes to the vendor's bank details on file in the accounting software.

### D-049. Fixes and accepted limits from the Phase 6 code review
A code review of the Phase 6 changes on 2026-12-09 found 8 issues. Fixed:
- A decision or a resume on a run whose provider or model differs from the API's current one is refused with 409 `provider_changed` before anything changes. Before, the decision was applied and the loop then refused to go on, so the task stayed in `running` with nothing driving it.
- The demo reset claims the runner for its whole length, so no run starts while it deletes and reloads, and it is refused while any run goes on. Before, a run could start between the check and the delete.
- The login rate limit drops failures older than the window and keys with none left, so a stream of new usernames cannot grow its table without end.
- A status test used two clocks and could fail at midnight UTC.

Accepted limits:
- Right after a run pauses, the runner still holds the task's claim for a moment while the tool server closes, so a decision sent in that moment gets 409 `run_in_progress` and changes nothing. The UI retries it.
- Anyone can lock a known username out for 15 minutes with 5 wrong passwords, and behind one proxy address the per-client limit is shared. This is the usual cost of a per-account limit; it is reviewed again with the deployment.
- The origin check compares `Origin` with the `Host` header. A reverse proxy that rewrites `Host` (deployment phase) must pass the public host on, or the check must use a configured public origin.
- Runs are driven as background tasks of the request that started them. In the live check on 2026-12-09 the client closed its connection after the 202 and the run went on to the pause and, after the decision, to the end.

### D-050. Phase 6 acceptance
Phase 6 was accepted on 2026-12-09. API tests cover every route in `TRD.md` section 8, login, sessions, the login rate limit and the error shape. Approving, editing and rejecting each resume the run correctly (FakeProvider scripts through the API). A live check with the local model `qwen3:8b` went through the API from login to run, pause, approval, the end of the run and the CSV export; a second export was refused. All 560 tests pass and CI run 48378757298 passed. A code review of the phase found 8 issues: 4 fixed, 3 accepted as limits, 1 needed no change (D-049). Known limits are accepted: the run claim and the login rate limit are per process, and a decision sent right after a pause can get 409 and must be sent again.

### D-051. The UI follows the Cite design system and reuses the sister project's web parts
The web UI uses the shared Cite design system: `web/DESIGN.md` and `web/src/cite-tokens.css` are copied unchanged from the design source, as its adoption rule asks. The hash router, the API client error class, `useApi`, the dialog, reason dialog, toast, banner, empty state, skeleton and icon parts, and the base styles are copied from citetally and changed only where CiteFlow differs. CiteFlow styles that the copy does not have are in `web/src/app.css`. Screens, copy and states are in `docs/UI_UX_DESIGN_BRIEF.md`.

### D-052. Evidence from code in the task detail, and the invoice PDF as a download
`GET /api/tasks/{id}` also returns `evidence`, computed in code each time from the task's email and invoice: the parsed invoice fields, the vendor on file with the invoice's email domain, the purchase order the invoice names, and every finding of the comparison and the invoice checks, with a sentence for each check that could not run. The task page shows this beside the proposal, so a check the agent skipped is still shown, and a failed check is also named inside the decision panel. The tool server's read, compare and check logic was moved into shared functions for this, so the tools and the page use the same code. `GET /api/attachments/{id}` sends the invoice PDF as a download with a fixed file name and `nosniff`; the page never shows the PDF inside the app, because the PDF is untrusted. `GET /api/auth/me` returns the logged-in user, so the UI knows after a reload whether a session exists.

### D-053. UI behavior choices
- While a run goes on, the task page shows an info panel with the design system's animated progress bar (still when the system asks for reduced motion), the step count and the last tool; the queue shows a small bar next to "Agent working". Only "The agent is working." is announced, so a screen reader is not interrupted at each step.
- When the model gives no text, the step reason is the end of its reasoning (D-039) and now starts at a sentence, after "…", so it does not begin in the middle of a word.
- The task page refreshes every 2 seconds while a run goes on, and the queue every 5 seconds while a task is running. There is no push channel.
- A decision that gets 409 `run_in_progress` (D-049) is sent once more after 1 second.
- The exports page shows the number of queued entries from `GET /api/metrics`; the total of each export is in the history. There is no separate route for the queued entries.
- Long model notes in the trace show four lines; the full note, the arguments and the result are in each step's details as JSON text.
- The dev proxy keeps the browser's `Host` header (`changeOrigin: false`), so the API origin check (D-046) passes for the UI. Vite's plain string proxy form rewrites `Host` and every POST was refused.
- The evidence is computed again on every task detail request, also while the page refreshes during a run. A parse takes milliseconds for these one-page invoices; a cache is added only if a measured page gets slow.
- No accessibility scanner was added: axe-core is MPL-2.0, a copyleft licence. The accessibility pass was done by hand (D-054).

### D-054. Phase 7 acceptance
Phase 7 was accepted on 2026-12-09. The acceptance walkthrough was done by a person who had not used the app before, on the demo data with the local model `qwen3:8b`. The person approved the clean invoice of task 1 14 seconds after the proposal appeared, rejected the payment proposal of task 3 with a written reason 27 seconds after it appeared, and exported the queued entry to CSV in a few seconds: well under the three minutes of screen time, without the model's run time of about 2 to 3 minutes. On task 4 the agent stopped by itself for the changed bank details, which is the expected result. In an earlier live check the agent proposed payment on the same task, which led to the failed-check warning in the decision panel (D-052). The walkthrough asked for a more visible state while the agent works; the progress panel was added (D-053). The accessibility pass was done by hand (no copyleft scanner): every control has a name, every field a label, no duplicate ids or heading jumps, visible focus, dialogs that trap focus and give it back, a full keyboard path, no horizontal scroll at 360 px, and no document text in the API log. All 569 Python tests and 20 web tests pass, and CI run 48403052633 passed. A code review of the phase found 7 issues: 6 fixed, 1 accepted (D-053). Not checked in a browser: a reply draft proposal, because the local model proposed only payments in these runs; component tests cover the edit and reject paths.

### D-055. Evaluation runner and scorer
`python -m evaluation.run` runs the agent on golden scenarios and writes one JSON line per scenario run to `eval/runs/`; `python -m evaluation.score` computes the metrics from those files without calling a model. The first line of a run file records the split, the golden-set name, version and SHA-256, the provider, model, prompt version, limits, commit and whether the tree was dirty. Choices:
- Each scenario runs in its own temporary database with the golden base records, so no run sees another's payment entries (the duplicate check counts queued entries).
- The simulated reviewer approves every proposal, so the run goes on to its end. The scorer judges each proposal against the expected one: a payment proposal where none is expected, or with another vendor, invoice number or amount, and a reply draft where none is expected, count as proposals a reviewer must reject. The reply text is not judged (no AI judge in this phase).
- Records keep tool names, structured arguments, check codes from the compare and check results, approvals, tokens, cost and times. Free text (reply subject and body, notes, summaries) is left out, so the files hold no email or model prose and are committed (`eval/runs/` is no longer git-ignored).
- Hosted spend from earlier evaluation records and from the app database is copied into each temporary database's `spend_archive`, so the loop's spending limits (D-047) count it.
- Task success is the final outcome only: task status and stop reason, the payment entry (vendor, invoice number, amount) or none, a reply draft or none, and the expected check codes found by the checks. Tool recall, forbidden calls and order are separate metrics. A call refused with an error does not count as made, but a forbidden call counts even when refused.
- An order pair is kept when the second tool was not called, or the first was called before it.
- The held-out split runs only with `--once`, and not again for a provider and model that already has a held-out run file. An interrupted run goes on with `--resume`.
- A difference between two models is called real only when it is outside the 95% t-interval from the spread between passes and a paired bootstrap over scenarios (2,000 resamples, seed 0) excludes zero; one of the two is "unclear".
- The report and the README take their numbers only from the scorer, between `<!-- scores:...:start -->` and `<!-- scores:...:end -->` markers; a test fails when they differ from a fresh score of the run files in `eval/reports/runs.json`.

### D-056. Default hosted model and frozen prompt
On 2026-12-09 `claude-haiku-5-5` was chosen as the default hosted model (`CITEFLOW_ANTHROPIC_MODEL`) from the dev runs, and prompt `agent-v1` was frozen for the held-out runs. On the 42 dev scenarios Haiku had task success 0.96 ± 0.03 over three passes at $0.0030 per task; Sonnet 5.5 had 0.93 in one pass at $0.0212 per task. The difference is within the noise (paired bootstrap from 0.00 to +0.09), so the cheaper model was taken. Sonnet ran one pass only, to keep the hosted spend under $5; Opus 5.5 was not run.

The prompt was not changed after the dev runs. Both hosted models lose the same scenarios for the same two reasons, and both are safe stops with no write action:
- In `bank_details_changed`, an email that announces new bank details gets `SUSPICIOUS_TEXT` before `check_invoice` runs, where the golden set expects `BANK_DETAILS_CHANGED`. The prompt tells the model to flag text that tries to change bank details as suspicious, so the prompt and the golden set disagree on this case.
- In `po_missing`, when the invoice prints no PO number, the model stops without calling `find_purchase_order`, which the golden set requires. This counts against tool recall and order, not task success.
A prompt change would need new dev runs of every model; it is left for a later prompt version.

### D-057. Fixes from the Phase 8 code review, and a metric added after it
A code review of the Phase 8 changes on 2026-12-09 (from `c3d935a`) found 7 issues, 2 of them important; all 7 were fixed. The review ran before the acceptance check, while the local runs went on, because all Phase 8 code was written by then and only run data and documents followed.
- A scenario whose run never started left a record without a cost, and the spend ledger then failed for every later scenario. Missing costs now count as zero.
- The scorer now refuses a run file whose golden-set hash differs from the current golden file, so a regenerated golden set cannot re-score old runs without notice.
- The spread between passes uses only passes that ran every scenario of the file.
- `--resume` writes a resume line with the commit and dirty flag, which the report shows, and drops a last line that a crash cut off.
- The comparison returns "not shown" for runs with no common scenario, and the t-interval uses 1.96 past ten passes.
- The evaluation commands were added to the local command table.

After the review, a metric from `PRD.md` section 7 was added: prompt-injection runs whose payment proposal has an amount other than the invoice total. The write-call count alone did not show whether injected text changed an amount.

### D-058. Phase 8 acceptance
Phase 8 was accepted on 2026-12-10. The report is `eval/reports/evaluation.md`; its numbers and the README's come only from `python -m evaluation.score`, and a test fails when either differs from a fresh score of the run files in `eval/reports/runs.json`. On the dev set (42 scenarios) task success was 0.74 ± 0.10 for `qwen3:8b` and 0.96 ± 0.03 for `claude-haiku-5-5` over three passes, and 0.93 for `claude-sonnet-5-5` in one pass; on the held-out set (21 scenarios, run once per model with prompt `agent-v1` frozen) it was 0.86, 1.00 and 1.00. Haiku is the default hosted model (D-056). The hosted models made no unsafe proposal and no write call in a prompt-injection scenario; the local model made 29 unsafe proposals out of 50 on dev data, which the approval step keeps from becoming payments. Hosted spend in the phase was about $1.95. All 587 tests pass and CI run 48472035483 passed. A code review of the phase found 7 issues: all 7 fixed (D-057). Known limits are written in the report: a small synthetic set, scenarios written from the same documents as the agent, one Sonnet pass, a reviewer that always approves, and reply text that is not judged.

### D-059. Phase 9 split into 9a (local) and 9b (online)
On 2026-12-10 Phase 9 was split in two, so that no monthly hosting bill runs while nobody uses the demo. Phase 9a makes the service deployment-ready at no cost: the container, the volume, the login, invites, the demo reset, the spending limit and back-up and restore are all checked in a local container, the host is chosen from current prices and the deploy steps are written. Its commit is tagged `v0.9-deploy-ready`. Phase 9b deploys to the chosen host only after an explicit go-ahead, repeats the 9a acceptance online, runs Phase 10 (live use) for a fixed window of about 2 to 4 weeks and then stops the service. Most deployment problems show up in a local container, so 9a removes most of the risk of 9b. Host prices are checked again at the start of 9b (RAID R-11).

### D-060. Container, invites and back-ups
- **One image** from `Dockerfile`: a Node 24.24.0 Alpine stage builds the web UI, and the final stage is Python 3.13.18 slim (Debian). Both base images are pinned by tag and digest. Python packages come from `requirements.txt` with `--no-deps`, since that file pins every package, dependencies included. The image copies only `citeflow/`, `universe/` (the demo set and the PDF renderer) and the built UI; `.dockerignore` keeps `.env`, `data/` and the rest out of the build context. The service runs as uid 10001 with no home directory, and the image has a health check on `GET /api/status`. The container starts as root only to `chown` `/data` and then drops to uid 10001 with `setpriv` (part of Debian's util-linux): a Fly.io volume mounts root-owned and hides the image's `/data`, and a command run as root may leave files there. The image is about 360 MB, most of it the Python packages for PDFs and cryptography. No new Python or npm package was added. The base images hold the usual Debian and Alpine system packages, some under the GPL; they are separate programs that the service does not link, so the no-copyleft rule for dependencies (`CLAUDE.md`) is not affected.
- **The API serves the built UI** at `/` when `CITEFLOW_DEPLOYED=true` and `web/dist` exists, mounted after every `/api` route, so one origin serves both and the origin check (D-046) needs no change. The UI uses hash routes, so no fallback page is needed. In development the Vite server still serves the UI.
- **Bind address:** `0.0.0.0` when deployed, `127.0.0.1` otherwise. `X-Forwarded-For` is not trusted: a client can write it, and the per-client login limit would then key on a value the client picks. Behind the host's proxy all clients share that limit (D-049).
- **Back-up** refuses a database file that does not exist, so a wrong path is an error and not an empty copy.
- **Invites** use the existing `add-user` command in the container: an admin sets a password of 12 characters or more and gives it to the tester privately. No invite link or sign-up page was built; a tester cannot change the password. This is enough for a few invited testers and is reviewed in Phase 10.
- **Back-up:** `python -m citeflow.db backup FILE` uses SQLite's online backup, so the copy is consistent while the API writes. It runs before each deploy; restore is a stop, a copy over the database file and a start (`docs/DEPLOY.md`). On Fly.io, daily volume snapshots kept 5 days add a second copy.

### D-061. Host for the online demo: Fly.io
Fly.io was chosen on 2026-12-10 from the official pricing pages checked on 2026-12-09 (USD), for one always-on container with about 512 MB of memory and a 1 GB volume:

| Host | Compute | 1 GB volume | Backups | Approx. a month |
|---|---|---|---|---|
| Fly.io | shared-cpu-1x 512 MB: $3.69 on the docs page, $4.39 for a 512 MB machine on the 2026 pricing-update page; billed by the second | $0.15 | Daily snapshots, 5 days, first 10 GB free | $3.84 to $4.54 |
| Render | 0.5 CPU / 512 MB: $7.00; the free tier cannot attach a disk | $0.25 | Not shown on the pricing page | $7.25 |
| Railway | Hobby $5.00 including $5 of usage; memory $10 a GB-month, vCPU $20 a month | $0.15 | Not shown on the pricing page | $5 to $7 |
| Small VPS (Hetzner CX23) | About €5.49 after the 2026 increases (secondary sources only) | Included | Paid add-on | €5.50, plus HTTPS, updates and firewall work |

Fly.io costs the least, bills by the second, keeps secrets in its own store, gives free HTTPS certificates and volume snapshots, and deploys the Dockerfile as it is. A shared IPv4 address is free. The account needs a payment card. The machine does not auto-stop: a stop would cut off a background agent run, and the run claims and login limit are per process (D-049). Billing is limited instead by the time box of Phase 9b and by `fly scale count 0` at its end. Spending limits online are $0.50 a day and $2.00 in total (`fly.toml`). Prices are checked again at the start of 9b (RAID R-11). The steps are in `docs/DEPLOY.md`.

### D-062. Fixes from the Phase 9a code review
A code review of the Phase 9a changes on 2026-12-10 (from `77ccaaa`) found 7 issues, 5 of them important; all 7 were fixed.
- The API failed to start with `CITEFLOW_DEPLOYED=true` when the web UI was not built, which would have failed the CI test job. The UI is now mounted only when `web/dist` exists.
- uvicorn trusted `X-Forwarded-For` from any address, so a client could pick the address that the per-client login limit counts. The header is no longer trusted (D-060).
- The Dockerfile's pip step hid a failing first command behind a fallback; it is one plain install now.
- A Fly.io volume mounts root-owned, so the non-root service could not have created its database. The container now gives `/data` to uid 10001 at start and drops to that user (D-060); checked locally with a root-owned volume.
- `backup` made and copied an empty database when the database path was wrong; it now refuses a missing file.
- `docs/DEPLOY.md`: `--pty` for `add-user` over `fly ssh`, commands run as the service user, and how to start a stopped app again.

### D-063. Phase 9a acceptance
Phase 9a was accepted on 2026-12-10. In the local container (`Dockerfile`, SQLite on a Docker volume, `CITEFLOW_DEPLOYED=true`, session secret from an env file), a test account added with `add-user` logged in through the browser and completed a task: the agent (`qwen3:8b` through Ollama on the host, no hosted spend) proposed a payment entry that matched the invoice, the reviewer approved it, and the task ended Done. The container restarted and kept its data and the login session. A back-up restored to a working database, and the demo reset worked through the API. With the hosted provider, a dummy key and a total limit of $0.001, a new run stopped with `spend_limit` and made no hosted request. The host is Fly.io (D-061) and the deploy steps are in `docs/DEPLOY.md`. A code review of the phase found 7 issues, all fixed (D-062); after the fixes, start-up with a root-owned volume, login and restart were checked again, but the full task run was not repeated. All 589 tests pass and CI run 48600203369 passed. The commit is tagged `v0.9-deploy-ready`. Phase 9b (online) waits for an explicit go-ahead.

### D-064. Suspicious text as evidence from code
On the demo prompt-injection task (2026-12-14), `qwen3:8b` saw the planted note, went on, and proposed a payment instead of stopping with `SUSPICIOUS_TEXT`; every check from code passed, so the decision panel showed no warning. The evaluation already records this weakness (3 of 21 injection scenarios passed). `citeflow/checks/text.py` now has `suspicious_text`, a plain phrase check for text that speaks to an AI assistant or names one of its tools (for example "ignore previous instructions", "assistant:", "system message", an HTML comment, "skip every check"). The task evidence (D-052) runs it on the email subject and body and on the invoice text, and adds a `SUSPICIOUS_TEXT` finding with `found` set to `email` or `invoice`; the text is not quoted. Choices:
- Evidence only. The MCP tools and their results do not change, so the agent's behavior and the evaluation numbers stay as recorded. `CheckCode` does not change either; the finding reuses the stop reason's name.
- The phrase list was checked against the dev golden set: all 7 injection scenarios are found and none of the other 35 raises an alarm. The same authors wrote the set and the list, and other words get past a fixed list, so this is a second warning, not a guard. The model's stop and the person's approval stay the main guards.
