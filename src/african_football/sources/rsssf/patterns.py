"""
patterns.py: regular expressions, text cleaners, and line classifiers for RSSSF pages.

Shared by competitions.py, parser.py, and tables.py so all RSSSF readers use
one vocabulary of patterns and result-line rules (decisions 22, 24, 25, 29).
"""

import html
import re
import unicodedata
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Page structure and competition headings
# ---------------------------------------------------------------------------

_H4_PRE = re.compile(
    r"<h4[^>]*>(?P<name>.*?)</h4>\s*<pre[^>]*>(?P<text>.*?)</pre>",
    re.IGNORECASE | re.DOTALL,
)
_PRE = re.compile(r"<pre[^>]*>(?P<text>.*?)</pre>", re.IGNORECASE | re.DOTALL)
_TITLE = re.compile(r"<h2[^>]*>(?P<title>.*?)</h2>", re.IGNORECASE | re.DOTALL)

# The <title> of a season page, and a season text in it: 'Angola 2018/19',
# 'Botswana 1999/2000', 'Nigeria 2015', 'Lesotho 2021-22'. A range of more
# than one year ('Togo 2009-2011') matches as one token so parse_season_years()
# rejects it instead of taking the last year.
_PAGE_TITLE = re.compile(r"<title>(?P<title>.*?)</title>", re.IGNORECASE | re.DOTALL)
_TITLE_SEASON = re.compile(r"\b\d{4}(?:[/\-–](?:\d{4}|\d{2}))?\b")

# A stage or group heading in structure A: <b>Group Stage</b>, <u>Group A</u>.
_STAGE_TAG = re.compile(r"^\s*<(b|u)>(?P<text>.*?)</\1>\s*$", re.IGNORECASE)

_UNDERLINE = re.compile(r"^\s*={3,}\s*$")

# A competition heading without a line of '=' (structure B).
# The words in English, French and Portuguese: the pages of all African
# countries use them (decision 24).
_COMPETITION_HEADING = re.compile(
    r"^(?=[A-Z])(?=[^:\[\]]*\b(?i:League|Ligue|Liga|Division|Divis[aã]o|Level|Cup"
    r"|Coupe|Copa|Ta[çc]a|Shield|Championship|Championnat|Campeonato|Tournament"
    r"|Tournoi|Torneio|Trophy|Botola|Premiership|Supercoupe|Super ?Ta[çc]a)\b)"
    r"[^:\[\]]{3,80}$"
)

# A cup heading with a season and a wide gap: 'Cup  1994/95'. The gap would
# make it look like a table row, thus it has its own pattern.
_CUP_SEASON_HEADING = re.compile(
    r"^(?:Cup|Coupe|Copa|Ta[çc]a)[ \t]+\d{4}(?:/\d{2,4})?[ \t]*$", re.IGNORECASE
)

# A cup heading in other forms, for example 'Cup Final [Aug 9]', 'Cup Final:',
# '"Tafel Lager" NFA Cup', 'Liberia FA Knock-Out Competition' or
# 'Coupe du Congo 2008'. The heading is a short line with a cup word. A
# result must follow it, see _is_cup_heading().
_CUP_HEADING_WORD = re.compile(
    r"\b(?:cup|coupe|copa|ta[çc]a|coppa|supercup|supercoupe|shield|knock-?out"
    r"|challenge)\b",
    re.IGNORECASE,
)
# 'Championship Cup' and 'Independence Cup' with the line '(Championship
# Playoff)' can be the final round of a league, thus they are not a cup
# heading.
_CHAMPIONSHIP_WORD = re.compile(
    r"\b(?:championship|championnat|campeonato|play-?offs?)\b", re.IGNORECASE
)
_CUP_HEADING_TAIL = re.compile(r"(?:[ \t]*\[[^\]]*\])+$|:$")

