"""
paths.py — Explicit filesystem layout derived from one project root.

Passing a ProjectPaths object avoids mutating process-global working directory
state (os.chdir) in Airflow tasks and tests.
"""

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ProjectPaths:
    """Filesystem locations derived from a single project root directory."""

    root: Path = Path(".")

    @classmethod
    def from_env(
        cls,
        folder: str | Path | None = None,
        default: str | Path = ".",
    ) -> "ProjectPaths":
        """Build ProjectPaths from an explicit folder, PROJECT_DIR, or default."""
        target = (
            folder if folder is not None else (os.environ.get("PROJECT_DIR") or default)
        )
        return cls(Path(target))

    @property
    def leagues_file(self) -> Path:
        return self.root / "config" / "leagues.yaml"

    @property
    def canonical_teams_dir(self) -> Path:
        return self.root / "config" / "canonical_teams"

    @property
    def raw_sources_dir(self) -> Path:
        return self.root / "data" / "sources"

    @property
    def json_dir(self) -> Path:
        return self.root / "data" / "raw"

    @property
    def submission_dir(self) -> Path:
        return self.root / "data" / "submission"

    @property
    def logs_dir(self) -> Path:
        return self.root / "data" / "logs" / "pipeline"
