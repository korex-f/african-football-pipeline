-- 006_match_pairs.sql: two match rows of two sources that are one match
-- (decision 36).
--
-- One season can have rows from two sources (one season row, or two linked
-- season rows, migration 005). A row of match_pairs tells that a row of one
-- source and a row of the other source are one match: the same season, the
-- same home team and the same away team. If a source has more rows for one
-- fixture (an abandoned match and the replay), the rows with the nearest
-- dates are the pair (match_pairs.pair_fixture). A row without a pair is not
-- in this table.
--
-- The row of source_match_pk_a is from the source whose name comes first in
-- alphabetical order. The columns keep the differences between the two rows:
--   days_apart   the date of b minus the date of a, in days. NULL if a row
--                has no date.
--   same_status  the two rows have the same status.
--   same_score   the two rows have a full score, and the scores are the
--                same. False also if a row has no score: same_status then
--                tells why.

CREATE TABLE match_pairs (
    source_match_pk_a bigint NOT NULL REFERENCES source_matches (
        source_match_pk
    ),
    source_match_pk_b bigint NOT NULL REFERENCES source_matches (
        source_match_pk
    ),
    days_apart        int,
    same_status       boolean NOT NULL,
    same_score        boolean NOT NULL,
    created_at        timestamptz NOT NULL DEFAULT now(),

    PRIMARY KEY (source_match_pk_a, source_match_pk_b),
    CONSTRAINT chk_match_pairs_two_rows CHECK (
        source_match_pk_a <> source_match_pk_b
    )
);

COMMENT ON CONSTRAINT chk_match_pairs_two_rows ON match_pairs IS
'A pair has two different match rows.';

-- The primary key finds the pairs of a row of source a. This index finds the
-- pairs of a row of source b.
CREATE INDEX match_pairs_source_match_pk_b_idx ON match_pairs (
    source_match_pk_b
);
