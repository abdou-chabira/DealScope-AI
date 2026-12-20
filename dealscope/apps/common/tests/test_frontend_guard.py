"""Static guard: no DOM-injection sinks, inline script bodies or inline event handlers in shipped frontend code.

Backs the CSP (`script-src 'self'`) and the XSS fix: if someone reintroduces `innerHTML` (or an inline
`<script>`), this fails in CI instead of in production. The detectors are themselves unit-tested below.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]  # dealscope/

SINK_RE = re.compile(
    r"innerHTML|outerHTML|insertAdjacentHTML|document\s*\.\s*write(?:ln)?\b|\.srcdoc\b|\beval\s*\(|new\s+Function\b"
    r"|setAttribute\s*\(\s*['\"`]\s*on[a-z]+|javascript\s*:",
    re.IGNORECASE,
)
SCRIPT_RE = re.compile(r"<script\b([^>]*)>(.*?)(?:</script\s*>|\Z)", re.IGNORECASE | re.DOTALL)
DATA_SCRIPT_TYPE_RE = re.compile(r"""\btype\s*=\s*["']?(application/(?:ld\+)?json)\b""", re.IGNORECASE)
TAG_RE = re.compile(r"<[a-z][^>]*>", re.IGNORECASE | re.DOTALL)
EVENT_ATTR_RE = re.compile(r"""(?:^|[\s"'/])on[a-z]+\s*=""", re.IGNORECASE)
TEMPLATE_TAG_RE = re.compile(r"\{%.*?%\}|\{\{.*?\}\}", re.DOTALL)
HTML_COMMENT_RE = re.compile(r"<!--.*?-->|\{#.*?#\}|\{%\s*comment\s*%\}.*?\{%\s*endcomment\s*%\}", re.DOTALL)


def _non_comment_js_lines(source: str) -> str:
    """Drop only lines that are *entirely* comments, so a sink after code on the same line is still scanned."""
    kept, in_block = [], False
    for line in source.splitlines():
        stripped = line.strip()
        if in_block:
            if "*/" in stripped:
                in_block = False
                stripped = stripped.split("*/", 1)[1].strip()
                if stripped:
                    kept.append(stripped)
            continue
        if stripped.startswith("//"):
            continue
        if stripped.startswith("/*"):
            if "*/" not in stripped:
                in_block = True
            else:
                rest = stripped.split("*/", 1)[1].strip()
                if rest:
                    kept.append(rest)
            continue
        kept.append(line)
    return "\n".join(kept)


def js_violations(source: str) -> list[str]:
    return [f"sink {m.group(0)!r}" for m in SINK_RE.finditer(_non_comment_js_lines(source))]


def html_violations(source: str) -> list[str]:
    problems = []
    text = HTML_COMMENT_RE.sub("", source)
    for m in SCRIPT_RE.finditer(text):
        attrs, body = m.group(1), m.group(2)
        if DATA_SCRIPT_TYPE_RE.search(attrs):
            continue  # json_script data block: not executable
        if body.strip():
            problems.append("inline <script> with a body")
        elif "src" not in attrs.lower():
            problems.append("<script> without src")
    without_scripts = SCRIPT_RE.sub("", text)
    for m in SINK_RE.finditer(without_scripts):
        problems.append(f"sink {m.group(0)!r}")
    flattened = TEMPLATE_TAG_RE.sub("X", without_scripts)
    for tag in TAG_RE.findall(flattened):
        if EVENT_ATTR_RE.search(tag):
            problems.append(f"inline event handler in {tag[:60]!r}")
    return problems


def _frontend_files():
    html = sorted((ROOT / "templates").rglob("*.html"))
    js = sorted(ROOT.glob("apps/*/static/**/*.js"))
    return html, js


def test_guard_finds_the_frontend_files():
    html, js = _frontend_files()
    names = {p.name for p in html} | {p.name for p in js}
    assert {"index.html", "settings.html", "dashboard.js", "settings.js"} <= names


@pytest.mark.parametrize("path", _frontend_files()[0], ids=lambda p: p.relative_to(ROOT).as_posix())
def test_templates_have_no_inline_script_or_injection_sinks(path):
    assert html_violations(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("path", _frontend_files()[1], ids=lambda p: p.relative_to(ROOT).as_posix())
def test_static_js_has_no_injection_sinks(path):
    assert js_violations(path.read_text(encoding="utf-8")) == []


# --------------------------------------------------------------------------- the detectors themselves
@pytest.mark.parametrize(
    "snippet",
    [
        "el.innerHTML = x;",
        "el.INNERHTML = x;",
        "el.outerHTML = x;",
        "el.insertAdjacentHTML('beforeend', x);",
        "document.write(x)",
        "document . write (x)",
        "eval(code)",
        "new Function('return 1')",
        "el.setAttribute('onclick', 'x()')",
        "iframe.srcdoc = x",
        "a.href = 'javascript:alert(1)'",
        "foo(); // fine\nel.innerHTML = x; // trailing comment does not hide it",
        "/* c */ el.innerHTML = x;",
        "/* multi\nline */ el.innerHTML = x;",
        "// comment\nel.innerHTML = x;",
    ],
)
def test_js_detector_flags_sinks(snippet):
    assert js_violations(snippet)


@pytest.mark.parametrize(
    "snippet",
    [
        "el.textContent = x;",
        "// we never use innerHTML here",
        "/* innerHTML is banned */",
        "/*\n * innerHTML is banned\n */\nel.textContent = x;",
        "el.onclick = handler;",
    ],
)
def test_js_detector_ignores_safe_code_and_full_line_comments(snippet):
    assert js_violations(snippet) == []


@pytest.mark.parametrize(
    "snippet",
    [
        "<script>alert(1)</script>",
        "<SCRIPT>alert(1)</SCRIPT>",
        "<script type='text/javascript'>x()</script>",
        "<script src='/a.js'>x()</script>",
        "<script>\n  var a = 1;\n",  # unclosed
        "<script></script>",
        "<script defer></script>",
        "<button onclick='x()'>b</button>",
        "<BUTTON ONCLICK='x()'>b</BUTTON>",
        "<img src=x onerror=alert(1)>",
        "<a href=# class=a\nonmouseover = 'x()'>",
        '<div title="a{% if x %}b{% endif %}" onload="x()">',
        "<a href='javascript:x()'>l</a>",
        "<script>x()</script><!-- note --><script>y()</script>",
    ],
)
def test_html_detector_flags_violations(snippet):
    assert html_violations(snippet)


@pytest.mark.parametrize(
    "snippet",
    [
        "<script src=\"{% static 'a.js' %}\" defer></script>",
        "<SCRIPT SRC='/a.js'></SCRIPT>",
        '<script id="d" type="application/json">{"a": 1}</script>',
        '<script type="application/ld+json">{"a": 1}</script>',
        "{{ data|json_script:'d' }}",
        "<!-- <script>old()</script> -->",
        "{# <script>old()</script> #}",
        "<p>Turn on = never an attribute</p>",
        "<p>Click on the button</p>",
        "<a href='/x' data-conversation=1>l</a>",
        "{% if a > b %}<p>ok</p>{% endif %}",
    ],
)
def test_html_detector_accepts_safe_markup(snippet):
    assert html_violations(snippet) == []
