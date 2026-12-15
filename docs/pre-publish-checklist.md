# Pre-publish checklist

First run 2026-12-14, before the repository was made public on the same day; the fixes are in commits cf36a84 to a1c8997. Full re-run 2026-12-15 at a1c8997, with the results below. The formal checklist of Phase 11 (task 3) runs again when that phase is done.

## Result

Every checked item passes. Nothing is hosted, so the hosted-deployment items do not apply yet; they apply to Phase 9b.

| Item | Status | Evidence | Fix |
|---|---|---|---|
| Secrets in tree and history | PASS | `tools/secret_scan.py --history` (gitleaks): 79 commits, no leaks. `.env` is ignored; `.env.example` holds blank values only | |
| Personal data and local paths | PASS | `tools/check_personal_info.py --all`: 151 files clean. All commits use a GitHub noreply address | |
| Ignored files | PASS | `.env`, `data/`, the database, `CLAUDE.local.md` and `.claude/` are ignored; none is tracked | |
| Large files and binaries | PASS | The largest tracked file is a 145 KB evaluation run log; the six README screenshots are smaller | |
| License | PASS | MIT `LICENSE` matches the README. No copyleft dependencies (rule 9) | |
| Python dependency vulnerabilities | PASS | `pip-audit --path .venv\Lib\site-packages --skip-editable`: no known vulnerabilities | |
| Web dependency vulnerabilities | PASS | `npm --prefix web audit`: 0 vulnerabilities. eslint 10.17.0 and typescript-eslint 8.76.0 pinned in 3262c89 (MIT, BSD-2-Clause, BlueOak-1.0.0) | |
| Synthetic data labelled | PASS | README banner and "SYNTHETIC TEST DATA" in the run steps; phones 555-01xx and emails at example.com (rule 10); the screenshots show demo data only | |
| Claims match evidence | PASS | `evaluation.score --check`: the README and report tables match the run files in `eval/runs/`. Spot-checked: qwen3:8b dev 0.74, Haiku dev 0.96, Sonnet dev 0.93, held-out 0.86/1.00/1.00, injection 3/21 and 21/21, 29 of 50 proposals to reject | |
| Limits and known failures stated | PASS | `eval/reports/evaluation.md` gives the method, error analysis and limits; the README links to it | |
| Tests and CI | PASS | 654 Python tests pass; ruff, format and mypy clean; web lint, typecheck and 20 tests pass; CI on `main` passed at a1c8997 | |
| Links and paths in README | PASS | Every linked file and named path exists | |
| Repository description and topics | PASS | Description and 11 topics set on 2026-12-14 | |
| README status current | PASS | Phases 0 to 9a done, 9b to 11 not done (e967d65) | |
| Screenshots with empty, error and stop states | PASS | `docs/screenshots/` (54c42c4) | |
| Prompt-injection behavior tested and stated | PASS | Injection family in the golden sets; local model 3/21 on dev, stated in the README table; evidence warning for suspicious text (D-064) | |
| Container runs as a non-root user | PASS | `Dockerfile` creates user `citeflow` (uid 10001); one port, 8400 | |
| Hosted deployment hardening | Not applicable | Nothing is hosted; rate limits, CORS and spending limits are checked again in Phase 9b and Phase 10 | |

## Not checked

- A clone into a fresh folder on a new machine, with the README steps followed from the start.
- The architecture diagram and walkthrough recording of Phase 11, task 2 (not made yet).
- The Ollama and Docker binaries outside the project folder.

## How to repeat the checks

```powershell
.venv\Scripts\python.exe tools\secret_scan.py --history
.venv\Scripts\python.exe tools\check_personal_info.py --all
py -3.13 -m venv .tools\audit-venv
.tools\audit-venv\Scripts\python.exe -m pip install pip-audit
.tools\audit-venv\Scripts\pip-audit.exe --path .venv\Lib\site-packages --skip-editable
npm --prefix web audit
.venv\Scripts\python.exe -m evaluation.score --check
.venv\Scripts\pytest
```
