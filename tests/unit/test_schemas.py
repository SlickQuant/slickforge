"""Schema behaviour: JSON round trips, money as decimal strings, and the guards that matter."""

from __future__ import annotations

import json
import pickle
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from slickforge.core.fixed import from_fixed
from slickforge.core.schemas import (
    FrozenDict,
    Instrument,
    L2Clearance,
    Position,
    PublicSignal,
    RiskAdvice,
    Signal,
    TargetPortfolio,
)
from slickforge.core.schemas.export import SCHEMAS
from slickforge.core.schemas.types import MONEY, NON_NEGATIVE_MONEY, POSITIVE_MONEY
from tests.unit import factories as f


def test_money_serializes_as_a_string_never_a_float() -> None:
    payload = json.loads(f.signal().model_dump_json())

    assert payload["ref_price"] == "580.15"
    assert isinstance(payload["ref_price"], str)
    assert Decimal(payload["ref_price"]) == Decimal("580.15")


def test_every_artifact_round_trips_through_json() -> None:
    artifacts = [
        f.instrument(),
        f.option_instrument(),
        f.future_instrument(),
        f.perp_instrument(),
        f.fx_instrument(),
        f.evidence(),
        f.idea(),
        f.signal(),
        f.abstain_signal(),
        f.target(),
        f.target(entries=[f.hedge_leg(), f.hedge_leg(instrument="EQ:ARCA:QQQ", target_qty="-80")]),
        f.execution_report(),
        f.position_snapshot(),
        f.risk_state(),
        f.risk_state(kills=[f.kill(), f.kill(scope="global", target=None)]),
        f.risk_advice(),
        f.public_signal(),
        f.public_record(),
        f.decision_record(),
    ]
    for artifact in artifacts:
        restored = type(artifact).model_validate_json(artifact.model_dump_json())
        assert restored == artifact


def test_extra_fields_are_refused() -> None:
    with pytest.raises(ValidationError):
        f.idea(surprise=1)


def test_artifacts_are_frozen() -> None:
    with pytest.raises(ValidationError):
        f.idea().summary = "rewritten"


def test_float_money_is_refused() -> None:
    with pytest.raises(ValidationError, match="floats are refused"):
        f.instrument(tick_size=0.01)


def test_naive_datetime_is_refused() -> None:
    with pytest.raises(ValidationError):
        f.idea(as_of="2026-12-01T21:15:00")


def test_thesis_over_five_sentences_is_refused() -> None:
    with pytest.raises(ValidationError, match="limit is 5"):
        f.idea(thesis="One. Two. Three. Four. Five. Six.")


def test_summary_is_one_line() -> None:
    with pytest.raises(ValidationError, match="one plain sentence"):
        f.idea(summary="line one\nline two")


def test_calibration_may_raise_an_underconfident_number() -> None:
    # Isotonic calibration maps raw 0.4 to the observed 0.55 for an underconfident model.
    assert f.idea(confidence_raw=0.4, confidence=0.55).confidence == 0.55


def test_long_form_text_is_not_capped_at_a_label_length() -> None:
    sentence = "Free cash flow has covered the dividend in every one of the last twelve quarters. "
    thesis = (sentence * 5).strip()
    assert 256 < len(thesis) <= 4000

    assert f.idea(thesis=thesis).thesis == thesis
    assert f.risk_advice(rationale="x" * 300).rationale == "x" * 300


def test_red_line_needs_a_time_once_triggered() -> None:
    with pytest.raises(ValidationError, match="triggered_at"):
        f.idea(red_lines=[{"condition": "close below 400", "action": "cut", "status": "triggered"}])


def test_signal_score_stays_in_the_band() -> None:
    with pytest.raises(ValidationError):
        f.signal(score=1.5)


def test_abstain_carries_no_confidence_or_levels() -> None:
    with pytest.raises(ValidationError, match="no confidence"):
        f.signal(direction="abstain")
    with pytest.raises(ValidationError, match="no stop or target"):
        f.abstain_signal(stop=Decimal("540"))


