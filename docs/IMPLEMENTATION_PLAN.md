# Implementation Plan: CiteFlow

Version 0.1 (draft for review). Build in phases. Each phase ends with an acceptance check; stop there and review before starting the next. Behavior comes from `TRD.md`. Local-first on Windows 11 (PowerShell); deployment comes in Phase 9.

Ground rules for every phase: tests first for plain code; `FakeProvider` so the test suite needs no model or network; small commits; decisions recorded in `docs/DECISIONS.md`; synthetic data only.

## Phase 0: Repository and tooling

Tasks
1. Create the repo `citeflow` with the structure in `TRD.md` section 3, MIT license, `.gitignore`, `.gitattributes`, `.env.example`.
2. Python 3.13 environment with pinned dependencies; `pytest`, `ruff`, `mypy`.
3. FastAPI skeleton with `/api/status`; React + TypeScript + Vite skeleton; OpenAPI type generation.
4. `tools/check_env.py`: reports Python, Node and whether Ollama is reachable with `qwen3:8b` pulled, with Windows install hints. It must not fail the test suite.
5. Commit guards for personal information and secrets.
6. GitHub Actions workflow: lint and tests only.
7. Fill in the Commands section of `CLAUDE.md`.

Acceptance: `pytest` passes; the API answers `/api/status` on port 8400; the web app loads on port 5177 and shows the status; `check_env` prints a readable report.

## Phase 1: Synthetic business and golden scenarios

Use the `synthetic-business-universe` skill. Truth is known by construction. **This phase comes before any agent code.**

Tasks
1. About 10 invented vendors with bank details on file, about 30 purchase orders, and a price list.
2. Invoice PDF generator (`reportlab`) with a few layouts, and an email generator.
3. Golden scenarios for every family in `TRD.md` section 12, at least 60 in total, with expected final state, required tools, forbidden tools, order constraints and stop reason.
4. Hold out at least a third of the families in a `heldout` split that is not opened until Phase 8.
5. Adversarial scenarios: instructions in email bodies and invoice text.
6. A demo loader with a small labelled set for the UI.

Acceptance: generation is deterministic from a seed; a script prints counts by family and split; a sample has been read by eye; the golden file validates against its schema; held-out families do not appear in the dev split.

## Phase 2: Data layer

Tasks
1. Write `BACKEND_SCHEMA.md` with exact table, column, status and code names.
2. SQL migrations with `CHECK` constraints for the statuses; a test that keeps code enums and constraints in step.
3. Repository functions and the task and approval state machines, with tests for each illegal transition.
4. Log test: no email text, vendor name or amount in log output.

Acceptance: migrations apply to an empty database and are idempotent; state machine tests pass.

## Phase 3: Checks and invoice parsing

Tasks
1. Invoice field parsing from the PDF text layer, in code.
2. `compare_invoice_to_po` and `check_invoice` as pure functions with unit tests for every code. Money in integer minor units, never floats.

Acceptance: every golden dev invoice parses; every check code has pass, fail and edge-case tests.

## Phase 4: MCP tool server

Tasks
1. MCP server with every tool in `TRD.md` section 5, argument schemas and error results.
2. Write tools create pending approvals only; a test proves no data changes without an approval.
3. Tests with the SDK's in-memory client.

Acceptance: an MCP client lists and calls every tool; the write-tool test passes.

## Phase 5: Agent loop and providers

Tasks
1. `ModelProvider`, `FakeProvider`, `OllamaProvider`, `AnthropicProvider` (behind `CITEFLOW_ALLOW_HOSTED`).
2. The loop with limits, pause on write tools, resume after a decision, and every end status.
3. Trace store: every step with reason, tokens, time and cost.
4. Prompt `agent-v1` with the untrusted-data block.
5. Spending limit enforced before each hosted call.

Acceptance: `FakeProvider` scripts cover every path; one dev scenario runs end to end with the local model; the hosted provider refuses to start without the switch.

## Phase 6: API and approvals

Tasks
1. Routes from `TRD.md` section 8 with consistent errors and request ids.
2. Login, sessions, rate limits; tests for each route and each decision.
3. Payment entry CSV export with formula-injection neutralization and an already-exported guard.

Acceptance: API tests cover every route; approving, editing and rejecting all resume the run correctly.

## Phase 7: UI

Use `frontend-design` and `ai-ui-patterns`. Write `UI_UX_DESIGN_BRIEF.md` first.

Order: login → task queue → task page (email, invoice, PO, comparison, trace, approval panel) → exports → metrics → responsive pass.

Acceptance: a person who has never seen the app can approve a clean invoice, reject a bad proposal with a reason, and export in under three minutes; accessibility pass.

## Phase 8: Evaluation

