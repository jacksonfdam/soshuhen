"""Character avatars: the picker's list, and each picture from this installation's cache."""

from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response

from app import avatars
from app.api.routes_reader import MEDIA_TYPES
from app.config import get_settings
from app.profiles import AVATAR_KEYS
from app.reader import covers

router = APIRouter(prefix="/api/avatars", tags=["avatars"])


@router.get("")
async def catalogue() -> dict[str, Any]:
    # No AniList URL leaves the server: clients only ever ask for /image below.
    return {"original": list(AVATAR_KEYS), "series": avatars.catalogue().picker()}


@router.get("/{key}/image")
async def image(key: str, request: Request) -> Response:
    url = avatars.catalogue().image_url(key)
    if not url:
        raise HTTPException(status_code=404, detail="no such character avatar")
    root = get_settings().reader_cache_path / "avatars"
    path = covers.cached(root, url)
    if path is None:
        data = await covers.fetch(url, transport=covers.TRANSPORT)
        if data is None:
            # Nothing is stored, so the next request tries the CDN again.
            raise HTTPException(status_code=404, detail="the avatar could not be fetched")
        path = covers.store(root, url, data)
    etag = f'"{covers.key(url)}"'
    headers = {"ETag": etag, "Cache-Control": "public, max-age=86400"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(
        content=path.read_bytes(),
        media_type=MEDIA_TYPES.get(path.suffix.lstrip("."), "application/octet-stream"),
        headers=headers,
    )
