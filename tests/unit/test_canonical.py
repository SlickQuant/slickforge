"""Canonical JSON: the RFC 8785 cases that decide whether two hashes can disagree."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from slickforge.core.canonical import MAX_INT, CanonicalJSONError, canonical_json, canonical_json_bytes


def test_keys_sort_by_utf16_code_units() -> None:
    # U+1F600 is a surrogate pair starting at 0xD83D, so it sorts before U+FFFF, which is
    # the opposite of code point order. This is the case RFC 8785 calls out.
    encoded = canonical_json({"\uffff": 1, "\U0001f600": 2})

    assert encoded == '{"\U0001f600":2,"\uffff":1}'


def test_the_euro_sign_sorts_where_utf16_puts_it() -> None:
    encoded = canonical_json({"\ufb33": 1, "\u20ac": 2, "\r": 3})

    assert encoded == '{"\\r":3,"\u20ac":2,"\ufb33":1}'


def test_strings_escape_only_what_json_requires() -> None:
    assert canonical_json('"\u001f') == '"\\"\\u001f"'
    assert canonical_json("\u001f") == '"\\u001f"'
    assert canonical_json("€") == '"€"'  # no \u escape for printable non-ASCII
    assert canonical_json("\n\t") == '"\\n\\t"'


def test_lone_surrogate_is_refused() -> None:
    with pytest.raises(CanonicalJSONError, match="surrogate"):
        canonical_json_bytes("\ud800")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (1e21, "1e+21"),
        (1e20, "100000000000000000000"),
        (1e-7, "1e-7"),
        (0.000001, "0.000001"),
        (1.5, "1.5"),
        (2.0, "2"),
        (0.1, "0.1"),
        (-0.0, "0"),
        (123.456, "123.456"),
        (5e-324, "5e-324"),
        (1.7976931348623157e308, "1.7976931348623157e+308"),
    ],
)
def test_floats_follow_ecmascript_number_format(value: float, expected: str) -> None:
    assert canonical_json(value) == expected


def test_integers_are_capped_at_two_to_the_53_minus_one() -> None:
    assert canonical_json(MAX_INT) == str(MAX_INT)
    with pytest.raises(CanonicalJSONError, match=r"2\^53"):
        canonical_json(MAX_INT + 1)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_numbers_are_refused(value: float) -> None:
    with pytest.raises(CanonicalJSONError, match="finite"):
        canonical_json(value)


@pytest.mark.parametrize("value", [Decimal("1.5"), {"a"}, object(), b"bytes"])
def test_values_outside_json_are_refused(value: object) -> None:
    with pytest.raises(CanonicalJSONError):
        canonical_json(value)


def test_keys_must_be_strings() -> None:
    with pytest.raises(CanonicalJSONError, match="string key"):
        canonical_json({1: "one"})


def test_quotes_and_backslashes_are_escaped() -> None:
    assert canonical_json('a"b\\c') == '"a\\"b\\\\c"'


def test_rfc_8785_numbers_vector() -> None:
    # Appendix B of RFC 8785, minus its string case, which the tests above cover.
    value = {"numbers": [333333333.33333329, 1e30, 4.50, 2e-3, 1e-27], "literals": [None, True, False]}

    assert canonical_json(value) == (
        '{"literals":[null,true,false],"numbers":[333333333.3333333,1e+30,4.5,0.002,1e-27]}'
    )


def test_nesting_round_trips_through_canonical_form() -> None:
    value = {"b": [1, 2.5, None, True], "a": {"c": "text", "d": False}}

    encoded = canonical_json(value)

    assert encoded == '{"a":{"c":"text","d":false},"b":[1,2.5,null,true]}'
    assert canonical_json(json.loads(encoded)) == encoded
