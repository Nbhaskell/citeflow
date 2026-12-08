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
