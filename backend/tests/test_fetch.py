"""Reading a visitor-supplied address safely: what is accepted, where the
connection really goes, and what a store's robots.txt can forbid."""

from __future__ import annotations

import httpx
import pytest

from app.fetch import Fetcher, FetchError, Robots, is_public_address, normalize_host

from .conftest import PUBLIC_IP, public_resolver, store_pages, store_transport


@pytest.mark.parametrize(
    ("typed", "host"),
    [
        ("allbirds.com", "allbirds.com"),
        ("  HTTPS://WWW.Allbirds.com/products/wool-runner?x=1 ", "www.allbirds.com"),
        ("http://shop.example.co.uk", "shop.example.co.uk"),
        ("allbirds.com:443", "allbirds.com"),
        ("allbirds.com.", "allbirds.com"),
    ],
)
def test_normalize_host_accepts_what_people_type(typed: str, host: str) -> None:
    assert normalize_host(typed) == host


@pytest.mark.parametrize(
    "typed",
    [
        "",
        "localhost",
        "127.0.0.1",
        "http://169.254.169.254/latest/meta-data",
        "[::1]",
        "10.0.0.5",
        "router.local",
        "db.internal",
        "allbirds.com:8080",
        "user:pass@allbirds.com",
        "ftp://allbirds.com",
        "file:///etc/passwd",
        "all birds.com",
        "x" * 400 + ".com",
    ],
)
def test_normalize_host_rejects_anything_but_a_public_name(typed: str) -> None:
    with pytest.raises(FetchError) as caught:
        normalize_host(typed)
    assert caught.value.code == "bad_url"


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("93.184.216.34", True),
        ("2606:4700::6810:84e5", True),
        ("127.0.0.1", False),
        ("10.1.2.3", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),  # cloud metadata
        ("100.64.0.1", False),  # carrier-grade NAT
        ("::1", False),
        ("fd00::1", False),
        ("::ffff:127.0.0.1", False),  # IPv4-mapped loopback
        ("224.0.0.1", False),
        ("not-an-address", False),
    ],
)
def test_only_global_addresses_are_public(address: str, public: bool) -> None:
    assert is_public_address(address) is public


def make_fetcher(
    pages: dict, seen: list | None = None, host: str = "tidewater.example.com"
) -> Fetcher:
    return Fetcher(
        host,
        user_agent="test-agent",
        robots_token="storefront-assistant-demo",
        pause_s=0,
        transport=store_transport(pages, seen),
        resolver=public_resolver,
    )


async def test_connects_to_the_resolved_address_with_the_store_as_host() -> None:
    seen: list[httpx.Request] = []
    async with make_fetcher(store_pages(), seen) as fetcher:
        page = await fetcher.get("/meta.json", max_bytes=10_000, accept="application/json")
    assert page.status == 200
    # The socket goes to the address that was checked, not to a second DNS answer.
    assert {request.url.host for request in seen} == {PUBLIC_IP}
    assert {request.headers["host"] for request in seen} == {"tidewater.example.com"}
    assert seen[-1].extensions["sni_hostname"] == "tidewater.example.com"
    assert seen[-1].headers["user-agent"] == "test-agent"


async def test_redirect_to_a_private_name_is_refused() -> None:
    pages = store_pages(
        **{"/meta.json": (302, "", "https://internal.tidewater.example.com/meta.json")}
    )
    async with make_fetcher(pages) as fetcher:
        with pytest.raises(FetchError) as caught:
            await fetcher.get("/meta.json", max_bytes=10_000, accept="application/json")
    assert caught.value.code == "bad_url"


async def test_redirect_to_plain_http_is_refused() -> None:
    pages = store_pages(**{"/meta.json": (301, "", "http://tidewater.example.com/meta.json")})
    async with make_fetcher(pages) as fetcher:
        with pytest.raises(FetchError) as caught:
            await fetcher.get("/meta.json", max_bytes=10_000, accept="application/json")
    assert caught.value.code == "unavailable"


async def test_redirect_loop_gives_up() -> None:
    pages = store_pages(**{"/meta.json": (302, "", "/meta.json")})
    async with make_fetcher(pages) as fetcher:
        with pytest.raises(FetchError) as caught:
            await fetcher.get("/meta.json", max_bytes=10_000, accept="application/json")
    assert caught.value.code == "unavailable"


