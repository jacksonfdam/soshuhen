"""Character avatars served from this installation, so a client never leaves the LAN."""

import json

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app import avatars
from app.api.main import app
from app.config import get_settings
from app.reader import covers

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("READER_CACHE_PATH", str(tmp_path / "cache"))
    get_settings.cache_clear()
    path = tmp_path / "characters.json"
    path.write_text(
        json.dumps(
            {
                "series": [
                    {
                        "anilist_id": 1,
                        "title": "One Piece",
                        "characters": [
                            {"key": "char-40", "anilist_id": 40, "name": "Luffy", "image_url": "https://cdn.test/40.jpg"},
                            {
                                "key": "char-41",
                                "anilist_id": 41,
                                "name": "Zoro",
                                "image_url": "https://cdn.test/41.jpg",
                                "retired": True,
                            },
                        ],
                    }
                ]
            }
        )
    )
    catalogue = avatars.load(path)
    monkeypatch.setattr(avatars, "catalogue", lambda: catalogue)
    yield
    get_settings.cache_clear()


@pytest.fixture
def cdn(monkeypatch):
    """Answers in turn from `replies`; each is bytes or a status code."""
    state = {"calls": 0, "replies": [JPEG]}

    def handler(request: httpx.Request) -> httpx.Response:
        reply = state["replies"][min(state["calls"], len(state["replies"]) - 1)]
        state["calls"] += 1
        if isinstance(reply, int):
            return httpx.Response(reply)
        return httpx.Response(200, content=reply)

    monkeypatch.setattr(covers, "TRANSPORT", httpx.MockTransport(handler))
    return state


async def test_list_has_originals_and_active_characters_only(client):
    body = (await client.get("/api/avatars")).json()
    assert body["original"][0] == "avatar-01"
    assert len(body["original"]) == 12
    assert [c["key"] for s in body["series"] for c in s["characters"]] == ["char-40"]
    assert "cdn.test" not in json.dumps(body)


async def test_image_is_fetched_once_then_served_from_cache(client, cdn):
    first = await client.get("/api/avatars/char-40/image")
    second = await client.get("/api/avatars/char-40/image")
    assert first.status_code == second.status_code == 200
    assert first.content == JPEG
    assert first.headers["content-type"] == "image/jpeg"
    assert cdn["calls"] == 1


async def test_retired_character_is_still_served(client, cdn):
    assert (await client.get("/api/avatars/char-41/image")).status_code == 200


async def test_unknown_key_is_404_without_reaching_the_cdn(client, cdn):
    assert (await client.get("/api/avatars/char-999/image")).status_code == 404
    assert (await client.get("/api/avatars/avatar-01/image")).status_code == 404
    assert cdn["calls"] == 0


async def test_cdn_failure_is_404_and_stores_nothing(client, cdn):
    cdn["replies"] = [500, JPEG]
    assert (await client.get("/api/avatars/char-40/image")).status_code == 404
    assert (await client.get("/api/avatars/char-40/image")).status_code == 200


async def test_cdn_html_page_is_not_kept(client, cdn):
    cdn["replies"] = [b"<html>error</html>", JPEG]
    assert (await client.get("/api/avatars/char-40/image")).status_code == 404
    assert (await client.get("/api/avatars/char-40/image")).status_code == 200


async def test_matching_etag_is_304(client, cdn):
    etag = (await client.get("/api/avatars/char-40/image")).headers["etag"]
    response = await client.get("/api/avatars/char-40/image", headers={"If-None-Match": etag})
    assert response.status_code == 304


def test_two_writers_of_one_url_both_succeed(tmp_path, monkeypatch):
    # The picker and the profile row ask for the same cold picture at once; a
    # second writer finishing inside the first one's write must not leave the
    # first renaming a file that is already gone.
    original = covers.Path.write_bytes
    nested = {"done": False}

    def write_then_race(self, data):
        written = original(self, data)
        if not nested["done"]:
            nested["done"] = True
            covers.store(tmp_path / "race", "https://cdn.test/40.jpg", JPEG)
        return written

    monkeypatch.setattr(covers.Path, "write_bytes", write_then_race)
    path = covers.store(tmp_path / "race", "https://cdn.test/40.jpg", JPEG)
    assert path.read_bytes() == JPEG
    assert not list((tmp_path / "race").glob("*.part*"))
