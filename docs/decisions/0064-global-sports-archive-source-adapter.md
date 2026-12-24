# 64. Add Global Sports Archive (GSA) as an independent third source adapter

*Status: accepted (December 2026). Extends [decision 2](0002-multi-source-fallback.md), [decision 4](0004-sources-and-fetchers.md), [decision 6](0006-independent-sources.md), and [decision 10](0010-raw-store-files-with-manifest.md). [All decisions](README.md)*

- **What:** Built `src/african_football/sources/gsa/` (`GsaHttp`, HTML parsers, and `GsaAdapter` implementing `SourceAdapter` with `name = "gsa"`) and added an optional `gsa_url: str | None = None` field to `LeagueConfig`. Left `SOURCE_PRIORITY` and `config/leagues.yaml` unchanged until league URLs are mapped and verified in a follow-up pull request.
- **Why:** The full submission audit exposed gaps that Soccerway and RSSSF alone cannot cover:
  - Six of the 49 leagues have no Soccerway page (`cg_l1`, `dj_pl`, `gw_cn`, `na_pl`, `znz_pl`, `re_r1`), leaving RSSSF without cross-source verification or date backfill.
  - Soccerway drops early rounds on some smaller leagues (for example Mauritius 2014/15 to 2017/18 missing Matchdays 1 to 10) where RSSSF has no match list.
  - Other major live-score sites (Flashscore, Soccer24, BetExplorer, OddsPortal) belong to Livesport Group — the same upstream feed as Soccerway — violating [decision 6](0006-independent-sources.md). SofaScore, Transfermarkt, Playmakerstats, and FootballDatabase use heavy Cloudflare WAF / Turnstile challenges that break on GitHub Actions datacenter IPs.
  - Global Sports Archive (`globalsportsarchive.com`) is powered by Data Sports Group (independent of Livesport), covers Mauritius 2014–2018 and all 6 non-Soccerway leagues, serves plain Apache HTTP 200 HTML with semantic BEM classes and stable numeric `data-match_id` values, and exposes clean POST widget endpoints without Playwright or Cloudflare.
- **How the project did it:** see below.

## The debate

**Paid football API vs. Global Sports Archive HTTP adapter.** Free API tiers do not cover African domestic history (`football-data.org` has zero African leagues, Sportmonks limits free tiers to four European leagues, API-Football free covers only the last 2 to 4 seasons with 100 requests/day). Paid API-Football Pro (~$16–19/month) breaks the zero-cost budget of [decision 46](0046-github-actions-weekly-run.md). Global Sports Archive works over plain HTTP with `RawStore` caching and polite intervals at zero cost.

**Wire GSA into `SOURCE_PRIORITY` immediately vs. land the adapter opt-in first.** Adding `gsa_url` as an optional config field and landing the tested adapter separately from league URL mapping keeps each pull request small, reviewable, and non-disruptive to the weekly pipeline until league URLs and canonical team aliases are verified.

## How the project did it

1. **Configuration (`models/league_model.py`, `config/config_loader.py`).** Added optional `gsa_url: str | None = None` with non-empty string validation.
2. **HTTP client (`sources/gsa/http.py`).** Implemented `GsaHttp` with polite rate limiting, `get()` and AJAX `post()` (`X-Requested-With: XMLHttpRequest`), retries with backoff on transient 429/5xx/network errors, and immediate failure on permanent 4xx responses.
3. **Parsers (`sources/gsa/parser.py`).** Parsed competition metadata (`competition_id`, `round_key`, `weeks`, season dropdown links), gameweek match rows (`data-match_id`, `DD.MM.YYYY`, full team names, scores, kickoff times, and safe live-match handling via `.gsa-match-playing`), div-based BEM standings tables (splitting qualifier notes like `(CW)` into `SourceTableRow.note`), and halftime scores from `.gsa-match-timeline__content-period__label`.
4. **Adapter (`sources/gsa/adapter.py`).** Implemented `GsaAdapter` conforming to `SourceAdapter`: discovers seasons from `league.gsa_url`, fetches and caches competition, gameweek, and optional halftime match pages in `RawStore`, and produces deduplicated `SourceMatch` and `SourceTableRow` records.

## Verification

1. Live-probed Global Sports Archive competition pages (Morocco Botola Pro, Egypt Ora League), gameweek POST endpoint (`/en/widget/match_competition_round_gameweek`), and match detail page (`1st Half` score) — confirmed plain Apache HTTP 200 and verified parser outputs against all live pages.
2. Added offline unit tests in `tests/unit/test_gsa_http.py`, `tests/unit/test_gsa_parser.py`, `tests/unit/test_gsa_adapter.py`, and `tests/unit/test_config_loader.py`.
3. Verified `pytest tests/unit/ -q`, `ruff check .`, `ruff format --check .`, and `basedpyright`.

## Trade-offs

- **Modern coverage only (~2010s–2026).** GSA solves modern gaps, non-Soccerway leagues, and cross-source date/home-away verification, but does not replace RSSSF for 1960s–2000s historical seasons.
- **External HTML structure.** Although GSA has no Cloudflare protection today, future markup or WAF changes would require updating `sources/gsa/parser.py` or `http.py`.
- **Canonical team aliases.** Before enabling GSA per league in `config/leagues.yaml`, GSA's club spellings need canonical team alias verification.