def test_scored_signal_needs_a_calibrated_confidence() -> None:
    with pytest.raises(ValidationError, match="needs a calibrated confidence"):
        f.signal(confidence=None)


def test_signal_must_expire_after_publication() -> None:
    with pytest.raises(ValidationError, match="expires before"):
        f.signal(expires=f.NOW)


def test_instrument_ids_are_namespaced() -> None:
    with pytest.raises(ValidationError):
        f.signal(instrument="SPY")


def test_instrument_tag_must_match_the_asset_class() -> None:
    with pytest.raises(ValidationError, match="ids start with"):
        f.instrument(id="FX:ARCA:SPY")


def test_option_requires_its_identifying_fields() -> None:
    with pytest.raises(ValidationError, match="OPTION needs strike"):
        f.option_instrument(strike=None)


def test_equity_must_not_carry_option_fields() -> None:
    with pytest.raises(ValidationError, match="must not set strike"):
        f.instrument(strike=Decimal("580"))


def test_fx_requires_both_legs_and_a_pip() -> None:
    with pytest.raises(ValidationError, match="FX_SPOT needs fx_base"):
        f.fx_instrument(fx_base=None)


def test_target_has_one_entry_per_instrument() -> None:
    with pytest.raises(ValidationError, match="appears twice"):
        f.target(entries=[f.target_entry(), f.target_entry()])


def test_target_windows_move_forward() -> None:
    with pytest.raises(ValidationError, match="window_end"):
        f.target_entry(window_end=f.NOW)


def test_target_validity_follows_as_of() -> None:
    with pytest.raises(ValidationError, match="valid_until"):
        f.target(valid_until=f.NOW)


def test_target_quantity_must_fit_the_wire() -> None:
    with pytest.raises(ValidationError, match="wire-representable"):
        f.target_entry(target_qty=Decimal("1e11"))


def test_risk_advice_can_only_tighten() -> None:
    with pytest.raises(ValidationError, match="less than or equal to 1"):
        f.risk_advice(scale={"crypto_desk": 1.5})
    with pytest.raises(ValidationError, match="greater than 0"):
        f.risk_advice(scale={"crypto_desk": 0.0})


def test_a_kill_names_what_it_stops() -> None:
    with pytest.raises(ValidationError, match="names its target"):
        f.kill(scope="sleeve", target=None)
    with pytest.raises(ValidationError, match="names none"):
        f.kill(scope="global", target="rl_multi_daily")


def test_risk_state_carries_concurrent_kills_and_says_who_is_stopped() -> None:
    state = f.risk_state(kills=[f.kill(), f.kill(scope="account", target="oanda-live")])

    assert state.kill_switch
    assert state.is_killed(sleeve="rl_multi_daily", account="alpaca-paper")
    assert state.is_killed(sleeve="fx_carry", account="oanda-live")
    assert not state.is_killed(sleeve="fx_carry", account="alpaca-paper")
    assert not f.risk_state().kill_switch


def test_risk_state_refuses_a_duplicate_kill() -> None:
    with pytest.raises(ValidationError, match="one kill per"):
        f.risk_state(kills=[f.kill(), f.kill()])


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_risk_state_refuses_non_finite_numbers(bad: float) -> None:
    with pytest.raises(ValidationError):
        f.risk_state(loss_pct_vs_hwm={"rl_multi_daily": bad})
    with pytest.raises(ValidationError):
        f.risk_state(margin_use_pct=bad)


def test_position_snapshot_has_one_row_per_instrument() -> None:
    row = {"instrument": "EQ:ARCA:SPY", "qty": "1", "avg_price": "580"}
    with pytest.raises(ValidationError, match="one row per instrument"):
        f.position_snapshot(positions=[row, row])


@pytest.mark.parametrize("field", ["entry", "benchmark", "predicted_event", "scoring_contract"])
def test_signal_states_its_settlement_terms(field: str) -> None:
    # None must be explicit: a forgotten benchmark would score as an absolute return.
    data = f.signal().model_dump()
    del data[field]

    with pytest.raises(ValidationError, match="Field required"):
        Signal.model_validate(data)


