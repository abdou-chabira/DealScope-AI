"""deadline_s is a hard wall-clock limit, proven against real loopback servers that stall on purpose."""

import ipaddress
import os
import socket
import ssl
import sys
import threading
import time

import pytest
import requests
import trustme

from apps.common.services import safe_fetch
from apps.common.services.safe_fetch import FetchTimeoutError, safe_get

pytestmark = pytest.mark.allow_local_network

HOSTNAME = "slow.acme-test.com"
DEADLINE = 1.0
MAX_ELAPSED = 1.5


class _StallingServer:
    """Accepts connections and sends ``chunks`` (bytes, delay-after) to every client."""

    def __init__(self, chunks, tls_context=None):
        self.chunks = chunks
        self.tls_context = tls_context
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        while not self._stop.is_set():
            try:
                client, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(client,), daemon=True).start()

    def _handle(self, client):
        try:
            if self.tls_context is not None:
                client.settimeout(5)
                client = self.tls_context.wrap_socket(client, server_side=True)
            client.settimeout(2)
            try:
                client.recv(65536)
            except OSError:
                return
            for data, delay in self.chunks:
                client.sendall(data)
                if self._stop.wait(delay):
                    return
        except OSError:
            pass
        finally:
            try:
                client.close()
            except OSError:
                pass

    def close(self):
        self._stop.set()
        self.sock.close()
        self.thread.join(timeout=3)


@pytest.fixture
def serve(monkeypatch, tmp_path):
    ca = trustme.CA()
    ca_path = tmp_path / "ca.pem"
    ca.cert_pem.write_to_path(ca_path)
    tls_context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ca.issue_cert(HOSTNAME).configure_cert(tls_context)
    monkeypatch.setattr(safe_fetch, "_CA_BUNDLE", str(ca_path))
    real = safe_fetch.is_public_ip
    monkeypatch.setattr(safe_fetch, "is_public_ip", lambda ip: ip == ipaddress.ip_address("127.0.0.1") or real(ip))
    started = []

    def start(chunks, tls=False):
        server = _StallingServer(chunks, tls_context=tls_context if tls else None)
        started.append(server)
        monkeypatch.setattr(safe_fetch, "_ALLOWED_PORTS", frozenset({80, 443, *(srv.port for srv in started)}))
        return server

    yield start
    for server in started:
        server.close()


def _live_timers():
    return [t for t in threading.enumerate() if isinstance(t, threading.Timer)]


def _fetch(server, scheme="http", **kwargs):
    return safe_get(
        f"{scheme}://{HOSTNAME}:{server.port}/",
        deadline_s=DEADLINE,
        timeout=(5, 10),
        resolver=lambda host, port: ["127.0.0.1"],
        **kwargs,
    )


def _assert_times_out(server, scheme="http"):
    start = time.monotonic()
    with pytest.raises(FetchTimeoutError) as info:
        _fetch(server, scheme)
    elapsed = time.monotonic() - start
    assert elapsed < MAX_ELAPSED, f"deadline overshot: {elapsed:.2f}s"
    assert not isinstance(info.value, requests.RequestException)  # never auto-retried
    assert not _live_timers()  # the watchdog timer did not leak


def test_slow_trickled_body_hits_the_deadline(serve):
    head = b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 40\r\n\r\n"
    server = serve([(head, 0)] + [(b"x", 1.0)] * 40)
    _assert_times_out(server)


def test_slow_trickled_headers_hit_the_deadline(serve):
    head = b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nX-Pad: " + b"a" * 40
    server = serve([(bytes([b]), 0.3) for b in head])
    _assert_times_out(server)


def test_silent_server_hits_the_deadline(serve):
    server = serve([(b"", 30)])
    _assert_times_out(server)


# Bytes arrive faster than the per-read timeout (capped to the time left), so only the watchdog can
# stop these; without it each fetch would last 400 * 0.2 s.
_TRICKLE_HEAD = b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 400\r\n\r\n"
_TRICKLE_HEADERS = b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nX-Pad: " + b"a" * 400


def test_https_slow_trickled_body_hits_the_deadline(serve):
    # Regression: TLS wrapping detaches the raw socket, so the watchdog must hold a dup().
    server = serve([(_TRICKLE_HEAD, 0)] + [(b"x", 0.2)] * 400, tls=True)
    _assert_times_out(server, "https")


def test_https_slow_trickled_headers_hit_the_deadline(serve):
    server = serve([(bytes([b]), 0.2) for b in _TRICKLE_HEADERS], tls=True)
    _assert_times_out(server, "https")


def test_https_silent_server_hits_the_deadline(serve):
    server = serve([(b"", 30)], tls=True)
    _assert_times_out(server, "https")


def test_body_without_content_length_is_not_returned_truncated(serve):
    head = b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nConnection: close\r\n\r\n"
    server = serve([(head, 0)] + [(b"x", 1.0)] * 40)
    _assert_times_out(server)


def test_fast_response_is_unaffected_and_timer_is_cancelled(serve):
    body = b"hello"
    server = serve([(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 5\r\n\r\n" + body, 0)])
    assert _fetch(server).text == "hello"
    assert not _live_timers()


def _open_fds() -> int:
    return len(os.listdir("/dev/fd"))


@pytest.mark.skipif(not sys.platform.startswith(("darwin", "linux")), reason="needs /dev/fd")
@pytest.mark.parametrize("scheme", ["http", "https"])
def test_watchdog_dups_do_not_leak_file_descriptors(serve, scheme):
    ok = b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 2\r\n\r\nok"
    stall = _TRICKLE_HEAD
    fast = serve([(ok, 0)], tls=scheme == "https")
    slow = serve([(stall, 0)] + [(b"x", 0.05)] * 400, tls=scheme == "https")

    def run_all():
        for _ in range(10):
            assert _fetch(fast, scheme).text == "ok"
        for _ in range(10):  # the timeout path, where the watchdog actually fires
            with pytest.raises(FetchTimeoutError):
                safe_get(
                    f"{scheme}://{HOSTNAME}:{slow.port}/",
                    deadline_s=0.2,
                    timeout=(5, 10),
                    resolver=lambda host, port: ["127.0.0.1"],
                )

    run_all()  # warm up lazily-opened fds
    time.sleep(0.5)  # let server-side handler threads close their ends
    before = _open_fds()
    run_all()
    time.sleep(0.5)
    assert _open_fds() <= before + 2
