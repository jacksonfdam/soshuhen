"""Comix's JSON readers, against the recordings and small inline payloads."""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from app.sources.comix import parse

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def test_titles_are_scored_and_sorted_best_first():
    payload = load("comix_search.json")
    names = [item["title"] for item in payload["result"]["items"]]
    candidates = parse.parse_titles(payload, [names[-1]])
    assert candidates[0].title == names[-1]
    assert [c.score for c in candidates] == sorted((c.score for c in candidates), reverse=True)
    assert len(candidates) == len(names)


def test_candidate_urls_and_covers_are_absolute():
    candidate = parse.parse_titles(load("comix_search.json"), ["solo"])[0]
    assert candidate.source_site == "comix"
    assert candidate.source_url.startswith("https://comix.li/title/")
    assert candidate.cover_url and candidate.cover_url.startswith("https://comix.li/images/")


def test_titles_without_title_or_url_are_skipped():
    payload = {"result": {"items": [{"url": "/title/a-b"}, {"title": "X"}, {"title": "Y", "url": "/title/c-d"}]}}
    assert [c.title for c in parse.parse_titles(payload, ["y"])] == ["Y"]


def test_chapter_numbers_stay_exact_decimals():
    payload = {
        "result": {
            "items": [
                {"number": 10.5, "volume": 0, "name": "", "url": "/title/a-b/11-chapter-10-5"},
                {"number": 0, "volume": 2, "name": "Prologue", "url": "/title/a-b/12-chapter-0"},
                {"number": None, "url": "/title/a-b/13-chapter-x"},
                {"number": "n/a", "url": "/title/a-b/14-chapter-y"},
            ]
        }
    }
    chapters = parse.parse_chapters(payload)
    assert [c.number for c in chapters] == [Decimal("10.5"), Decimal("0")]
    assert chapters[0].title is None and chapters[0].volume is None
    assert chapters[1].title == "Prologue" and chapters[1].volume == "2"
    assert chapters[0].url == "https://comix.li/title/a-b/11-chapter-10-5"


def test_chapter_recording_parses_every_item():
    payload = load("comix_chapters.json")
    chapters = parse.parse_chapters(payload)
    assert len(chapters) == len(payload["result"]["items"])
    assert all(c.url.startswith("https://comix.li/title/") for c in chapters)


def test_has_more_follows_the_meta():
    assert parse.has_more({"result": {"meta": {"page": 1, "lastPage": 2}}})
    assert not parse.has_more({"result": {"meta": {"page": 2, "lastPage": 2}}})
    assert not parse.has_more({"result": {}})


def test_pages_are_the_recorded_urls_without_headers():
    pages = parse.parse_pages(load("comix_pages.json"))
    assert pages and all(p.url.startswith("https://") and p.headers == {} for p in pages)


@pytest.mark.parametrize(
    "url",
    [
        "https://comix.to/title/1vj2d-dawn-of-vengeance",
        "https://comix.li/title/1vj2d-dawn-of-vengeance/55-chapter-3",
        "https://www.comix.ws/title/1vj2d-dawn-of-vengeance",
        "https://comix.st/title/1vj2d-dawn-of-vengeance",
        "/title/1vj2d-dawn-of-vengeance",
    ],
)
def test_title_id_accepts_every_host_and_a_bare_path(url):
    assert parse.title_id(url) == "1vj2d"


@pytest.mark.parametrize("url", ["https://example.com/title/1vj2d-x", "https://comix.li/", "x"])
def test_title_id_rejects_foreign_or_malformed_urls(url):
    with pytest.raises(ValueError):
        parse.title_id(url)


def test_chapter_id_is_the_number_before_chapter_slug():
    recorded = parse.parse_chapters(load("comix_chapters.json"))[0]
    assert parse.chapter_id(recorded.url).isdigit()
    assert parse.chapter_id("https://comix.li/title/a-b/8273948-chapter-38") == "8273948"
