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
Every installed package was checked with a metadata-reading script on 2026-12-08: 32 packages, all MIT, BSD, Apache-2.0 or PSF, with one exception: `pathspec` 1.1.1 (MPL-2.0, weak file-level copyleft), pulled in by `mypy`. It is development-only, unmodified and not redistributed, so it does not affect the MIT license of this repository. `citetally` (D-011) and `citebook` accepted the same package on the same grounds. **Pending confirmation** for this repository. No AGPL or GPL.
