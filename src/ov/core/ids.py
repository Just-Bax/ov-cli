from __future__ import annotations

import os
import re
import time
import uuid

UUID_PATTERN = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
UUID_ONLY = re.compile(f"^{UUID_PATTERN}$")
NS_PER_MS = 1_000_000
RANDOM_BYTES = 10
VERSION = 7
VARIANT = 0b10
RANDOM_A_BITS = 12
RANDOM_B_BITS = 62


def uuid7_at(ms: int, entropy: bytes) -> str:
    if len(entropy) < RANDOM_BYTES:
        raise ValueError(f"A UUIDv7 needs {RANDOM_BYTES} random bytes.")

    random = int.from_bytes(entropy[:RANDOM_BYTES], "big")
    random_a = random >> (RANDOM_BYTES * 8 - RANDOM_A_BITS)
    random_b = random & ((1 << RANDOM_B_BITS) - 1)
    value = (ms << 80) | (VERSION << 76) | (random_a << 64) | (VARIANT << 62) | random_b
    return str(uuid.UUID(int=value))


def new_id() -> str:
    return uuid7_at(time.time_ns() // NS_PER_MS, os.urandom(RANDOM_BYTES))
