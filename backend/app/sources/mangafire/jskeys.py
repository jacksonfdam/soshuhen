"""Read MangaFire's signing keys by running the script that holds them.

The keys rotate with the site's daily rebuild, so they cannot be constants. The
site's own `polyfill-*.js` is an obfuscated axios bundle whose first export is a
request signer; it passes the keys to `crypto.subtle.importKey` the moment it is
asked to sign, and that is the only place they exist in the clear. The upstream
extension (`VrfSigner.kt`) reads them out of a WebView by hooking `importKey`
and signing a request; this does the same in QuickJS, which has no DOM, so the
script gets only the few globals it touches.

The script is third-party code. It runs in a context of its own per call, under a
time and memory limit, with nothing bound to the host.

What each shim is for was found by running the real script, not copied from a
list of what a browser has, and one of them hides the failure: without `atob`
the script loads, signs nothing, and returns the request untouched, with no
error anywhere. Extend the shim only when the opt-in test against a saved copy
fails.
"""

import json
import re
from urllib.parse import urlsplit

import quickjs

HEX_KEY_SIZE = 64


class KeyReadError(RuntimeError):
    pass


_IMPORT = re.compile(r'\s*import\s*\{([^}]*)\}\s*from\s*"(\.[^"]+)"\s*;?')
_EXPORT = re.compile(r"export\s*\{([^}]*)\}\s*;?\s*$")

