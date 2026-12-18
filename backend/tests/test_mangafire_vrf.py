"""MangaFire's request token and response encryption.

Guard tests, not proof of correctness: only the site can say whether a token is
right, and the suite cannot reach it. What they do is make the failure legible.
If the keys are edited, if the MAC input drifts, or if the period arithmetic is
"tidied", a test goes red here rather than every request quietly coming back
unauthorised weeks later.

The golden token below was produced by this implementation and checked against
the live site on 2026-12-18 (`/api/v2/titles` answered 200 with it). It says
"this is what we send today", which is what you need when the site rotates its
keys and you are working out whether the port or the site changed.
"""

import os
import zlib

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.sources.mangafire.vrf import DATA_KEY, SIGN_KEY, decrypt, sign, target


def test_the_keys_are_the_size_the_algorithm_needs():
    assert len(SIGN_KEY) == 32
    assert len(DATA_KEY) == 32


def test_the_token_has_the_shape_the_site_parses():
    period, mac = sign("/api/v2/titles?page=1", now=1_800_000_000).split(".")[1:]
    # 1_800_000_000 // 600 = 3_000_000, which is "1satc" in base 36.
    assert period == "1satc"
    assert len(mac) == 16


def test_signing_is_stable():
    assert sign("/api/v2/titles?keyword=naruto", now=1_800_000_000) == "utl.1satc.yAoNAW0oNeRXd4DR"


def test_a_different_request_signs_differently():
    assert sign("/api/v2/titles?page=1", now=0) != sign("/api/v2/titles?page=2", now=0)


def test_the_token_expires_with_its_ten_minute_period():
    start = 1_800_000_000
    assert sign("/x", now=start) == sign("/x", now=start + 599)
    assert sign("/x", now=start) != sign("/x", now=start + 600)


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

    assert decrypt(iv + AESGCM(DATA_KEY).encrypt(iv, deflated, None)) == payload
