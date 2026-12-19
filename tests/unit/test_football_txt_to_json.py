"""Tests for scripts/football_txt_to_json.rb (OpenFootball parser JSON bridge)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "football_txt_to_json.rb"
RUBY = shutil.which("ruby")


def _has_ruby_fbtok() -> bool:
    if RUBY is None:
        return False
    probe = subprocess.run(
        [RUBY, "-e", "require 'fbtok'"],
        capture_output=True,
        text=True,
        check=False,
    )
    return probe.returncode == 0


pytestmark = pytest.mark.skipif(
    not _has_ruby_fbtok(),
    reason="Ruby with gem 'fbtok' is not installed in this environment",
)


def test_football_txt_to_json_converts_valid_file_and_records_errors(
    tmp_path: Path,
) -> None:
    """Valid Football.TXT files produce match lists; broken files produce error entries."""
    source_dir = tmp_path / "samples"
    ghana_dir = source_dir / "ghana"
    ghana_dir.mkdir(parents=True)

    (ghana_dir / "2017_gh1.txt").write_text(
        "= Ghana | Premier League 2017\n"
        "\n"
        "# Date       Sun Feb 12 2017 - Sun Feb 12 2017 (1d)\n"
        "# Teams      2\n"
        "# Matches    1\n"
        "\n"
        "▪ Matchday 1\n"
        "  Sun Feb 12 2017\n"
        "    15:00  Aduana FC        v Ashanti Gold SC  1-0 (0-0)\n",
        encoding="utf-8",
    )
    (ghana_dir / "broken.txt").write_text(
        "not a valid football.txt file\n[[[ broken",
        encoding="utf-8",
    )

    assert RUBY is not None
    out_json = tmp_path / "out.json"
    result = subprocess.run(
        [RUBY, str(SCRIPT), str(source_dir), str(out_json)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(out_json.read_text(encoding="utf-8"))

    assert data["ghana/2017_gh1.txt"] == [
        {
            "date": "2017-02-12",
            "team1": "Aduana FC",
            "team2": "Ashanti Gold SC",
            "score": [1, 0],
            "status": None,
        }
    ]
    assert "ghana/broken.txt" in data