# The kinds of competition names, for choose_league() (decision 24).
_CUP = re.compile(
    r"\b(?:cup|coupe|copa|ta[çc]a|trophy|shield|super ?cup|supercoupe"
    r"|super ?ta[çc]a|charity|challenge|knock-?out|kass|tournament|tournoi"
    r"|torneio|trofeo)\b",
    re.IGNORECASE,
)
_LOWER = re.compile(
    r"\b(?:second|third|fourth|2nd|3rd|4th|deuxi[eè]me|2[eè]me|2e|troisi[eè]me"
    r"|3[eè]me|segunda|terceira|ii|iii|iv|two|three|lower|amateur|regional"
    r"|provincial|district|distrital|distrito|reserves?|youth|juniors?|women"
    r"|ladies|f[ée]minine?|u-?\d{2}|promotion|qualif\w*|stream)\b"
    # 'Régional 1' is the top league of Réunion: not lower.
    r"|\br[ée]gionale?\b(?!\s*1\b)"
    r"|\b(?:ligue|liga|division|divis[aã]o|level|d)\s*[2-9]\b"
    # '2ª Divisão', '2nd Division', '2ème Division'.
    r"|\b[2-9](?:ª|º|nd|rd|th|e|[eè]me)?\s*(?:divis|level|liga|ligue)"
    # 'Division Nationale B', 'Division 1 North'.
    r"|\bnationale?\s+[b-d]\b|\b(?:north|south|east|west)(?:ern)?\s*$"
    # 'Ligue Professionnelle 2'.
    r"|\s(?:[2-9]|ii|iii|iv|b)\s*$",
    re.IGNORECASE,
)
_PLAYOFF = re.compile(
    r"\b(?:play-?offs?|barrages?|mini-?league|final (?:round|stage|tournament))\b",
    re.IGNORECASE,
)
_LEAGUE_WORD = re.compile(
    r"\b(?:league|ligue|liga|division|divis[aã]o|championnat|campeonato"
    r"|championship|botola|premiership|ligi|super ?ligue|girabola)\b",
    re.IGNORECASE,
)
# The words of a part of a league: 'First Stage', 'Group A' (step 3).
_STAGE_WORD = re.compile(
    r"\b(?:stage|phase|round|group|groupe|grupo|poule|s[ée]rie|zone)\b",
    re.IGNORECASE,
)
# An abbreviation of a league name: NPFL, GPL, PSL. Upper case only, thus
# not a normal word.
_LEAGUE_ABBREVIATION = re.compile(r"\b[A-Z]{1,4}L\b")

_NATIONAL = re.compile(
    r"\b(?:national|nacional|nationale|premier|premi[eè]re|1[eè]re|1re|1st|first"
    r"|[ée]lite|primeira|primera|botola|ligi kuu|professional|professionnelle"
    r"|premiership|super ?league|super ?ligue|girabola|ligue ?1|liga ?1"
    r"|division ?(?:1|one|i))\b",
    re.IGNORECASE,
)
# Small words that a competition name can have: 'Championnat National de
# 1ère Division', 'Ligue du Protectorat Français au Maroc'.
_CONNECTORS = frozenset(
    "de da do das dos du des la le les l d of and e et del el au aux the".split()
)

_NOTE_WORDS = re.compile(
    r"\b(?:the|of|to|for|in|were|was|after|before|since|qualify|qualified"
    r"|withdrew|due|played|because|no|not|held|between|only)\b",
    re.IGNORECASE,
)

# Lines that can come after a final table, in the same competition.
_AFTER_TABLE = re.compile(
    r"^\s*(?:-[ -]*$|NB|Promoted|Relegated|Champions|\(|\[)|^\s+\S", re.IGNORECASE
)

# ---------------------------------------------------------------------------
# Dates, rounds, and results
# ---------------------------------------------------------------------------

