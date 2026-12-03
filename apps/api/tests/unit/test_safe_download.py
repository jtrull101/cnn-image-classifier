"""Downloads reach only public HTTPS hosts, on every redirect hop, within size and time limits."""

import time
from collections.abc import Callable, Iterator
from itertools import count
from pathlib import Path

import httpx
import pytest

from img_classifier_api.safe_download import (
    DownloadLimits,
    DownloadRefused,
    Network,
    download,
    is_public_address,
)

pytestmark = pytest.mark.unit

_PUBLIC = "93.184.216.34"
_OTHER_PUBLIC = "1.1.1.1"
_LIMITS = DownloadLimits(max_bytes=1000, max_seconds=60.0)
_URL = "https://files.example.com/data.zip"

Handler = Callable[[httpx.Request], httpx.Response]


def _network(
    handler: Handler,
    hosts: dict[str, list[str]] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> Network:
    """A fake network: ``hosts`` resolve as given, anything else to one public address."""
    table = hosts or {}
    return Network(
        resolve=lambda host, port: table.get(host, [_PUBLIC]),
        transport=httpx.MockTransport(handler),
        clock=clock,
    )


def _ok(request: httpx.Request) -> httpx.Response:
    """A small successful download."""
    return httpx.Response(200, content=b"payload")


@pytest.mark.parametrize(
    ("address", "public"),
    [
        (_PUBLIC, True),
        ("2606:4700:4700::1111", True),
        ("127.0.0.1", False),
        ("127.9.9.9", False),
        ("0.0.0.0", False),
        ("10.0.0.5", False),
        ("172.16.0.1", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("224.0.0.1", False),
        ("255.255.255.255", False),
        ("::1", False),
        ("::", False),
        ("fe80::1", False),
        ("fe80::1%eth0", False),
        ("fd00::1", False),
        ("ff02::1", False),
        ("::ffff:127.0.0.1", False),
        ("::ffff:169.254.169.254", False),
        ("64:ff9b::a9fe:a9fe", False),
        ("2002:7f00:1::", False),
        ("not-an-address", False),
    ],
)
def test_only_public_addresses_are_allowed(address: str, public: bool) -> None:
    """Loopback, private, link-local, multicast and embedded-IPv4 forms are all refused."""
    assert is_public_address(address) is public


def test_the_connection_is_pinned_to_the_checked_address(tmp_path: Path) -> None:
    """The request goes to the resolved IP, keeping the host for the Host header and TLS name."""
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _ok(request)

    download(_URL, tmp_path / "f", {}, _LIMITS, _network(record))

    request = seen[0]
    assert (
        request.url.host,
        request.headers["Host"],
        request.extensions["sni_hostname"],
        (tmp_path / "f").read_bytes(),
    ) == (_PUBLIC, "files.example.com", "files.example.com", b"payload")


def test_dns_is_resolved_once_per_hop(tmp_path: Path) -> None:
    """A name that changes its answer after the check cannot redirect the connection."""
    answers = iter([[_PUBLIC], ["127.0.0.1"]])
    network = Network(resolve=lambda h, p: next(answers), transport=httpx.MockTransport(_ok))

    download(_URL, tmp_path / "f", {}, _LIMITS, network)

    assert next(answers) == ["127.0.0.1"]


@pytest.mark.parametrize(
    "url",
    [
        "http://files.example.com/a",
        "ftp://files.example.com/a",
        "https://user:pw@files.example.com/a",
        "https:///nohost",
        "https://[bad/a",
    ],
)
def test_unacceptable_urls_are_refused_without_a_request(tmp_path: Path, url: str) -> None:
    """Only plain https URLs with a host and no embedded credentials are fetched."""
    seen: list[httpx.Request] = []

    with pytest.raises(DownloadRefused):
        download(url, tmp_path / "f", {}, _LIMITS, _network(lambda r: seen.append(r) or _ok(r)))

    assert seen == []


@pytest.mark.parametrize(
    "addresses",
    [
        pytest.param(["127.0.0.1"], id="loopback"),
        pytest.param(["169.254.169.254"], id="metadata"),
        pytest.param([_PUBLIC, "10.0.0.1"], id="one-private-among-public"),
        pytest.param([], id="no-answer"),
    ],
)
def test_hosts_resolving_to_non_public_addresses_are_refused(
    tmp_path: Path, addresses: list[str]
) -> None:
    """Every address of the host must be public."""
    with pytest.raises(DownloadRefused):
        download(_URL, tmp_path / "f", {}, _LIMITS, _network(_ok, {"files.example.com": addresses}))


def test_a_resolution_failure_is_refused(tmp_path: Path) -> None:
    """An unknown host is a refusal, not a raw socket error."""

    def fail(host: str, port: int) -> list[str]:
        raise OSError("nope")

    with pytest.raises(DownloadRefused):
        download(_URL, tmp_path / "f", {}, _LIMITS, Network(resolve=fail))


@pytest.mark.parametrize(
    "location",
    ["https://internal.example.com/x", "http://files.example.com/x", "https://127.0.0.1/x"],
)
def test_every_redirect_hop_is_checked(tmp_path: Path, location: str) -> None:
    """A public URL cannot bounce the download to a private host or to plaintext."""
    hosts = {"internal.example.com": ["10.1.2.3"], "127.0.0.1": ["127.0.0.1"]}

    def bounce(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": location})

    with pytest.raises(DownloadRefused):
        download(_URL, tmp_path / "f", {}, _LIMITS, _network(bounce, hosts))


@pytest.mark.parametrize(
    ("location", "kept"),
    [
        pytest.param("/next", True, id="same-origin-relative"),
        pytest.param("https://cdn.example.net/next", False, id="other-host"),
        pytest.param("https://files.example.com:8443/next", False, id="other-port"),
    ],
)
def test_authorization_follows_only_to_the_same_origin(
    tmp_path: Path, location: str, kept: bool
) -> None:
    """A redirect elsewhere never receives the caller's credential."""
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("Authorization"))
        if len(seen) == 1:
            return httpx.Response(302, headers={"Location": location})
        return _ok(request)

    hosts = {"cdn.example.net": [_OTHER_PUBLIC]}
    download(_URL, tmp_path / "f", {"Authorization": "Bearer t"}, _LIMITS, _network(handler, hosts))

    assert seen == ["Bearer t", "Bearer t" if kept else None]


def test_endless_redirects_are_refused(tmp_path: Path) -> None:
    """A redirect loop ends after a fixed number of hops."""
    hops = count()

    def loop(request: httpx.Request) -> httpx.Response:
        next(hops)
        return httpx.Response(302, headers={"Location": "/again"})

    with pytest.raises(DownloadRefused, match="redirect"):
        download(_URL, tmp_path / "f", {}, _LIMITS, _network(loop))

    assert next(hops) == 6


@pytest.mark.parametrize("size", [1001, 100_000])
def test_a_body_over_the_size_limit_is_refused_and_removed(tmp_path: Path, size: int) -> None:
    """The limit counts received bytes, so a missing or false length does not help."""

    def big(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=iter([b"x" * size]))

    with pytest.raises(DownloadRefused, match="size"):
        download(_URL, tmp_path / "f", {}, _LIMITS, _network(big))

    assert not (tmp_path / "f").exists()


def test_a_declared_length_over_the_limit_is_refused_before_reading(tmp_path: Path) -> None:
    """An honest oversized Content-Length is refused at once."""

    def declared(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"Content-Length": "5000"}, content=iter([b"x"]))

    with pytest.raises(DownloadRefused, match="size"):
        download(_URL, tmp_path / "f", {}, _LIMITS, _network(declared))


def test_a_body_exactly_at_the_limit_is_kept(tmp_path: Path) -> None:
    """The limit is inclusive."""
    exact = _network(lambda r: httpx.Response(200, content=b"x" * 1000))

    download(_URL, tmp_path / "f", {}, _LIMITS, exact)

    assert (tmp_path / "f").stat().st_size == 1000


def test_a_download_over_the_time_limit_is_refused_and_removed(tmp_path: Path) -> None:
    """A server that trickles data cannot hold the download open for ever."""
    ticks = count(step=25)

    def trickle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=iter([b"x"] * 10))

    with pytest.raises(DownloadRefused, match="time"):
        download(
            _URL, tmp_path / "f", {}, _LIMITS, _network(trickle, clock=lambda: float(next(ticks)))
        )

    assert not (tmp_path / "f").exists()


