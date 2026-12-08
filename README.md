# CiteFlow

> **Work in progress.** This project is under construction and is not ready to use.

> **Demo data. All vendors, purchase orders, emails and invoices are invented.** Every name, email address, phone number and amount in this repository is synthetic. There is no real business data here.

CiteFlow is an accounts-payable agent for a small business. A supplier invoice arrives by email. The agent reads the email and the invoice, finds the vendor and the purchase order, has code compare the invoice with the purchase order, and then proposes a reply draft or a payment entry. Each step is recorded as a trace with its reason, tokens, time and cost. The tools are served over MCP.

**CiteFlow never pays, posts or sends anything automatically. A person approves every action that changes data; replies stay drafts and payment entries leave only as a CSV.**

## Status

Phase 0 (repository and tooling) is in progress. There is no agent, tool server or data yet. See `docs/IMPLEMENTATION_PLAN.md`.

## Documentation

Planning documents are in `docs/`. Start with `docs/PRD.md`, then `docs/TRD.md`. Decisions the plans do not cover are in `docs/DECISIONS.md`.

## License

MIT. See `LICENSE`.
