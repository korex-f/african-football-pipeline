# 65. On-demand Wikipedia MediaWiki cross-check helper (`tools/wiki_crosscheck.py`)

*Status: accepted (December 2026). Extends [decision 6](0006-independent-sources.md), [decision 52](0052-swapped-and-repeated-matches.md), and [decision 64](0064-global-sports-archive-source-adapter.md). [All decisions](README.md)*

- **What:** Added an on-demand CLI tool (`tools/wiki_crosscheck.py`) backed by the official MediaWiki API (`en`, `fr`, and `ar` Wikipedia) to search season articles, extract standings tables and home/away results cross-tables, and detect circular RSSSF sourcing in external links and references. Kept Wikipedia out of the automated weekly `SourceAdapter` pipeline.
- **Why:** Historical African seasons before 2010 (for example Algeria 1964–1982 and Egypt 1997/98) are rarely covered by modern digital sports APIs or Global Sports Archive, so RSSSF remains the main automated historical source. When RSSSF contains repeated rounds, wrong team pairings, or double-home swaps, verifying a correction under [decision 52](0052-swapped-and-repeated-matches.md) requires an independent source. French, English, and Arabic Wikipedia season articles often preserve historical standings and home/away cross-tables, and the MediaWiki API has zero anti-bot friction. However, Wikipedia articles have no uniform schema across countries, decades, or languages and often omit match dates or cite RSSSF verbatim.
- **How the project did it:** see below.

## The debate

**Full automated Wikipedia `SourceAdapter` vs. on-demand `tools/` cross-check helper.** Adding a Wikipedia scraper to the weekly pipeline would require brittle multi-language wikitext parsing across inconsistent templates, would rarely supply match dates pre-2000, and would risk circularly validating RSSSF against RSSSF-sourced articles. A standalone `tools/wiki_crosscheck.py` CLI provides fast structured standings, home/away cross-tables, and explicit RSSSF citation warnings during manual audits without adding fragile maintenance to weekly CI runs.

## How the project did it

1. **MediaWiki API client (`tools/wiki_crosscheck.py`).** Implemented `--lang {en,fr,ar}` with `--search` (`action=query&list=search`) and `--page` (`action=parse&prop=text|externallinks|displaytitle`), polite `User-Agent`, timeouts, and `--json` or human-readable output.
2. **Table and cross-table extraction.** Added multi-language standings header detection (English, French, Arabic) and `N x N` results cross-table extraction that normalizes en/em/minus dashes and resolves club abbreviations to `(home, away, score)` pairs.
3. **Circular-sourcing check.** Scanned both MediaWiki `externallinks` and rendered reference HTML (including archived web.archive.org URLs) for `rsssf.org` / `rsssf.com` domains while rejecting lookalike hostnames, flagging whether an article cites RSSSF.
4. **Tests (`tests/unit/test_wiki_crosscheck.py`).** Added 26 offline unit tests covering English/French/Arabic standings, cross-table resolution, score normalization, circular-sourcing detection, CLI exit codes, and standalone script execution outside the repository root.

## Verification

1. `pytest tests/unit/test_wiki_crosscheck.py -v`: 26 passed (offline, mocked HTTP).
2. `ruff check .`, `ruff format --check .`, and `basedpyright`: passed with 0 errors.

## Trade-offs

- **Manual audit workflow.** Wikipedia verification stays an on-demand operator step rather than an automated database source, which keeps weekly pipeline complexity low while still speeding up historical audits and `swapped_matches` verification.
- **Template variance.** Unusual non-`wikitable` page layouts may still require opening the article in a browser, though standard English, French, and Arabic season articles parse cleanly.
