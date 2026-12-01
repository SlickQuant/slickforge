"""Merkle root and inclusion proofs over a day's body hashes."""

from __future__ import annotations

import hashlib

import pytest

from slickforge.core.ledger import ProofStep, inclusion_proof, merkle_root, verify_inclusion


def _hash(index: int) -> str:
    return hashlib.sha256(f"record {index}".encode()).hexdigest()


def test_a_single_record_roots_at_its_leaf() -> None:
    leaf = _hash(0)

    assert merkle_root([leaf]) == hashlib.sha256(b"\x00" + bytes.fromhex(leaf)).hexdigest()


def test_an_empty_day_has_no_root() -> None:
    with pytest.raises(ValueError, match="at least one"):
        merkle_root([])


@pytest.mark.parametrize("count", [1, 2, 3, 5, 7, 8])
def test_every_record_proves_against_the_root(count: int) -> None:
    hashes = [_hash(index) for index in range(count)]
    root = merkle_root(hashes)

    for index in range(count):
        proof = inclusion_proof(hashes, index)
        assert verify_inclusion(hashes[index], proof, root), f"record {index} of {count}"


def test_a_tampered_record_fails_its_proof() -> None:
    hashes = [_hash(index) for index in range(7)]
    root = merkle_root(hashes)
    proof = inclusion_proof(hashes, 3)

    assert not verify_inclusion(_hash(99), proof, root)


def test_the_proof_does_not_transfer_to_another_record() -> None:
    hashes = [_hash(index) for index in range(7)]
    root = merkle_root(hashes)

    assert not verify_inclusion(hashes[4], inclusion_proof(hashes, 3), root)


def test_a_proof_only_verifies_against_its_own_root() -> None:
    hashes = [_hash(index) for index in range(5)]
    root = merkle_root(hashes)
    proof = inclusion_proof(hashes, 2)

    assert verify_inclusion(hashes[2], proof, root)
    assert not verify_inclusion(hashes[2], proof, merkle_root(hashes[:-1]))


def test_the_promoted_last_node_still_has_a_proof() -> None:
    hashes = [_hash(index) for index in range(5)]

    proof = inclusion_proof(hashes, 4)

    assert len(proof) == 1, "it rides up one level unpaired, then pairs at the next"
    assert verify_inclusion(hashes[4], proof, merkle_root(hashes))


def test_an_out_of_range_index_is_refused() -> None:
    with pytest.raises(IndexError):
        inclusion_proof([_hash(0)], 1)


def test_a_malformed_sibling_is_not_accepted() -> None:
    hashes = [_hash(0), _hash(1)]
    root = merkle_root(hashes)

    assert not verify_inclusion(hashes[0], (ProofStep("not-hex", "right"),), root)