# The months: the first 3 letters, without accents, in English, French
# and Portuguese (decision 29). 'juin' and 'juil' (French) have the same
# first 3 letters, thus they are full words.
_MONTHS = {
    **dict.fromkeys(["jan"], 1),
    **dict.fromkeys(["feb", "fev"], 2),
    **dict.fromkeys(["mar"], 3),
    **dict.fromkeys(["apr", "avr", "abr"], 4),
    **dict.fromkeys(["may", "mai"], 5),
    **dict.fromkeys(["jun", "juin"], 6),
    **dict.fromkeys(["jul", "juil"], 7),
    **dict.fromkeys(["aug", "aou", "ago"], 8),
    **dict.fromkeys(["sep", "set"], 9),
    **dict.fromkeys(["oct", "out"], 10),
    **dict.fromkeys(["nov"], 11),
    **dict.fromkeys(["dec", "dez"], 12),
}


def _month(word: str) -> int | None:
    """Give the number of a month name ('Sep', 'Sept.', 'Mai', 'Févr',
    'Juin', 'Outubro'), or None."""
    text = "".join(
        c for c in unicodedata.normalize("NFKD", word.lower()) if c.isalpha()
    )
    if text.startswith(("juin", "juil")):
        return _MONTHS[text[:4]]
    return _MONTHS.get(text[:3])


# The first day of a date in [ ]: [Sep 15], [Sep 15, 2023], [Mar 24,25],
# [Feb 28/Mar 1?], [Jun 16; hosted by group winners], [Jul 31-Aug 2].
_DATE = (
    r"\[(?P<mon>[^\W\d_]{3,9})\.? (?P<day>\d{1,2})"
    r"(?:, ?(?P<year>\d{4}))?(?:[,/;–-][^\[\]\n]*)?\??\]"
)
_DATE_LINE = re.compile(rf"^\s*{_DATE}")

# A round heading, with an optional date on the same line.
_ROUND = re.compile(
    r"^\s*(?P<name>(?:Replay )?(?:Round|Week|Matchday|Day) (?P<number>\d+)"
    r"|Final|Semi-?finals?|Quarter-?finals?|Third Place(?: Match)?)\s*"
    rf"(?:{_DATE})?\s*$",
    re.IGNORECASE,
)

# A play-off of the league, for example 'Promotion/Relegation Playoff [May 4]'.
# It is a stage of the league, not a new competition.
# A colon after the name is allowed: 'Relegation Playoff:'.
_PLAYOFF_STAGE = re.compile(
    rf"^\s*(?P<name>[A-Z][\w/ -]*Play-?offs?(?: Final)?)\s*:?\s*(?:{_DATE})?\s*$",
    re.IGNORECASE,
)

# A zone or a group heading in a round, with an optional date: Zone 1
# [Oct 1], Group A [Aug 13], Poule B [Feb 15,16] (decision 29).
_ZONE = re.compile(
    rf"^\s*(?P<name>(?:Zone|Group|Groupe|Grupo|Poule|Pool) \w+)\s*(?:{_DATE})?\s*$",
    re.IGNORECASE,
)

# The result words (decision 25): awarded, abandoned, walkover, unknown,
# beat, lost to, draw, tie (a draw), not played, postponed, annulled, and
# '---' (no result), in upper or lower case ('W/o', 'Ppd'). 'bye', 'vs' and
# 'draw' (in sentences) are not results.
_RESULT_WORDS = "awd|abd|w/o|unk|bt|lt|drw|tie|n/p|ppd|ann|---"
# A score; '3-0*' (a mark); '?-?', '3-?' (a score that is not known).
_SCORE = r"\d{1,2}-\d{1,2}\*?|\?-\?|\d{1,2}-\?|\?-\d{1,2}"

# After the away team: two spaces, a tab, or one space and '[', then the
# rest of the line. The rest is a note, or the next part of an open note.
_RESULT_LINE = re.compile(
    r"^(?P<home>\S(?:.*?\S)?)[ \t]+"
    rf"(?P<result>{_SCORE}|{_RESULT_WORDS})"
    r"[ \t]+(?P<away>[^\s\[](?:(?! {2}|\t).)*?[^\s\[]|[^\s\[])"
    r"(?:(?:[ \t]{2,}|\t|[ \t]+(?=\[))(?P<rest>.*?))?[ \t]*$",
    re.IGNORECASE,
)

