"""MangaFire's request token and response encryption.

Guard tests, not proof of correctness: only the site can say whether a token is
right, and the suite cannot reach it. What they do is make the failure legible.
If the keys are edited, if the MAC input drifts, or if the period arithmetic is
"tidied", a test goes red here rather than every request quietly coming back
unauthorised weeks later.

The golden token below was produced by this implementation with the keys the site
used on 2026-12-18 and checked against the live site then (`/api/v2/titles`
answered 200 with it). Those keys are retired now and live here as test data
only: the signer takes its keys as an argument, and what the live site wants
today is read from its script (`test_mangafire_keys.py`).
"""

import os
import zlib

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.sources.mangafire.keys import SiteKeys
from app.sources.mangafire.vrf import decrypt, sign, target

KEYS = SiteKeys(
    prefix="utl",
    sign=bytes.fromhex("094a0f89c9824dc1c39867de5ad376c0173f4f48554d3bed808732de70132e96"),
    data=bytes.fromhex("b60ceae8b003f9d2e44e28cd96bc90b041c675b05a2062bbad46032ee2783ec7"),
)


def test_the_token_has_the_shape_the_site_parses():
    period, mac = sign("/api/v2/titles?page=1", KEYS, now=1_800_000_000).split(".")[1:]
    # 1_800_000_000 // 600 = 3_000_000, which is "1satc" in base 36.
    assert period == "1satc"
    assert len(mac) == 16


def test_signing_is_stable():
    assert sign("/api/v2/titles?keyword=naruto", KEYS, now=1_800_000_000) == "utl.1satc.yAoNAW0oNeRXd4DR"


def test_a_different_request_signs_differently():
    assert sign("/api/v2/titles?page=1", KEYS, now=0) != sign("/api/v2/titles?page=2", KEYS, now=0)


def test_the_prefix_and_key_come_from_the_keys_given():
    other = SiteKeys(prefix="c73", sign=bytes(32), data=bytes(32))
    ours, theirs = sign("/x", KEYS, now=0), sign("/x", other, now=0)
    assert theirs.startswith("c73.")
    assert ours.split(".")[2] != theirs.split(".")[2]


def test_the_token_expires_with_its_ten_minute_period():
    start = 1_800_000_000
    assert sign("/x", KEYS, now=start) == sign("/x", KEYS, now=start + 599)
    assert sign("/x", KEYS, now=start) != sign("/x", KEYS, now=start + 600)


def test_the_target_keeps_the_order_it_was_given_and_encodes_brackets():
    """The site recomputes the MAC from the bytes it receives, so what is signed
    must be what is sent."""
    assert target("/api/v2/titles", []) == "/api/v2/titles"
    assert (
        target("/api/v2/titles", [("languages[]", "en"), ("keyword", "moby dick")])
        == "/api/v2/titles?languages%5B%5D=en&keyword=moby%20dick"
    )


@pytest.mark.parametrize("payload", [b'{"data":[]}', b'{"data":' + b"[1,2,3]," * 50 + b'"x":0}'])
def test_an_encrypted_response_round_trips(payload):
    """12-byte IV, then AES-GCM over raw deflate: the layout `VrfSigner.kt` reads."""
    compressor = zlib.compressobj(wbits=-zlib.MAX_WBITS)
    deflated = compressor.compress(payload) + compressor.flush()
    iv = os.urandom(12)

    assert decrypt(iv + AESGCM(KEYS.data).encrypt(iv, deflated, None), KEYS) == payload
