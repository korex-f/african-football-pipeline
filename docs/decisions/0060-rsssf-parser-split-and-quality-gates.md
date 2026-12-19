# 60. Split the RSSSF parser, expand Ruff rules, and add coverage and CLI entrypoints

*Status: accepted (December 2026). Extends [decision 12](0012-basedpyright-in-standard-mode.md) and [decision 22](0022-rsssf-parser.md). [All decisions](README.md)*

- **What:**
  - **Split `sources/rsssf/parser.py` into three focused modules.** Extracted regex vocabulary, text cleaners, and result-line classifiers into `sources/rsssf/patterns.py`, extracted competition splitting and national-league selection into `sources/rsssf/competitions.py`, kept match parsing in `sources/rsssf/parser.py`, and updated `sources/rsssf/tables.py` to import public helpers from `patterns.py` instead of private symbols from `parser.py`.
  - **Expand Ruff linting rules.** Configured `[tool.ruff.lint]` in `pyproject.toml` with `select = ["E", "F", "I", "B", "UP", "S", "PT"]` and `combine-as-imports = true`, replacing production `assert` statements with explicit `RuntimeError` or `ValueError` guards.
  - **Add coverage reporting, CLI scripts, and a Ruby converter test.** Added `pytest-cov` (`branch = true`) and CI `--cov=african_football` reporting, added `[project.scripts]` (`af-run`, `af-submission`, `af-scheduled`, `af-migrate`), unified package versioning in `src/african_football/__init__.py`, and added `tests/unit/test_football_txt_to_json.py` in CI's `openfootball` job.
- **Why:**
  - `sources/rsssf/parser.py` had grown to nearly 1,500 lines handling regexes, competition splitting, date resolution, and match construction, while `tables.py` coupled directly to five private `_` symbols inside `parser.py`.
  - Without `[tool.ruff.lint]`, Ruff enforced only basic `E4`/`E7`/`E9`/`F` checks, missing import drift, bugbear pitfalls, Bandit security issues, and `assert` statements stripped by `python -O`.
  - Test coverage was invisible in CI, `scripts/football_txt_to_json.rb` had zero automated test coverage, version strings had drifted across three files, and running pipeline commands required long `python -m african_football...` invocations.
- **How the project did it:** see below.

## The debate

**Split `rsssf/parser.py` into 3 modules or 5+ small files.** Splitting into `patterns.py` (shared vocabulary and classifiers), `competitions.py` (competition boundaries and top-league choice), and `parser.py` (dates and match lines) cleanly breaks the private import cycle with `tables.py` and cuts file size roughly in half without scattering closely coupled date-window and match-line logic across tiny files.

**Treat `S101` (assert) as an error in `src/` only, or everywhere.** `pytest` tests rely on `assert`. Allowing `S101` (and test-specific `S603`/`S608`/`PT011`/`PT018`) under `[tool.ruff.lint.per-file-ignores] "tests/**"` enforces strict runtime guards in production code without breaking idiomatic `pytest` tests.

## How the project did it

1. **RSSSF module split.** Created `src/african_football/sources/rsssf/patterns.py` and `src/african_football/sources/rsssf/competitions.py`, updated `tables.py` and `parser.py`, and re-exported public helpers where existing callers expected them.
2. **Ruff and coverage.** Added `[tool.ruff.lint]`, `[tool.coverage.*]`, and `[project.scripts]` in `pyproject.toml`, replaced 12 production `assert` statements with explicit exceptions, wired `--cov=african_football --cov-report=term-missing` in `.github/workflows/ci.yml`, and added `tests/unit/test_football_txt_to_json.py` to CI's `openfootball` job.
3. **Unified version.** Added `src/african_football/__init__.py` backed by `importlib.metadata.version("african-football-leagues-pipeline")` so `PIPELINE_VERSION` and the RSSSF `USER_AGENT` read from one source.

## Verification

1. `ruff format --check .`, `ruff check --no-fix .`, `basedpyright`, and `sqlfluff lint` all pass with zero warnings.
2. `pytest --cov=african_football` passes across unit and PostgreSQL integration tests, and CI's `openfootball` job runs `tests/unit/test_football_txt_to_json.py` against Ruby 3.3 and `fbtok` 0.9.1.
3. `tests/unit/test_config_loader.py` asserts `PIPELINE_VERSION == __version__` and `USER_AGENT` includes `african-football-pipeline/{__version__}`.

## Trade-offs

- **No hard coverage fail-under gate yet.** CI prints line and branch coverage on every PR for visibility without blocking legitimate doc or scraper-fixture PRs on an arbitrary percentage threshold.
- **`test_football_txt_to_json.py` skips locally when Ruby `fbtok` is absent.** It runs unconditionally in CI's `openfootball` job.
