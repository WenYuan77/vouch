"""Fetching pages from a storefront a visitor typed in.

The address comes from an anonymous visitor, so this module assumes it is
hostile until shown otherwise:

* only ``https`` on the default port, and only to a public DNS name;
* the name is resolved here and every address it maps to must be public. The
  connection is then made to that exact address (with the real name for TLS
  and the Host header), so a second DNS answer cannot redirect it to an
  internal service;
* redirects are followed by hand, a few at most, and each hop goes through the
  same checks;
* responses are streamed with a byte cap and a wall-clock deadline;
* ``robots.txt`` is read first and honoured for every path.
"""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
import time
from dataclasses import dataclass, field
from typing import Self
from urllib.parse import urljoin, urlsplit

import httpx

MAX_REDIRECTS = 3
_HOST = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
# Names that never belong to a public storefront, whatever they resolve to.
_BLOCKED_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home", ".corp", ".test")


class FetchError(Exception):
    """A fetch that was refused or failed, with a code the UI can explain."""

    def __init__(self, code: str, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def normalize_host(raw: str) -> str:
    """Turn what a visitor typed ("Allbirds.com/products/x", a full URL...) into a bare host name.

    Raises ``FetchError("bad_url")`` for anything that is not a plain public domain name.
    """
    text = raw.strip().lower()
    if not text or len(text) > 300 or any(c.isspace() for c in text):
        raise FetchError("bad_url", "That does not look like a store address.")
    if "://" not in text:
        text = "https://" + text
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError as exc:
        raise FetchError("bad_url", "That does not look like a store address.") from exc
    if parts.scheme not in ("http", "https") or parts.username or parts.password:
        raise FetchError("bad_url", "That does not look like a store address.")
    if port not in (None, 443, 80):
        raise FetchError("bad_url", "Store addresses with a port number are not supported.")
    host = (parts.hostname or "").rstrip(".")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise FetchError("bad_url", "That does not look like a store address.") from exc
    if not _HOST.match(host) or host.endswith(_BLOCKED_SUFFIXES):
        raise FetchError("bad_url", "That does not look like a public store address.")
    return host


def is_public_address(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


async def resolve_public(host: str) -> str:
    """Resolve ``host`` and return one address to connect to. Every answer must be public."""
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise FetchError("not_found", f"Could not find {host}.") from exc
    addresses = [info[4][0] for info in infos]
    if not addresses or not all(is_public_address(a) for a in addresses):
        raise FetchError("bad_url", "That address does not point to a public website.")
    v4 = [a for a in addresses if ":" not in a]
    return v4[0] if v4 else addresses[0]


# ------------------------------------------------------------------ robots.txt


def _pattern(rule: str) -> re.Pattern[str]:
    """A robots.txt path rule as a regex: ``*`` matches anything, a trailing ``$`` anchors."""
    anchored = rule.endswith("$")
    body = rule[:-1] if anchored else rule
    regex = "".join(".*" if ch == "*" else re.escape(ch) for ch in body)
    return re.compile(regex + ("$" if anchored else ""))


@dataclass
class Robots:
    """The rules of one robots.txt that apply to one crawler.

    Follows the common convention: the most specific user-agent group wins,
    and within it the longest matching rule decides, with Allow winning ties.
    """

    rules: list[tuple[bool, str]] = field(default_factory=list)  # (allow, path pattern)

    @classmethod
    def parse(cls, text: str, token: str) -> Robots:
        token = token.lower()
        groups: list[tuple[list[str], list[tuple[bool, str]]]] = []
        agents: list[str] = []
        rules: list[tuple[bool, str]] = []
        in_rules = False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            key, value = (part.strip() for part in line.split(":", 1))
            key = key.lower()
            if key == "user-agent":
                if in_rules:
                    groups.append((agents, rules))
                    agents, rules, in_rules = [], [], False
                agents.append(value.lower())
            elif key in ("allow", "disallow"):
                in_rules = True
                if value:  # an empty Disallow allows everything
                    rules.append((key == "allow", value))
        if agents:
            groups.append((agents, rules))

        named = [r for a, r in groups if any(x != "*" and x in token for x in a)]
        chosen = named or [r for a, r in groups if "*" in a]
        return cls([rule for group in chosen for rule in group])

    def allows(self, path: str) -> bool:
        best_len, allowed = -1, True
        for allow, rule in self.rules:
            if _pattern(rule).match(path):
                length = len(rule)
                if length > best_len or (length == best_len and allow):
                    best_len, allowed = length, allow
        return allowed


# --------------------------------------------------------------------- fetcher


@dataclass
class Page:
    url: str
    status: int
    content_type: str
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


class Fetcher:
    """One visitor-supplied store, fetched politely and safely."""

    def __init__(
        self,
        host: str,
        *,
        user_agent: str,
        robots_token: str,
        timeout_s: float = 12.0,
        pause_s: float = 0.6,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver=resolve_public,
    ) -> None:
        self.host = host
        self.user_agent = user_agent
        self.robots_token = robots_token
        self.timeout_s = timeout_s
        self.pause_s = pause_s
        self._resolver = resolver
        self._client = httpx.AsyncClient(
            transport=transport,
            follow_redirects=False,
            timeout=httpx.Timeout(timeout_s, connect=6.0),
            headers={"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"},
        )
        self._robots: dict[str, Robots] = {}
        self._last_request = 0.0
        self.requests = 0

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._client.aclose()

    async def _robots_for(self, host: str) -> Robots:
        if host not in self._robots:
            try:
                page = await self._get(host, "/robots.txt", max_bytes=500_000, accept="text/plain")
                rules = Robots.parse(page.text, self.robots_token) if page.status == 200 else None
            except FetchError as exc:
                if exc.code == "bad_url":
                    raise
                rules = None
            # No robots.txt (or an unreadable one) places no restriction.
            self._robots[host] = rules or Robots()
        return self._robots[host]

    async def allowed(self, path: str) -> bool:
        return (await self._robots_for(self.host)).allows(path)

    async def get(self, path: str, *, max_bytes: int, accept: str) -> Page:
        """GET ``https://{host}{path}``, following a few same-rules redirects.

        Raises ``FetchError`` with code ``robots`` if the store's robots.txt
        disallows the path, ``blocked`` / ``rate_limited`` / ``not_found`` /
        ``unavailable`` for HTTP failures, ``too_large`` past the byte cap.
        """
        host, target = self.host, path
        for _ in range(MAX_REDIRECTS + 1):
            if not (await self._robots_for(host)).allows(target):
                raise FetchError("robots", f"{host} asks crawlers not to read {target}.")
            page = await self._get(host, target, max_bytes=max_bytes, accept=accept)
            if page.status not in (301, 302, 303, 307, 308):
                return self._checked(page)
            location = page.content_type  # _get stores the Location header here for redirects
            parts = urlsplit(urljoin(f"https://{host}{target}", location))
            if parts.scheme != "https":
                raise FetchError("unavailable", "The store redirected to an insecure address.")
            host = normalize_host(parts.netloc)
            target = parts.path or "/"
            if parts.query:
                target += "?" + parts.query
            if host != self.host and target.split("?")[0] == path.split("?")[0]:
                # The store lives on another name (allbirds.com -> www.allbirds.com).
                self.host = host
        raise FetchError("unavailable", "The store redirected too many times.")

    @staticmethod
    def _checked(page: Page) -> Page:
        if page.status == 200:
            return page
        if page.status in (401, 403):
            raise FetchError("blocked", "The store refused the request.", page.status)
        if page.status == 429:
            raise FetchError("rate_limited", "The store is rate limiting requests.", page.status)
        if page.status in (404, 410):
            raise FetchError("not_found", "The store has no such page.", page.status)
        raise FetchError("unavailable", f"The store answered with HTTP {page.status}.", page.status)

    async def _get(self, host: str, target: str, *, max_bytes: int, accept: str) -> Page:
        wait = self.pause_s - (time.monotonic() - self._last_request)
        if wait > 0:
            await asyncio.sleep(wait)
        address = await self._resolver(host)
        literal = f"[{address}]" if ":" in address else address
        self.requests += 1
        deadline = time.monotonic() + self.timeout_s * 2
        try:
            async with self._client.stream(
                "GET",
                f"https://{literal}{target}",
                headers={"Host": host, "Accept": accept},
                extensions={"sni_hostname": host},
            ) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    return Page(
                        f"https://{host}{target}",
                        response.status_code,
                        response.headers.get("location", ""),
                        b"",
                    )
                chunks: list[bytes] = []
                size = 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        raise FetchError("too_large", "The store sent more data than expected.")
                    if time.monotonic() > deadline:
                        raise FetchError("unavailable", "The store took too long to answer.")
                    chunks.append(chunk)
                return Page(
                    f"https://{host}{target}",
                    response.status_code,
                    response.headers.get("content-type", ""),
                    b"".join(chunks),
                )
        except httpx.TimeoutException as exc:
            raise FetchError("unavailable", "The store took too long to answer.") from exc
        except httpx.HTTPError as exc:
            raise FetchError("unavailable", "Could not connect to the store.") from exc
        finally:
            self._last_request = time.monotonic()
