"""Request signing for Comix, pinned against HMAC-SHA256.

`SiteKey.kt` runs the SHA-256 compression function from IVs the site supplies,
with the length field counting one extra 64-byte block. That is exactly what
HMAC does after absorbing its padded key, so when the supplied IVs are those
absorbed states the result must equal `hmac`. That identity is the oracle here:
nothing else offline can say the port is right.
"""

import base64
import hashlib
import hmac
import struct

import pytest

from app.sources.comix.sign import SiteKey, _blocks, canonical, sign

H0 = (
    0x6A09E667, 0xBB67AE85, 0x3C6EF372, 0xA54FF53A,
    0x510E527F, 0x9B05688C, 0x1F83D9AB, 0x5BE0CD19,
)  # fmt: skip


def _key_from_hmac_key(hmac_key: bytes, mask: bytes = bytes(1024)) -> SiteKey:
    padded = hmac_key.ljust(64, b"\x00")
    inner = _blocks(H0, bytes(b ^ 0x36 for b in padded))
    outer = _blocks(H0, bytes(b ^ 0x5C for b in padded))
    material = b"".join(struct.pack(">8I", *words) for words in (inner, outer)) + mask
    return SiteKey.of("tst", material)


def test_canonical_strips_api_prefix_and_drops_underscore():
    assert canonical("/api/v1/manga", [("_", "x"), ("page", "2")]) == "/manga?page=2"


def test_canonical_numbers_array_params_in_order():
    params = [("genres_in[]", "7"), ("genres_in[]", "3"), ("page", "1")]
    assert canonical("/api/v1/manga", params) == "/manga?genres_in[0]=7&genres_in[1]=3&page=1"


def test_canonical_sorts_by_base_then_nested_then_index():
    params = [("page", "1"), ("order[number]", "desc"), ("order[chapter_updated_at]", "asc")]
    assert canonical("/api/v1/manga", params) == (
        "/manga?order[chapter_updated_at]=asc&order[number]=desc&page=1"
    )


def test_canonical_without_params_is_just_the_path():
    assert canonical("/api/v1/chapters/9", []) == "/chapters/9"


def test_sign_is_hmac_when_ivs_are_the_padded_key_states():
    hmac_key = bytes(range(32))
    key = _key_from_hmac_key(hmac_key)
    params = [("page", "1"), ("keyword", "solo")]
    expected = hmac.new(
        hmac_key, ("z|" + canonical("/api/v1/manga", params)).encode(), hashlib.sha256
    ).digest()[:12]
    want = "tst~" + base64.urlsafe_b64encode(expected).decode().rstrip("=")
    assert sign(key, "/api/v1/manga", params) == want


def test_sign_changes_when_a_parameter_changes():
    key = _key_from_hmac_key(bytes(range(32)))
    assert sign(key, "/api/v1/manga", [("page", "1")]) != sign(key, "/api/v1/manga", [("page", "2")])


def test_site_key_rejects_wrong_material_length():
    with pytest.raises(ValueError):
        SiteKey.of("tst", bytes(1087))


def test_canonical_signs_decoded_values():
    """OkHttp's queryParameterValue decodes, and the extension signs that, so the
    text signed is the user's words and not their percent-encoding."""
    assert canonical("/api/v1/manga", [("keyword", "solo leveling ö&=")]) == (
        "/manga?keyword=solo leveling ö&="
    )
