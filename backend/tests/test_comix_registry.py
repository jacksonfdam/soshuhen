"""Comix is built by the registry from a catalogue row and a stored cookie."""

import pytest
from sqlalchemy import text

from app import settings_store
from app.db import get_sessionmaker
from app.sources import registry
from app.sources.comix.source import ComixSource

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
async def clean():
    async with get_sessionmaker()() as session:
        await session.execute(
            text("delete from setting where key = :key"), {"key": settings_store.COMIX_WAF_PASS}
        )
        await session.commit()
    yield


async def test_comix_is_a_native_site_this_deployment_can_run():
    assert "comix" in registry.native_keys()


async def test_the_catalogue_row_is_seeded_but_not_enabled():
    async with get_sessionmaker()() as session:
        row = (
            await session.execute(
                text(
                    """
                    select c.name, c.template, c.base_url, c.nsfw, c.rate_limit,
                           (select count(*) from source_pref p where p.key = c.key) as prefs
                      from site_catalogue c where c.key = 'comix'
                    """
                )
            )
        ).one()
    assert row.template == "native"
    assert row.base_url == "https://comix.li"
    assert row.nsfw is True
    assert row.rate_limit == {"permits": 2, "period_seconds": 1}
    assert row.prefs == 0


async def test_configured_natives_builds_comix_with_the_stored_cookie():
    async with get_sessionmaker()() as session:
        await settings_store.set_value(session, settings_store.COMIX_WAF_PASS, "pasted")
        await session.commit()
        natives = await registry._configured_natives(session)
    source = natives["comix"]
    assert isinstance(source, ComixSource)
    assert source.client._client.cookies.get("waf_pass") == "pasted"


async def test_waf_pass_is_listed_with_the_other_settings():
    async with get_sessionmaker()() as session:
        assert settings_store.COMIX_WAF_PASS in await settings_store.all_settings(session)
