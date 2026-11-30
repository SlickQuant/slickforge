"""DecisionRecord: the envelope every artifact is written under.

Everything that describes *how* a decision was made has to sit inside the bytes that get
hashed and signed. An earlier draft kept ``model_ids``, ``prompt_hash`` and
``data_snapshot_id`` as unsigned columns beside the payload, which would let anyone with
table access rewrite which model produced a call. They live in ``meta`` here, and
``unsigned_body()`` is the exact structure the hash covers (WP0.3 canonicalizes and signs it).

``payload`` and ``meta`` are frozen and read-only, and the payload is stored JSON-normal
(decimal strings, UTC datetimes), so the body is identical before and after a JSON or
Postgres round trip. ``body_hash``, ``prev_hash`` and ``signature`` are derived values and
the only fields outside the body.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import to_jsonable_python

from slickforge.core.schemas.artifacts import Idea, Signal
from slickforge.core.schemas.execution import ExecutionReport, PositionSnapshot, RiskState
from slickforge.core.schemas.portfolio import TargetPortfolio
from slickforge.core.schemas.risk import RiskAdvice
from slickforge.core.schemas.types import (
    Artifact,
    FrozenDict,
    FrozenJsonObject,
    FrozenMap,
    HashHex,
    JsonId,
    NonEmptyStr,
    UtcDatetime,
    plain_decimal,
    to_utc,
)

RecordKind = Literal[
    "idea",
    "signal",
    "target",
    "exec",
    "position",
    "risk_state",
    "risk_advice",
    "promotion",
    "lesson",
    "review",
    "publication",
    "score",
]

# Kinds whose payload schema exists today. The remaining kinds (promotion, lesson, review,
# publication, score) are added by the work packages that define them; until then their
# payloads stay free-form JSON rather than inventing a shape here.
PAYLOAD_MODELS: Mapping[str, type[BaseModel]] = MappingProxyType(
    {
        "idea": Idea,
        "signal": Signal,
        "target": TargetPortfolio,
        "exec": ExecutionReport,
        "position": PositionSnapshot,
        "risk_state": RiskState,
        "risk_advice": RiskAdvice,
    }
)

# Everything else is signed, so a field added later is covered unless it is listed here.
DERIVED_FIELDS = frozenset({"body_hash", "prev_hash", "signature"})


def _plain(value: Any) -> Any:
    """JSON-normal data with no model instances left at any depth, or ValueError.

    Only dicts, lists and tuples nest. A set has no stable order, and pydantic takes any
    iterable where a tuple is expected, handing the instances inside it back unchecked.
    """
    if isinstance(value, BaseModel):
        value = dict(value)  # raw fields: model_dump can raise TypeError on an unvalidated instance
    if isinstance(value, Mapping):
        return {_key(key): _plain(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(item) for item in value]
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"{value} has no JSON form; send a finite number or null")
        return plain_decimal(value)
    if isinstance(value, datetime):
        value = to_utc(value)
    leaf = to_jsonable_python(value)
    if isinstance(leaf, dict | list):
        raise ValueError(f"{type(value).__name__} is not plain data; send a dict or a list")
    return _storable(leaf) if isinstance(leaf, str) else leaf


def _key(key: Any) -> str:
    if not isinstance(key, str):  # 1 and "1" would collapse into one JSON key
        raise ValueError(f"{key!r} is not a string key")
    return _storable(key)


def _storable(text: str) -> str:
    """jsonb refuses NUL, and a lone surrogate has no UTF-8 form to hash."""
    if "\0" in text:
        raise ValueError("text contains a NUL character")
    if not text.isascii():
        try:
            text.encode()
        except UnicodeEncodeError as exc:
            raise ValueError("text contains a lone surrogate") from exc
    return text


class RecordMeta(Artifact):
    """Provenance, inside the signed body."""

    model_ids: tuple[str, ...] = ()
    prompt_hash: HashHex | None = None
    skill_hashes: FrozenMap[str] = Field(default_factory=FrozenDict)
    data_snapshot_id: HashHex | None = None
    signer_key_id: NonEmptyStr | None = None


class DecisionRecord(Artifact):
    # An existing record passed to model_validate is checked again, not handed back.
    model_config = ConfigDict(revalidate_instances="always")

    seq: JsonId
    kind: RecordKind
    as_of: UtcDatetime
    written_at: UtcDatetime
    payload: FrozenJsonObject
    meta: RecordMeta = Field(default_factory=RecordMeta)
    body_hash: HashHex | None = None
    prev_hash: HashHex | None = None
    signature: NonEmptyStr | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_payload(cls, data: Any) -> Any:
        """Validate the payload for its kind and store the JSON-normal form the hash covers.

        model_validate hands model instances back unchecked, at any depth, and
        model_construct or a bypassed __setattr__ can leave one invalid. So the payload and
        meta are turned into plain data first, and the ledger validates every field itself.
        """
        if isinstance(data, DecisionRecord):
            data = dict(data)
        if not isinstance(data, Mapping) or "payload" not in data:
            return data
        payload = _plain(data["payload"])
        kind = data.get("kind")
        model = PAYLOAD_MODELS.get(kind) if isinstance(kind, str) else None
        if model is not None:
            payload = model.model_validate(payload).model_dump(mode="json")
        plain = {**data, "payload": payload}
        if "meta" in data:
            plain["meta"] = _plain(data["meta"])
        return plain

    def unsigned_body(self) -> dict[str, Any]:
        """Exactly the structure the hash and signature cover, as plain JSON values.

        For writing only. A reloaded record gains any field added to its schema since, so
        verify hashes the stored bytes and never rebuilds the body (WP0.3).
        """
        return self.model_dump(mode="json", exclude=set(DERIVED_FIELDS))
