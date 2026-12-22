"""The site hands its keys to `crypto.subtle` inside an obfuscated script. These
tests use a stub with the same shape, so they run without the site; the real
script is covered by an opt-in test that reads saved copies.
"""

import os
import time
from pathlib import Path

import pytest

from app.sources.mangafire.jskeys import KeyReadError, import_specs, read_keys

FIXTURES = Path(__file__).parent / "fixtures"
POLYFILL = (FIXTURES / "mangafire_polyfill_stub.js").read_text()
RUNTIME = {"./rolldown-runtime-stub.js": (FIXTURES / "mangafire_runtime_stub.js").read_text()}
BASE = "https://mangafire.to"


def test_reads_the_prefix_and_both_keys():
    prefix, sign, data = read_keys(POLYFILL, RUNTIME, base_url=BASE)
    assert prefix == "stb"
    assert sign == bytes([1]) * 32
    assert data == bytes([2]) * 32


def test_names_the_modules_a_script_imports():
    assert import_specs(POLYFILL) == ["./rolldown-runtime-stub.js"]
    assert import_specs("globalThis.x = 1;") == []


def test_an_import_that_was_not_fetched_is_named():
    with pytest.raises(KeyReadError, match="rolldown-runtime-stub"):
        read_keys(POLYFILL, {}, base_url=BASE)


def test_a_script_that_exports_nothing_is_a_layout_change():
    with pytest.raises(KeyReadError, match="exports nothing"):
        read_keys("globalThis.x = 1;", {}, base_url=BASE)


def test_a_signer_that_returns_the_request_unsigned_is_reported():
    """What the real script did without `atob`: no error, no signature."""
    unsigned = POLYFILL.replace('atob("c2lnbg==") !== "sign"', "true")
    with pytest.raises(KeyReadError, match="expected size"):
        read_keys(unsigned, RUNTIME, base_url=BASE)


def test_a_signing_function_that_throws_is_reported():
    broken = POLYFILL.replace("async function sign(config, adapter) {", 'async function sign(config, adapter) { throw new Error("boom");')
    with pytest.raises(KeyReadError, match="boom"):
        read_keys(broken, RUNTIME, base_url=BASE)


def test_a_key_of_the_wrong_size_is_rejected():
    short = POLYFILL.replace("new Uint8Array(32).fill(2)", "new Uint8Array(16).fill(2)")
    with pytest.raises(KeyReadError, match="expected size"):
        read_keys(short, RUNTIME, base_url=BASE)


def test_runaway_script_hits_time_limit():
    started = time.monotonic()
    with pytest.raises(KeyReadError, match="time"):
        read_keys("while (true) {}\nexport{x as a};", {}, base_url=BASE, time_limit=0.5)
    assert time.monotonic() - started < 5


def test_each_read_uses_a_fresh_context():
    read_keys(POLYFILL, RUNTIME, base_url=BASE)
    with pytest.raises(KeyReadError):
        read_keys("globalThis.y = 2;\nexport{y as a};", {}, base_url=BASE)


@pytest.mark.skipif(
    not (os.environ.get("MANGAFIRE_POLYFILL_JS") and os.environ.get("MANGAFIRE_RUNTIME_JS")),
    reason="needs saved copies of polyfill-*.js and rolldown-runtime-*.js",
)
def test_real_script_yields_keys():
    script = Path(os.environ["MANGAFIRE_POLYFILL_JS"]).read_text()
    runtime = Path(os.environ["MANGAFIRE_RUNTIME_JS"]).read_text()
    (spec,) = import_specs(script)
    prefix, sign, data = read_keys(script, {spec: runtime}, base_url=BASE)
    assert prefix
    assert len(sign) == len(data) == 32
