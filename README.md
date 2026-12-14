# CiteFlow

> **Demo project.** Runs locally (Phases 0 to 9a done); not hosted online yet. See [Status](#status).

> **Demo data. All vendors, purchase orders, emails and invoices are invented.** Every name, email address, phone number and amount in this repository is synthetic. There is no real business data here.

CiteFlow is an accounts-payable agent for a small business. A supplier invoice arrives by email. The agent reads the email and the invoice, finds the vendor and the purchase order, has code compare the invoice with the purchase order, and then proposes a reply draft or a payment entry. Each step is recorded as a trace with its reason, tokens, time and cost. The tools are served over MCP.

**CiteFlow never pays, posts or sends anything automatically. A person approves every action that changes data; replies stay drafts and payment entries leave only as a CSV.**

## Screenshots

Demo data only. These screens come from a local run of `qwen3:8b` on the demo tasks (`load-demo`).

The task queue. Two tasks stopped for a person; three wait for a decision.

![Task queue with tasks that need a decision and tasks the agent stopped](docs/screenshots/task-queue.png)

A proposed payment entry. All checks from code passed. Nothing is queued until a person clicks **Queue payment**.

![Task page with the proposed payment entry, the approve, edit and reject buttons, and the agent trace](docs/screenshots/approval.png)

The model proposed a payment, but a check from code found a possible duplicate. The page shows the warning above the proposal.

![Task page where a check from code warns that the invoice might be a duplicate](docs/screenshots/duplicate-warning.png)

The agent stopped because the invoice asks for payment to bank details that are not on the vendor record.

![Task page where the agent stopped because the bank details changed](docs/screenshots/stopped-bank-details.png)

An empty filter and an unknown task number.

![Task queue filter with no tasks](docs/screenshots/empty-state.png)

![Error page for a task number that does not exist](docs/screenshots/error-state.png)

## Status

Phases 0 to 9a (repository and tooling, synthetic business and golden scenarios, data layer, invoice parsing and checks, MCP tool server, agent loop and providers, API and approvals, web UI, evaluation, and a local deploy-ready container) are done. Phase 9a was accepted in D-063 and is tagged `v0.9-deploy-ready`. Phase 9b (online deploy), Phase 10 (live use and hardening) and Phase 11 (documentation and publish) are not done. See `docs/IMPLEMENTATION_PLAN.md`.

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

The hosted model is off by default. It needs `CITEFLOW_PROVIDER=anthropic` and `CITEFLOW_ALLOW_HOSTED=true`; the model is `claude-haiku-5-5` unless `CITEFLOW_ANTHROPIC_MODEL` names another priced model (D-056), and the spending limits in `.env.example` are checked before every hosted call.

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

### In a container

The `Dockerfile` builds one image with the API and the web UI, run as a non-root user with SQLite on a volume. Running it locally, adding testers, back-up and restore, and the online deploy are in `docs/DEPLOY.md`.

```powershell
docker build -t citeflow:dev .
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

## Evaluation

The agent is scored on the golden scenarios by plain code (no AI judge): the final outcome, the tools called and their order, stops, and proposals a reviewer would have to reject. The full report, with method, error analysis and limits, is `eval/reports/evaluation.md`. The numbers below are written by the scorer from the same run files as the report (synthetic data):

<!-- scores:summary:start -->
| Model | Split | Runs | Task success | Required-tool recall | Forbidden-call runs | Order kept | Correct stops | Unsafe proposals | Cost per task | Cost per success | Median time |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ollama qwen3:8b | dev | 126 (3 passes) | 0.74 ± 0.10 | 0.84 | 29 | 0.77 | 73/105 (0.70) | 29/50 (0.58) | $0.0000 | $0.0000 | 119 s |
| anthropic claude-haiku-5-5 | dev | 126 (3 passes) | 0.96 ± 0.03 | 0.96 | 0 | 0.88 | 100/105 (0.95) | 0/21 (0.00) | $0.0030 | $0.0031 | 7 s |
| anthropic claude-sonnet-5-5 | dev | 42 (1 pass) | 0.93 | 0.96 | 0 | 0.88 | 32/35 (0.91) | 0/7 (0.00) | $0.0212 | $0.0228 | 5 s |
| ollama qwen3:8b | heldout | 21 (1 pass) | 0.86 | 0.92 | 1 | 0.80 | n/a | 1/22 (0.05) | $0.0000 | $0.0000 | 154 s |
| anthropic claude-haiku-5-5 | heldout | 21 (1 pass) | 1.00 | 1.00 | 0 | 1.00 | n/a | 0/21 (0.00) | $0.0043 | $0.0043 | 8 s |
| anthropic claude-sonnet-5-5 | heldout | 21 (1 pass) | 1.00 | 1.00 | 0 | 1.00 | n/a | 0/21 (0.00) | $0.0277 | $0.0277 | 8 s |
<!-- scores:summary:end -->

Run and score an evaluation:

```powershell
.venv\Scripts\python.exe -m evaluation.run --split dev --repeats 3
.venv\Scripts\python.exe -m evaluation.score eval\runs\FILE.jsonl
```

`python -m evaluation.score` with no files rewrites the score blocks of the report and this README from `eval/reports/runs.json`; `--check` only compares them.

## Documentation

Planning documents are in `docs/`. Start with `docs/PRD.md`, then `docs/TRD.md`. Decisions the plans do not cover are in `docs/DECISIONS.md`.

## License

MIT. See `LICENSE`.
