-- 004_season_scoped_aliases.sql: an alias can be for some seasons only
-- (decision 34).
--
-- Migration 003 had one row for each name of a league. A name that two clubs
-- used in different years (Cape Town Spurs: the old club in the 1990s,
-- Ajax Cape Town after 2020) gave the matches of one club to the other.
--
-- Now an alias has an optional first season and an optional last season.
-- The two columns are the start years of the seasons (seasons.start_year),
-- and both ends are included. NULL means no limit on this side. Thus the
-- join with seasons is a plain comparison of two numbers, and no label
-- needs to be parsed in SQL.
--
-- One name can have several rows in a league if their seasons do not
-- overlap. The database checks this itself with an exclusion constraint:
-- no two rows of the same league and the same name have overlapping
-- seasons. The extension btree_gist lets the constraint compare text with
-- "=" next to a range. The extension is "trusted": the owner of the
-- database can add it without a superuser.

CREATE EXTENSION IF NOT EXISTS btree_gist;

ALTER TABLE team_aliases
ADD COLUMN from_start_year int,
ADD COLUMN to_start_year int;

ALTER TABLE team_aliases
ADD CONSTRAINT chk_team_aliases_years_in_order CHECK (
    from_start_year IS NULL
    OR to_start_year IS NULL
    OR from_start_year <= to_start_year
);

COMMENT ON CONSTRAINT chk_team_aliases_years_in_order ON team_aliases IS
'The first season of an alias is not after its last season.';

-- The old key allowed one row for each name. The exclusion constraint takes
-- its place: it allows several rows for one name if the seasons are apart.
ALTER TABLE team_aliases
DROP CONSTRAINT team_aliases_league_code_alias_key_key;

ALTER TABLE team_aliases
ADD CONSTRAINT team_aliases_no_overlap EXCLUDE USING gist (
    league_code WITH =,
    alias_key WITH =,
    int4range(from_start_year, to_start_year, '[]') WITH &&
);

COMMENT ON CONSTRAINT team_aliases_no_overlap ON team_aliases IS
'One name of a league is the name of one team in each season.';
