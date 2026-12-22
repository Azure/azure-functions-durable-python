from typing import Any
from urllib.parse import quote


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
    """Percent-encode a value for use as exactly one URL path segment.

    Parameters
    ----------
    value: Any
        The raw, not previously encoded, value

    Raises
    ------
    ValueError
        When the value is `.` or `..`. URL parsers resolve these as relative
        segments even when percent-encoded, which would change the request target.

    Returns
    -------
    str
        The percent-encoded value
    """
    segment = encode_url_component(value)
    if segment in ('.', '..'):
        raise ValueError(f"'{segment}' cannot be used as a name, key, or ID in a URL path")
    return segment
