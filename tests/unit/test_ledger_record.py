"""DecisionRecord: what the hash covers, and what stays outside it."""

from __future__ import annotations

import copy
import pickle
from collections import deque
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from slickforge.core.schemas import DecisionRecord, EvidenceRef, RecordMeta, RiskAdvice, TargetPortfolio
from tests.unit import factories as f


def test_payload_is_validated_and_normalized_for_its_kind() -> None:
    # A python-mode dump still has datetimes and Decimals; the record stores JSON-normal.
    record = f.decision_record(payload=f.idea().model_dump())

    assert isinstance(record.payload["as_of"], str)
    assert record.payload["confidence"] == 0.62


def test_payload_for_a_known_kind_is_checked() -> None:
    with pytest.raises(ValidationError):
        f.decision_record(kind="signal", payload={"id": "only-an-id"})


def test_kinds_without_a_schema_yet_stay_free_form() -> None:
    record = f.decision_record(kind="lesson", payload={"text": "the moat was priced in"})

    assert record.payload == {"text": "the moat was priced in"}


def test_the_signed_body_carries_the_provenance() -> None:
    body = f.decision_record().unsigned_body()

    assert set(body) == {"seq", "kind", "as_of", "written_at", "meta", "payload"}
    assert body["meta"]["model_ids"] == ["claude-sonnet-5-5"]
    assert body["meta"]["prompt_hash"] == f.HASH
    assert body["meta"]["data_snapshot_id"] == "b" * 64
    assert body["meta"]["signer_key_id"] == "ledger-2026-11"


def test_derived_values_stay_outside_the_body() -> None:
    record = f.decision_record(body_hash="d" * 64, prev_hash="e" * 64, signature="ed25519:abc")

    body = record.unsigned_body()

    assert "body_hash" not in body
    assert "prev_hash" not in body
    assert "signature" not in body


def test_rewriting_the_model_changes_the_signed_body() -> None:
    first = f.decision_record()
    second = f.decision_record(meta=RecordMeta(model_ids=("some-other-model",)))

    assert first.unsigned_body() != second.unsigned_body()


def test_seq_starts_at_one() -> None:
    with pytest.raises(ValidationError):
        f.decision_record(seq=0)


def test_the_record_cannot_be_edited_after_validation() -> None:
    record = f.decision_record(meta=RecordMeta(skill_hashes={"crypto-funding": "abc"}))

    with pytest.raises(ValidationError, match="frozen"):
        record.kind = "signal"
    with pytest.raises(TypeError):
        record.payload["confidence"] = 5.0  # type: ignore[index]
    instruments: Any = record.payload["instruments"]
    with pytest.raises(AttributeError):
        instruments.append("EQ:ARCA:QQQ")
    with pytest.raises(TypeError):
        record.meta.skill_hashes["crypto-funding"] = "forged"  # type: ignore[index]


def test_the_body_survives_a_json_round_trip_for_free_form_kinds() -> None:
    record = f.decision_record(kind="lesson", payload={"at": f.NOW, "amt": Decimal("1.5"), "xs": [1, 2]})

    restored = DecisionRecord.model_validate_json(record.model_dump_json())

    assert restored.unsigned_body() == record.unsigned_body()
    assert record.unsigned_body()["payload"] == {"at": "2026-12-01T21:15:00Z", "amt": "1.5", "xs": [1, 2]}


def test_envelope_times_hash_the_same_after_postgres_returns_them_in_utc() -> None:
    plus_two = timezone(timedelta(hours=2))
    record = f.decision_record(as_of=datetime(2026, 12, 1, 23, 15, tzinfo=plus_two))

    from_db = f.decision_record(as_of=f.NOW)  # timestamptz comes back as UTC

    assert record.unsigned_body() == from_db.unsigned_body()
    assert record.unsigned_body()["as_of"] == "2026-12-01T21:15:00Z"


def test_non_finite_numbers_are_refused_in_free_form_payloads() -> None:
    with pytest.raises(ValidationError, match="no JSON form"):
        f.decision_record(kind="score", payload={"brier": float("nan")})


def test_the_record_pickles_for_process_handoff() -> None:
    record = f.decision_record()

    assert pickle.loads(pickle.dumps(record)) == record


def test_defaulted_mappings_are_frozen_too() -> None:
    with pytest.raises(TypeError):
        RecordMeta().skill_hashes["x"] = "y"  # type: ignore[index]
    with pytest.raises(TypeError):
        EvidenceRef(id="e1", tool="price_history", as_of=f.NOW).arguments["x"] = 1  # type: ignore[index]


def test_a_tampered_model_instance_is_revalidated_at_the_ledger() -> None:
    # frozen only guards __setattr__; object.__setattr__ (or a C extension) gets past it.
    idea = f.idea()
    object.__setattr__(idea, "instruments", ("not-an-instrument",))

    with pytest.raises(ValidationError, match="should match pattern"):
        f.decision_record(payload=idea)


def test_an_unvalidated_model_construct_is_refused_at_the_ledger() -> None:
    advice = RiskAdvice.model_construct(**{**f.risk_advice().model_dump(), "scale": {"crypto_desk": 1.5}})

    with pytest.raises(ValidationError, match="less than or equal to 1"):
        f.decision_record(kind="risk_advice", payload=advice)


