# CiteFlow

> **Work in progress.** This project is under construction and is not ready to use.

> **Demo data. All vendors, purchase orders, emails and invoices are invented.** Every name, email address, phone number and amount in this repository is synthetic. There is no real business data here.

CiteFlow is an accounts-payable agent for a small business. A supplier invoice arrives by email. The agent reads the email and the invoice, finds the vendor and the purchase order, has code compare the invoice with the purchase order, and then proposes a reply draft or a payment entry. Each step is recorded as a trace with its reason, tokens, time and cost. The tools are served over MCP.

**CiteFlow never pays, posts or sends anything automatically. A person approves every action that changes data; replies stay drafts and payment entries leave only as a CSV.**

## Status

Phases 0 to 4 (repository and tooling, synthetic business and golden scenarios, data layer, invoice parsing and checks, MCP tool server) are done. There is no agent loop yet. See `docs/IMPLEMENTATION_PLAN.md`.

## Run it (Windows, PowerShell)

Needs Python 3.13 and Node.js 20.19 or newer. Ollama with `qwen3:8b` is needed from Phase 5.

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
