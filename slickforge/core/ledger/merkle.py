"""Daily Merkle root over a day's records, and the proofs a customer gets (WP0.3).

Leaves and inner nodes are domain-separated (0x00 and 0x01), so a leaf hash can never be
mistaken for a node. An odd node at a level is promoted unchanged rather than duplicated,
which keeps every proof unambiguous.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

_LEAF_PREFIX = b"\x00"
_NODE_PREFIX = b"\x01"


@dataclass(frozen=True, slots=True)
class ProofStep:
    sibling: str  # hex
    side: Literal["left", "right"]


def merkle_root(body_hashes: Sequence[str]) -> str:
    if not body_hashes:
        raise ValueError("a Merkle root needs at least one record")
    level = [_leaf(body_hash) for body_hash in body_hashes]
    while len(level) > 1:
        level = _next_level(level)
    return level[0].hex()


def inclusion_proof(body_hashes: Sequence[str], index: int) -> tuple[ProofStep, ...]:
    if not 0 <= index < len(body_hashes):
        raise IndexError(f"index {index} is outside {len(body_hashes)} leaves")
    level = [_leaf(body_hash) for body_hash in body_hashes]
    steps: list[ProofStep] = []
    cursor = index
    while len(level) > 1:
        if cursor % 2 == 1:
            steps.append(ProofStep(level[cursor - 1].hex(), "left"))
        elif cursor + 1 < len(level):
            steps.append(ProofStep(level[cursor + 1].hex(), "right"))
        # An unpaired last node adds no step: it moves up as it is.
        level = _next_level(level)
        cursor //= 2
    return tuple(steps)


def verify_inclusion(body_hash: str, proof: Sequence[ProofStep], root: str) -> bool:
    try:
        node = _leaf(body_hash)
        for step in proof:
            sibling = bytes.fromhex(step.sibling)
            node = _node(sibling, node) if step.side == "left" else _node(node, sibling)
    except ValueError:
        return False
    return node.hex() == root


def _leaf(body_hash: str) -> bytes:
    return hashlib.sha256(_LEAF_PREFIX + bytes.fromhex(body_hash)).digest()


def _node(left: bytes, right: bytes) -> bytes:
    return hashlib.sha256(_NODE_PREFIX + left + right).digest()


def _next_level(level: list[bytes]) -> list[bytes]:
    nodes = [_node(level[index], level[index + 1]) for index in range(0, len(level) - 1, 2)]
    if len(level) % 2:
        nodes.append(level[-1])
    return nodes
