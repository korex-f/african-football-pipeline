"""African Football Leagues Pipeline package."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("african-football-leagues-pipeline")
except PackageNotFoundError:
    __version__ = "2.0.0"

__all__ = ["__version__"]