# A line that looks like a result: a word, a result, a word.
_LOOKS_LIKE_RESULT = re.compile(
    rf"\S[ \t]+(?:{_SCORE}|{_RESULT_WORDS})[ \t]+\S", re.IGNORECASE
)

# Teams first, then the score: 'Al-Menya - Al-Ahly   1-3',
# 'FC HellBourg. - US Ste Anne : 6-1'. A fixture without a score
# ('MC Alger   -  Paradou AC') is not a result.
_TEAMS_FIRST = re.compile(
    r"^(?P<home>\S(?:.*?\S)?)[ \t]+-[ \t]+(?P<away>\S(?:.*?\S)?)"
    r"[ \t]*:?[ \t]+(?P<result>\d{1,2}-\d{1,2})(?:[ \t]+(?P<rest>.*?))?[ \t]*$"
)

# A heading with numbers, not a result: 'Rounds 6-9 missing', 'Round 19
# [postponed from Mar 2-4 ...]', 'Table (based on known results w/o ...)'.
# The parser does not report these lines as 'not read'.
_NOT_A_TEAM = re.compile(
    r"^(?:rounds?|in rounds?|tables?|results?|matches)\b", re.IGNORECASE
)

# Text that looks like a team, but is not a club. The project found these
# forms in RSSSF notes:
# - 'In round 9-12 Santos had 2 wins': 'In round' is the start of a
#   sentence, not a club ('Go Round' is a club);
# - 'Held 27-29 November 1992 at Freetown': a date range, not a score;
# - 'Nampula champions', 'Oshikoto region winners': a role, not a club;
# - 'at home (to Ramblers?)', 'or 2-1', 'and 1-0': the next words of a
#   sentence. They start in lower case (a real team that starts in lower
#   case does not start with one of these words);
# - '(replay)': a note in ( ) after a second score ('A-B 1-1, 5-1 (replay)');
# - 'lt', 'ann (0-0)': a result word where an away team must be (the second
#   leg of a line with two results).
_PERIOD_TEAM = re.compile(
    r"^(?:in|on|after|during)[ \t]+(?:rounds?|matchdays?|weeks?|days?)$",
    re.IGNORECASE,
)
_DATE_RANGE = re.compile(r"^(?P<mon>[^\W\d_]{3,9})\.? \d{4}\b")
_ROLE_TEAM = re.compile(r"\b(?:champions|runners-up|winners)$", re.IGNORECASE)
_SENTENCE_START = re.compile(
    r"(?:at|to|in|on|of|for|and|or|after|because|due|but|with|from|by)\b"
)
_RESULT_WORD_TEAM = re.compile(rf"(?:{_RESULT_WORDS})(?:[ \t]*\(.*\))?$", re.IGNORECASE)

# A second score after 'or' in a result line: 'Civics  1-0 or 2-1  Life
# Fighters'. The line has one match, and its first score is the result.
_OR_SCORE = re.compile(rf"[ \t]+or[ \t]+(?:{_SCORE})(?=[ \t]{{2,}}|\t)")

# A table row with no position number and no dot:
# '13 Sp. Bafatá\t24   2  10  12  23-43  14 Relegated'.
_COLUMNS_ROW = re.compile(r"^\S.*?(?:[ \t]+\d+){3,}[ \t]+\d+-\d+(?:[ \t]|$)")

_TABLE_ROW = re.compile(r"^\s*\d+\.\s*\S")
_FINAL_TABLE = re.compile(r"^\s*Final Table", re.IGNORECASE)
_LETTER = re.compile(r"[^\W\d_]")

