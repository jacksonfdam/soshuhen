"""Character avatars: the catalogue committed in `characters.json`.

The file holds references, never images. The server fetches each picture once
and serves its own copy (see `routes_avatars`), so no client reaches AniList.
"""

import functools
import json
import logging
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

CATALOGUE_PATH = Path(__file__).resolve().parent / "characters.json"


class Catalogue:
    def __init__(self, series: list[dict[str, Any]]) -> None:
        self._series = series
        self._images = {
            character["key"]: character["image_url"]
            for item in series
            for character in item["characters"]
        }

    def knows(self, key: str) -> bool:
        # Retired characters count: a profile that chose one keeps it.
        return key in self._images

    def image_url(self, key: str) -> str | None:
        return self._images.get(key)

    def picker(self) -> list[dict[str, Any]]:
        offered = []
        for item in self._series:
            characters = [
                {"key": character["key"], "name": character["name"]}
                for character in item["characters"]
                if not character.get("retired")
            ]
            if characters:
                offered.append(
                    {"anilist_id": item["anilist_id"], "title": item["title"], "characters": characters}
                )
        return offered


def load(path: Path) -> Catalogue:
    try:
        data = json.loads(path.read_text())
        return Catalogue(list(data["series"]))
    except (OSError, ValueError, KeyError, TypeError) as failure:
        # A broken file costs the characters, not the API: the twelve original
        # avatars need nothing from it.
        log.error("avatar catalogue %s could not be read: %s", path, failure)
        return Catalogue([])


@functools.cache
def catalogue() -> Catalogue:
    return load(CATALOGUE_PATH)
