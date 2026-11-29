"""Regenerate app/avatars/characters.json from AniList. Run by hand, from backend/:

    .venv/bin/python scripts/build_avatar_catalogue.py

The twenty most popular manga that are not on the deny list, then the extra
ids in file order, eight characters each. Characters the new run no longer
produces stay in the file as retired, so a profile that chose one keeps it.

The query arguments were read from AniList's own schema by introspection
against https://graphql.anilist.co (docs.anilist.co refuses automated
clients): `Page.media(type, sort, isAdult)`, `PageInfo.hasNextPage`,
`Media.characters(sort, perPage)` with `CharacterSort` values ROLE and
FAVOURITES_DESC. The endpoint reported `X-RateLimit-Limit: 30` per minute.
"""

import datetime
import json
import sys
import time
from pathlib import Path

import httpx

from app.avatars import CATALOGUE_PATH
from app.avatars.build import merge, read_ids, series_from_media

ENDPOINT = "https://graphql.anilist.co"
HERE = Path(__file__).resolve().parent
EXTRA = HERE / "avatar_extra_ids.txt"
DENY = HERE / "avatar_deny_ids.txt"
TOP = 20
PER_SERIES = 8
# 30 requests a minute is the reported limit; 2.5 s keeps well under it.
PAUSE = 2.5

POPULAR = """
query ($page: Int) {
  Page(page: $page, perPage: 50) {
    pageInfo { hasNextPage }
    media(type: MANGA, sort: [POPULARITY_DESC], isAdult: false) { id }
  }
}
"""

SERIES = """
query ($id: Int, $perPage: Int) {
  Media(id: $id, type: MANGA) {
    id
    title { romaji english }
    characters(perPage: $perPage, sort: [ROLE, FAVOURITES_DESC]) {
      edges { role node { id name { full } image { large } } }
    }
  }
}
"""


def ask(client: httpx.Client, query: str, variables: dict) -> dict:
    time.sleep(PAUSE)
    response = client.post(ENDPOINT, json={"query": query, "variables": variables})
    if response.status_code == 429:
        # Writing nothing keeps the committed file whole; retrying in a loop
        # would only dig the limit deeper.
        sys.exit(f"AniList rate limit hit; retry after {response.headers.get('Retry-After', '?')} s. Nothing written.")
    response.raise_for_status()
    body = response.json()
    if body.get("errors"):
        sys.exit(f"AniList answered with errors: {body['errors']}. Nothing written.")
    return body["data"]


def popular(client: httpx.Client, denied: set[int]) -> list[int]:
    ids: list[int] = []
    page = 1
    while len(ids) < TOP:
        data = ask(client, POPULAR, {"page": page})["Page"]
        ids += [m["id"] for m in data["media"] if m["id"] not in denied and m["id"] not in ids]
        if not data["pageInfo"]["hasNextPage"]:
            break
        page += 1
    return ids[:TOP]


def main() -> None:
    denied = set(read_ids(DENY.read_text()))
    previous = json.loads(CATALOGUE_PATH.read_text()) if CATALOGUE_PATH.exists() else None
    with httpx.Client(timeout=30, headers={"User-Agent": "soshuhen-avatar-catalogue"}) as client:
        ids = popular(client, denied)
        ids += [i for i in read_ids(EXTRA.read_text()) if i not in denied and i not in ids]
        fresh = []
        for media_id in ids:
            media = ask(client, SERIES, {"id": media_id, "perPage": PER_SERIES})["Media"]
            fresh.append(series_from_media(media))
            print(f"{fresh[-1]['title']}: {len(fresh[-1]['characters'])} characters")
    today = datetime.datetime.now(datetime.UTC).date().isoformat()
    result = merge(previous, fresh, today)
    CATALOGUE_PATH.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {CATALOGUE_PATH} with {len(result['series'])} series")


if __name__ == "__main__":
    main()