# Nothing here is a real implementation of what it is named for. `importKey` is
# the point of the exercise and records the raw key; `sign` answers with zeros,
# because only the prefix of the token is read back and the MAC is never used.
_SHIM = """
globalThis.window = globalThis;
globalThis.self = globalThis;
globalThis.top = globalThis;
globalThis.parent = globalThis;
globalThis.navigator = {appCodeName: 'Mozilla', userAgent: 'Mozilla/5.0', language: 'en-US'};
globalThis.location = %(location)s;
const _node = () => new Proxy(function () {}, {
  get(t, k) {
    if (typeof k === 'symbol' || k === 'then') return undefined;
    if (k === 'length') return 0;
    return _node();
  },
  apply() { return _node(); },
  set() { return true; },
});
globalThis.document = {
  location: globalThis.location,
  domain: globalThis.location.hostname,
  URL: globalThis.location.href,
  referrer: '',
  cookie: '',
  readyState: 'complete',
  querySelector() { return null; },
  querySelectorAll() { return []; },
  getElementById() { return null; },
  getElementsByTagName() { return []; },
  addEventListener() {},
  removeEventListener() {},
  body: _node(),
  documentElement: _node(),
  head: _node(),
};
globalThis.console = {log() {}, warn() {}, error() {}};
globalThis.setTimeout = function (f) { __timers.push(f); return __timers.length; };
globalThis.clearTimeout = function () {};
globalThis.setInterval = function () { return 0; };
globalThis.clearInterval = function () {};
globalThis.queueMicrotask = function (f) { Promise.resolve().then(f); };
globalThis.__timers = [];
globalThis.__keys = {};

const _b64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
globalThis.atob = function (s) {
  s = String(s).split('=').join('').split(' ').join('');
  let out = '', bits = 0, acc = 0;
  for (let i = 0; i < s.length; i++) {
    const v = _b64.indexOf(s[i]);
    if (v < 0) throw new Error('InvalidCharacterError');
    acc = (acc << 6) | v;
    bits += 6;
    if (bits >= 8) { bits -= 8; out += String.fromCharCode((acc >> bits) & 255); }
  }
  return out;
};
globalThis.btoa = function (s) {
  let out = '';
  for (let i = 0; i < s.length; i += 3) {
    const a = s.charCodeAt(i), b = s.charCodeAt(i + 1), c = s.charCodeAt(i + 2);
    out += _b64[a >> 2] + _b64[((a & 3) << 4) | ((b || 0) >> 4)]
      + (isNaN(b) ? '=' : _b64[((b & 15) << 2) | ((c || 0) >> 6)])
      + (isNaN(c) ? '=' : _b64[c & 63]);
  }
  return out;
};
const _store = () => {
  const m = {};
  return {
    getItem(k) { return k in m ? m[k] : null; },
    setItem(k, v) { m[k] = String(v); },
    removeItem(k) { delete m[k]; },
    clear() {},
    key() { return null; },
    length: 0,
  };
};
globalThis.localStorage = _store();
globalThis.sessionStorage = _store();

globalThis.TextEncoder = class {
  encode(s) {
    const o = unescape(encodeURIComponent(s));
    const a = new Uint8Array(o.length);
    for (let i = 0; i < o.length; i++) a[i] = o.charCodeAt(i);
    return a;
  }
};
globalThis.URLSearchParams = class URLSearchParams {
  constructor(init) {
    this._p = [];
    if (typeof init === 'string') {
      init.replace(/^\\?/, '').split('&').filter(Boolean).forEach((kv) => {
        const i = kv.indexOf('=');
        const k = i < 0 ? kv : kv.slice(0, i);
        const v = i < 0 ? '' : kv.slice(i + 1);
        this._p.push([decodeURIComponent(k), decodeURIComponent(v)]);
      });
    } else if (init && typeof init === 'object') {
      for (const k of Object.keys(init)) this._p.push([k, String(init[k])]);
    }
  }
  append(k, v) { this._p.push([k, String(v)]); }
  set(k, v) {
    const f = this._p.find((x) => x[0] === k);
    if (f) f[1] = String(v); else this._p.push([k, String(v)]);
  }
  get(k) { const f = this._p.find((x) => x[0] === k); return f ? f[1] : null; }
  has(k) { return this._p.some((x) => x[0] === k); }
  delete(k) { this._p = this._p.filter((x) => x[0] !== k); }
  forEach(f) { this._p.forEach(([k, v]) => f(v, k)); }
  entries() { return this._p[Symbol.iterator](); }
  [Symbol.iterator]() { return this._p[Symbol.iterator](); }
  toString() {
    return this._p.map(([k, v]) => encodeURIComponent(k) + '=' + encodeURIComponent(v)).join('&');
  }
};
globalThis.URL = class URL {
  constructor(u) {
    const m = /^(https?:)\\/\\/([^\\/?#]+)([^?#]*)(\\?[^#]*)?(#.*)?$/.exec(u);
    if (!m) throw new TypeError('Invalid URL');
    this.protocol = m[1];
    this.host = m[2];
    this.hostname = m[2].split(':')[0];
    this.port = '';
    this.origin = m[1] + '//' + m[2];
    this.pathname = m[3] || '/';
    this.searchParams = new URLSearchParams(m[4] || '');
    this.hash = m[5] || '';
  }
  get search() { const s = this.searchParams.toString(); return s ? '?' + s : ''; }
  get href() { return this.origin + this.pathname + this.search + this.hash; }
  toString() { return this.href; }
};
for (const name of ['FormData', 'Blob', 'XMLHttpRequest']) globalThis[name] = class {};
globalThis.fetch = function () { return Promise.reject(new Error('no network')); };

class SubtleCrypto {
  importKey(format, key, algorithm) {
    const name = (algorithm && algorithm.name) || algorithm;
    __keys[name] = Array.from(new Uint8Array(key), (b) => b.toString(16).padStart(2, '0')).join('');
    return Promise.resolve({type: 'secret', algorithm});
  }
  sign() { return Promise.resolve(new Uint8Array(32).buffer); }
  digest() { return Promise.resolve(new Uint8Array(32).buffer); }
  encrypt() { return Promise.resolve(new Uint8Array(32).buffer); }
  decrypt() { return Promise.resolve(new Uint8Array(0).buffer); }
}
globalThis.SubtleCrypto = SubtleCrypto;
globalThis.crypto = {
  subtle: new SubtleCrypto(),
  getRandomValues(a) { for (let i = 0; i < a.length; i++) a[i] = (i * 31 + 7) & 255; return a; },
};
"""

# The extension's own call: a request for any API path, and an adapter that hands
# the signed config straight back instead of sending it.
_SIGN = """
globalThis.__outcome = null;
(async () => {
  const sign = Object.keys(__exports).sort().map((k) => __exports[k])
    .find((v) => typeof v === 'function' && v.length === 2);
  if (!sign) throw new Error('the script exports no signing function');
  const config = await sign({url: location.origin + '/api/v2/me'}, (c) => c.url);
  __outcome = JSON.stringify({url: String(config && config.url), keys: __keys});
})().catch((e) => { __outcome = JSON.stringify({error: String((e && e.message) || e)}); });
"""


