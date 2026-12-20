"""Record live Comix answers as test fixtures, and prove the extracted key works.

Run from `backend/`: `.venv/bin/python scripts/record_comix.py [--waf-pass VALUE]`.
Not imported by the app. If the site accepts a request signed with the key the
script engine produced, the key and the signing port are right; a `key_retired`
or `invalid_token` refusal on the first call means one of them is not.
"""

import argparse
import asyncio
import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.sources.comix.crypt import decrypt
from app.sources.comix.keys import KeyStore
from app.sources.comix.sign import sign

BASE = "https://comix.li"
FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"


def _trim(name: str, payload: dict) -> dict:
    """Keep the shape, drop the bulk and the synopses, which are the site's text.

    The first answer is read in full by the caller before trimming only for the
    fields it needs (a title URL and a chapter URL), so those stay first.
    """
    result = payload["result"]
    if name == "search":
        safe = [i for i in result["items"] if i.get("contentRating") == "safe"]
        result["items"] = (safe or result["items"])[:3]
        for item in result["items"]:
            item.pop("synopsis", None)
            item.pop("synopsisHtml", None)
    elif name == "chapters":
        result["items"] = result["items"][:3]
    elif name == "pages":
        result["pages"]["items"] = result["pages"]["items"][:3]
    return payload


async def main(waf_pass: str) -> int:
    cookies = {"waf_pass": waf_pass} if waf_pass else {}
    async with httpx.AsyncClient(
        headers={"User-Agent": UA}, cookies=cookies, follow_redirects=True, timeout=30
    ) as http:

        async def fetch_text(url: str) -> str:
            return (await http.get(url)).text

        home = await fetch_text(BASE + "/")
        trimmed = "\n".join(re.findall(r"<script[^>]*dist/main-[^>]*></script>", home))
        (FIXTURES / "comix_home.html").write_text(f"<html>{trimmed}</html>\n")

        store = KeyStore(fetch_text, lambda: BASE)
        key = await store.current()
        print(f"key read: kid={key.kid} build={key.build}")

        async def api(path: str, params: list[tuple[str, str]], referer: str, name: str):
            signature = sign(key, path, params)
            query = "&".join(f"{quote(k, safe='')}={quote(v, safe='')}" for k, v in params)
            url = f"{BASE}{path}?{query}&_={quote(signature, safe='')}"
            response = await http.get(
                url,
                headers={
                    "Accept": "application/json",
                    "X-Requested-With": "XMLHttpRequest",
                    "X-Rt": "0",
                    "Referer": referer,
                },
            )
            enc = response.headers.get("x-enc")
            print(f"{name}: {response.status_code} x-enc={enc}")
            if response.status_code != 200:
                print(response.text[:300])
                raise SystemExit(1)
            body = decrypt(key, response.content) if enc == "3" else response.content
            payload = _trim(name, json.loads(body))
            (FIXTURES / f"comix_{name}.json").write_text(
                json.dumps(payload, indent=1, ensure_ascii=False) + "\n"
            )
            return payload, signature

        search, signature = await api(
            "/api/v1/manga",
            [("keyword", "solo"), ("limit", "28"), ("page", "1")],
            BASE + "/browse",
            "search",
        )
        first = search["result"]["items"][0]["url"]  # /title/<hid>-<slug>
        title_id = first.rsplit("/", 1)[-1].split("-", 1)[0]
        chapters, _ = await api(
            f"/api/v1/manga/{title_id}/chapters",
            [("page", "1"), ("limit", "100"), ("order[number]", "desc"), ("v", "0"), ("w", "0")],
            BASE + first,
            "chapters",
        )
        chapter = chapters["result"]["items"][0]
        chapter_id = chapter["url"].rstrip("/").rsplit("/", 1)[-1].split("-chapter-")[0]
        await api(
            f"/api/v1/chapters/{chapter_id}",
            [("v", "0"), ("w", "0")],
            BASE + chapter["url"],
            "pages",
        )
        (FIXTURES / "comix_signed_request.json").write_text(
            json.dumps(
                {
                    "kid": key.kid,
                    "path": "/api/v1/manga",
                    "params": [["keyword", "solo"], ["limit", "28"], ["page", "1"]],
                    "signature": signature,
                    "key_material_sha256": hashlib.sha256(
                        b"".join(w.to_bytes(4, "big") for w in key.inner + key.outer) + key.mask
                    ).hexdigest(),
                },
                indent=1,
            )
            + "\n"
        )
    print("recorded; the site accepted the signed requests")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--waf-pass", default="")
    raise SystemExit(asyncio.run(main(parser.parse_args().waf_pass)))
