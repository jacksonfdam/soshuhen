"""Readers for Comix's JSON, kept pure so they can be tested from recordings.

Shapes were read from answers recorded on 2026-12-20 (`scripts/record_comix.py`),
not from the extension's DTOs; where the two differ the recording wins.
"""

from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urljoin, urlsplit

from app.sources.base import Candidate, ChapterRef, PageRef
from app.text_utils import best_similarity

SITE = "comix"
BASE_URL = "https://comix.li"

# The site lives under several names and has moved before; a mapping stored from
# an old one must still resolve, so every known host is accepted on the way in.
HOSTS = frozenset({"comix.li", "comix.ws", "comix.st", "comix.to"})


def parse_titles(payload: dict[str, Any], titles: list[str]) -> list[Candidate]:
    candidates: list[Candidate] = []
    for item in (payload.get("result") or {}).get("items") or []:
        name, url = item.get("title"), item.get("url")
        if not name or not url:
            continue
        poster = item.get("poster") or {}
        cover = poster.get("large") or poster.get("medium")
        candidates.append(
            Candidate(
                source_site=SITE,
                source_url=urljoin(BASE_URL, url),
                title=name,
                cover_url=urljoin(BASE_URL, cover) if cover else None,
                chapter_count=_int_or_none(item.get("latestChapter")),
                year=_int_or_none(item.get("year")),
                score=max((best_similarity([name], t) for t in titles), default=0.0),
                alt_titles=[a for a in item.get("altTitles") or [] if isinstance(a, str)],
            )
        )
    return sorted(candidates, key=lambda c: c.score, reverse=True)


def parse_chapters(payload: dict[str, Any]) -> list[ChapterRef]:
    chapters: list[ChapterRef] = []
    for item in (payload.get("result") or {}).get("items") or []:
        number = _decimal_or_none(item.get("number"))
        url = item.get("url")
        if number is None or not url:
            continue
        volume = _int_or_none(item.get("volume"))
        chapters.append(
            ChapterRef(
                number=number,
                url=urljoin(BASE_URL, url),
                title=item.get("name") or None,
                volume=str(volume) if volume and volume > 0 else None,
                language=item.get("language") or "en",
            )
        )
    return chapters


def has_more(payload: dict[str, Any]) -> bool:
    meta = (payload.get("result") or {}).get("meta") or {}
    page, last = _int_or_none(meta.get("page")), _int_or_none(meta.get("lastPage"))
    return page is not None and last is not None and page < last


def parse_pages(payload: dict[str, Any]) -> list[PageRef]:
    pages = ((payload.get("result") or {}).get("pages") or {}).get("items") or []
    return [PageRef(url=p["url"]) for p in pages if p.get("url")]


def title_id(url: str) -> str:
    """`/title/1vj2d-dawn-of-vengeance` on any known host -> `1vj2d`."""
    parts = urlsplit(url)
    if parts.netloc and parts.netloc.removeprefix("www.") not in HOSTS:
        raise ValueError(f"not a comix url: {url}")
    segments = [s for s in parts.path.split("/") if s]
    if len(segments) < 2 or segments[0] != "title" or not segments[1].partition("-")[0]:
        raise ValueError(f"not a comix title url: {url}")
    return segments[1].partition("-")[0]


def chapter_id(url: str) -> str:
    last = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    found = last.partition("-chapter-")[0]
    if not found:
        raise ValueError(f"not a comix chapter url: {url}")
    return found


def _int_or_none(value: Any) -> int | None:
    # Counts arrive as numbers, strings, or empty strings; an empty one reaching
    # an integer column fails at bind time, far from here.
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _decimal_or_none(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None
