"""Fetch a file from a public HTTPS host without letting the URL reach anything internal.

A client chooses the URL, so each hop is checked: HTTPS only, every address of the host must be
public, and the connection goes to the checked address (so a DNS answer that changes afterwards
has no effect) while TLS still verifies the host name. Redirects are followed by hand so each
target is checked too, and the body is bounded in size and time.
"""

import ipaddress
import os
import socket
import ssl
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import httpx

_MAX_BYTES_VAR = "IMG_CLASSIFIER_MAX_DOWNLOAD_BYTES"
_MAX_SECONDS_VAR = "IMG_CLASSIFIER_MAX_DOWNLOAD_SECONDS"
_DEFAULT_MAX_BYTES = 10 * 1024**3
_DEFAULT_MAX_SECONDS = 3600.0
_MAX_REDIRECTS = 5
_IO_TIMEOUT_SECONDS = 30.0
_HTTPS_PORT = 443
_AUTHORIZATION = "authorization"
_ENCODING = "ascii"
_METHOD = "GET"
_HOST_HEADER = "Host"
_LOCATION_HEADER = "Location"
_LENGTH_HEADER = "Content-Length"
# IPv6 ranges that carry an IPv4 address inside them, which could be an internal one.
_EMBEDDED_IPV4_NETWORKS = (
    ipaddress.ip_network("64:ff9b::/96"),
    ipaddress.ip_network("64:ff9b:1::/48"),
    ipaddress.ip_network("2002::/16"),
)


class DownloadRefused(Exception):
    """The download breaks a safety rule; the message is safe to show to the client."""


@dataclass(frozen=True)
class DownloadLimits:
    """How large and how long one download may be."""

    max_bytes: int = _DEFAULT_MAX_BYTES
    max_seconds: float = _DEFAULT_MAX_SECONDS

    @classmethod
    def from_environment(cls, env: Mapping[str, str] | None = None) -> "DownloadLimits":
        """The limits set in ``env`` (default: the process environment).

        Raises:
            DownloadRefused: when a limit is set to something that is not a positive number.
        """
        values = os.environ if env is None else env
        return cls(
            max_bytes=int(positive_setting(values, _MAX_BYTES_VAR, _DEFAULT_MAX_BYTES, int)),
            max_seconds=positive_setting(values, _MAX_SECONDS_VAR, _DEFAULT_MAX_SECONDS, float),
        )


def positive_setting(
    values: Mapping[str, str], name: str, default: float, parse: Callable[[str], float]
) -> float:
    """The positive number in ``name``, or ``default`` when unset."""
    raw = values.get(name, "").strip()
    if not raw:
        return default
    try:
        number = parse(raw)
    except ValueError:
        number = 0
    if not number > 0:
        raise DownloadRefused(f"{name} must be a number above 0")
    return number


