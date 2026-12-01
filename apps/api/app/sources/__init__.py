"""Source registry: the single place that knows which adapters exist."""

from __future__ import annotations

from app.models.enums import JobKind
from app.sources.adzuna import adzuna
from app.sources.arbeitnow import ArbeitnowSource
from app.sources.ashby import AshbySource
from app.sources.base import JobSource
from app.sources.greenhouse import GreenhouseSource
from app.sources.himalayas import HimalayasSource
from app.sources.jobicy import JobicySource
from app.sources.jooble import jooble
from app.sources.jsearch import jsearch
from app.sources.lever import LeverSource
from app.sources.remoteok import RemoteOkSource
from app.sources.remotive import RemotiveSource
from app.sources.weworkremotely import weworkremotely
from app.sources.workingnomads import WorkingNomadsSource

SOURCES: dict[str, JobSource] = {
    "greenhouse": GreenhouseSource(),
    "lever": LeverSource(),
    "ashby": AshbySource(),
    "remotive": RemotiveSource(),
    "arbeitnow": ArbeitnowSource(),
    "himalayas": HimalayasSource(),
    "remoteok": RemoteOkSource(),
    "jobicy": JobicySource(),
    "workingnomads": WorkingNomadsSource(),
    "weworkremotely": weworkremotely,
}
# Key-gated feeds are advertised only when their credentials exist, so the UI
# status panel never shows a permanently broken source.
if adzuna.configured:
    SOURCES["adzuna"] = adzuna
if jooble.configured:
    SOURCES["jooble"] = jooble
if jsearch.configured:
    SOURCES["jsearch"] = jsearch

SOURCE_META = {
    key: {
        "key": key,
        "display_name": source.display_name,
        "kind": source.kind.value if isinstance(source.kind, JobKind) else str(source.kind),
        "base_url": source.base_url,
        "attribution": source.attribution,
        # Aggregators cannot give an authoritative open/closed signal.
        "authoritative": source.kind == JobKind.ats_board,
    }
    for key, source in SOURCES.items()
}


def get_source(key: str) -> JobSource | None:
    return SOURCES.get(key)


__all__ = ["SOURCES", "SOURCE_META", "get_source"]