def import_specs(script: str) -> list[str]:
    """The relative modules a script imports before anything else."""
    specs = []
    rest = script
    while match := _IMPORT.match(rest):
        specs.append(match.group(2))
        rest = rest[match.end() :]
    return specs


def _exports(clause: str) -> list[tuple[str, str]]:
    pairs = []
    for item in clause.split(","):
        local, _, exported = item.strip().partition(" as ")
        pairs.append((local, exported or local))
    return pairs


def _evaluable(script: str, modules: dict[str, str], depth: int = 0) -> tuple[str, str | None]:
    """The script as a classic script, with each import inlined, and its exports.

    The site's modules are a script and the one tiny runtime it imports. The
    script is not run as a module because a module's top-level `this` is
    undefined, and the script's own `this === globalThis` check then keeps what
    it defines private.
    """
    if depth > 3:
        raise KeyReadError("the site's scripts import each other too deeply")
    prelude = ""
    while match := _IMPORT.match(script):
        spec = match.group(2)
        if spec not in modules:
            raise KeyReadError(f"the script imports {spec}, which was not fetched")
        body, exports = _evaluable(modules[spec], modules, depth + 1)
        wanted = []
        for item in match.group(1).split(","):
            name, _, local = item.strip().partition(" as ")
            wanted.append(f"{name}:{local or name}")
        prelude += f"const {{{','.join(wanted)}}}=(()=>{{{body};return {exports}}})();"
        script = script[match.end() :]
    exported = _EXPORT.search(script)
    if exported is None:
        return prelude + script, None
    pairs = _exports(exported.group(1))
    table = "{" + ",".join(f"{name}:{local}" for local, name in pairs) + "}"
    return prelude + script[: exported.start()], table


def read_keys(
    script: str,
    modules: dict[str, str],
    *,
    base_url: str,
    time_limit: float = 20.0,
    memory_limit: int = 64 * 1024 * 1024,
) -> tuple[str, bytes, bytes]:
    """`(prefix, sign key, data key)`."""
    body, exports = _evaluable(script, modules)
    if exports is None:
        raise KeyReadError("the site's script exports nothing; the page's bundle layout changed")
    parts = urlsplit(base_url)
    location = json.dumps(
        {
            "href": base_url + "/",
            "origin": base_url,
            "host": parts.netloc,
            "hostname": parts.hostname or "",
            "protocol": parts.scheme + ":",
            "pathname": "/",
            "search": "",
            "hash": "",
        }
    )
    try:
        ctx = quickjs.Context()
        ctx.set_memory_limit(memory_limit)
        ctx.set_time_limit(time_limit)
        ctx.eval(_SHIM % {"location": location})
    except Exception as exc:
        raise KeyReadError(f"could not start the script engine: {exc}") from exc

    try:
        ctx.eval(f"{body};globalThis.__exports={exports};")
        ctx.eval(_SIGN)
        for _ in range(100):
            while ctx.execute_pending_job():
                pass
            if not ctx.eval("__timers.length"):
                break
            ctx.eval(
                "(() => { for (const f of __timers.splice(0)) "
                "{ try { if (typeof f === 'function') f(); } catch (e) {} } })()"
            )
        outcome = ctx.eval("__outcome")
    except quickjs.JSException as exc:
        if "interrupted" in str(exc).lower():
            raise KeyReadError(f"the site's script ran past the {time_limit}s time limit") from exc
        raise KeyReadError(f"the site's script failed: {exc}") from exc

    if not outcome:
        raise KeyReadError("the site's script never finished signing a request")
    result = json.loads(outcome)
    if "error" in result:
        raise KeyReadError(f"the site's script could not sign a request: {result['error']}")
    match = re.search(r"[?&]vrf=([^&.]+)\.", result["url"])
    sign_key = result["keys"].get("HMAC", "")
    data_key = result["keys"].get("AES-GCM", "")
    if match is None or len(sign_key) != HEX_KEY_SIZE or len(data_key) != HEX_KEY_SIZE:
        raise KeyReadError(
            "the site's script signed a request but did not use a key of the expected "
            "size; the page's bundle layout has probably changed"
        )
    return match.group(1), bytes.fromhex(sign_key), bytes.fromhex(data_key)