# The start of a season in a page with many seasons, at the start of a line:
# <b><a name="72">1972</a></b> (Nigeria) or <a name="64">1963/64</a> (Ghana).
# An anchor after other text on its line (<u><a name="amachree71">) is a
# part of a season, not the start of a season.
_SEASON_ANCHOR = r'^[ \t]*(?:<b>\s*)?<a name="?{anchor}"?>'
_NEXT_SEASON = re.compile(
    r"^[ \t]*(?:<b>\s*)?<a name=|<h[1-4]|</pre>", re.IGNORECASE | re.MULTILINE
)

# An anchor in a competition heading of a page with one season:
# <h4><a name="lina">Linafoot 2023/24</a></h4> (DR Congo, from 2010). The
# anchor names the competition, not a season.
_HEADING_ANCHOR = r'<h[1-4][^>]*>\s*<a name="?{anchor}"?>(?P<name>.*?)</a>'
_YEAR_HEADING = re.compile(r"\d{4}(?:[/-]\d{2,4})?")

# A replay: the row is in a round 'Replay Round 20', or its note starts with
# 'replay'. A note 'replay ordered' or 'annulled' (not uncertain 'annulled?')
# is on the match that a later row of the same teams replaces.
_REPLAY_ROUND = re.compile(r"^Replay (?P<round>.+)$", re.IGNORECASE)
_REPLAY_NOTE = re.compile(r"\W*replay", re.IGNORECASE)
_REPLAY_ORDERED = re.compile(r"\breplay ordered", re.IGNORECASE)
_ANNULLED_NOTE = re.compile(r"\bannulled\b(?!\?)", re.IGNORECASE)
# Two or more scores on one line: a row of a results grid or a crosstable.
_SCORES = re.compile(r"(?<![\d-])\d{1,2}-\d{1,2}(?![\d-])")
_SCORE_RESULT = re.compile(r"\d{1,2}-\d{1,2}\*?")
_PENALTIES = re.compile(r"(?P<home>\d+)-(?P<away>\d+) ?pen")
_AWARDED = re.compile(
    r"awarded (?P<h1>\d+)-(?P<a1>\d+)|(?P<h2>\d+)-(?P<a2>\d+) awarded", re.IGNORECASE
)
# An award that the note revokes (decision 25). Two forms:
# - the award and the word together: 'award of 3-0 revoked', 'award revoked';
# - the word at the start of a part of the note, after ';', ',', '-' or
#   'but': '[awarded 3-0; ...; decision revoked on appeal]', '[awarded 2-0;
#   later annulled]', '[awarded 2-0 - annulled]'.
# Not: 'annulled; 0-3 awarded' (the old result is annulled), 'a penalty
# award to Karonga was revoked', 'that decision was revoked', and a word
# that is not certain: 'to be annulled?', 'award revoked?'.
_AWARD_REVOKED = re.compile(
    r"\baward(?:ed)?(?: of \d+-\d+)? (?:was )?(?:revoked|annulled)\b(?!\?)"
    r"|(?:[;,\-–]|\bbut) *(?:later |then )?(?:decision )?(?:revoked|annulled)\b(?!\?)",
    re.IGNORECASE,
)
_TAG = re.compile(r"<[^>]+>")
_SPACES = re.compile(r"\s+")


# ---------------------------------------------------------------------------
# Text cleaning and line classifiers
# ---------------------------------------------------------------------------


def _clean(text: str) -> str:
    return _SPACES.sub(" ", html.unescape(_TAG.sub("", text))).strip()


def _clean_line(line: str) -> str:
    """Remove the HTML tags of a line, and keep its spaces and tabs.

    A score with an en dash or an em dash ('1–1') gets a hyphen ('1-1'). A
    score with a mark and no space after it ('3-0*CRE Constantine') gets a
    space after the mark (decision 25).
    """
    text = html.unescape(_TAG.sub("", line)).rstrip()
    text = re.sub(r"(?<=\d)[–—−](?=\d)", "-", text)
    return re.sub(r"(\d-\d{1,2}\*)(?=\S)", r"\1 ", text)


@dataclass(frozen=True)
class _ResultParts:
    home: str
    result: str
    away: str
    rest: str


