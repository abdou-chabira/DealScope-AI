"""End-to-end proof that the IP pin keeps SNI, certificate verification and Host on the real hostname.

Runs against real local TLS/plain servers (loopback only). The loopback exemption is test-only:
it patches module-private knobs in safe_fetch, never a setting.
"""

import http.server
import ipaddress
import ssl
import threading

import pytest
import requests
import trustme

from apps.common.services import safe_fetch
from apps.common.services.safe_fetch import safe_get

pytestmark = pytest.mark.allow_local_network

HOSTNAME = "secure.acme-test.com"
WRONG_HOSTNAME = "wrong.acme-test.com"


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        body = f"host={self.headers['Host']} path={self.path}".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class _QuietServer(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):  # clients aborting the handshake is expected
        pass


class _Server:
    def __init__(self, ssl_context=None):
        self.sni_names = []
        self.httpd = _QuietServer(("127.0.0.1", 0), _Handler)
        if ssl_context is not None:
            ssl_context.sni_callback = self._record_sni
            self.httpd.socket = ssl_context.wrap_socket(self.httpd.socket, server_side=True)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def _record_sni(self, sock, server_name, ctx):
        self.sni_names.append(server_name)

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


@pytest.fixture
def loopback_allowed(monkeypatch, tmp_path):
    """Allow 127.0.0.1 and the ephemeral test port; trust only the throwaway test CA."""
    ca = trustme.CA()
    ca_path = tmp_path / "ca.pem"
    ca.cert_pem.write_to_path(ca_path)

    real = safe_fetch.is_public_ip
    monkeypatch.setattr(safe_fetch, "is_public_ip", lambda ip: ip == ipaddress.ip_address("127.0.0.1") or real(ip))
    monkeypatch.setattr(safe_fetch, "_CA_BUNDLE", str(ca_path))
    return ca, monkeypatch


def _start(servers, **kw):
    server = _Server(**kw)
    servers.append(server)
    return server


@pytest.fixture
def servers():
    started = []
    yield started
    for server in started:
        server.close()


def _resolver(mapping):
    return lambda host, port: [mapping[host]]


def _allow_port(monkeypatch, port):
    monkeypatch.setattr(safe_fetch, "_ALLOWED_PORTS", frozenset({80, 443, port}))


def _tls_server(ca, servers, names=(HOSTNAME,)):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ca.issue_cert(*names).configure_cert(context)
    return _start(servers, ssl_context=context)


def test_https_through_pin_verifies_cert_sni_and_host(loopback_allowed, servers):
    ca, monkeypatch = loopback_allowed
    server = _tls_server(ca, servers)
    _allow_port(monkeypatch, server.port)

    result = safe_get(f"https://{HOSTNAME}:{server.port}/page", resolver=_resolver({HOSTNAME: "127.0.0.1"}))

    assert result.text == f"host={HOSTNAME}:{server.port} path=/page"
    assert result.url == f"https://{HOSTNAME}:{server.port}/page"
    assert server.sni_names == [HOSTNAME]  # SNI is the real name, not 127.0.0.1


def test_certificate_for_another_hostname_fails_verification(loopback_allowed, servers):
    ca, monkeypatch = loopback_allowed
    server = _tls_server(ca, servers, names=(HOSTNAME,))
    _allow_port(monkeypatch, server.port)

    # Same server and IP, but we ask for a name the certificate does not cover.
    with pytest.raises(requests.exceptions.SSLError, match="match|hostname"):
        safe_get(f"https://{WRONG_HOSTNAME}:{server.port}/", resolver=_resolver({WRONG_HOSTNAME: "127.0.0.1"}))


def test_untrusted_ca_fails_verification(loopback_allowed, servers, tmp_path):
    ca, monkeypatch = loopback_allowed
    rogue_ca = trustme.CA()
    server = _tls_server(rogue_ca, servers)
    _allow_port(monkeypatch, server.port)

    with pytest.raises(requests.exceptions.SSLError):
        safe_get(f"https://{HOSTNAME}:{server.port}/", resolver=_resolver({HOSTNAME: "127.0.0.1"}))


def test_plain_http_through_pin_sends_real_host_header(loopback_allowed, servers):
    _ca, monkeypatch = loopback_allowed
    server = _start(servers)
    _allow_port(monkeypatch, server.port)

    result = safe_get(f"http://{HOSTNAME}:{server.port}/x", resolver=_resolver({HOSTNAME: "127.0.0.1"}))

    assert result.text == f"host={HOSTNAME}:{server.port} path=/x"


def test_loopback_is_still_blocked_without_the_test_override(servers):
    server = _start(servers)
    with pytest.raises(safe_fetch.UnsafeURLError):
        safe_get(f"http://{HOSTNAME}:{server.port}/", resolver=_resolver({HOSTNAME: "127.0.0.1"}))
