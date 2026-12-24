"""Global Sports Archive (gsa) source adapter package."""

from african_football.sources.gsa.adapter import GsaAdapter
from african_football.sources.gsa.http import GsaHttp

__all__ = ["GsaAdapter", "GsaHttp"]
