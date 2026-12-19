"""merge the two 0030 migrations

0030_proxy_tips and 0030_character_schools were made on separate branches and both come after 0029_economy_spending,
which gave alembic two heads: `alembic upgrade head` then refuses to run. This revision joins them and changes nothing
itself. Neither 0030 is renamed, since real databases may have applied either one.

Revision ID: 0031_merge_0030_heads
Revises: 0030_proxy_tips, 0030_character_schools
Create Date: 2026-12-19 12:00:00.000000

"""
from typing import Sequence, Union


# revision identifiers, used by Alembic.
revision: str = '0031_merge_0030_heads'
down_revision: Union[str, Sequence[str], None] = ('0030_proxy_tips', '0030_character_schools')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