def test_a_broken_transfer_leaves_no_partial_file(tmp_path: Path) -> None:
    """A connection lost mid-body is raised and the partial file removed."""

    def body() -> Iterator[bytes]:
        yield b"x"
        raise httpx.ReadError("reset")

    with pytest.raises(httpx.ReadError):
        download(
            _URL,
            tmp_path / "f",
            {},
            _LIMITS,
            _network(lambda r: httpx.Response(200, content=body())),
        )

    assert not (tmp_path / "f").exists()


def test_an_error_status_is_raised(tmp_path: Path) -> None:
    """A 404 from the host fails the download."""
    with pytest.raises(httpx.HTTPStatusError):
        download(_URL, tmp_path / "f", {}, _LIMITS, _network(lambda r: httpx.Response(404)))


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        pytest.param({}, DownloadLimits(10 * 1024**3, 3600.0), id="defaults"),
        pytest.param(
            {"IMG_CLASSIFIER_MAX_DOWNLOAD_BYTES": "5", "IMG_CLASSIFIER_MAX_DOWNLOAD_SECONDS": "2"},
            DownloadLimits(5, 2.0),
            id="overridden",
        ),
    ],
)
def test_limits_come_from_the_environment(env: dict[str, str], expected: DownloadLimits) -> None:
    """Both limits have safe defaults and can be changed."""
    assert DownloadLimits.from_environment(env) == expected


@pytest.mark.parametrize("value", ["0", "-1", "lots"])
@pytest.mark.parametrize(
    "name", ["IMG_CLASSIFIER_MAX_DOWNLOAD_BYTES", "IMG_CLASSIFIER_MAX_DOWNLOAD_SECONDS"]
)
def test_invalid_limits_are_refused(name: str, value: str) -> None:
    """A bad limit stops the download instead of silently removing the bound."""
    with pytest.raises(DownloadRefused, match=name):
        DownloadLimits.from_environment({name: value})