def test_a_payload_instance_of_the_wrong_kind_is_refused() -> None:
    with pytest.raises(ValidationError):
        f.decision_record(kind="signal", payload=f.idea())


def test_a_record_built_from_an_instance_reloads_from_its_own_json() -> None:
    record = f.decision_record(payload=f.idea())

    assert DecisionRecord.model_validate_json(record.model_dump_json()) == record


def test_the_record_deep_copies() -> None:
    record = f.decision_record(meta=RecordMeta(skill_hashes={"crypto-funding": "abc"}))

    assert copy.deepcopy(record) == record


def test_a_tampered_instance_nested_in_a_dict_payload_is_revalidated() -> None:
    # model_copy(update=...) skips validation, and the entry sits inside a plain dict.
    bad_entry = f.target_entry().model_copy(update={"instrument": "SPY"})
    payload = {**f.target().model_dump(), "entries": [bad_entry]}

    with pytest.raises(ValidationError, match="should match pattern"):
        f.decision_record(kind="target", payload=payload)


def test_a_dict_payload_holding_valid_instances_reloads_from_its_own_json() -> None:
    payload = {**f.target().model_dump(), "entries": [f.target_entry()]}

    record = f.decision_record(kind="target", payload=payload)

    assert DecisionRecord.model_validate_json(record.model_dump_json()) == record


def test_instances_nested_in_a_free_form_payload_are_stored_as_plain_json() -> None:
    record = f.decision_record(kind="lesson", payload={"cites": [f.idea()]})

    assert record.payload["cites"][0]["id"] == "idea_01"  # type: ignore[index,call-overload]
    assert DecisionRecord.model_validate_json(record.model_dump_json()) == record


def test_a_tampered_meta_instance_is_revalidated() -> None:
    meta = RecordMeta.model_construct(prompt_hash="not-a-hash")

    with pytest.raises(ValidationError, match="should match pattern"):
        f.decision_record(meta=meta)


def test_an_existing_record_is_revalidated_not_handed_back() -> None:
    record = f.decision_record()
    object.__setattr__(record, "kind", "signal")  # the payload is an Idea

    with pytest.raises(ValidationError):
        DecisionRecord.model_validate(record)


@pytest.mark.parametrize("wrap", [set, frozenset, deque, iter, lambda items: dict(enumerate(items)).values()])
def test_a_tampered_instance_cannot_hide_in_another_iterable(wrap: Any) -> None:
    # pydantic takes any iterable for a tuple field and hands the instances back unchecked.
    bad_entry = f.target_entry().model_copy(update={"instrument": "SPY"})
    payload = {**f.target().model_dump(), "entries": wrap([bad_entry])}

    with pytest.raises(ValidationError, match=r"not plain data|unknown type"):
        f.decision_record(kind="target", payload=payload)


def test_free_form_datetimes_are_normalized_to_utc() -> None:
    plus_two = datetime(2026, 12, 1, 23, 15, tzinfo=timezone(timedelta(hours=2)))

    assert f.decision_record(kind="lesson", payload={"at": plus_two}).payload == {
        "at": "2026-12-01T21:15:00Z"
    }
    with pytest.raises(ValidationError, match="need a timezone"):
        f.decision_record(kind="lesson", payload={"at": f.NOW.replace(tzinfo=None)})


def test_free_form_decimals_are_finite_and_plain() -> None:
    record = f.decision_record(kind="score", payload={"pnl": Decimal("0E-8"), "n": [Decimal("1E+3")]})

    assert record.unsigned_body()["payload"] == {"pnl": "0.00000000", "n": ["1000"]}
    with pytest.raises(ValidationError, match="no JSON form"):
        f.decision_record(kind="score", payload={"pnl": Decimal("NaN")})


def test_keys_that_would_collapse_in_json_are_refused() -> None:
    with pytest.raises(ValidationError, match="not a string key"):
        f.decision_record(kind="lesson", payload={"a": {1: "x", "1": "y"}})


@pytest.mark.parametrize("text", ["a\x00b", "\ud800"])
def test_text_postgres_cannot_store_is_refused(text: str) -> None:
    for payload in ({"text": text}, {text: 1}, {"nested": [{"text": text}]}):
        with pytest.raises(ValidationError, match="text contains"):
            f.decision_record(kind="lesson", payload=payload)


def test_a_nul_in_a_typed_payload_is_refused() -> None:
    with pytest.raises(ValidationError, match="NUL"):
        f.decision_record(payload=f.idea(thesis="cash\x00flow"))


def test_a_set_inside_an_unvalidated_instance_is_a_validation_error() -> None:
    # model_dump raised a raw TypeError here, past any `except ValidationError`.
    bad_entry = f.target_entry().model_copy(update={"instrument": "SPY"})
    portfolio = TargetPortfolio.model_construct(**{**dict(f.target()), "entries": {bad_entry}})

    with pytest.raises(ValidationError, match="set is not plain data"):
        f.decision_record(kind="target", payload=portfolio)
