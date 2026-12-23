from typing import Any
from urllib.parse import quote, unquote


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
        When the value is `.` or `..`, or a percent-encoded form such as `%2E%2E`.
        URL parsers resolve these as relative segments even when percent-encoded,
        which would change the request target.

    Returns
    -------
    str
        The percent-encoded value
    """
    # The Durable extension decodes the path before parsing it as a URL, so a
    # literal `%2E%2E` reaches its parser as a dot segment too.
    if unquote(str(value)) in ('.', '..'):
        raise ValueError(f"'{value}' cannot be used as a name, key, or ID in a URL path")
    return encode_url_component(value)
