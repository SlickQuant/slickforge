"""Ed25519 keys for the ledger and the owner (docs/IMPLEMENTATION_PLAN.md, Keys).

A key file holds 64 lowercase hex characters: the 32-byte seed for a private key, or the
32-byte public key. Files live outside the repo, which ``doctor`` checks. Key ids are
filenames, so rotation is a new file plus a trust list that holds both.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

_HEX_LENGTH = 64
_HEX_DIGITS = frozenset("0123456789abcdef")


class KeyFormatError(ValueError):
    """A key file or signature that cannot be used."""


def _read_hex(path: Path) -> bytes:
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise KeyFormatError(f"{path} is unreadable: {exc.strerror or exc}") from exc
    except UnicodeDecodeError:  # the exception carries the file's bytes, so it is not chained
        raise KeyFormatError(f"{path} is not UTF-8 text") from None
    if len(text) != _HEX_LENGTH or not set(text) <= _HEX_DIGITS:
        raise KeyFormatError(f"{path} must hold {_HEX_LENGTH} lowercase hex characters")
    return bytes.fromhex(text)


def encode_signature(signature: bytes) -> str:
    """URL-safe base64 without padding, which is what the ledger stores."""
    return base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")


def decode_signature(text: str) -> bytes:
    """Only the form ``encode_signature`` writes: the stdlib decoder skips stray characters."""
    try:
        signature = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except ValueError as exc:  # binascii.Error is one
        raise KeyFormatError("signature is not url-safe base64") from exc
    if encode_signature(signature) != text:
        raise KeyFormatError("signature is not canonical url-safe base64")
    return signature


@dataclass(frozen=True, slots=True, repr=False)
class SigningKey:
    key_id: str
    private: Ed25519PrivateKey

    @classmethod
    def load(cls, path: Path, key_id: str) -> SigningKey:
        return cls(key_id=key_id, private=Ed25519PrivateKey.from_private_bytes(_read_hex(path)))

    @classmethod
    def generate(cls, key_id: str) -> SigningKey:
        """A fresh key, for tests and key generation. A ledger never mints its own."""
        return cls(key_id=key_id, private=Ed25519PrivateKey.generate())

    @property
    def public_hex(self) -> str:
        return self.private.public_key().public_bytes_raw().hex()

    def sign(self, data: bytes) -> str:
        return encode_signature(self.private.sign(data))

    def public_key(self) -> VerifyKey:
        return VerifyKey(key_id=self.key_id, public=self.private.public_key())

    def __repr__(self) -> str:
        return f"SigningKey(key_id={self.key_id!r})"


@dataclass(frozen=True, slots=True)
class VerifyKey:
    key_id: str
    public: Ed25519PublicKey

    @classmethod
    def load(cls, path: Path, key_id: str) -> VerifyKey:
        return cls(key_id=key_id, public=Ed25519PublicKey.from_public_bytes(_read_hex(path)))

    def verify(self, data: bytes, signature: str) -> bool:
        try:
            self.public.verify(decode_signature(signature), data)
        except InvalidSignature:
            return False
        return True


def load_verify_keys(directory: Path) -> dict[str, VerifyKey]:
    """Every ``<key_id>.pub`` in a directory, keyed by its stem."""
    keys: dict[str, VerifyKey] = {}
    for path in sorted(directory.glob("*.pub")):
        keys[path.stem] = VerifyKey.load(path, path.stem)
    return keys
