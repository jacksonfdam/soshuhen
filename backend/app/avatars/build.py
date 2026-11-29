"""Turns AniList responses into the committed character catalogue.

Values in, values out: the network belongs to `scripts/build_avatar_catalogue.py`,
so this can be tested from literal data.
"""

from typing import Any


def read_ids(text: str) -> list[int]:
    ids: list[int] = []
    for line in text.splitlines():
        value = line.split("#", 1)[0].strip()
        if value and int(value) not in ids:
            ids.append(int(value))
    return ids


def series_from_media(media: dict[str, Any]) -> dict[str, Any]:
    title = media.get("title") or {}
    characters = []
    for edge in (media.get("characters") or {}).get("edges") or []:
        node = edge.get("node") or {}
        name = (node.get("name") or {}).get("full")
        image = (node.get("image") or {}).get("large")
        # A face with no picture cannot be an avatar.
        if not name or not image:
            continue
        characters.append(
            {"key": f"char-{node['id']}", "anilist_id": node["id"], "name": name, "image_url": image}
        )
    return {
        "anilist_id": media["id"],
        "title": title.get("english") or title.get("romaji"),
        "characters": characters,
    }


def merge(previous: dict[str, Any] | None, fresh: list[dict[str, Any]], generated_at: str) -> dict[str, Any]:
    placed: set[str] = set()
    result: list[dict[str, Any]] = []
    for item in fresh:
        characters = []
        for character in item["characters"]:
            # Crossovers and spin-offs share characters; one key, one place.
            if character["key"] in placed:
                continue
            placed.add(character["key"])
            characters.append({k: v for k, v in character.items() if k != "retired"})
        result.append({**item, "characters": characters})

    # A character a profile chose must keep its face when the ranking moves, so
    # whatever the fresh run lost stays, marked retired, under its old series.
    by_id = {item["anilist_id"]: item for item in result}
    for old in (previous or {}).get("series", []):
        lost = [
            {**character, "retired": True}
            for character in old["characters"]
            if character["key"] not in placed
        ]
        if not lost:
            continue
        for character in lost:
            placed.add(character["key"])
        if old["anilist_id"] in by_id:
            by_id[old["anilist_id"]]["characters"].extend(lost)
        else:
            kept = {**old, "characters": lost}
            result.append(kept)
            by_id[old["anilist_id"]] = kept

    return {"generated_at": generated_at, "source": "AniList", "series": result}
