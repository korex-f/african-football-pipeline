# 59. Security and supply-chain hardening for Airflow, GitHub Actions, and RawStore

*Status: accepted (December 2026). Extends [decision 10](0010-raw-store-files-with-manifest.md), [decision 43](0043-airflow-dag.md), [decision 46](0046-github-actions-weekly-run.md), and [decision 50](0050-openfootball-pr-workflow.md). [All decisions](README.md)*

- **What:**
  - **Airflow Docker Compose and locked image builds.** Fixed `AIRFlOW__API_AUTH__JWT_*` typos and wired `${FERNET_KEY:-}` in `airflow/docker-compose.yaml`, added `airflow/.env.example`, bound Airflow API (`8080`) and Flower (`5555`) to `127.0.0.1`, restricted `airflow-init` ownership changes so mounted host repository folders (`config/`, `data/`) are never `chown`ed, and updated `airflow/Dockerfile` to export hashed runtime requirements from `uv.lock` via `uv`.
  - **GitHub Actions hardening and cache-key efficiency.** Pinned all third-party actions across `ci.yml`, `weekly-pipeline.yml`, and `openfootball-pr.yml` to immutable 40-character commit SHAs, switched Git push authentication from tokens in remote URLs to `http.https://github.com/.extraheader`, quoted shell loop variables and sanitized workflow dispatch inputs (`inputs.league`), and keyed weekly raw-store caches by `manifest.json` hash instead of `github.run_id`.
  - **RawStore containment and atomic writes.** Validated `source`, `league_code`, and `season` segments against path traversal, enforced resolved path containment under `store.folder` in `RawStore.load()`, and wrote `.html.gz` files atomically via temporary file plus `os.replace()`.
- **Why:**
  - The lowercase `l` typo in `AIRFlOW__API_AUTH__JWT_SECRET` and hardcoded empty `AIRFLOW__CORE__FERNET_KEY` silently disabled encryption and fell back to the default JWT secret. Binding `0.0.0.0:8080` exposed default credentials on the local network, `chown -R` mutated host repository permissions, and `pip install .` in `airflow/Dockerfile` ignored `uv.lock`, risking unpinned dependency drift and Playwright browser mismatches.
  - Embedding tokens in `git remote add origin` persisted credentials in `.git/config`, mutable action tags (`@v7`) created supply-chain risk, unquoted `$codes` risked glob expansion, and saving 49 brand-new `raw-{code}-{run_id}` caches every Monday churned toward GitHub's 10 GB repository cache limit even when no new pages changed.
  - A tampered `manifest.json` could cause `RawStore.load()` to read outside the store folder, and non-atomic `.html.gz` writes could leave a truncated gzip file on disk after a crash.
- **How the project did it:** see below.

## The debate

**Run `uv sync` directly inside the Airflow image, or export hashed requirements from `uv.lock`.** The Airflow base image installs Python packages into its existing global environment rather than a project `.venv`. Exporting `--format requirements.txt --no-dev --locked` with `ghcr.io/astral-sh/uv:0.13.12` and installing with `pip install --require-hashes --no-deps` honors every locked version and hash in `uv.lock` without fighting Airflow's pre-installed Python environment.

**Bind Airflow ports on `0.0.0.0` or `127.0.0.1`.** The Airflow stack in `airflow/docker-compose.yaml` is for local development, matching `127.0.0.1:5433` in root `docker-compose.yaml`. Binding to `127.0.0.1` keeps local browser access unchanged on Linux, macOS, and Windows while preventing accidental LAN exposure.

**Key raw-store caches by run ID or by manifest hash.** Keying by `hashFiles('data/sources/*/{code}/**/manifest.json')` uploads a new cache archive only when new or changed pages actually update a league's manifest, eliminating weekly no-op cache churn while keeping restore fallback via `restore-keys`.

## How the project did it

1. **Airflow config and image.** Updated `airflow/docker-compose.yaml`, added `airflow/.env.example`, and updated `airflow/Dockerfile` to generate locked hashed requirements from `uv.lock` before installing `african_football` with `--no-deps`.
2. **Workflows.** Updated `.github/workflows/ci.yml`, `.github/workflows/weekly-pipeline.yml`, and `.github/workflows/openfootball-pr.yml` with 40-char commit SHAs, `http.extraheader` push auth, quoted inputs/sanitized artifact names, and manifest-hash cache keys.
3. **RawStore.** Added segment validation, resolved containment checks in `RawStore.load()`, and atomic `.html.gz` writes in `src/african_football/sources/raw_store.py`.

## Verification

1. Unit tests in `tests/unit/test_raw_store.py` verify path-traversal rejection on `__init__` and `load()`, and atomic write safety.
2. Verified all three workflow files and `airflow/docker-compose.yaml` syntax, plus `uv lock --check` and full CI runs (`lint`, `test`, `openfootball`).

## Trade-offs

- **Updating pinned GitHub Actions requires updating commit SHAs.** Version comments next to each SHA keep updates readable, and `uv.lock` updates stay the single source of truth for both local and Airflow Docker installs.
- **Airflow UI is localhost-only by default.** Accessing Airflow from another host on a LAN now requires an explicit override or SSH tunnel.
