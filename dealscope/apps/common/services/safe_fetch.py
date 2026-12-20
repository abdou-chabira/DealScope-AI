"""The single outbound HTTP layer for third-party URLs (SSRF defence).

Every hop: validate the URL, resolve the host once, require *all* answers to be public IPs, then
connect to the validated IP (pinned) while keeping SNI, certificate checks and ``Host`` on the real
hostname. Redirects are followed manually so each hop is re-validated.
See docs/specs/ssrf-and-outreach-xss/design.md section 4.
"""

import ipaddress
import logging
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from email.message import Message
from urllib.parse import SplitResult, urljoin, urlsplit

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

logger = logging.getLogger(__name__)

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address

USER_AGENT = "DealScopeBot/1.0"
ACCEPT = "text/html,application/xhtml+xml;q=0.9,text/plain;q=0.5"
ALLOWED_CONTENT_TYPES = {"text/html", "application/xhtml+xml", "text/plain"}
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
CHUNK_SIZE = 8192
MIN_IO_TIMEOUT = 0.05
DEFAULT_TIMEOUT = (5.0, 10.0)
DEFAULT_DEADLINE_S = 20.0

# Module-private knobs that tests monkeypatch. They are deliberately not settings or env vars, so
# production configuration can never relax them.
_ALLOWED_PORTS: frozenset[int] = frozenset({80, 443})
_CA_BUNDLE: bool | str = True

MSG_BAD_SCHEME = "Only http:// and https:// URLs are supported."
MSG_CREDENTIALS = "Remove the username or password from the URL."
MSG_PORT = "Custom ports aren't supported. Use the site's normal address."
MSG_INVALID = "Enter a valid URL."
MSG_PRIVATE = "This URL points to a private or local network address and can't be analyzed."

_BLOCKED_SUFFIXES = (".localhost", ".local", ".localdomain", ".internal", ".home.arpa")

# Prefixes that embed an IPv4 address a gateway could translate (NAT64, 6to4) or tunnel (Teredo).
_BLOCKED_V6_NETWORKS = tuple(
    ipaddress.ip_network(net) for net in ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "2001::/32")
)


class FetchError(Exception):
    """Non-transient fetch failure. Not a requests.RequestException, so it is never auto-retried."""


class UnsafeURLError(FetchError):
    """Destination blocked (scheme, port, credentials, host, IP or redirect target)."""


class FetchTimeoutError(FetchError):
    """The wall-clock deadline for the whole fetch passed. Deliberately not retried."""


class DNSResolutionError(FetchError):
    """Host did not resolve. Non-transient on purpose: it must behave exactly like a blocked host."""


class ResponseTooLargeError(FetchError):
    pass


class UnsupportedContentError(FetchError):
    pass


@dataclass(frozen=True)
class FetchResult:
    url: str  # final logical URL (hostname, never the pinned IP)
    status_code: int
    content_type: str
    text: str


