"""What can be checked offline about the recordings.

They were captured by `scripts/record_comix.py` on 2026-12-20 after the site
accepted requests signed with the key the script engine produced, which is the
real proof the key and the signing port are right. The key itself is not
committed, so these only pin that the recordings still have the shapes the
parsers are written against.
"""

import json
from pathlib import Path

from app.sources.comix.keys import _MAIN_SCRIPT

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def test_search_recording_has_items_with_title_and_url():
    result = load("comix_search.json")["result"]
    assert result["items"]
    for item in result["items"]:
        assert item["title"]
        assert item["url"].startswith("/title/")
    assert "lastPage" in result["meta"]


def test_chapters_recording_has_numbers_and_chapter_urls():
    result = load("comix_chapters.json")["result"]
    assert result["items"]
    for item in result["items"]:
        assert isinstance(item["number"], int | float)
        assert "-chapter-" in item["url"]
    assert result["meta"]["page"] <= result["meta"]["lastPage"]


def test_pages_recording_has_image_urls():
    pages = load("comix_pages.json")["result"]["pages"]
    assert pages["items"]
    assert all(page["url"].startswith("https://") for page in pages["items"])


def test_home_recording_names_the_main_script():
    html = (FIXTURES / "comix_home.html").read_text()
    match = _MAIN_SCRIPT.search(html)
    assert match
    assert match.group(1).endswith(".js")


def test_signed_request_recording_names_a_key_id_and_signature():
    recorded = load("comix_signed_request.json")
    assert recorded["signature"].startswith(recorded["kid"] + "~")
