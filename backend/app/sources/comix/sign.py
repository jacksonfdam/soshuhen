"""Comix signs every API request with a `_` parameter. A port of `SiteKey.kt`.

Re-read 2026-12-20 from `keiyoushi/extensions-source`, `src/en/comix`
(versionCode 70), not reverse engineered from traffic.

The signature is SHA-256's compression function run twice, but from initial
states the site supplies instead of the standard ones, and with the length
field counting one extra 64-byte block. That is precisely what HMAC does once
it has absorbed its padded key, so the two IVs are an HMAC key in disguise: the
tests pin the port against `hmac` itself, which is the only oracle available
without the live site.

The digest is cut to 12 bytes and sent URL-safe base64 without padding, behind
the key's id, so a site that rotates its key can be told apart from one that
rejects a signature.
"""

import struct
from base64 import urlsafe_b64encode
from dataclasses import dataclass

IV_WORDS = 8
MASK_SIZE = 1024
MATERIAL_SIZE = IV_WORDS * 4 * 2 + MASK_SIZE
SIGNED_PREFIX = "z|"
API_PREFIX = "/api/v1"
_M = 0xFFFFFFFF

_K = (
    0x428A2F98, 0x71374491, 0xB5C0FBCF, 0xE9B5DBA5, 0x3956C25B, 0x59F111F1, 0x923F82A4, 0xAB1C5ED5,
    0xD807AA98, 0x12835B01, 0x243185BE, 0x550C7DC3, 0x72BE5D74, 0x80DEB1FE, 0x9BDC06A7, 0xC19BF174,
    0xE49B69C1, 0xEFBE4786, 0x0FC19DC6, 0x240CA1CC, 0x2DE92C6F, 0x4A7484AA, 0x5CB0A9DC, 0x76F988DA,
    0x983E5152, 0xA831C66D, 0xB00327C8, 0xBF597FC7, 0xC6E00BF3, 0xD5A79147, 0x06CA6351, 0x14292967,
    0x27B70A85, 0x2E1B2138, 0x4D2C6DFC, 0x53380D13, 0x650A7354, 0x766A0ABB, 0x81C2C92E, 0x92722C85,
    0xA2BFE8A1, 0xA81A664B, 0xC24B8B70, 0xC76C51A3, 0xD192E819, 0xD6990624, 0xF40E3585, 0x106AA070,
    0x19A4C116, 0x1E376C08, 0x2748774C, 0x34B0BCB5, 0x391C0CB3, 0x4ED8AA4A, 0x5B9CCA4F, 0x682E6FF3,
    0x748F82EE, 0x78A5636F, 0x84C87814, 0x8CC70208, 0x90BEFFFA, 0xA4506CEB, 0xBEF9A3F7, 0xC67178F2,
)  # fmt: skip


@dataclass(frozen=True)
class SiteKey:
    kid: str
    inner: tuple[int, ...]
    outer: tuple[int, ...]
    mask: bytes
    # Which site build produced it, and for which host: the key store compares
    # the first to notice a rotation and the second to notice a moved domain.
    build: str | None = None
    host: str = ""

    @classmethod
    def of(
        cls, kid: str, material: bytes, *, build: str | None = None, host: str = ""
    ) -> "SiteKey":
        if len(material) != MATERIAL_SIZE:
            raise ValueError(f"key material is {len(material)} bytes, expected {MATERIAL_SIZE}")
        words = struct.unpack(">16I", material[:64])
        return cls(
            kid=kid,
            inner=words[:IV_WORDS],
            outer=words[IV_WORDS:],
            mask=bytes(material[64:]),
            build=build,
            host=host,
        )


def _rotr(value: int, bits: int) -> int:
    return ((value >> bits) | (value << (32 - bits))) & _M


def _blocks(iv: tuple[int, ...], data: bytes) -> tuple[int, ...]:
    """The compression function over already padded 64-byte blocks."""
    h = list(iv)
    for offset in range(0, len(data), 64):
        w = list(struct.unpack(">16I", data[offset : offset + 64]))
        for i in range(16, 64):
            s0 = _rotr(w[i - 15], 7) ^ _rotr(w[i - 15], 18) ^ (w[i - 15] >> 3)
            s1 = _rotr(w[i - 2], 17) ^ _rotr(w[i - 2], 19) ^ (w[i - 2] >> 10)
            w.append((w[i - 16] + s0 + w[i - 7] + s1) & _M)
        a, b, c, d, e, f, g, hh = h
        for i in range(64):
            s1 = _rotr(e, 6) ^ _rotr(e, 11) ^ _rotr(e, 25)
            t1 = (hh + s1 + ((e & f) ^ (~e & _M & g)) + _K[i] + w[i]) & _M
            s0 = _rotr(a, 2) ^ _rotr(a, 13) ^ _rotr(a, 22)
            t2 = (s0 + ((a & b) ^ (a & c) ^ (b & c))) & _M
            hh, g, f, e, d, c, b, a = g, f, e, (d + t1) & _M, c, b, a, (t1 + t2) & _M
        h = [(x + y) & _M for x, y in zip(h, (a, b, c, d, e, f, g, hh), strict=True)]
    return tuple(h)


def _compress(iv: tuple[int, ...], message: bytes) -> bytes:
    """Pad as the site does and run the blocks.

    The bit length counts 64 bytes more than the message: the IV stands in for a
    key block that was already absorbed, as HMAC's inner and outer hashes do.
    """
    padded_size = ((len(message) + 8) // 64 + 1) * 64
    padded = bytearray(message) + bytearray(padded_size - len(message))
    padded[len(message)] = 0x80
    padded[-8:] = struct.pack(">Q", (len(message) + 64) * 8)
    return struct.pack(">8I", *_blocks(iv, bytes(padded)))


def canonical(path: str, params: list[tuple[str, str]]) -> str:
    """The text that is signed: the path without `/api/v1`, and a sorted query.

    `_` is the signature itself. A `name[]` parameter is numbered by its order of
    appearance, so the site and this client agree whatever order they were added
    in. Sorting is by base name, then the bracketed remainder, then that index.
    """
    path = path.removeprefix(API_PREFIX)
    indexes: dict[str, int] = {}
    entries: list[tuple[str, str, int, str]] = []
    for name, value in params:
        if name == "_":
            continue
        base = name.partition("[")[0]
        if name.endswith("[]"):
            index = indexes.get(base, 0)
            indexes[base] = index + 1
            entries.append((base, "", index, f"{base}[{index}]={value}"))
        else:
            entries.append((base, name.removeprefix(base), 0, f"{name}={value}"))
    if not entries:
        return path
    entries.sort(key=lambda e: e[:3])
    return path + "?" + "&".join(e[3] for e in entries)


def sign(key: SiteKey, path: str, params: list[tuple[str, str]]) -> str:
    message = (SIGNED_PREFIX + canonical(path, params)).encode()
    digest = _compress(key.outer, _compress(key.inner, message))
    return f"{key.kid}~{urlsafe_b64encode(digest[:12]).decode().rstrip('=')}"
