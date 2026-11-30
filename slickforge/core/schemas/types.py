"""The artifact base model and the field types the schemas share.

Money and quantities are ``Decimal`` end to end (docs/INSTRUMENTS_AND_DATA.md). Floats and
bools are refused at the boundary, and JSON carries plain decimal strings: ``str(Decimal)``
would write a flat position from the bridge as ``0E-8``.

Datetimes are normalized to UTC, so a record hashes the same before and after Postgres
hands it back. Names that cross the bridge are capped at the C++ ``char[N]`` width minus
the NUL, and restricted to ASCII so characters and bytes agree.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, NoReturn, TypeVar

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    JsonValue,
    PlainSerializer,
    StringConstraints,
    WithJsonSchema,
)

INSTRUMENT_ID = r"^[A-Z]{2,6}:[A-Za-z0-9._-]{1,32}:[A-Za-z0-9._-]{1,64}$"
WIRE_NAME = r"^[A-Za-z0-9._-]+$"
CURRENCY = r"^[A-Z]{3}$"
HASH_HEX = r"^[0-9a-f]{64}$"
SCORING_CONTRACT = r"^settle-[a-z0-9][a-z0-9._-]*$"
MONEY = r"^-?\d+(\.\d+)?$"
NON_NEGATIVE_MONEY = r"^\d+(\.\d+)?$"
POSITIVE_MONEY = r"^(\d*[1-9]\d*(\.\d+)?|\d+\.\d*[1-9]\d*)$"
SLEEVE_MAX = 31  # char[32]
ACCOUNT_MAX = 15  # char[16]
UINT32_MAX = 2**32 - 1
# Signed bodies are RFC 8785 JSON, where every number is a double: past this, two ids collide.
JSON_INT_MAX = 2**53 - 1
# Far past any price or quantity. Without it "1E+999999" expands to a megabyte of zeros.
_MONEY_EXPONENT_MAX = 40

V = TypeVar("V")


class Artifact(BaseModel):
    """Base of every artifact: immutable, and unknown fields are refused."""

    model_config = ConfigDict(frozen=True, extra="forbid")


def _reject_float(value: object) -> object:
    if isinstance(value, float):
        raise ValueError("floats are refused for money and quantities; send a decimal string")
    if isinstance(value, bool):
        raise ValueError("bool is not a number")
    return value


def _bounded(value: Decimal) -> Decimal:
    if abs(value.adjusted()) > _MONEY_EXPONENT_MAX:
        raise ValueError(f"exponent is outside 1e+-{_MONEY_EXPONENT_MAX}")
    return value.copy_abs() if value.is_zero() else value  # no "-0"


def _positive(value: Decimal) -> Decimal:
    if value <= 0:
        raise ValueError("must be greater than 0")
    return value


def _non_negative(value: Decimal) -> Decimal:
    if value < 0:
        raise ValueError("must not be negative")
    return value


def plain_decimal(value: Decimal) -> str:
    """Decimal as a JSON string, never in exponent form."""
    return format(_bounded(value), "f")


def to_utc(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("datetimes need a timezone")
    try:
        return value.astimezone(UTC)
    except OverflowError as exc:  # pydantic only converts ValueError and AssertionError
        raise ValueError(f"{value} is out of range in UTC") from exc


def _one_line(value: str) -> str:
    if "\n" in value or "\r" in value:
        raise ValueError("summary is one plain sentence, without line breaks")
    return value


class FrozenDict(dict[str, Any]):
    """A dict that refuses mutation, for content inside a signed or frozen artifact.

    pydantic's ``frozen`` is shallow, so a plain dict field could still be edited in
    place after validation. Being a dict subclass, it serializes natively; ``__reduce__``
    keeps pickle and deepcopy from rebuilding it through ``__setitem__``.
    """

    __slots__ = ()

    def _read_only(self, *_args: Any, **_kwargs: Any) -> NoReturn:
        raise TypeError("FrozenDict is read-only")

    __setitem__ = __delitem__ = __ior__ = _read_only
    clear = pop = popitem = setdefault = update = _read_only

    def __reduce__(self) -> tuple[type[FrozenDict], tuple[dict[str, Any]]]:
        return (FrozenDict, (dict(self),))

    def __hash__(self) -> int:  # type: ignore[override]
        return hash(frozenset(self.items()))


def freeze(value: Any) -> Any:
    """Mappings become FrozenDict and lists become tuples, all the way down."""
    if isinstance(value, Mapping):
        return FrozenDict({key: freeze(item) for key, item in value.items()})
    if isinstance(value, list | tuple):
        return tuple(freeze(item) for item in value)
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{value} has no JSON form; send a finite number or null")
    if isinstance(value, int) and abs(value) > JSON_INT_MAX:
        raise ValueError(f"{value} has no exact JSON form; send a string")
    return value


def thaw(value: Any) -> Any:
    """The inverse of :func:`freeze`: plain dicts and lists, ready for JSON."""
    if isinstance(value, Mapping):
        return {key: thaw(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [thaw(item) for item in value]
    return value


Money = Annotated[
    Decimal,
    BeforeValidator(_reject_float),
    AfterValidator(_bounded),
    PlainSerializer(plain_decimal, return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "pattern": MONEY}),
]
# Not Field(gt=0): on a type that serializes to a string it exports as a nonstandard "gt".
PositiveMoney = Annotated[
    Money, AfterValidator(_positive), WithJsonSchema({"type": "string", "pattern": POSITIVE_MONEY})
]
NonNegativeMoney = Annotated[
    Money, AfterValidator(_non_negative), WithJsonSchema({"type": "string", "pattern": NON_NEGATIVE_MONEY})
]

UtcDatetime = Annotated[AwareDatetime, AfterValidator(to_utc)]

InstrumentId = Annotated[str, StringConstraints(pattern=INSTRUMENT_ID)]
WireInstrumentId = Annotated[InstrumentId, StringConstraints(max_length=31)]  # char instrument[32]
Sleeve = Annotated[str, StringConstraints(min_length=1, max_length=SLEEVE_MAX, pattern=WIRE_NAME)]
Account = Annotated[str, StringConstraints(min_length=1, max_length=ACCOUNT_MAX, pattern=WIRE_NAME)]
# Strict: True and "7" are not integers. Ids are uint64 on the wire, capped to stay exact in JSON.
Uint32 = Annotated[int, Field(strict=True, ge=0, le=UINT32_MAX)]
JsonUint = Annotated[int, Field(strict=True, ge=0, le=JSON_INT_MAX)]
JsonId = Annotated[int, Field(strict=True, ge=1, le=JSON_INT_MAX)]

Currency = Annotated[str, StringConstraints(pattern=CURRENCY)]
HashHex = Annotated[str, StringConstraints(pattern=HASH_HEX)]
ScoringContract = Annotated[str, StringConstraints(pattern=SCORING_CONTRACT)]

# Labels: tool names, ids, short codes.
NonEmptyStr = Annotated[str, StringConstraints(min_length=1, max_length=256, strip_whitespace=True)]
# Model-written prose: theses, rationales, conditions. The cap only stops runaway output.
Text = Annotated[str, StringConstraints(min_length=1, max_length=4000, strip_whitespace=True)]
Summary = Annotated[
    str, StringConstraints(min_length=1, max_length=240, strip_whitespace=True), AfterValidator(_one_line)
]

# Collections inside artifacts are tuples and FrozenDicts, so a validated artifact can't be
# edited in place. A flat map of scalars serializes natively.
FrozenMap = Annotated[Mapping[str, V], AfterValidator(freeze)]
# Nested JSON holds tuples after freezing, so it is thawed back to lists on the way out.
FrozenJsonObject = Annotated[
    Mapping[str, JsonValue],
    BeforeValidator(thaw),  # JsonValue refuses the tuples of an already frozen value
    AfterValidator(freeze),
    PlainSerializer(thaw, return_type=dict[str, JsonValue]),
]
