# 62. Short-lived GitHub App tokens and least-privilege PostgreSQL roles in CI

*Status: accepted (December 2026). Extends [decision 46](0046-github-actions-weekly-run.md), [decision 50](0050-openfootball-pr-workflow.md), and [decision 59](0059-security-and-supply-chain-hardening.md). [All decisions](README.md)*

- **What:**
  - **GitHub App tokens for `openfootball/world` pushes.** Replaced the static `OPENFOOTBALL_TOKEN` personal access token in `.github/workflows/openfootball-pr.yml` with an ephemeral 1-hour installation token minted on each run via `actions/create-github-app-token` (`v3.5.0`, pinned by commit SHA), scoped strictly to repository `world` (`Contents: Read and write`), using repository variable `OPENFOOTBALL_APP_ID` and repository secret `OPENFOOTBALL_APP_PRIVATE_KEY`. Kept `OPENFOOTBALL_TOKEN` as an optional fallback.
  - **Least-privilege PostgreSQL role split in `weekly-pipeline.yml`.** Wired the `prepare` job (which applies SQL migrations) to `secrets.MIGRATOR_DATABASE_URL || secrets.DATABASE_URL`, while the 49 parallel `league` jobs and the `report` job use `secrets.DATABASE_URL` backed by a dedicated non-owner `pipeline_worker` role granted only `SELECT`, `INSERT`, `UPDATE`, `DELETE`, and sequence usage (no `CREATE`, `ALTER`, or `DROP`).
- **Why:**
  - A static personal access token (`OPENFOOTBALL_TOKEN`) remains valid until revoked or expired. Minting a 1-hour GitHub App installation token per workflow run eliminates long-lived push tokens and restricts access strictly to `korex-f/world`.
  - Neon PostgreSQL does not support passwordless GitHub OIDC for `psycopg` connections. Running all 49 parallel Playwright/HTTP scraper jobs under the database owner role gave every job unnecessary DDL permissions. Splitting migrations (`MIGRATOR_DATABASE_URL`) from runtime data writes (`DATABASE_URL`) enforces least privilege without interrupting weekly runs.
- **How the project did it:** see below.

## The debate

**Fine-grained PAT vs. dedicated GitHub App.** A fine-grained PAT is simpler to set up, but it is still a static long-lived credential that requires manual rotation. A personal GitHub App installed only on `korex-f/world` mints a fresh 1-hour token per run via `actions/create-github-app-token`, with zero manual token expiry outages.

**Hard cutover vs. graceful fallback.** Using `steps.app_token.outputs.token || secrets.OPENFOOTBALL_TOKEN` and `secrets.MIGRATOR_DATABASE_URL || secrets.DATABASE_URL` avoids breaking scheduled runs or forks during setup, while allowing immediate removal of the old `OPENFOOTBALL_TOKEN` PAT after one successful run.

## How the project did it

1. **GitHub App setup.** Created a personal GitHub App with `Contents: Read and write` installed only on `korex-f/world`, stored its ID in repository variable `OPENFOOTBALL_APP_ID` and private key in repository secret `OPENFOOTBALL_APP_PRIVATE_KEY`.
2. **Workflow updates.** Added a credential check and SHA-pinned `actions/create-github-app-token` step to `.github/workflows/openfootball-pr.yml`, forwarded `OPENFOOTBALL_APP_PRIVATE_KEY` from `.github/workflows/weekly-pipeline.yml`, and updated the `prepare` job to read `MIGRATOR_DATABASE_URL || DATABASE_URL`.
3. **Neon role separation.** Created the non-owner `pipeline_worker` role in Neon PostgreSQL with DML-only privileges on schema `public`, stored the owner URL in `MIGRATOR_DATABASE_URL`, and updated `DATABASE_URL` to `pipeline_worker`.
4. **Tests.** Updated `tests/unit/test_scheduled.py` to verify the GitHub App token step ordering and per-job `DATABASE_URL` / `MIGRATOR_DATABASE_URL` scoping.

## Verification

1. Validated `.github/workflows/openfootball-pr.yml` and `.github/workflows/weekly-pipeline.yml` with `actionlint` and YAML parsing.
2. Verified `tests/unit/test_scheduled.py` (including SHA-pinning, token-masking, and per-job secret scoping assertions) passes cleanly.
3. Verified `OPENFOOTBALL_APP_ID`, `OPENFOOTBALL_APP_PRIVATE_KEY`, `MIGRATOR_DATABASE_URL`, and `DATABASE_URL` are configured on the repository.

## Trade-offs

- **Two secrets still exist in GitHub Actions.** `OPENFOOTBALL_APP_PRIVATE_KEY` (private key for minting 1-hour tokens) and the Neon connection strings remain repository secrets, so standard key/password rotation hygiene still applies.
- **Role maintenance.** New tables created by future migrations automatically inherit `pipeline_worker` DML privileges via `ALTER DEFAULT PRIVILEGES IN SCHEMA public`, as long as migrations run under the same owner role that executed the default-privilege grant.