# --------------------------------------------------------------------------- validation
def is_public_ip(ip: IPAddress) -> bool:
    """True only for globally routable unicast addresses."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if (
        not ip.is_global
        or ip.is_multicast
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return False
    if isinstance(ip, ipaddress.IPv6Address) and any(ip in net for net in _BLOCKED_V6_NETWORKS):
        return False
    return True


def _parse_ip_literal(host: str) -> IPAddress | None:
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    try:  # legacy forms such as 2130706433, 0x7f.1, 127.1
        return ipaddress.IPv4Address(socket.inet_aton(host))
    except (OSError, ValueError):
        return None


def _ascii_host(host: str) -> str:
    return host.rstrip(".").encode("idna").decode("ascii")


def check_url_syntax(url: str) -> SplitResult:
    """Validate scheme, credentials, port and host shape without any I/O."""
    if not isinstance(url, str) or any(ch.isspace() or ord(ch) < 32 or ch in "\\" for ch in url):
        raise UnsafeURLError(MSG_INVALID)
    try:
        parts = urlsplit(url)
        scheme = parts.scheme.lower()
        if scheme not in {"http", "https"}:
            raise UnsafeURLError(MSG_BAD_SCHEME)
        if parts.username is not None or parts.password is not None:
            raise UnsafeURLError(MSG_CREDENTIALS)
        try:
            port = parts.port
        except ValueError:
            raise UnsafeURLError(MSG_PORT) from None
        if port is not None and port not in _ALLOWED_PORTS:
            raise UnsafeURLError(MSG_PORT)
        host = (parts.hostname or "").rstrip(".").lower()
    except ValueError:
        raise UnsafeURLError(MSG_INVALID) from None

    if not host or len(host) > 253 or "%" in host:
        raise UnsafeURLError(MSG_INVALID)
    literal = _parse_ip_literal(host)
    if literal is not None:
        if not is_public_ip(literal):
            raise UnsafeURLError(MSG_PRIVATE)
        return parts
    try:
        ascii_host = _ascii_host(host)
    except UnicodeError:
        raise UnsafeURLError(MSG_INVALID) from None
    if not ascii_host or len(ascii_host) > 253:
        raise UnsafeURLError(MSG_INVALID)
    if ascii_host == "localhost" or "." not in ascii_host or ascii_host.endswith(_BLOCKED_SUFFIXES):
        raise UnsafeURLError(MSG_PRIVATE)
    return parts


# --------------------------------------------------------------------------- pinning
def _resolve(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(info[4][0] for info in infos))


class _Deadline:
    """Hard wall-clock limit. A watchdog timer shuts down every socket opened for this fetch.

    A blocked connect/handshake/header/body read then fails at once, however slowly the peer trickles
    bytes (per-read timeouts alone reset on every received byte).
    """

    def __init__(self, seconds: float):
        self.end = time.monotonic() + seconds
        self.expired = False
        self._closed = False
        self._lock = threading.Lock()
        self._sockets: list[socket.socket] = []
        self._timer = threading.Timer(max(seconds, 0.0), self._abort)
        self._timer.daemon = True

    def start(self) -> None:
        self._timer.start()

    @property
    def passed(self) -> bool:
        """True once the watchdog fired or the clock is at the deadline (a read timeout can win the race)."""
        return self.expired or self.remaining() <= 0.01

    def remaining(self) -> float:
        return self.end - time.monotonic()

    def register(self, sock: socket.socket) -> None:
        """Track a ``dup()`` of the connection socket; ``stop()`` closes it.

        A dup is required because TLS wrapping detaches the original socket object (fd becomes -1),
        which would make shutdown a silent no-op. Shutting down a dup shuts down the shared connection.
        """
        with self._lock:
            if self._closed:
                sock.close()
                return
            self._sockets.append(sock)
            expired = self.expired
        if expired:
            self._shutdown(sock)

    @staticmethod
    def _shutdown(sock: socket.socket) -> None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def _abort(self) -> None:
        with self._lock:
            self.expired = True
            sockets = list(self._sockets)
        for sock in sockets:
            self._shutdown(sock)

    def stop(self) -> None:
        self._timer.cancel()
        if self._timer.is_alive() and self._timer is not threading.current_thread():
            self._timer.join(timeout=2)
        with self._lock:
            self._closed = True
            socks, self._sockets = self._sockets, []
        for sock in socks:
            try:
                sock.close()
            except OSError:
                pass


def _tracked_pool_classes(deadline: _Deadline):
    class _HTTPConn(HTTPConnection):
        def _new_conn(self):
            sock = super()._new_conn()
            deadline.register(sock.dup())
            return sock

    class _HTTPSConn(HTTPSConnection):
        def _new_conn(self):
            sock = super()._new_conn()
            deadline.register(sock.dup())
            return sock

    class _HTTPPool(HTTPConnectionPool):
        ConnectionCls = _HTTPConn

    class _HTTPSPool(HTTPSConnectionPool):
        ConnectionCls = _HTTPSConn

    return {"http": _HTTPPool, "https": _HTTPSPool}


class _PinnedIPAdapter(HTTPAdapter):
    """Connect to a pre-validated IP while TLS/SNI/Host stay on the real hostname."""

    def __init__(self, hostname: str, ip: str, deadline: _Deadline | None = None, **kwargs):
        self._hostname = hostname
        self._ip = ip
        self._deadline = deadline
        super().__init__(**kwargs)

    def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
        pool_kwargs["server_hostname"] = self._hostname
        pool_kwargs["assert_hostname"] = self._hostname
        super().init_poolmanager(connections, maxsize, block=block, **pool_kwargs)
        if self._deadline is not None:
            self.poolmanager.pool_classes_by_scheme = _tracked_pool_classes(self._deadline)

    def send(self, request, **kwargs):
        parts = urlsplit(request.url)
        ip_host = f"[{self._ip}]" if ":" in self._ip else self._ip
        netloc = f"{ip_host}:{parts.port}" if parts.port else ip_host
        request.url = parts._replace(netloc=netloc).geturl()
        request.headers["Host"] = f"{self._hostname}:{parts.port}" if parts.port else self._hostname
        return super().send(request, **kwargs)


def _charset(content_type: str) -> str:
    message = Message()
    message["content-type"] = content_type
    return message.get_content_charset() or "utf-8"


def _decode(raw: bytes, content_type: str) -> str:
    try:
        return raw.decode(_charset(content_type), errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _read_limited(response: requests.Response, max_bytes: int, deadline: _Deadline) -> bytes:
    declared = response.headers.get("Content-Length", "")
    if declared.isdigit() and int(declared) > max_bytes:
        raise ResponseTooLargeError("Response exceeds size limit")
    body = bytearray()
    for chunk in response.iter_content(CHUNK_SIZE):
        body.extend(chunk)
        if len(body) > max_bytes:
            raise ResponseTooLargeError("Response exceeds size limit")
        if deadline.passed:
            raise FetchTimeoutError("Fetch deadline exceeded")
    return bytes(body)


def _bounded(timeout: tuple[float, float], deadline: _Deadline) -> tuple[float, float]:
    """Never let a single connect/read wait longer than what is left of the deadline."""
    left = max(deadline.remaining(), MIN_IO_TIMEOUT)
    return (min(timeout[0], left), min(timeout[1], left))


def _fetch_hop(
    url: str,
    parts: SplitResult,
    resolver: Callable[[str, int], list[str]],
    timeout: tuple[float, float],
    deadline: _Deadline,
) -> requests.Response:
    host = _ascii_host(parts.hostname)
    port = parts.port or (443 if parts.scheme.lower() == "https" else 80)
    try:
        addrs = resolver(host, port)
    except OSError as exc:  # socket.gaierror included
        raise DNSResolutionError(f"DNS resolution failed for {host}") from exc
    if not addrs:
        raise DNSResolutionError(f"DNS resolution returned no addresses for {host}")
    try:
        parsed = [ipaddress.ip_address(addr) for addr in addrs]
    except ValueError as exc:
        raise DNSResolutionError(f"Resolver returned an invalid address for {host}") from exc
    if not all(is_public_ip(ip) for ip in parsed):
        raise UnsafeURLError(MSG_PRIVATE)

    session = requests.Session()
    session.trust_env = False  # a proxy from the environment would bypass the pin
    adapter = _PinnedIPAdapter(host, str(parsed[0]), deadline)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    try:
        response = session.get(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": ACCEPT},
            timeout=_bounded(timeout, deadline),
            allow_redirects=False,
            stream=True,
            verify=_CA_BUNDLE,
        )
    except BaseException:
        session.close()
        raise
    # Keep the session alive until the body is read; close it together with the response.
    response.connection_session = session  # type: ignore[attr-defined]
    return response


def _close(response: requests.Response) -> None:
    response.close()
    session = getattr(response, "connection_session", None)
    if session is not None:
        session.close()


def safe_get(
    url: str,
    *,
    timeout: tuple[float, float] = DEFAULT_TIMEOUT,
    max_bytes: int | None = None,
    max_redirects: int | None = None,
    deadline_s: float = DEFAULT_DEADLINE_S,
    resolver: Callable[[str, int], list[str]] = _resolve,
) -> FetchResult:
    """GET ``url`` with SSRF protections. See the module docstring for the guarantees."""
    max_bytes = settings.SAFE_FETCH_MAX_BYTES if max_bytes is None else max_bytes
    max_redirects = settings.SAFE_FETCH_MAX_REDIRECTS if max_redirects is None else max_redirects
    deadline = _Deadline(deadline_s)
    deadline.start()
    try:
        return _follow(url, timeout, max_bytes, max_redirects, resolver, deadline)
    except FetchError:
        raise
    except Exception as exc:
        if deadline.passed:  # the watchdog killed the socket; report the cause, not the symptom
            raise FetchTimeoutError("Fetch deadline exceeded") from exc
        raise
    finally:
        deadline.stop()


def _follow(
    url: str,
    timeout: tuple[float, float],
    max_bytes: int,
    max_redirects: int,
    resolver: Callable[[str, int], list[str]],
    deadline: _Deadline,
) -> FetchResult:
    current = url
    for hop in range(max_redirects + 1):
        if deadline.passed:
            raise FetchTimeoutError("Fetch deadline exceeded")
        parts = check_url_syntax(current)
        response = _fetch_hop(current, parts, resolver, timeout, deadline)
        try:
            status = response.status_code
            if status in REDIRECT_STATUSES:
                location = response.headers.get("Location")
                if not location or hop >= max_redirects:
                    raise FetchError("Too many redirects" if location else "Redirect without Location")
                current = urljoin(current, location.strip())
                continue
            if status >= 400:
                raise requests.HTTPError(f"HTTP {status}", response=response)
            content_type = response.headers.get("Content-Type", "")
            main_type = content_type.split(";", 1)[0].strip().lower()
            if main_type and main_type not in ALLOWED_CONTENT_TYPES:
                raise UnsupportedContentError(f"Unsupported content type: {main_type}")
            raw = _read_limited(response, max_bytes, deadline)
            if deadline.passed:  # a shut-down socket can look like a clean EOF: never return a truncated body
                raise FetchTimeoutError("Fetch deadline exceeded")
            return FetchResult(
                url=current, status_code=status, content_type=content_type, text=_decode(raw, content_type)
            )
        finally:
            _close(response)
    raise FetchError("Too many redirects")  # pragma: no cover - loop always returns or raises
