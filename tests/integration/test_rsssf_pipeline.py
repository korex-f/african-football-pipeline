"""
Integration tests: collect_season() with the RSSSF adapter and the pipeline
database (roadmap step 4, part 4).

The raw store has the page before the run, thus the adapter does not use the
network. The page is the fixture nig2024.html (NPFL 2023/24).
"""

import asyncio
from pathlib import Path

import psycopg
import pytest

from african_football.db.loader import LoadSummary
from african_football.models.season_model import SeasonRecord, SeasonStatus
from african_football.pipeline.source_manager import collect_season
from african_football.sources.raw_store import RawStore
from african_football.sources.rsssf.http import decode_page
from african_football.utils.logger import PipelineLogger

pytestmark = pytest.mark.db

PAGE_URL = "https://www.rsssf.org/tablesn/nig2024.html"
FIXTURE = (
    Path(__file__).parent.parent / "fixtures" / "rsssf" / "seasons" / "nig2024.html"
)
SEASON = SeasonRecord(
    season="2023/2024",
    start_year=2023,
    end_year=2024,
    status=SeasonStatus.COMPLETED,
    url=PAGE_URL,
)


def _run(nigeria_npfl, tmp_path: Path, database_url: str) -> LoadSummary:
    store = RawStore(tmp_path, "rsssf", nigeria_npfl.code, SEASON.season)
    store.save(
        PAGE_URL,
        "nig2024.html",
        decode_page(FIXTURE.read_bytes()),
        nigeria_npfl.timezone,
    )

    return asyncio.run(
        collect_season(
            nigeria_npfl,
            SeasonRecord(**vars(SEASON)),
            "rsssf",
            PipelineLogger(log_dir=str(tmp_path / "logs")),
            database_url=database_url,
            raw_root=tmp_path,
        )
    )


def test_rsssf_run_writes_the_matches_and_the_table(
    pipeline_database, nigeria_npfl, tmp_path
):
    summary = _run(nigeria_npfl, tmp_path, pipeline_database)

    # 20 teams: 380 matches, and 1 replay of an abandoned match.
    assert summary.matches_parsed == 381
    assert summary.table_rows == 20
    with psycopg.connect(pipeline_database) as conn:
        run = conn.execute("SELECT source, status FROM collection_runs").fetchall()
        tables = conn.execute(
            "SELECT count(*) FROM source_tables WHERE source = 'rsssf'"
        ).fetchone()
        matches = conn.execute(
            "SELECT count(*) FROM source_matches WHERE source = 'rsssf'"
        ).fetchone()
    assert run == [("rsssf", "succeeded")]
    assert tables == (20,)
    assert matches == (381,)


def test_second_rsssf_run_changes_nothing(pipeline_database, nigeria_npfl, tmp_path):
    _run(nigeria_npfl, tmp_path, pipeline_database)
    summary = _run(nigeria_npfl, tmp_path, pipeline_database)

    assert (summary.matches_new, summary.matches_not_seen) == (0, 0)
