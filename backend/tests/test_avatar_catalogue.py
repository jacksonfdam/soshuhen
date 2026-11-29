"""The committed catalogue as the server reads it."""

import json
import logging

from app.avatars import load


def write(tmp_path, series):
    path = tmp_path / "characters.json"
    path.write_text(json.dumps({"generated_at": "2026-11-29", "source": "AniList", "series": series}))
    return path


LUFFY = {"key": "char-40", "anilist_id": 40, "name": "Luffy Monkey", "image_url": "https://x/40.png"}
ZORO = {"key": "char-41", "anilist_id": 41, "name": "Zoro", "image_url": "https://x/41.png", "retired": True}


def test_load_missing_file_is_empty(tmp_path, caplog):
    caplog.set_level(logging.ERROR)
    catalogue = load(tmp_path / "none.json")
    assert catalogue.picker() == []
    assert catalogue.knows("char-1") is False
    assert "avatar catalogue" in caplog.text


def test_load_malformed_file_is_empty(tmp_path):
    path = tmp_path / "characters.json"
    path.write_text("{not json")
    assert load(path).picker() == []


def test_retired_is_known_and_served_but_not_offered(tmp_path):
    catalogue = load(write(tmp_path, [{"anilist_id": 1, "title": "One Piece", "characters": [LUFFY, ZORO]}]))
    assert catalogue.knows("char-41")
    assert catalogue.image_url("char-41") == "https://x/41.png"
    assert catalogue.image_url("char-999") is None
    assert catalogue.picker() == [
        {"anilist_id": 1, "title": "One Piece", "characters": [{"key": "char-40", "name": "Luffy Monkey"}]}
    ]


def test_series_with_only_retired_characters_is_not_offered(tmp_path):
    catalogue = load(write(tmp_path, [{"anilist_id": 1, "title": "One Piece", "characters": [ZORO]}]))
    assert catalogue.picker() == []
    assert catalogue.knows("char-41")
