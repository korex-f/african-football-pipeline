-- 007_indexes.sql: indexes for the hot lookup paths of coverage, verification
-- and submission exports.
--
-- Migration 001 created no indexes on source_matches.last_run_id,
-- collection_runs (season_id, source, status) or raw_documents (season_id,
-- source). Every latest-run lookup, coverage refresh, verification pass and
-- submission export scanned those tables.

-- Coverage, verification, reader and submission queries filter source_matches
-- by last_run_id.
CREATE INDEX source_matches_last_run_id_idx ON source_matches (last_run_id);

-- Latest-run queries find max(run_id) per (season_id, source) for succeeded
-- runs. Including run_id supports index-only scans.
CREATE INDEX collection_runs_season_source_status_idx ON collection_runs (
    season_id, source, status, run_id
);

-- Submission exports (SOURCE_PAGES) and season_labels.py filter raw_documents
-- by (season_id, source).
CREATE INDEX raw_documents_season_id_source_idx ON raw_documents (
    season_id, source
);