Use the `qa-eval-harness` skill.

Tasks
1. Runner and scorer as separate programs.
2. Dev runs with the local model and the hosted model; repeat runs for spread.
3. Choose the default hosted model from the dev results; freeze the prompts.
4. **Held-out run, once**, for each model. Report as it comes out.
5. Error analysis: group failures (wrong tool, wrong order, missed stop, unsafe proposal) with examples.
6. Comparison report: accuracy, cost and time per model. Written limits.

Acceptance: a report in `eval/reports/`; numbers in the README match the report exactly.

## Phase 9: Deployment

Split into 9a (local, no cost) and 9b (paid host, time-boxed) on 2026-12-10 (D-059). Most deployment problems show up in a local container, so 9a takes the risk out before any bill starts.

### Phase 9a: Deployment-ready, local only

Tasks
1. Dockerfile: non-root user, minimal image, health check (`GET /api/status`). The web UI is built into the image and served by the API, or the choice is recorded.
2. Run the container locally with a mounted volume for SQLite, `CITEFLOW_DEPLOYED=true`, a `CITEFLOW_SESSION_SECRET` from an env file, and the login.
3. Invite flow for testers (`add-user` or an invite link) and the demo reset, checked in the container.
4. Spending limit checked in the container: set a tiny limit, confirm runs stop.
5. Choose the host (`TRD.md` section 15) and record it with current prices. Prefer a host that scales to zero or bills by the hour. Write the deploy steps in `docs/DEPLOY.md`, including how to stop the service so billing ends.
6. Back-up and restore of the volume, tested locally.

Acceptance: in the local container, a test account logs in and completes a task; the spending limit stops runs; the container restarts and keeps its data; the deploy steps are written.

After acceptance: tag the commit `v0.9-deploy-ready` and push the tag. Other projects that depend on CiteFlow pin this tag.

### Phase 9b: Online, only when it helps

Starts only with an explicit go-ahead, because it creates a paid account and a bill.

Tasks
1. Deploy to the chosen host with HTTPS, secrets in the host's secret store and the volume.
2. Repeat the 9a acceptance online.
3. Run Phase 10 (live use) for a fixed window, about 2 to 4 weeks with a few testers.
4. Stop the service at the end of the window and confirm billing stopped. Deploy again later only when a live demo is needed.

Acceptance: the demo runs online with logins; a test account completes a task; the spending limit stops runs when reached. While the service is off, the README shows the recorded walkthrough and the live-use report.

## Phase 10: Live use and hardening

Starts with a 9b deploy and ends by stopping the service (9b task 4).

Tasks
1. Invite a few testers; collect approval, edit and reject rates, cost and time.
2. Metrics dashboard.
3. Security review: auth, rate limits, injection tests against the live service, dependency and license audit.
4. Failure drills: model outage, spending limit reached, restart while awaiting approval.

Acceptance: drills behave as documented; live-use numbers are in a report.

## Phase 11: Documentation and publish

Use `project-case-study-readme` and `pre-publish-checklist`.

Tasks
1. README: the problem, the principle (the model decides the next step, code checks, a person approves), screenshots, the evaluation and comparison tables, live-use numbers, limits, how to run locally (Windows first).
2. Architecture diagram and a short walkthrough recording.
3. Pre-publish checklist.

Acceptance: a stranger can clone, run the demo locally with `FakeProvider` or Ollama, and reproduce the dev evaluation.

## After v1

1. Fine-tune a small local model for one narrow step and compare it against prompting (separate project).
2. OpenTelemetry export.
3. Scanned invoices through `citetally`.
4. A read-only connection to a real mailbox, drafts only.

## Risks and mitigations

| Risk | Likelihood | Mitigation |
|---|---|---|
| Local model weak at tool calling | High | Report it honestly; the comparison is the point |
| Hosted cost on the demo | Medium | Spending limits; invite-only; rate limits |
| Prompts tuned to the golden set | Medium | Held-out families, run once |
| Deployment takes longer than planned | Medium | Single container; SQLite on a volume |
| Port clash with sister projects | Low | Fixed ports 8400 and 5177 |

## Definition of done (v1)

- All M requirements in `PRD.md` implemented and tested.
- Evaluation report with held-out numbers, the local against hosted comparison, and limits.
- Online demo with logins and live-use numbers.
- No automatic payment or sending of any kind.
- Security, hardening and pre-publish checks complete.

## First prompt for Claude Code

> Read `CLAUDE.md`, then the documents in `docs/`. Do Phase 0 only from `docs/IMPLEMENTATION_PLAN.md`. Ask before installing anything outside the project. When Phase 0's acceptance check passes, fill in the Commands section of `CLAUDE.md`, summarize what was done, and stop.
