-- 005_season_links.sql: two season rows of one league that are one season
-- (decision 35).
--
-- The seasons table has one row for each label of a league. Two sources can
-- give one season different labels (RSSSF '2023', Soccerway '2022/2023').
-- Then one season has two rows, and the comparison of the sources does not
-- compare their matches. A row of season_links tells that two rows are one
-- season.
--
-- method tells how the link was found:
--   dates     the match dates of the two seasons overlap
--             (season_links.same_season).
--   override  leagues.yaml names the pair. An override is for a pair where
--             the dates give the wrong answer.
--
-- A link has no direction: (7, 12) and (12, 7) are one link. The smaller id
-- is always season_id_a, so each link can have only one row, and the
-- primary key refuses a second row. A season cannot have a link to itself.

CREATE TABLE season_links (
    season_id_a bigint NOT NULL REFERENCES seasons (season_id),
    season_id_b bigint NOT NULL REFERENCES seasons (season_id),
    method      text NOT NULL CHECK (method IN ('dates', 'override')),
    created_at  timestamptz NOT NULL DEFAULT now(),

    PRIMARY KEY (season_id_a, season_id_b),
    CONSTRAINT chk_season_links_pair_order CHECK (season_id_a < season_id_b)
);

COMMENT ON CONSTRAINT chk_season_links_pair_order ON season_links IS
'One row for each pair: the smaller season id is season_id_a.';
