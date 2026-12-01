"""HTTP helpers with SSRF protection for fetching untrusted URLs."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

import httpx

USER_AGENT = "AutoApplyAI/0.1 (+job-discovery; contact: local-dev)"
MAX_BYTES = 2_000_000


def _is_public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for info in infos:
        address = info[4][0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            return False
    return True


def validate_public_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    return _is_public_host(parsed.hostname)


_client: httpx.AsyncClient | None = None


def _build_client(trust_env: bool) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(20.0, connect=8.0),
        follow_redirects=False,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/html;q=0.9"},
        limits=httpx.Limits(max_connections=24, max_keepalive_connections=12),
        trust_env=trust_env,
    )


def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        try:
            _client = _build_client(trust_env=True)
        except httpx.InvalidURL:
            # httpx 0.28 parses NO_PROXY entries as URL patterns and crashes on
            # bracketed IPv6 such as "[::1]"; ignoring env proxies still works.
            _client = _build_client(trust_env=False)
    return _client


async def close_client() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


class FetchResult:
    __slots__ = ("status_code", "text", "url", "error", "final_url")

    def __init__(self, status_code: int | None, text: str = "", url: str = "",
                 error: str | None = None, final_url: str | None = None):
        self.status_code = status_code
        self.text = text
        self.url = url
        self.error = error
        self.final_url = final_url or url


async def safe_fetch(url: str, *, max_redirects: int = 3, timeout: float = 6.0) -> FetchResult:
    """Fetch an untrusted URL, refusing private hosts and re-validating redirects.

    Used only for *verification*. A 200 here is a weak signal, never proof that a
    role is open.
    """
    current = url
    for _ in range(max_redirects + 1):
        if not validate_public_url(current):
            return FetchResult(None, url=url, error="blocked_url")
        try:
            response = await get_client().get(
                current, timeout=timeout, follow_redirects=False,
                headers={"Accept": "text/html,application/xhtml+xml"},
            )
        except httpx.HTTPError as exc:
            return FetchResult(None, url=url, error=type(exc).__name__)

        if response.status_code in {301, 302, 303, 307, 308}:
            location = response.headers.get("location")
            if not location:
                return FetchResult(response.status_code, url=url, error="bad_redirect")
            current = str(httpx.URL(current).join(location))
            continue

        text = response.text[:20000] if response.content else ""
        return FetchResult(response.status_code, text=text, url=url, final_url=current)

    return FetchResult(None, url=url, error="too_many_redirects")