def test_signal_benchmark_may_be_explicitly_none_or_another_instrument() -> None:
    assert f.signal(benchmark=None).benchmark is None
    assert f.signal(benchmark="EQ:ARCA:IWM").benchmark == "EQ:ARCA:IWM"


def test_signal_cannot_be_benchmarked_against_itself() -> None:
    with pytest.raises(ValidationError, match="against itself"):
        f.signal(benchmark="EQ:ARCA:SPY")


def test_datetimes_are_normalized_to_utc() -> None:
    plus_two = datetime(2026, 12, 1, 23, 15, tzinfo=timezone(timedelta(hours=2)))

    signal = f.signal(as_of=plus_two, expires=f.LATER)

    assert signal.as_of == f.NOW
    assert signal.as_of.utcoffset() == timedelta(0)
    assert json.loads(signal.model_dump_json())["as_of"] == "2026-12-01T21:15:00Z"


def test_evidence_arguments_take_any_json_value_and_are_read_only() -> None:
    ref = f.evidence(arguments={"window": 252, "adjusted": True, "fields": ["close", "volume"]})

    assert ref.arguments["window"] == 252
    assert ref.arguments["fields"] == ("close", "volume")
    with pytest.raises(TypeError):
        ref.arguments["window"] = 1  # type: ignore[index]


def test_target_carries_generation_and_account() -> None:
    for field in ("generation", "account"):
        data = f.target().model_dump()
        del data[field]
        with pytest.raises(ValidationError, match="Field required"):
            TargetPortfolio.model_validate(data)


@pytest.mark.parametrize("bad", ["tgt_01", "7", True, 7.0, 0, 2**53])
def test_target_id_is_exact_in_signed_json(bad: object) -> None:
    with pytest.raises(ValidationError):
        f.target(target_id=bad)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("sleeve", "s" * 32),  # char sleeve[32] needs room for the NUL
        ("sleeve", "sleeve é"),  # multi-byte UTF-8 would overrun the byte width
        ("account", "a" * 16),  # char account[16]
    ],
)
def test_target_names_fit_the_wire(field: str, value: str) -> None:
    with pytest.raises(ValidationError):
        f.target(**{field: value})


def test_target_instrument_fits_the_wire_but_research_ids_may_be_longer() -> None:
    long_id = "OPT:OPRA:" + "X" * 23  # 32 characters

    with pytest.raises(ValidationError, match="at most 31"):
        f.target_entry(instrument=long_id)
    assert f.signal(instrument=long_id).instrument == long_id


def test_target_quantity_past_eight_places_is_refused_not_rounded() -> None:
    with pytest.raises(ValidationError, match="more than 8 decimal places"):
        f.target_entry(target_qty=Decimal("1.123456789"))
    assert f.target_entry(target_qty=Decimal("1.12345678")).target_qty == Decimal("1.12345678")


def test_huge_target_quantity_is_a_validation_error() -> None:
    with pytest.raises(ValidationError, match="does not fit"):
        f.target_entry(target_qty=Decimal("1e25"))


def test_hedge_bound_is_set_exactly_with_a_group() -> None:
    with pytest.raises(ValidationError, match="exactly when hedge_group"):
        f.target_entry(hedge_group=1)
    with pytest.raises(ValidationError, match="exactly when hedge_group"):
        f.target_entry(max_leg_imbalance_bp=200)


def test_hedge_group_needs_two_legs() -> None:
    with pytest.raises(ValidationError, match="one leg"):
        f.target(entries=[f.hedge_leg(), f.target_entry(instrument="EQ:ARCA:QQQ")])


def test_hedge_legs_share_one_bound_and_window() -> None:
    with pytest.raises(ValidationError, match="share the imbalance bound"):
        f.target(entries=[f.hedge_leg(), f.hedge_leg(instrument="EQ:ARCA:QQQ", max_leg_imbalance_bp=50)])
    with pytest.raises(ValidationError, match="share the imbalance bound"):
        f.target(entries=[f.hedge_leg(), f.hedge_leg(instrument="EQ:ARCA:QQQ", window_end=f.LATER2)])


