-- 003_teams.sql: the canonical teams, their names in each league, and the
-- teams of each match (roadmap step 5, part 1, decision 31).
--
-- The files in config/canonical_teams/ give the teams and their aliases. The
-- module db/teams.py writes them to these tables. The loader then gives each
-- match the ids of its two teams. A name without an alias keeps no id: only
-- an exact alias is a match, never a similar name.
--
-- Two names are the same name if they are the same after these changes:
-- lower case, no spaces at the start and at the end, one space between
-- words. The database makes this key itself (a generated column), for the
-- aliases and for the names of the matches. Thus the two sides always use
-- the same rule.

CREATE TABLE teams (
    team_id        text PRIMARY KEY,
    canonical_name text NOT NULL,

    CONSTRAINT chk_teams_team_id_slug CHECK (
        team_id ~ '^[a-z0-9]+(-[a-z0-9]+)*$'
    )
);

COMMENT ON CONSTRAINT chk_teams_team_id_slug ON teams IS
'A team id is a slug: lower-case letters and digits, with hyphens between words.';

-- league_code has no reference to leagues: the files can be written before
-- the first run of a league.
CREATE TABLE team_aliases (
    league_code text NOT NULL,
    alias       text NOT NULL,
    alias_key   text GENERATED ALWAYS AS (
        lower(regexp_replace(btrim(alias), '\s+', ' ', 'g'))
    ) STORED,
    team_id     text NOT NULL REFERENCES teams (team_id),

    UNIQUE (league_code, alias_key)
);

ALTER TABLE source_matches
ADD COLUMN home_team_key text GENERATED ALWAYS AS (
    lower(regexp_replace(btrim(home_team_raw), '\s+', ' ', 'g'))
) STORED,
ADD COLUMN away_team_key text GENERATED ALWAYS AS (
    lower(regexp_replace(btrim(away_team_raw), '\s+', ' ', 'g'))
) STORED,
ADD COLUMN home_team_id text REFERENCES teams (team_id),
ADD COLUMN away_team_id text REFERENCES teams (team_id);
