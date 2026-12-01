"""RFC 8785 (JCS) canonical JSON: the one byte form that gets hashed and signed.

A ledger body is plain JSON data by the time it reaches this module, because
``DecisionRecord`` turns Decimals and datetimes into strings first. Numbers use
ECMAScript formatting, object keys sort by UTF-16 code units, and integers stop at
2^53-1 since JCS numbers are IEEE doubles. Anything outside that raises rather than
being serialized some other way, so two programs cannot disagree about the bytes.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

MAX_INT = 2**53 - 1
_SHORT_ESCAPES = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\f": "\\f",
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
}


class CanonicalJSONError(ValueError):
    """A value with no canonical JSON form."""


def canonical_json(value: Any) -> str:
    return _encode(value)


def canonical_json_bytes(value: Any) -> bytes:
    """UTF-8 of :func:`canonical_json`. A lone surrogate is refused, never replaced."""
    try:
        return _encode(value).encode("utf-8")
    except UnicodeEncodeError as exc:
        raise CanonicalJSONError("text contains a lone surrogate") from exc


def _encode(value: Any) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, int):  # after the bool checks, so True is not 1
        return _integer(value)
    if isinstance(value, float):
        return _number(value)
    if isinstance(value, Mapping):
        return _object(value)
    if isinstance(value, list | tuple):
        return "[" + ",".join(_encode(item) for item in value) + "]"
    raise CanonicalJSONError(f"{type(value).__name__} has no canonical JSON form")


def _integer(value: int) -> str:
    if abs(value) > MAX_INT:
        raise CanonicalJSONError(f"{value} is outside the 2^53-1 that JCS numbers hold")
    return str(value)


def _number(value: float) -> str:
    """ECMAScript Number::toString, the format RFC 8785 mandates."""
    if not math.isfinite(value):
        raise CanonicalJSONError(f"{value!r} is not a finite number")
    if value == 0:
        return "0"  # also -0.0
    sign = "-" if value < 0 else ""
    digits, exponent = _shortest_digits(abs(value))
    count = len(digits)
    point = count + exponent  # value == 0.<digits> * 10**point
    if -6 < point <= 21:
        return sign + _plain(digits, point)
    mantissa = digits if count == 1 else f"{digits[0]}.{digits[1:]}"
    return f"{sign}{mantissa}e{point - 1:+d}"


def _shortest_digits(value: float) -> tuple[str, int]:
    """The shortest digits that round-trip, and the exponent of the last one."""
    _, digits, exponent = Decimal(repr(value)).as_tuple()
    if not isinstance(exponent, int):  # NaN and infinity carry a letter here
        raise CanonicalJSONError(f"{value!r} has no finite decimal form")
    text = "".join(str(digit) for digit in digits)
    stripped = text.rstrip("0")
    return (stripped or "0", exponent + (len(text) - len(stripped)))


def _plain(digits: str, point: int) -> str:
    count = len(digits)
    if point >= count:
        return digits + "0" * (point - count)
    if point > 0:
        return f"{digits[:point]}.{digits[point:]}"
    return "0." + "0" * -point + digits


def _string(value: str) -> str:
    out: list[str] = ['"']
    for char in value:
        escape = _SHORT_ESCAPES.get(char)
        if escape is not None:
            out.append(escape)
        elif char < " ":
            out.append(f"\\u{ord(char):04x}")
        else:
            out.append(char)
    out.append('"')
    return "".join(out)


def _object(value: Mapping[str, Any]) -> str:
    members = [f"{_string(key)}:{_encode(value[key])}" for key in _sorted_keys(value)]
    return "{" + ",".join(members) + "}"


def _sorted_keys(value: Mapping[str, Any]) -> list[str]:
    keys = list(value)
    for key in keys:
        if not isinstance(key, str):
            raise CanonicalJSONError(f"{key!r} is not a string key")
    try:
        # RFC 8785 sorts on UTF-16 code units, which is not Unicode code point order:
        # an emoji pair sorts before U+FFFF, while its code point is higher.
        return sorted(keys, key=lambda key: key.encode("utf-16-be"))
    except UnicodeEncodeError as exc:
        raise CanonicalJSONError("a key contains a lone surrogate") from exc
