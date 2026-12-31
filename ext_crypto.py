"""Zero-dependency pure-Python RFC 8032 Ed25519 signature helpers.

Used by Holly's Chess Analyzer to cryptographically verify official Verified
`.hcaext` extension signatures without external C dependencies.
"""
from __future__ import annotations

import hashlib
import hmac
import os
from typing import Optional, Tuple

# Curve25519 / Ed25519 domain parameters (RFC 8032 Section 5.1)
_B = 256
_Q = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493


def _inv(z: int) -> int:
    return pow(z, _Q - 2, _Q)


_D = (-121665 * _inv(121666)) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)


def _xrecover(y: int) -> int:
    xx = (y * y - 1) * _inv(_D * y * y + 1)
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q != 0:
        x = (x * _I) % _Q
    if x % 2 != 0:
        x = _Q - x
    return x


_BY = (4 * _inv(5)) % _Q
_BX = _xrecover(_BY)
_BP = (_BX % _Q, _BY % _Q, 1, (_BX * _BY) % _Q)
_NEUTRAL = (0, 1, 1, 0)


def _edwards_add(
    p1: Tuple[int, int, int, int],
    p2: Tuple[int, int, int, int],
) -> Tuple[int, int, int, int]:
    x1, y1, z1, t1 = p1
    x2, y2, z2, t2 = p2
    a = ((y1 - x1) * (y2 - x2)) % _Q
    b = ((y1 + x1) * (y2 + x2)) % _Q
    c = (2 * _D * t1 * t2) % _Q
    d = (2 * z1 * z2) % _Q
    e = (b - a) % _Q
    f = (d - c) % _Q
    g = (d + c) % _Q
    h = (b + a) % _Q
    return ((e * f) % _Q, (g * h) % _Q, (f * g) % _Q, (e * h) % _Q)


def _scalarmult(p: Tuple[int, int, int, int], e: int) -> Tuple[int, int, int, int]:
    res = _NEUTRAL
    cur = p
    k = e
    while k > 0:
        if k & 1:
            res = _edwards_add(res, cur)
        cur = _edwards_add(cur, cur)
        k >>= 1
    return res


def _encode_point(p: Tuple[int, int, int, int]) -> bytes:
    x, y, z, _t = p
    zi = _inv(z)
    xa = (x * zi) % _Q
    ya = (y * zi) % _Q
    bits = bytearray(ya.to_bytes(32, "little"))
    if xa & 1:
        bits[31] |= 0x80
    return bytes(bits)


def _decode_point(data: bytes) -> Optional[Tuple[int, int, int, int]]:
    if len(data) != 32:
        return None
    y = int.from_bytes(data, "little")
    sign = (y >> 255) & 1
    y &= (1 << 255) - 1
    if y >= _Q:
        return None
    x_sq = ((y * y - 1) * _inv(_D * y * y + 1)) % _Q
    if x_sq == 0:
        if sign == 1:
            return None
        return (0, y, 1, 0)
    x = pow(x_sq, (_Q + 3) // 8, _Q)
    if (x * x - x_sq) % _Q != 0:
        x = (x * _I) % _Q
    if (x * x - x_sq) % _Q != 0:
        return None
    if (x & 1) != sign:
        x = _Q - x
    return (x, y, 1, (x * y) % _Q)


def _clamp_scalar(h_lower: bytes) -> int:
    b = bytearray(h_lower)
    b[0] &= 248
    b[31] &= 127
    b[31] |= 64
    return int.from_bytes(b, "little")


def _hint(m: bytes) -> int:
    return int.from_bytes(hashlib.sha512(m).digest(), "little") % _L


def generate_keypair() -> Tuple[bytes, bytes]:
    """Generate a new (private_seed_32, public_key_32) Ed25519 keypair."""
    seed = os.urandom(32)
    return seed, public_key_from_seed(seed)


def public_key_from_seed(seed: bytes) -> bytes:
    """Derive the 32-byte Ed25519 public key from a 32-byte private seed."""
    if not isinstance(seed, (bytes, bytearray)) or len(seed) != 32:
        raise ValueError("Ed25519 private seed must be exactly 32 bytes.")
    h = hashlib.sha512(bytes(seed)).digest()
    a = _clamp_scalar(h[:32])
    return _encode_point(_scalarmult(_BP, a))


def sign(seed: bytes, message: bytes) -> bytes:
    """Sign `message` with a 32-byte Ed25519 private seed and return a 64-byte signature."""
    if not isinstance(seed, (bytes, bytearray)) or len(seed) != 32:
        raise ValueError("Ed25519 private seed must be exactly 32 bytes.")
    msg = bytes(message)
    h = hashlib.sha512(bytes(seed)).digest()
    a = _clamp_scalar(h[:32])
    prefix = h[32:64]
    pub = _encode_point(_scalarmult(_BP, a))
    r = _hint(prefix + msg)
    cap_r = _encode_point(_scalarmult(_BP, r))
    k = _hint(cap_r + pub + msg)
    s = (r + k * a) % _L
    return cap_r + s.to_bytes(32, "little")


def verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
    """Verify an Ed25519 64-byte signature against a 32-byte public key (RFC 8032)."""
    try:
        if (
            not isinstance(public_key, (bytes, bytearray))
            or not isinstance(signature, (bytes, bytearray))
            or len(public_key) != 32
            or len(signature) != 64
        ):
            return False
        pub = bytes(public_key)
        sig = bytes(signature)
        msg = bytes(message)
        cap_r_bytes = sig[:32]
        s = int.from_bytes(sig[32:], "little")
        if s >= _L:
            return False
        a_pt = _decode_point(pub)
        r_pt = _decode_point(cap_r_bytes)
        if a_pt is None or r_pt is None:
            return False
        k = _hint(cap_r_bytes + pub + msg)
        lhs = _encode_point(_scalarmult(_BP, s))
        rhs = _encode_point(_edwards_add(r_pt, _scalarmult(a_pt, k)))
        return hmac.compare_digest(lhs, rhs)
    except Exception:
        return False