def resolve_host(host: str, port: int) -> list[str]:
    """Every address the system resolver gives for ``host``."""
    return [str(info[4][0]) for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


def is_public_address(address: str) -> bool:
    """Whether ``address`` is an ordinary public unicast address."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.scope_id is not None or any(ip in network for network in _EMBEDDED_IPV4_NETWORKS):
            return False
        ip = ip.ipv4_mapped or ip
    return ip.is_global and not ip.is_multicast


@dataclass(frozen=True)
class Network:
    """How the download reaches the network; replaced in tests."""

    resolve: Callable[[str, int], list[str]] = resolve_host
    allows: Callable[[str], bool] = is_public_address
    clock: Callable[[], float] = time.monotonic
    tls: ssl.SSLContext | None = None
    transport: httpx.BaseTransport | None = None


def download(
    url: str,
    destination: Path,
    headers: Mapping[str, str],
    limits: DownloadLimits | None = None,
    network: Network | None = None,
) -> None:
    """Save the file at ``url`` to ``destination``, following checked redirects.

    ``headers`` that authorise the caller are dropped when a redirect leaves the origin.

    Raises:
        DownloadRefused: when the URL, an address, a redirect, the size or the time breaks a rule.
        httpx.HTTPError: when the host cannot be reached or answers with an error status.
    """
    bounds = limits or DownloadLimits.from_environment()
    net = network or Network()
    deadline = net.clock() + bounds.max_seconds
    current = parse_download_url(url)
    sent = dict(headers)
    for _ in range(_MAX_REDIRECTS + 1):
        target = _fetch(current, destination, sent, bounds, net, deadline)
        if target is None:
            return
        following = parse_download_url(str(current.join(target)))
        if _origin(following) != _origin(current):
            sent = {k: v for k, v in sent.items() if k.lower() != _AUTHORIZATION}
        current = following
    raise DownloadRefused(f"More than {_MAX_REDIRECTS} redirects")


def parse_download_url(url: str) -> httpx.URL:
    """The URL, if it is an HTTPS URL with a host and no embedded credentials.

    Raises:
        DownloadRefused: for anything else, including a URL that cannot be parsed.
    """
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL:
        raise DownloadRefused("The download URL is not valid") from None
    # httpx percent-encodes characters a host cannot hold instead of rejecting them.
    if parsed.scheme != "https" or not parsed.host or b"%" in parsed.raw_host:
        raise DownloadRefused("Downloads must use an https URL with a host")
    if parsed.userinfo:
        raise DownloadRefused("The download URL must not contain credentials")
    return parsed


def _origin(url: httpx.URL) -> tuple[str, int]:
    """Host and port, the parts that decide who receives a credential."""
    return url.host, url.port or _HTTPS_PORT


def _checked_address(url: httpx.URL, net: Network) -> str:
    """An address for the URL's host, after requiring all of its addresses to be allowed."""
    host, port = _origin(url)
    try:
        addresses = net.resolve(host, port)
    except OSError:
        raise DownloadRefused(f"Could not resolve '{host}'") from None
    if not addresses or not all(net.allows(address) for address in addresses):
        raise DownloadRefused(f"'{host}' is not a public host")
    return addresses[0]


def _fetch(
    url: httpx.URL,
    destination: Path,
    headers: Mapping[str, str],
    limits: DownloadLimits,
    net: Network,
    deadline: float,
) -> str | None:
    """Request one hop: return the redirect target, or save the body and return None."""
    address = _checked_address(url, net)
    host = url.raw_host.decode(_ENCODING)
    # Environment proxies are ignored: a proxy would resolve the name again, unchecked.
    with (
        httpx.Client(
            follow_redirects=False,
            timeout=_IO_TIMEOUT_SECONDS,
            trust_env=False,
            verify=net.tls or True,
            transport=net.transport,
        ) as client,
        client.stream(
            _METHOD,
            url.copy_with(host=address),
            headers={**headers, _HOST_HEADER: url.netloc.decode(_ENCODING)},
            extensions={"sni_hostname": host},
        ) as response,
    ):
        if response.has_redirect_location:
            return response.headers[_LOCATION_HEADER]
        response.raise_for_status()
        _save(response, destination, limits, net, deadline)
    return None


def _save(
    response: httpx.Response,
    destination: Path,
    limits: DownloadLimits,
    net: Network,
    deadline: float,
) -> None:
    """Write the body, giving up (and removing the partial file) past either limit."""
    too_large = DownloadRefused(f"The download exceeds the size limit of {limits.max_bytes} bytes")
    declared = response.headers.get(_LENGTH_HEADER)
    if declared is not None and declared.isdigit() and int(declared) > limits.max_bytes:
        raise too_large
    received = 0
    try:
        with open(destination, "wb") as handle:
            # No chunk size: data is checked as it arrives, even when a server trickles it.
            for chunk in response.iter_bytes():
                received += len(chunk)
                if received > limits.max_bytes:
                    raise too_large
                if net.clock() > deadline:
                    raise DownloadRefused(
                        f"The download exceeds the time limit of {limits.max_seconds:g} seconds"
                    )
                handle.write(chunk)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