def test_public_signal_carries_no_prices_by_default() -> None:
    payload = json.loads(f.public_signal().model_dump_json())

    assert payload["ref_price"] is None
    assert payload["stop"] is None
    assert payload["target"] is None


def test_public_signal_states_its_settlement_terms() -> None:
    data = f.public_signal().model_dump()
    del data["benchmark"]

    with pytest.raises(ValidationError, match="Field required"):
        PublicSignal.model_validate(data)


def test_public_signal_follows_the_abstain_rules() -> None:
    with pytest.raises(ValidationError, match="no confidence"):
        f.public_signal(direction="abstain")
    with pytest.raises(ValidationError, match="needs a calibrated confidence"):
        f.public_signal(confidence=None)


def test_public_chain_starts_once() -> None:
    assert f.public_record(public_seq=1, public_prev_hash=None).public_seq == 1
    with pytest.raises(ValidationError, match="only public_seq 1"):
        f.public_record(public_seq=1)
    with pytest.raises(ValidationError, match="only public_seq 1"):
        f.public_record(public_prev_hash=None)


def test_public_body_excludes_only_the_derived_fields() -> None:
    record = f.public_record(signature="ed25519:abc", batch_proof=["f" * 64], timestamp_token="rfc3161:x")

    body = record.unsigned_body()

    assert {"signature", "batch_proof", "timestamp_token"}.isdisjoint(body)
    assert body["internal_commitment"] == "e" * 64
    assert body["signer_key_id"] == "pub-2026-11"
    assert body["public_prev_hash"] == "d" * 64


def test_collections_cannot_be_edited_after_validation() -> None:
    # Appending a bad instrument or raising a scale above 1 used to slip past validation.
    idea, advice, state, target = f.idea(), f.risk_advice(), f.risk_state(), f.target()

    with pytest.raises(AttributeError):
        idea.instruments.append("not-an-instrument")  # type: ignore[attr-defined]
    with pytest.raises(TypeError):
        advice.scale["crypto_desk"] = 1.5  # type: ignore[index]
    with pytest.raises(TypeError):
        state.reduce_only["rl_multi_daily"] = True  # type: ignore[index]
    with pytest.raises(TypeError):
        state.loss_pct_vs_hwm.update({"global": -99.0})  # type: ignore[attr-defined]
    with pytest.raises(AttributeError):
        target.entries.append(f.target_entry())  # type: ignore[attr-defined]


def test_frozen_dict_reads_like_a_dict_and_refuses_every_write() -> None:
    frozen = FrozenDict({"a": 1})

    assert frozen == {"a": 1}
    assert json.loads(json.dumps(frozen)) == {"a": 1}
    assert pickle.loads(pickle.dumps(frozen)) == frozen
    for write in (
        lambda: frozen.__setitem__("a", 2),
        lambda: frozen.__delitem__("a"),
        lambda: frozen.update(a=2),
        lambda: frozen.pop("a"),
        lambda: frozen.popitem(),
        lambda: frozen.setdefault("b", 2),
        frozen.clear,
    ):
        with pytest.raises(TypeError, match="read-only"):
            write()
    assert frozen == {"a": 1}


@pytest.mark.parametrize(("raw", "text"), [(0, "0.00000000"), (1, "0.00000001")])
def test_bridge_quantities_serialize_without_an_exponent(raw: int, text: str) -> None:
    row = Position(instrument="EQ:ARCA:SPY", qty=from_fixed(raw), avg_price=Decimal("1E+5"))

    payload = json.loads(row.model_dump_json())

    assert (payload["qty"], payload["avg_price"]) == (text, "100000")


@pytest.mark.parametrize("value", ["1E+999999", "1E-999999"])
def test_absurd_exponents_are_refused(value: str) -> None:
    with pytest.raises(ValidationError, match="exponent is outside"):
        f.position_snapshot(nav=value)


@pytest.mark.parametrize("value", ["9999-12-31T23:59:59-12:00", "0001-01-01T00:00:00+12:00"])
def test_a_datetime_out_of_range_in_utc_is_a_validation_error(value: str) -> None:
    with pytest.raises(ValidationError, match="out of range in UTC"):
        f.idea(as_of=value)


