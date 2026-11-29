"""The character catalogue is built from AniList responses and the file it replaces."""

from app.avatars.build import merge, read_ids, series_from_media

DAY = "2026-11-29"


def character(id_: int, name: str | None = None) -> dict:
    return {
        "key": f"char-{id_}",
        "anilist_id": id_,
        "name": name or f"Character {id_}",
        "image_url": f"https://x/{id_}.png",
    }


def series(id_: int, *characters: dict) -> dict:
    return {"anilist_id": id_, "title": f"Series {id_}", "characters": list(characters)}


def test_read_ids_skips_comments_blank_and_duplicates():
    assert read_ids("# extra\n\n30013\n 105778 \n30013\n") == [30013, 105778]


def test_series_from_media_prefers_english_and_skips_imageless():
    media = {
        "id": 1,
        "title": {"romaji": "Wan Pīsu", "english": "One Piece"},
        "characters": {
            "edges": [
                {
                    "role": "MAIN",
                    "node": {"id": 40, "name": {"full": "Luffy Monkey"}, "image": {"large": "https://x/40.png"}},
                },
                {
                    "role": "MAIN",
                    "node": {"id": 41, "name": {"full": "No Image"}, "image": {"large": None}},
                },
            ]
        },
    }
    assert series_from_media(media) == {
        "anilist_id": 1,
        "title": "One Piece",
        "characters": [
            {"key": "char-40", "anilist_id": 40, "name": "Luffy Monkey", "image_url": "https://x/40.png"}
        ],
    }


def test_series_from_media_falls_back_to_romaji():
    media = {"id": 2, "title": {"romaji": "Shingeki no Kyojin", "english": None}, "characters": {"edges": []}}
    assert series_from_media(media)["title"] == "Shingeki no Kyojin"


def test_merge_keeps_a_shared_character_under_the_first_series():
    result = merge(None, [series(1, character(40)), series(2, character(40), character(50))], DAY)
    assert [[c["key"] for c in s["characters"]] for s in result["series"]] == [
        ["char-40"],
        ["char-50"],
    ]
    assert result["generated_at"] == DAY and result["source"] == "AniList"


def test_merge_retires_a_character_the_fresh_run_lost():
    previous = merge(None, [series(1, character(40), character(41, "Old Name"))], "2026-01-01")
    result = merge(previous, [series(1, character(40))], DAY)
    assert result["series"][0]["characters"] == [
        character(40),
        {**character(41, "Old Name"), "retired": True},
    ]


def test_merge_keeps_a_whole_series_that_left_as_retired():
    previous = merge(None, [series(1, character(40)), series(2, character(50))], "2026-01-01")
    result = merge(previous, [series(1, character(40))], DAY)
    assert [s["anilist_id"] for s in result["series"]] == [1, 2]
    assert result["series"][1]["characters"] == [{**character(50), "retired": True}]


def test_merge_unretires_a_character_that_came_back():
    previous = {
        "generated_at": "2026-01-01",
        "source": "AniList",
        "series": [series(1, character(40), {**character(41), "retired": True})],
    }
    result = merge(previous, [series(1, character(40), character(41))], DAY)
    assert result["series"][0]["characters"] == [character(40), character(41)]


def test_merge_drops_a_retired_copy_when_the_character_moved_series():
    previous = merge(None, [series(1, character(40))], "2026-01-01")
    result = merge(previous, [series(2, character(40))], DAY)
    keys = [c["key"] for s in result["series"] for c in s["characters"]]
    assert keys == ["char-40"]
    assert result["series"][0]["anilist_id"] == 2


def test_merge_output_is_stable():
    fresh = [series(1, character(40), character(41)), series(2, character(50))]
    once = merge(None, fresh, DAY)
    assert merge(once, fresh, DAY) == once
