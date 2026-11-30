"""Fixed-point conversion for prices and quantities.

The C++ side carries ``price_t`` / ``qty_t`` as int64 scaled by 1e8
(docs/INSTRUMENTS_AND_DATA.md), so every value that crosses the bridge goes through
here. Floats are refused: a price that arrived as a float has already lost the exactness
the ledger is supposed to prove.
"""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation, localcontext

SCALE = 100_000_000
DECIMAL_PLACES = 8
_INT64_MIN = -(2**63)
_INT64_MAX = 2**63 - 1
_QUANTUM = Decimal(1)
# int64 / 1e8 is about 9.22e10, so anything at or past 1e11 cannot fit. Checking first keeps
# huge exponents (1e25) out of quantize, which would raise InvalidOperation instead.
_TOO_BIG = Decimal("1e11")


def to_fixed(value: Decimal | int | str, *, exact: bool = False) -> int:
    """Scale by 1e8, rounding half-even, and return the int64 the bridge expects.

    With ``exact``, a value with more than 8 decimal places is refused instead of rounded,
    so what is stored and what is sent are the same number.
    """
    amount = _as_decimal(value)
    if not amount.is_finite():
        raise ValueError(f"{amount!r} is not a finite number")
    if amount.copy_abs() >= _TOO_BIG:
        raise OverflowError(f"{amount} does not fit in int64 at 1e-{DECIMAL_PLACES}")
    with localcontext() as ctx:
        # Enough precision that scaling never rounds; the quantize below is the only rounding.
        ctx.prec = max(28, len(amount.as_tuple().digits) + DECIMAL_PLACES)
        shifted = amount.scaleb(DECIMAL_PLACES)
        scaled = shifted.quantize(_QUANTUM, rounding=ROUND_HALF_EVEN)
    if exact and scaled != shifted:
        raise ValueError(f"{amount} has more than {DECIMAL_PLACES} decimal places")
    result = int(scaled)
    if not _INT64_MIN <= result <= _INT64_MAX:
        raise OverflowError(f"{amount} does not fit in int64 at 1e-{DECIMAL_PLACES}")
    return result


def from_fixed(value: int) -> Decimal:
    """Inverse of :func:`to_fixed`."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"fixed point values are int, got {type(value).__name__}")
    if not _INT64_MIN <= value <= _INT64_MAX:
        raise ValueError(f"{value} is outside int64")
    with localcontext() as ctx:
        ctx.prec = 28
        return Decimal(value).scaleb(-DECIMAL_PLACES)


def _as_decimal(value: Decimal | int | str) -> Decimal:
    if isinstance(value, float):
        raise TypeError("floats are refused; pass a Decimal or a decimal string")
    if isinstance(value, bool):
        raise TypeError("bool is not a number")
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, str):
        try:
            return Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(f"{value!r} is not a decimal number") from exc
    raise TypeError(f"cannot convert {type(value).__name__} to fixed point")