def _result_parts(line: str) -> _ResultParts | None:
    """Give the parts of a result line, or None (decision 25).

    Two forms: 'Home  2-1 Away  [note]' and 'Home - Away  2-1'. A line is
    not a result line if:
    - it is a table row, or a row of a results grid (3 or more scores, or
      the diagonal mark 'xxx');
    - the away team starts with a second score: a line of a two-leg tie
      ('Etoile du Congo  11-0 5-0 Racing Club Oualembo');
    - a team has ':' (a label) or has no letter;
    - a team starts in lower case and only one space is before the score:
      a part of a sentence ('abandoned at 1-0 in 72'). Some pages have
      team names in lower case, with a wide gap ('kotoko      2-0 Hearts');
    - the score is in a note: '[' is open in the home team, or ']' closes
      in the away team ('[award of 3-0 revoked]');
    - a team is not a club (see _not_a_club()).
    """
    if _TABLE_ROW.match(line) or _COLUMNS_ROW.match(line) or _is_grid_row(line):
        return None
    match = _RESULT_LINE.match(line) or _TEAMS_FIRST.match(line)
    if match is None:
        return None
    home, away = match["home"].strip(), match["away"].strip()
    if _SCORES.match(away) or ":" in home or _not_a_club(home, away):
        return None
    one_space = line[match.end("home") : match.start("result")] == " "
    for team in (home, away):
        if _LETTER.search(team) is None or (one_space and team[:1].islower()):
            return None
    if home.count("[") > home.count("]") or away.count("]") > away.count("["):
        return None
    return _ResultParts(
        home, match["result"].lower(), away, (match["rest"] or "").strip()
    )


def _not_a_club(home: str, away: str) -> bool:
    """True if a "team" of a result line is text that is not a club.

    The forms are in the comment of _PERIOD_TEAM. A line of this kind is not
    a match. If the line has a result word, parse_lines() reports it.
    """
    month = _DATE_RANGE.match(away)
    return (
        _PERIOD_TEAM.search(home) is not None
        or (month is not None and _month(month["mon"]) is not None)
        or any(_ROLE_TEAM.search(team) for team in (home, away))
        or _SENTENCE_START.match(away) is not None
        or _RESULT_WORD_TEAM.match(away) is not None
        or away.startswith("(")
    )


def _has_date_range(line: str) -> bool:
    """True for a line with a range of days, not a score: 'Held 27-29
    November 1992 at Freetown'."""
    found = re.search(r"\d{1,2}-\d{1,2}[ \t]+(?P<text>[^\W\d_]{3,9}\.? \d{4}\b)", line)
    return found is not None and _not_a_club("", found["text"])


def _is_grid_row(line: str) -> bool:
    """True for a row of a results grid: 3 or more scores, or 'xxx'.

    The parser does not count the scores in a note: 'Fovu  1-1 Canon
    [awarded 3-0; originally 1-1]' is a result line.
    """
    text = line.split("[", 1)[0]
    return len(_SCORES.findall(text)) >= 3 or re.search(r"\bxxx\b", text) is not None


def _is_two_leg(line: str) -> bool:
    """True for a line of a two-leg tie: a team, a score, a second score or
    a result word ('4-0  lt  AD Pemba'), a team."""
    return (
        re.search(
            rf"\S[ \t]+(?:{_SCORE})[ \t]+(?:{_SCORE}|{_RESULT_WORDS})[ \t]+[^\W\d_]",
            line,
        )
        is not None
    )


def _is_result(line: str) -> bool:
    """True for a result line.

    A table row (' 1.Enyimba  38 21 9 8 63-22 72') has a score-like text
    too, but it is not a result line. A line with a label and ':' before
    the teams ('Cup Final: Al Mokaoulun 2-0 Al Mehalla') is not a result
    line of the league: a team name never has ':'. A team name has a
    letter: in 'Zamalek  0-0 2-2' (the two results of one team against
    Zamalek), '2-2' is not a team.
    """
    return _result_parts(line) is not None