def test_abbreviations_do_not_end_a_thesis_sentence() -> None:
    thesis = "The U.S. Treasury sold bonds. Apple Inc. Services grew vs. Microsoft. The U.S. Fed eased."

    assert f.idea(thesis=thesis).thesis == thesis
    with pytest.raises(ValidationError, match="thesis is 6 sentences"):
        f.idea(thesis=f"{thesis} Four. Five. Six.")


@pytest.mark.parametrize(("direction", "score"), [("long", -0.1), ("short", 0.1)])
def test_the_score_points_the_same_way_as_the_direction(direction: str, score: float) -> None:
    for build in (f.signal, f.public_signal):
        with pytest.raises(ValidationError, match="points against"):
            build(direction=direction, score=score)
        assert build(direction=direction, score=-score).score == -score


@pytest.mark.parametrize("target", ["rl_multi_daily ", "rl multi", ""])
@pytest.mark.parametrize("scope", ["sleeve", "account"])
def test_a_kill_target_is_a_name_something_can_have(scope: str, target: str) -> None:
    # is_killed compares exactly, so a padded name would stop nothing.
    with pytest.raises(ValidationError):
        f.kill(scope=scope, target=target)


def test_an_account_kill_target_fits_an_account_name() -> None:
    with pytest.raises(ValidationError, match="at most 15"):
        f.kill(scope="account", target="a" * 16)
    assert f.kill(scope="sleeve", target="a" * 16).target == "a" * 16


@pytest.mark.parametrize("blank", ["", "  "])
def test_a_blank_signature_attests_nothing(blank: str) -> None:
    signed = {"checked": True, "report_hash": f.HASH, "signed_by": "l2-2026-11", "signature": "ed25519:abc"}
    assert L2Clearance.model_validate(signed).is_attested
    for field in ("signed_by", "signature"):
        with pytest.raises(ValidationError):
            L2Clearance.model_validate({**signed, field: blank})
    with pytest.raises(ValidationError):
        f.public_record(signature=blank)
    with pytest.raises(ValidationError):
        f.decision_record(signature=blank)


def test_a_maker_rebate_is_a_negative_fee() -> None:
    assert f.execution_report(fee="-0.02").fee == Decimal("-0.02")


def test_a_future_may_stop_trading_before_first_notice() -> None:
    future = f.future_instrument()  # CL: last trade 21 Dec, first notice 23 Dec

    assert future.last_trade is not None
    assert future.first_notice is not None
    assert future.last_trade < future.first_notice


@pytest.mark.parametrize("build", [f.option_instrument, f.future_instrument])
def test_derivatives_state_their_multiplier(build: Any) -> None:
    data = build().model_dump()
    del data["multiplier"]

    with pytest.raises(ValidationError, match="needs an explicit multiplier"):
        Instrument.model_validate(data)
    assert f.instrument().multiplier == 1


@pytest.mark.parametrize(
    ("build", "field", "value"),
    [
        (f.perp_instrument, "strike", "5"),
        (f.perp_instrument, "right", "C"),
        (f.perp_instrument, "expiry", date(2026, 12, 18)),
        (f.instrument, "underlying", "EQ:ARCA:QQQ"),
        (f.instrument, "last_trade", date(2026, 12, 18)),
        (f.instrument, "funding_model", "hourly"),
        (f.fx_instrument, "first_notice", date(2026, 12, 18)),
        (f.option_instrument, "first_notice", date(2026, 12, 18)),
        (f.future_instrument, "strike", "5"),
    ],
)
def test_fields_of_another_asset_class_are_refused(build: Any, field: str, value: object) -> None:
    with pytest.raises(ValidationError, match=f"must not set {field}"):
        build(**{field: value})


def test_frozen_content_is_hashable() -> None:
    nested = FrozenDict({"fields": ("close",), "opts": FrozenDict({"adj": True})})

    assert hash(nested) == hash(FrozenDict({"opts": FrozenDict({"adj": True}), "fields": ("close",)}))
    for artifact in (
        f.evidence(arguments={"fields": ["close"]}),
        f.idea(),
        f.risk_state(),
        f.decision_record(),
    ):
        assert hash(artifact) == hash(artifact.model_copy())


