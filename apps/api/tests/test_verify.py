"""Verification states against mocked provider responses."""

from __future__ import annotations

import httpx
import respx

from app.sources.base import CompanyRef
from app.sources.greenhouse import BASE as GREENHOUSE
from app.sources.greenhouse import GreenhouseSource


async def test_greenhouse_200_is_open():
    adapter = GreenhouseSource()
    with respx.mock(assert_all_called=True) as mock:
        mock.get(f"{GREENHOUSE}/figma/jobs/141").mock(
            return_value=httpx.Response(200, json={"id": 141})
        )
        result = await adapter.verify(CompanyRef("figma", "Figma"), "141",
                                      "https://boards.greenhouse.io/figma/jobs/141")
    assert result.status == "open"
    assert result.method == "board_api_200"


async def test_greenhouse_404_is_closed():
    adapter = GreenhouseSource()
    with respx.mock(assert_all_called=True) as mock:
        mock.get(f"{GREENHOUSE}/figma/jobs/141").mock(return_value=httpx.Response(404))
        result = await adapter.verify(CompanyRef("figma", "Figma"), "141", "")
    assert result.status == "closed"


async def test_greenhouse_403_stays_unverified():
    adapter = GreenhouseSource()
    with respx.mock(assert_all_called=True) as mock:
        mock.get(f"{GREENHOUSE}/figma/jobs/141").mock(return_value=httpx.Response(403))
        result = await adapter.verify(CompanyRef("figma", "Figma"), "141", "")
    assert result.status == "unverified"


async def test_greenhouse_timeout_stays_unverified():
    adapter = GreenhouseSource()
    with respx.mock(assert_all_called=True) as mock:
        mock.get(f"{GREENHOUSE}/figma/jobs/141").mock(side_effect=httpx.ConnectTimeout("slow"))
        result = await adapter.verify(CompanyRef("figma", "Figma"), "141", "")
    assert result.status == "unverified"


async def test_aggregator_verify_never_claims_open():
    from app.sources.remotive import RemotiveSource

    adapter = RemotiveSource()
    with respx.mock(assert_all_called=True) as mock:
        mock.get("https://remotive.com/jobs/123").mock(
            return_value=httpx.Response(200, text="<html>role</html>")
        )
        result = await adapter.verify(None, "123", "https://remotive.com/jobs/123")
    assert result.status == "unverified"


async def test_aggregator_verify_404_is_closed():
    from app.sources.remotive import RemotiveSource

    adapter = RemotiveSource()
    with respx.mock(assert_all_called=True) as mock:
        mock.get("https://remotive.com/jobs/999").mock(return_value=httpx.Response(404))
        result = await adapter.verify(None, "999", "https://remotive.com/jobs/999")
    assert result.status == "closed"
