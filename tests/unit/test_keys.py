"""Ed25519 key loading, signing and verification."""

from __future__ import annotations

from pathlib import Path

import pytest

from slickforge.core.keys import KeyFormatError, SigningKey, VerifyKey, load_verify_keys

MESSAGE = b"the body of one decision"


def test_sign_and_verify_round_trip() -> None:
    key = SigningKey.generate("ledger-a")

    signature = key.sign(MESSAGE)

    assert key.public_key().verify(MESSAGE, signature)


def test_a_changed_byte_fails_verification() -> None:
    key = SigningKey.generate("ledger-a")
    signature = key.sign(MESSAGE)

    assert not key.public_key().verify(MESSAGE + b"!", signature)


def test_another_key_fails_verification() -> None:
    signature = SigningKey.generate("ledger-a").sign(MESSAGE)

    assert not SigningKey.generate("ledger-b").public_key().verify(MESSAGE, signature)


def test_malformed_signature_is_refused() -> None:
    with pytest.raises(KeyFormatError):
        SigningKey.generate("ledger-a").public_key().verify(MESSAGE, "not*base64*")


def test_private_key_never_shows_up_in_repr() -> None:
    key = SigningKey.generate("ledger-a")

    assert repr(key) == "SigningKey(key_id='ledger-a')"
    assert key.public_hex not in repr(key)


def test_key_files_load_by_name(tmp_path: Path) -> None:
    key = SigningKey.generate("ledger-a")
    (tmp_path / "ledger-a.key").write_text(key.public_hex, encoding="utf-8")  # shape only
    (tmp_path / "ledger-a.pub").write_text(key.public_hex, encoding="utf-8")

    trusted = load_verify_keys(tmp_path)

    assert set(trusted) == {"ledger-a"}
    assert trusted["ledger-a"].verify(MESSAGE, key.sign(MESSAGE))


def test_public_key_file_round_trip(tmp_path: Path) -> None:
    key = SigningKey.generate("owner")
    path = tmp_path / "owner.pub"
    path.write_text(key.public_hex, encoding="utf-8")

    loaded = VerifyKey.load(path, "owner")

    assert loaded.verify(MESSAGE, key.sign(MESSAGE))


@pytest.mark.parametrize("content", ["", "abc", "Z" * 64, "a" * 63])
def test_a_key_file_must_hold_64_lowercase_hex_characters(tmp_path: Path, content: str) -> None:
    path = tmp_path / "broken.pub"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(KeyFormatError):
        VerifyKey.load(path, "broken")


def test_a_missing_key_file_is_reported_not_raised_raw(tmp_path: Path) -> None:
    with pytest.raises(KeyFormatError, match="unreadable"):
        VerifyKey.load(tmp_path / "absent.pub", "absent")


def test_a_signature_has_exactly_one_spelling() -> None:
    key = SigningKey.generate("ledger-a")
    signature = key.sign(MESSAGE)
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    spare_bits = signature[:-1] + alphabet[alphabet.index(signature[-1]) ^ 1]

    for variant in (signature + "==", signature[:10] + "!*!*" + signature[10:], spare_bits):
        with pytest.raises(KeyFormatError):
            key.public_key().verify(MESSAGE, variant)


def test_a_key_file_that_is_not_utf8_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "utf16.pub"
    path.write_text("a" * 64, encoding="utf-16")  # what a PowerShell 5 redirect writes

    with pytest.raises(KeyFormatError, match="UTF-8"):
        VerifyKey.load(path, "utf16")