async def test_store_that_moved_to_www_is_followed_and_remembered() -> None:
    seen: list[httpx.Request] = []
    pages = store_pages()
    target = pages["/meta.json"]

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/meta.json" and request.headers["host"] == "tidewater.example.com":
            return httpx.Response(
                301, headers={"location": "https://www.tidewater.example.com/meta.json"}
            )
        if request.url.path == "/meta.json":
            return httpx.Response(200, headers={"content-type": target[1]}, content=target[2])
        return httpx.Response(404)

    fetcher = Fetcher(
        "tidewater.example.com",
        user_agent="t",
        robots_token="storefront-assistant-demo",
        pause_s=0,
        transport=httpx.MockTransport(handler),
        resolver=public_resolver,
    )
    async with fetcher:
        page = await fetcher.get("/meta.json", max_bytes=10_000, accept="application/json")
    assert page.status == 200
    assert fetcher.host == "www.tidewater.example.com"


async def test_response_larger_than_the_cap_is_abandoned() -> None:
    pages = store_pages(**{"/meta.json": (200, "application/json", "x" * 5000)})
    async with make_fetcher(pages) as fetcher:
        with pytest.raises(FetchError) as caught:
            await fetcher.get("/meta.json", max_bytes=1000, accept="application/json")
    assert caught.value.code == "too_large"


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (403, "blocked"),
        (401, "blocked"),
        (429, "rate_limited"),
        (404, "not_found"),
        (503, "unavailable"),
    ],
)
async def test_http_failures_map_to_codes(status: int, code: str) -> None:
    pages = store_pages(**{"/meta.json": (status, "text/plain", "no")})
    async with make_fetcher(pages) as fetcher:
        with pytest.raises(FetchError) as caught:
            await fetcher.get("/meta.json", max_bytes=10_000, accept="application/json")
    assert caught.value.code == code


async def test_robots_disallow_stops_the_request_before_it_is_made() -> None:
    seen: list[httpx.Request] = []
    robots = "User-agent: *\nDisallow: /products.json\n"
    async with make_fetcher(
        store_pages(**{"/robots.txt": (200, "text/plain", robots)}), seen
    ) as fetcher:
        with pytest.raises(FetchError) as caught:
            await fetcher.get(
                "/products.json?limit=250&page=1", max_bytes=10_000, accept="application/json"
            )
    assert caught.value.code == "robots"
    assert [request.url.path for request in seen] == ["/robots.txt"]


async def test_missing_robots_file_places_no_restriction() -> None:
    async with make_fetcher(store_pages(**{"/robots.txt": (404, "text/plain", "")})) as fetcher:
        assert await fetcher.allowed("/products.json")


# ------------------------------------------------------------------ robots.txt

SHOPIFY_ROBOTS = """
# we use Shopify as our ecommerce platform
User-agent: *
Disallow: /admin
Disallow: /cart
Disallow: /checkout
Disallow: /collections/*sort_by*
Disallow: /*/collections/*+*
Allow: /collections/all$
Disallow: /search

User-agent: adsbot-google
Disallow: /checkouts/

User-agent: Nutch
Disallow: /
"""


def test_robots_default_group_applies_to_an_unnamed_crawler() -> None:
    robots = Robots.parse(SHOPIFY_ROBOTS, "storefront-assistant-demo")
    assert robots.allows("/products.json?limit=250&page=1")
    assert robots.allows("/policies/refund-policy")
    assert not robots.allows("/cart")
    assert not robots.allows("/collections/shoes?sort_by=price")
    assert robots.allows("/collections/shoes")


def test_robots_named_group_replaces_the_default() -> None:
    text = "User-agent: *\nDisallow:\n\nUser-agent: storefront-assistant\nDisallow: /\n"
    assert not Robots.parse(text, "storefront-assistant-demo").allows("/products.json")
    assert Robots.parse(text, "some-other-bot").allows("/products.json")


def test_robots_longest_rule_wins_and_allow_wins_ties() -> None:
    robots = Robots.parse(
        "User-agent: *\nDisallow: /products\nAllow: /products.json\nDisallow: /a\nAllow: /a\n", "x"
    )
    assert robots.allows("/products.json")
    assert not robots.allows("/products/secret")
    assert robots.allows("/a")


def test_robots_end_anchor_and_wildcard() -> None:
    robots = Robots.parse("User-agent: *\nDisallow: /*.json$\n", "x")
    assert not robots.allows("/products.json")
    assert robots.allows("/products.json?page=2")


def test_robots_empty_disallow_and_comments_allow_everything() -> None:
    assert Robots.parse("User-agent: *  # everyone\nDisallow:   # nothing\n", "x").allows(
        "/anything"
    )
    assert Robots.parse("", "x").allows("/anything")
