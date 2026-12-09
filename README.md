# CiteFlow

> **Work in progress.** This project is under construction and is not ready to use.

> **Demo data. All vendors, purchase orders, emails and invoices are invented.** Every name, email address, phone number and amount in this repository is synthetic. There is no real business data here.

CiteFlow is an accounts-payable agent for a small business. A supplier invoice arrives by email. The agent reads the email and the invoice, finds the vendor and the purchase order, has code compare the invoice with the purchase order, and then proposes a reply draft or a payment entry. Each step is recorded as a trace with its reason, tokens, time and cost. The tools are served over MCP.

**CiteFlow never pays, posts or sends anything automatically. A person approves every action that changes data; replies stay drafts and payment entries leave only as a CSV.**

## Status

Phases 0 to 6 (repository and tooling, synthetic business and golden scenarios, data layer, invoice parsing and checks, MCP tool server, agent loop and providers, API and approvals) are done. Phase 7 (the web UI: login, task queue, task page with the approval panel, exports and metrics) is built and waits for its acceptance check. See `docs/IMPLEMENTATION_PLAN.md`.

## Run it (Windows, PowerShell)

Needs Python 3.13, Node.js 20.19 or newer, and Ollama with `qwen3:8b` for the local model.

Set up once, from the repository root:

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm --prefix web ci
Copy-Item .env.example .env
git config core.hooksPath .githooks
.venv\Scripts\python.exe tools\secret_scan.py --fetch
```

Start the API (http://127.0.0.1:8400/api/status):

```powershell
.venv\Scripts\python.exe -m citeflow
```

Start the web app in a second terminal (http://127.0.0.1:5177):

```powershell
npm --prefix web run dev
```

Check the machine:

```powershell
.venv\Scripts\python.exe tools\check_env.py
```

Run the agent on one golden dev scenario with the local model (SYNTHETIC TEST DATA). The run stops at each proposed reply draft or payment entry until a person decides; nothing is paid or sent:

```powershell
.venv\Scripts\python.exe -m citeflow.agent run --scenario dev-clean_match-01
.venv\Scripts\python.exe -m citeflow.agent decide --approval 1 approve
```

The API (`docs/TRD.md` section 8) needs a login for every route except `/api/status`. Add one (the command asks for a password of at least 12 characters; `--role admin` can also reset the demo):

```powershell
.venv\Scripts\python.exe -m citeflow.db add-user reviewer1
```

Open http://127.0.0.1:5177 and log in. The task queue lists the demo tasks (`python -m citeflow.db load-demo`). On a task page, **Start the agent** runs it; when the agent proposes a payment entry or a reply draft, the page shows the proposal beside the checks from code, the invoice, the purchase order, the email and the agent trace, with **Queue payment**, **Edit** and **Reject**. The **Exports** page writes the queued payment entries to a CSV file. Every screen is labelled as demo data.

`POST /api/tasks/{id}/run` starts a run and `POST /api/approvals/{id}` approves, edits or rejects; the run then goes on in the background. `POST /api/exports` returns the queued payment entries as one CSV file.

`run --task N` runs a task that is already loaded (for example after `python -m citeflow.db load-demo`), and `decide ... reject --reason TEXT` rejects. The tools of one run are also served over stdio with `.venv\Scripts\python.exe -m citeflow.tools --run-id N`.

The hosted model is off by default. It needs `CITEFLOW_PROVIDER=anthropic`, `CITEFLOW_ALLOW_HOSTED=true` and a priced `CITEFLOW_ANTHROPIC_MODEL`; the spending limits in `.env.example` are checked before every hosted call.

Run the checks:

```powershell
.venv\Scripts\pytest
.venv\Scripts\ruff check .
.venv\Scripts\ruff format --check .
.venv\Scripts\mypy
npm --prefix web run lint
npm --prefix web run typecheck
npm --prefix web test
```

After an API change, regenerate the web types:

```powershell
.venv\Scripts\python.exe -m tools.export_openapi
npm --prefix web run gen:api
```

## Synthetic data and golden scenarios

The invented business is in `universe/facts.json`. The golden scenarios for evaluation are in `eval/golden/` (`dev.json`, and `heldout.json`, which stays unread until the final evaluation); a small demo set is in `universe/demo.json`. All of it is rebuilt from one seed:

```powershell
.venv\Scripts\python.exe -m universe generate
.venv\Scripts\python.exe -m universe counts
```

Write the invoice PDFs and `.eml` files to the git-ignored `data\universe\` folder, and print one scenario as text:

```powershell
.venv\Scripts\python.exe -m universe render dev
.venv\Scripts\python.exe -m universe show dev-clean_match-01
```

Create the database (`data\citeflow.db`, git-ignored) and load the 6 labelled demo tasks. Both commands can run again safely:

```powershell
.venv\Scripts\python.exe -m citeflow.db migrate
.venv\Scripts\python.exe -m citeflow.db load-demo
```

Table, column and status names are in `docs/BACKEND_SCHEMA.md`.

Results on this data show that the pipeline works on invented, fairly clean documents. They do not show how it behaves on a real business's messy email.

## Documentation

Planning documents are in `docs/`. Start with `docs/PRD.md`, then `docs/TRD.md`. Decisions the plans do not cover are in `docs/DECISIONS.md`.

## License

MIT. See `LICENSE`.
