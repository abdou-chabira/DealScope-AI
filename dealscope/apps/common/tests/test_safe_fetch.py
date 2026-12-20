"""safe_fetch: URL syntax, IP policy, pinning, redirects, size/type limits. No network."""

import functools
import io
import ipaddress
from unittest.mock import patch

import pytest
import requests

from apps.common.services import safe_fetch
from apps.common.services.safe_fetch import (
    DNSResolutionError,
    FetchError,
    FetchTimeoutError,
    ResponseTooLargeError,
    UnsafeURLError,
    UnsupportedContentError,
    check_url_syntax,
    is_public_ip,
    safe_get,
)

SEND = "requests.adapters.HTTPAdapter.send"
PUBLIC = "93.184.216.34"


# --------------------------------------------------------------------------- helpers
def make_response(body=b"<p>hi</p>", status=200, headers=None, content_type="text/html; charset=utf-8"):
    response = requests.Response()
    response.status_code = status
    response.raw = io.BytesIO(body)
    response.headers.update({"Content-Type": content_type} if content_type else {})
    response.headers.update(headers or {})
    return response


class _UnreadableRaw:
    def read(self, *args, **kwargs):
        raise AssertionError("body must not be read")

    stream = read

    def close(self):
        pass


class Recorder:
    """Stands in for HTTPAdapter.send; records what would hit the wire and replays responses."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []
        self.adapters = []

    def __get__(self, adapter, owner=None):  # bind like a method when patched onto the class
        return functools.partial(self.__call__, adapter)

    def __call__(self, adapter, request, **kwargs):
        self.requests.append(request)
        self.adapters.append(adapter)
        self.kwargs = kwargs
        response = self.responses.pop(0)
        response.request = request
        response.url = request.url
        return response


def resolver_for(mapping):
    calls = []

    def _resolver(host, port):
        calls.append((host, port))
        return mapping[host] if isinstance(mapping[host], list) else [mapping[host]]

    _resolver.calls = calls
    return _resolver


# --------------------------------------------------------------------------- check_url_syntax
@pytest.mark.parametrize(
    "url",
    [
        "ftp://acme.com",
        "file:///etc/passwd",
        "https://user:pw@acme.com",
        "https://user@acme.com",
        "https://acme.com:6379",
        "https://acme.com:8080",
        "https://acme.com:notaport",
        "http://localhost",
        "http://localhost.",
        "http://x.localhost",
        "http://redis",
        "http://db.internal",
        "http://printer.local",
        "http://127.0.0.1",
        "http://2130706433",
        "http://0x7f.1",
        "http://127.1",
        "http://[::1]",
        "http://[::ffff:169.254.169.254]",
        "http://[::ffff:7f00:1]",
        "http://[fd00::1]",
        "http://10.0.0.1",
        "http://100.64.0.1",
        "http://169.254.169.254/latest/meta-data",
        "http://192.168.1.1",
        "http://0.0.0.0",
        "http://[64:ff9b::a9fe:a9fe]",
        "http://[fe80::1%25eth0]",
        "http://acme.com\\@127.0.0.1",
        "http://acme.com/ path",
        "http://",
        "",
    ],
)
def test_check_url_syntax_rejects(url):
    with pytest.raises(UnsafeURLError):
        check_url_syntax(url)


@pytest.mark.parametrize(
    "url",
    ["https://acme.com", "http://acme.com:443", "https://www.acme.com:80/x?y=1", "https://bücher.de", "http://8.8.8.8"],
)
def test_check_url_syntax_accepts(url):
    check_url_syntax(url)


def test_check_url_syntax_messages():
    with pytest.raises(UnsafeURLError, match="private or local"):
        check_url_syntax("http://127.0.0.1")
    with pytest.raises(UnsafeURLError, match="Custom ports"):
        check_url_syntax("https://acme.com:8080")
    with pytest.raises(UnsafeURLError, match="Only http"):
        check_url_syntax("ftp://acme.com")
    with pytest.raises(UnsafeURLError, match="username or password"):
        check_url_syntax("https://a:b@acme.com")


# --------------------------------------------------------------------------- is_public_ip
@pytest.mark.parametrize(
    "ip",
    [
        "169.254.169.254",
        "127.0.0.1",
        "0.0.0.0",
        "224.0.0.1",
        "10.1.2.3",
        "172.16.0.1",
        "192.168.0.1",
        "100.64.0.1",
        "240.0.0.1",
        "::1",
        "::",
        "fe80::1",
        "fc00::1",
        "fd00::1",
        "::ffff:10.0.0.1",
        "::ffff:127.0.0.1",
        "64:ff9b::a9fe:a9fe",
        "64:ff9b:1::1",
        "2002:7f00:1::",
        "2001::1",
        "ff02::1",
    ],
)
def test_is_public_ip_false(ip):
    assert not is_public_ip(ipaddress.ip_address(ip))


@pytest.mark.parametrize("ip", [PUBLIC, "8.8.8.8", "2606:4700::1111", "::ffff:93.184.216.34"])
def test_is_public_ip_true(ip):
    assert is_public_ip(ipaddress.ip_address(ip))


# --------------------------------------------------------------------------- resolution policy
@pytest.mark.parametrize(
    "bad", ["10.0.0.5", "127.0.0.1", "169.254.169.254", "::1", "::ffff:10.0.0.1", "64:ff9b::a9fe:a9fe"]
)
def test_private_resolution_blocked_before_any_connection(bad):
    with patch(SEND) as send, pytest.raises(UnsafeURLError):
        safe_get("https://acme.com", resolver=resolver_for({"acme.com": [bad]}))
    send.assert_not_called()


def test_mixed_public_and_private_answers_are_hostile():
    with patch(SEND) as send, pytest.raises(UnsafeURLError):
        safe_get("https://acme.com", resolver=resolver_for({"acme.com": [PUBLIC, "10.0.0.5"]}))
    send.assert_not_called()


def test_dns_failure_is_a_non_retryable_fetch_error():
    def failing(host, port):
        raise OSError("nxdomain")

    for resolver in (failing, lambda h, p: [], lambda h, p: ["not-an-ip"]):
        with pytest.raises(DNSResolutionError) as info:
            safe_get("https://acme.com", resolver=resolver)
        assert isinstance(info.value, FetchError)
        assert not isinstance(info.value, requests.RequestException)


def test_blocked_syntax_never_resolves():
    resolver = resolver_for({})
    with pytest.raises(UnsafeURLError):
        safe_get("http://localhost", resolver=resolver)
    assert resolver.calls == []


# --------------------------------------------------------------------------- pinning / rebinding
def test_connection_goes_to_the_checked_ip_even_if_dns_later_changes():
    answers = iter([[PUBLIC], ["127.0.0.1"]])
    calls = []

    def rebinding(host, port):
        calls.append((host, port))
        return next(answers)

    recorder = Recorder(make_response())
    with patch(SEND, recorder):
        result = safe_get("https://acme.com/path?q=1", resolver=rebinding)

    assert result.text == "<p>hi</p>"
    assert calls == [("acme.com", 443)]  # resolved exactly once for the hop
    sent = recorder.requests[0]
    assert sent.url == f"https://{PUBLIC}/path?q=1"
    assert sent.headers["Host"] == "acme.com"
    adapter = recorder.adapters[0]
    assert adapter.poolmanager.connection_pool_kw["server_hostname"] == "acme.com"
    assert adapter.poolmanager.connection_pool_kw["assert_hostname"] == "acme.com"


def test_ipv6_pin_is_bracketed_and_explicit_port_is_kept():
    recorder = Recorder(make_response())
    with patch(SEND, recorder):
        safe_get("http://acme.com:80/", resolver=resolver_for({"acme.com": "2606:4700::1111"}))
    assert recorder.requests[0].url == "http://[2606:4700::1111]:80/"
    assert recorder.requests[0].headers["Host"] == "acme.com:80"


def test_session_flags_and_request_options():
    recorder = Recorder(make_response())
    sessions = []
    real_session = requests.Session

    def tracking_session():
        session = real_session()
        sessions.append(session)
        return session

    with patch(SEND, recorder), patch.object(safe_fetch.requests, "Session", tracking_session):
        safe_get("https://acme.com", resolver=resolver_for({"acme.com": PUBLIC}))

    assert sessions[0].trust_env is False
    assert recorder.kwargs["stream"] is True
    assert recorder.kwargs["timeout"] == (5.0, 10.0)
    assert recorder.kwargs["verify"] is True
    assert recorder.requests[0].headers["User-Agent"] == "DealScopeBot/1.0"


# --------------------------------------------------------------------------- redirects
def test_redirect_to_metadata_ip_is_blocked():
    recorder = Recorder(make_response(status=302, headers={"Location": "http://169.254.169.254/"}))
    with patch(SEND, recorder), pytest.raises(UnsafeURLError):
        safe_get("https://acme.com", resolver=resolver_for({"acme.com": PUBLIC}))
    assert len(recorder.requests) == 1


def test_redirect_to_host_resolving_private_is_blocked():
    recorder = Recorder(make_response(status=301, headers={"Location": "https://evil.example.org/"}))
    resolver = resolver_for({"acme.com": PUBLIC, "evil.example.org": "10.0.0.5"})
    with patch(SEND, recorder), pytest.raises(UnsafeURLError):
        safe_get("https://acme.com", resolver=resolver)
    assert len(recorder.requests) == 1


def test_relative_redirect_resolves_against_logical_url_and_is_re_resolved():
    recorder = Recorder(make_response(status=302, headers={"Location": "/new?x=1"}), make_response(b"done"))
    resolver = resolver_for({"acme.com": PUBLIC})
    with patch(SEND, recorder):
        result = safe_get("https://acme.com/old", resolver=resolver)
    assert result.url == "https://acme.com/new?x=1"
    assert result.text == "done"
    assert recorder.requests[1].url == f"https://{PUBLIC}/new?x=1"
    assert len(resolver.calls) == 2


def test_too_many_redirects():
    hop = lambda: make_response(status=302, headers={"Location": "/again"})  # noqa: E731
    recorder = Recorder(hop(), hop(), hop(), hop())
    with patch(SEND, recorder), pytest.raises(FetchError, match="redirects"):
        safe_get("https://acme.com", resolver=resolver_for({"acme.com": PUBLIC}))
    assert len(recorder.requests) == 4  # initial + 3 redirects


def test_three_redirects_are_allowed():
    hop = lambda: make_response(status=302, headers={"Location": "/again"})  # noqa: E731
    recorder = Recorder(hop(), hop(), hop(), make_response(b"end"))
    with patch(SEND, recorder):
        assert safe_get("https://acme.com", resolver=resolver_for({"acme.com": PUBLIC})).text == "end"


def test_redirect_without_location_fails():
    with patch(SEND, Recorder(make_response(status=302))), pytest.raises(FetchError):
        safe_get("https://acme.com", resolver=resolver_for({"acme.com": PUBLIC}))


def test_fetch_error_is_not_a_requests_exception():
    assert not issubclass(FetchError, requests.RequestException)


# --------------------------------------------------------------------------- status, type, size, time
def test_http_error_status_raises_requests_http_error():
    with patch(SEND, Recorder(make_response(status=503))), pytest.raises(requests.HTTPError):
        safe_get("https://acme.com", resolver=resolver_for({"acme.com": PUBLIC}))


@pytest.mark.parametrize("content_type", ["application/pdf", "image/png", "application/octet-stream"])
def test_unsupported_content_type(content_type):
    with patch(SEND, Recorder(make_response(content_type=content_type))), pytest.raises(UnsupportedContentError):
        safe_get("https://acme.com", resolver=resolver_for({"acme.com": PUBLIC}))


@pytest.mark.parametrize("content_type", ["text/html", "application/xhtml+xml", "TEXT/PLAIN; charset=utf-8", None])
def test_supported_or_missing_content_type(content_type):
    with patch(SEND, Recorder(make_response(content_type=content_type))):
        assert safe_get("https://acme.com", resolver=resolver_for({"acme.com": PUBLIC})).text == "<p>hi</p>"


def test_declared_content_length_over_cap_is_rejected_without_reading():
    response = make_response(headers={"Content-Length": "3000000"})
    response.raw = _UnreadableRaw()
    with patch(SEND, Recorder(response)), pytest.raises(ResponseTooLargeError):
        safe_get("https://acme.com", resolver=resolver_for({"acme.com": PUBLIC}))


def test_streamed_body_over_cap_is_rejected():
    response = make_response(body=b"x" * (2 * 1024 * 1024 + 1))
    with patch(SEND, Recorder(response)), pytest.raises(ResponseTooLargeError):
        safe_get("https://acme.com", resolver=resolver_for({"acme.com": PUBLIC}))


def test_body_exactly_at_cap_is_accepted():
    response = make_response(body=b"x" * 1000)
    with patch(SEND, Recorder(response)):
        assert (
            len(safe_get("https://acme.com", max_bytes=1000, resolver=resolver_for({"acme.com": PUBLIC})).text) == 1000
        )


def test_expired_deadline_raises_typed_non_retryable_error():
    with patch(SEND) as send, pytest.raises(FetchTimeoutError) as info:
        safe_get("https://acme.com", deadline_s=0, resolver=resolver_for({"acme.com": PUBLIC}))
    send.assert_not_called()
    assert not isinstance(info.value, requests.RequestException)


def test_timeout_is_passed_through():
    recorder = Recorder(make_response())
    with patch(SEND, recorder):
        safe_get("https://acme.com", timeout=(5, 15), resolver=resolver_for({"acme.com": PUBLIC}))
    assert recorder.kwargs["timeout"] == (5, 15)


def test_charset_is_honoured_and_bad_charset_falls_back():
    body = "café".encode("latin-1")
    with patch(SEND, Recorder(make_response(body, content_type="text/html; charset=iso-8859-1"))):
        assert safe_get("https://acme.com", resolver=resolver_for({"acme.com": PUBLIC})).text == "café"
    with patch(SEND, Recorder(make_response(b"ok", content_type="text/html; charset=nope"))):
        assert safe_get("https://acme.com", resolver=resolver_for({"acme.com": PUBLIC})).text == "ok"
