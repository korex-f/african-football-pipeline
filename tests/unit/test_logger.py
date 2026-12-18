"""
test_logger.py — Unit tests for PipelineLogger.
"""

import os

from african_football.utils.logger import PipelineLogger


def test_loggers_created_back_to_back_use_distinct_files(tmp_path) -> None:
    first = PipelineLogger(log_dir=tmp_path)
    second = PipelineLogger(log_dir=tmp_path)

    assert first.log_file != second.log_file
    assert f"_{os.getpid()}_" in first.log_file.name
    assert f"_{os.getpid()}_" in second.log_file.name

    first.log("from first", to_console=False)
    second.log("from second", to_console=False)

    assert "from first" in first.log_file.read_text(encoding="utf-8")
    assert "from second" not in first.log_file.read_text(encoding="utf-8")
    assert "from second" in second.log_file.read_text(encoding="utf-8")
