# RAID log

Risks, assumptions, issues and dependencies for CiteFlow. Review at the end of each phase. Closed items stay in the table with their closing date. Decisions go in `DECISIONS.md`, not here.

Started 2026-12-08, at the end of Phase 0. Reviewed 2026-12-08, at the end of Phase 1. Updated 2026-12-10 for the Phase 9 split.

## Risks

Something that may happen and would hurt the project.

| Id | Risk | Likelihood | Impact | Mitigation | Status |
|---|---|---|---|---|---|
| R-01 | The local model (`qwen3:8b`) is weak at multi-step tool calling, so the local results are poor | High | Medium | It is part of the comparison, not a target; report it honestly; try a second local model if the first is unusable (TRD question 2) | Open |
| R-02 | Hosted model cost grows on the online demo | Medium | High | Hard daily and total spending limits checked before each call; invite-only; rate limits | Open |
| R-03 | Prompt injection in an email changes a tool call or a payment | Medium | High | Untrusted-data block; `BANK_DETAILS_CHANGED` computed in code; write tools need approval; adversarial golden scenarios | Open |
| R-04 | Prompts are tuned to the golden set | Medium | High | Held-out scenario families, run once after dev numbers are frozen | Open |
| R-05 | Deployment (host, volume, HTTPS, logins) takes longer than planned | Medium | Medium | Single container, SQLite on a volume; host chosen in Phase 9 from current prices | Open |
| R-06 | Scope grows into accounting features or a general agent | Medium | Medium | Non-goals in `PRD.md` section 6; extra ideas go to "After v1" in the plan | Open |
| R-07 | The MCP SDK or the Anthropic SDK changes its interface during the build | Low | Medium | Pinned versions; one adapter class for each | Open |
| R-08 | A copyleft dependency is added by mistake | Low | Medium | License check in each phase that adds a package; audit in Phase 10 | Open |
| R-09 | Live testers enter real business data into the demo | Low | High | Demo-data labels on every screen; invite note says synthetic data only; demo reset | Open |
| R-10 | The seeded held-out pick took every family that expects `draft_reply` (`price_higher`, `qty_higher`), so the reply path is not exercised in dev and may score low in Phase 8 | High | Medium | Accepted as an honest held-out result (D-018); FakeProvider tests cover the reply tool in Phase 5; report the gap in the evaluation | Open |
| R-11 | Free tiers and host prices change between Phase 9a and 9b, so the recorded host choice is no longer the cheapest | Medium | Low | Check prices again at the start of 9b and update the host decision if they changed (D-059) | Open |

## Assumptions

Something taken as true for planning. Check each one; if it turns out false, move it to Issues.

| Id | Assumption | How it is checked | Status |
|---|---|---|---|
| A-01 | Synthetic emails, invoices and purchase orders are enough to show the design works | Stated as a limit in the README and the evaluation report | Accepted |
| A-02 | Invoices are digital PDFs with a text layer | The Phase 1 generator makes only digital PDFs with a text layer (checked 2026-12-08); scans are a non-goal | Accepted |
| A-03 | `qwen3:8b` through Ollama supports tool calling well enough to run the loop | First end-to-end run in Phase 5 | Open |
| A-04 | A small container host with a persistent volume can run the demo within the spending limits | Host comparison in Phase 9a; checked online in 9b | Open |
| A-05 | A few invited testers are available for live use in Phase 10 | Invite list before Phase 10 | Open |
| A-06 | One currency (USD) and one business are enough for v1 | `PRD.md` section 4 | Accepted |

## Issues

Something that is a problem now.

| Id | Issue | Raised | Action | Status |
|---|---|---|---|---|
| I-01 | The development-only MPL-2.0 and CC-BY-4.0 packages (`pathspec`, `lightningcss`, `caniuse-lite`) need a recorded acceptance | 2026-12-08 | Accepted; recorded in `DECISIONS.md` D-005 and D-010 | Closed 2026-12-08 |
| I-02 | The repository is not on GitHub yet, so CI has not run | 2026-12-08 | Private repository created; first CI run passed (DECISIONS D-015) | Closed 2026-12-08 |
| I-03 | No Jira project exists for CiteFlow; the Jira connector cannot create projects or boards | 2026-12-08 | Jira space FLOW created; epics FLOW-1 to FLOW-12 (one per phase) and Phase 1 stories FLOW-13 to FLOW-18 added | Closed 2026-12-08 |

## Dependencies

Something outside this repository that the project needs.

| Id | Dependency | Needed from | Status |
|---|---|---|---|
| D-01 | Ollama with `qwen3:8b` on the development machine | Phase 5 | In place (checked 2026-12-08) |
| D-02 | Anthropic API key with billing | Phase 5 (hosted runs), Phase 8 (comparison) | Not set up |
| D-03 | MCP Python SDK, license checked | Phase 4 | Not installed |
| D-04 | Container host with a persistent volume and HTTPS | Phase 9b only (9a runs in a local container, D-059) | Fly.io chosen (D-061); account not created |
| D-05 | `synthetic-business-universe` and `qa-eval-harness` skills | Phase 1, Phase 8 | Used in Phase 1 (2026-12-08) |
| D-06 | GitHub repository and Actions | Phase 0 close | In place (private, 2026-12-08) |
