"""Fixed-point conversion: exact round trips, half-even rounding, floats refused."""

from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from slickforge.core.fixed import DECIMAL_PLACES, SCALE, from_fixed, to_fixed

INT64_LIMIT = Decimal("90000000000")  # 9e10 * 1e8 stays under 2**63


@given(st.decimals(min_value=-INT64_LIMIT, max_value=INT64_LIMIT, places=DECIMAL_PLACES))
def test_every_eight_place_decimal_round_trips(value: Decimal) -> None:
    assert from_fixed(to_fixed(value)) == value


def test_scale_is_one_e8() -> None:
    assert to_fixed(Decimal("1.5")) == 150_000_000
    assert SCALE == 100_000_000
    assert from_fixed(150_000_000) == Decimal("1.5")


def test_int_and_str_are_accepted() -> None:
    assert to_fixed(3) == 3 * SCALE
    assert to_fixed("0.01") == 1_000_000


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0.000000005", 0),  # ties to even: 0 is even
        ("0.000000015", 2),  # ties to even: 2 is even
        ("0.000000025", 2),
        ("-0.000000005", 0),
        ("0.0000000050001", 1),  # above the tie, so it rounds up
        ("0.0000000049999", 0),
    ],
)
def test_rounding_is_half_even(value: str, expected: int) -> None:
    assert to_fixed(Decimal(value)) == expected


@pytest.mark.parametrize("value", [1.5, 0.1])
def test_floats_are_refused(value: float) -> None:
    with pytest.raises(TypeError, match="floats are refused"):
        to_fixed(value)  # type: ignore[arg-type]


def test_bool_is_refused() -> None:
    with pytest.raises(TypeError, match="bool"):
        to_fixed(True)


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_is_refused(value: str) -> None:
    with pytest.raises(ValueError, match="finite"):
        to_fixed(Decimal(value))


def test_garbage_string_is_refused() -> None:
    with pytest.raises(ValueError, match="not a decimal number"):
        to_fixed("not a number")


def test_other_types_are_refused() -> None:
    with pytest.raises(TypeError, match="cannot convert"):
        to_fixed(object())  # type: ignore[arg-type]


def test_overflow_is_refused_in_both_directions() -> None:
    with pytest.raises(OverflowError):
        to_fixed(Decimal("1e12"))
    with pytest.raises(ValueError, match="outside int64"):
        from_fixed(2**63)


def test_from_fixed_refuses_non_int() -> None:
    with pytest.raises(TypeError, match="fixed point values are int"):
        from_fixed(1.0)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="fixed point values are int"):
        from_fixed(True)


@pytest.mark.parametrize("value", ["1e25", "-1e25", "1E+300"])
def test_huge_exponents_overflow_cleanly(value: str) -> None:
    # Used to escape as decimal.InvalidOperation from quantize.
    with pytest.raises(OverflowError):
        to_fixed(Decimal(value))


def test_zero_with_a_huge_exponent_is_still_zero() -> None:
    assert to_fixed(Decimal("0E+30")) == 0


def test_int64_edges() -> None:
    assert to_fixed(Decimal("92233720368.54775807")) == 2**63 - 1
    assert to_fixed(Decimal("-92233720368.54775808")) == -(2**63)
    with pytest.raises(OverflowError):
        to_fixed(Decimal("92233720368.54775808"))


def test_exact_mode_refuses_to_round() -> None:
    with pytest.raises(ValueError, match="more than 8 decimal places"):
        to_fixed(Decimal("1.123456789"), exact=True)
    assert to_fixed(Decimal("1.12345678"), exact=True) == 112_345_678
    assert to_fixed(Decimal("1.123456780000"), exact=True) == 112_345_678  # trailing zeros are exact
