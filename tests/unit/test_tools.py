"""Unit tests for the standalone CLI scripts in tools/."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tools.extract_teams import extract_teams_from_file
from tools.format_matches import format_file
from tools.merge_teams import (
    read_teams_from_file,
    save_all_teams,
    save_teams_with_stats,
    season_team_files,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = REPO_ROOT / "tools"


@pytest.mark.parametrize(
    "script_name",
    ["extract_teams.py", "merge_teams.py", "format_matches.py"],
)
def test_tools_scripts_import_from_outside_repo_root(
    script_name: str, tmp_path: Path
) -> None:
    """Each script resolves tools.shared when run directly from another directory."""
    script_path = TOOLS_DIR / script_name
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    probe = (
        "import runpy, sys; "
        f"sys.path[0] = {str(TOOLS_DIR)!r}; "
        f"runpy.run_path({str(script_path)!r}, run_name='loaded_tool')"
    )
    result = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_format_matches_cli_runs_directly(tmp_path: Path) -> None:
    """Running tools/format_matches.py directly does not raise ModuleNotFoundError."""
    missing = tmp_path / "missing.txt"
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    result = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "format_matches.py"), str(missing)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "ModuleNotFoundError" not in result.stderr
    assert "File not found" in result.stdout


def test_season_team_files_excludes_generated_outputs(tmp_path: Path) -> None:
    """season_team_files keeps per-season *_teams.txt files and skips merged outputs."""
    files = [
        str(tmp_path / "2019_teams.txt"),
        str(tmp_path / "2023-24_ng1_teams.txt"),
        str(tmp_path / "all_teams.txt"),
        str(tmp_path / "all_teams_with_stats.txt"),
        str(tmp_path / "notes.txt"),
    ]
    assert season_team_files(files) == [
        str(tmp_path / "2019_teams.txt"),
        str(tmp_path / "2023-24_ng1_teams.txt"),
    ]


def test_read_teams_from_file_skips_comments_and_blank_lines(tmp_path: Path) -> None:
    """read_teams_from_file ignores # comment headers and empty lines."""
    teams_file = tmp_path / "2023-24_teams.txt"
    teams_file.write_text(
        "# All Unique Teams\n"
        "# Total: 2 teams\n"
        "#================================\n"
        "\n"
        "Enyimba FC\n"
        "  # Indented comment\n"
        "Rangers International\n",
        encoding="utf-8",
    )
    assert read_teams_from_file(str(teams_file)) == {
        "Enyimba FC",
        "Rangers International",
    }


def test_save_helpers_do_not_print_success_on_oserror(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Write failures report an error without printing a success message."""
    directory_target = str(tmp_path)

    save_all_teams({"Enyimba FC"}, directory_target, "NPFL")
    out = capsys.readouterr().out
    assert "Error writing" in out
    assert "Saved" not in out

    save_teams_with_stats(
        {"Enyimba FC"}, directory_target, {"Enyimba FC": ["2023-24"]}, "NPFL"
    )
    out = capsys.readouterr().out
    assert "Error writing" in out
    assert "Saved" not in out

    source_file = tmp_path / "season.txt"
    source_file.write_text(
        "    15:00  Enyimba FC  v  Rangers FC  1-0\n", encoding="utf-8"
    )
    format_file(str(source_file), output_file=directory_target)
    out = capsys.readouterr().out
    assert "Error writing" in out
    assert "Formatted:" not in out


def test_extract_teams_handles_football_txt_headers_and_short_names(
    tmp_path: Path,
) -> None:
    """extract_teams_from_file skips Football.TXT headers and keeps 2-letter names."""
    match_file = tmp_path / "2024-25_gh1.txt"
    match_file.write_text(
        "= Ghana | Premier League 2024/2025\n"
        "\n"
        "# Matches    3\n"
        "\n"
        "▪ Matchday 1\n"
        "▪ Playoff: Ignored A v Ignored B\n"
        "  Sun Feb 12 2025\n"
        "    15:00  Aduana FC        v Ashanti Gold SC  1-0 (0-0)\n"
        "           Medeama SC       v Tema Youth FC    3-0 [awarded]\n"
        "    16.00  AS               v US               2-1\n"
        "» Matchday 2\n"
        "    15:00  Hearts of Oak    v Kotoko           0-0\n",
        encoding="utf-8",
    )

    teams = extract_teams_from_file(str(match_file))
    assert teams == {
        "Aduana FC",
        "Ashanti Gold SC",
        "Medeama SC",
        "Tema Youth FC",
        "AS",
        "US",
        "Hearts of Oak",
        "Kotoko",
    }
