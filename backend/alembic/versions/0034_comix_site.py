"""add comix to the catalogue, disabled

Revision ID: 0034_comix_site
Revises: 0033_profiles
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034_comix_site"
down_revision: str | None = "0033_profiles"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Module-level so the test suite can replay exactly this statement: other tests
# truncate site_catalogue, and a copy of the row in a test would drift from it.
#
# Keyed `comix`, not by its domain: the site has already moved once (comix.to to
# comix.li) and a native row is keyed by the source's own site. nsfw is true
# because upstream marks the content warning MIXED; what the interface does with
# that belongs to the settings screen.
CATALOGUE = sa.text(
    """
        insert into site_catalogue
            (key, name, template, base_url, lang, nsfw, overrides, rate_limit,
             version, hand_ported)
        values
            ('comix', 'Comix', 'native', 'https://comix.li', 'en', true,
             '{}'::jsonb, '{"permits": 2, "period_seconds": 1}'::jsonb, '1.0.0', true)
        on conflict (key) do nothing
        """
)


def upgrade() -> None:
    op.execute(CATALOGUE)
    # No source_pref row, so it is not enabled and not registered: a source that
    # is on but cannot answer is worse than one the reader turns on deliberately.
    op.execute("delete from source_pref where key = 'comix'")


def downgrade() -> None:
    op.execute("delete from source_pref where key = 'comix'")
    op.execute("delete from site_catalogue where key = 'comix'")