def test_evidence_can_be_rebuilt_from_its_own_frozen_arguments() -> None:
    ref = f.evidence(arguments={"fields": ["close", "volume"], "opts": {"n": [1, 2]}})

    assert f.evidence(arguments=ref.arguments) == ref


def test_evidence_arguments_stay_exact_in_json() -> None:
    assert f.evidence(arguments={"n": 2**53 - 1}).arguments["n"] == 2**53 - 1
    with pytest.raises(ValidationError, match="no exact JSON form"):
        f.evidence(arguments={"start_ns": 1_796_159_700_000_000_000})


def test_an_abstain_scores_zero() -> None:
    with pytest.raises(ValidationError, match="score of 0"):
        f.abstain_signal(score=0.9)
    with pytest.raises(ValidationError, match="score of 0"):
        f.public_signal(direction="abstain", confidence=None)


@pytest.mark.parametrize("bad", [True, "7", 7.0])
def test_integers_are_strict(bad: object) -> None:
    for build in (
        lambda: f.decision_record(seq=bad),
        lambda: f.signal(horizon_sessions=bad),
        lambda: f.hedge_leg(hedge_group=bad),
        lambda: f.target_entry(max_participation_bp=bad),
        lambda: f.execution_report(journal_seq=bad),
        lambda: f.public_record(public_seq=bad),
    ):
        with pytest.raises(ValidationError, match="valid integer"):
            build()


@pytest.mark.parametrize("bad", ["yes", 1, "false"])
def test_bools_are_strict(bad: object) -> None:
    with pytest.raises(ValidationError, match="valid boolean"):
        f.risk_state(stale=bad)
    with pytest.raises(ValidationError, match="valid boolean"):
        f.risk_state(reduce_only={"rl_multi_daily": bad})
    with pytest.raises(ValidationError, match="valid boolean"):
        L2Clearance(checked=bad, report_hash="c" * 64)  # type: ignore[arg-type]


def test_negative_zero_is_zero() -> None:
    row = {"instrument": "EQ:ARCA:SPY", "qty": "-0.00", "avg_price": "-0"}

    position = json.loads(f.position_snapshot(positions=[row]).model_dump_json())["positions"][0]

    assert position["qty"] == "0.00"
    assert position["avg_price"] == "0"


@pytest.mark.parametrize("bad", ["0", "-1"])
def test_positive_money_is_positive(bad: str) -> None:
    with pytest.raises(ValidationError, match="greater than 0"):
        f.signal(ref_price=bad)


def test_non_negative_money_refuses_a_negative() -> None:
    row = {"instrument": "EQ:ARCA:SPY", "qty": "-5", "avg_price": "-0.01"}
    with pytest.raises(ValidationError, match="must not be negative"):
        f.position_snapshot(positions=[row])


def test_exported_money_bounds_are_standard_json_schema() -> None:
    text = json.dumps([model.model_json_schema(mode="serialization") for model in SCHEMAS.values()])
    assert not re.findall(r'"(?:gt|ge|lt|le)":', text)

    props = RiskAdvice.model_json_schema(mode="serialization")["properties"]
    assert props["scale"]["additionalProperties"] == {"exclusiveMinimum": 0, "maximum": 1, "type": "number"}


@pytest.mark.parametrize(
    ("pattern", "good", "refused"),
    [
        (POSITIVE_MONEY, ["1", "10", "0.01", "580.15", "100.00"], ["0", "0.00", "-1", "1E-8", ""]),
        (NON_NEGATIVE_MONEY, ["0", "0.00", "1.5"], ["-1", "-0", "1E-8"]),
        (MONEY, ["0", "-1.5", "0.00000001"], ["1E-8", "+1", ".5", "NaN"]),
    ],
)
def test_money_patterns(pattern: str, good: list[str], refused: list[str]) -> None:
    assert all(re.fullmatch(pattern, text) for text in good)
    assert not any(re.fullmatch(pattern, text) for text in refused)
