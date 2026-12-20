import pytest

from apps.common.text import clean_text


@pytest.mark.parametrize(
    "value,kwargs,expected",
    [
        ("  hello  ", {}, "hello"),
        ("a\x00b\x07c\x7fd\x85e", {}, "abcde"),
        ("line1\nline2\tx", {}, "line1\nline2\tx"),
        ("a\r\n\tb\n\n c", {"single_line": True}, "a b c"),
        ("x" * 50, {}, "x" * 10),
        (None, {}, ""),
        (123, {}, "123"),
        ("<img src=x onerror=alert(1)>", {}, "<img src=x onerror=alert(1)>"),  # escaping is the render-time fix
        ("e\u0301", {}, "\u00e9"),  # NFC
    ],
)
def test_clean_text(value, kwargs, expected):
    assert clean_text(value, 10 if expected == "x" * 10 else 5000, **kwargs) == expected
