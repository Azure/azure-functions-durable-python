import re
from typing import Any
from urllib.parse import quote

_INVALID_SEGMENT_CHARACTERS = re.compile(r'[/\\?#\x00-\x1f\x7f-\x9f]')
_MULTIPLY_DECODED = re.compile('%25|%2B')


def encode_url_component(value: Any, safe: str = '') -> str:
    """Percent-encode a value for use in a URL query.

    Unlike `urllib.parse.quote`, `/` is encoded by default. Non-string values,
    such as `uuid.UUID`, are converted with `str`.

    Parameters
    ----------
    value: Any
        The raw, not previously encoded, value
    safe: str
        Additional characters to leave unencoded

    Returns
    -------
    str
        The percent-encoded value
    """
    return quote(str(value), safe=safe)


def encode_path_segment(value: Any) -> str:
    """Encode a value as one path segment of a Durable extension URL.

    The Functions host, the Durable HTTP handler, and its route matcher each
    decode the path, and the handler also turns `+` into a space. Literal `%`
    and `+` characters are therefore escaped further so that they survive. The
    JavaScript SDK encodes entity keys the same way.

    Parameters
    ----------
    value: Any
        The raw, not previously encoded, value

    Raises
    ------
    ValueError
        When the value is `.` or `..`, which URL parsers resolve as relative
        segments, or contains a slash, backslash, `?`, `#`, or control character, which
        the Durable extension does not allow in instance IDs or entity keys.

    Returns
    -------
    str
        The encoded path segment
    """
    segment = str(value)
    if segment in ('.', '..') or _INVALID_SEGMENT_CHARACTERS.search(segment):
        raise ValueError(
            f"{segment!r} cannot be used as a name, key, or ID: it must not be '.' or '..', "
            "or contain '/', '\\', '?', '#', or control characters")
    return _MULTIPLY_DECODED.sub(
        lambda match: '%252525' if match.group() == '%25' else '%252B',
        encode_url_component(segment))
