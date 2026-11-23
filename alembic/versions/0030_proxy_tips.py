"""proxy tips: who was sent the controls for character posts

The proxy_tips table records, per member and server, that the bot DMed them how to edit (✏️), delete (❌) and look up
(❓) character posts after their first one. Members who already posted as a character before this migration are filled
in, so only new posters get the message.

Revision ID: 0030_proxy_tips
Revises: 0029_economy_spending
Create Date: 2026-11-23 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0030_proxy_tips'
down_revision: Union[str, None] = '0029_economy_spending'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('proxy_tips',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('uid', sa.BigInteger(), nullable=False),
    sa.Column('guild_id', sa.BigInteger(), nullable=False),
    sa.Column('sent_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('uid', 'guild_id', name='uq_proxy_tips_uid_guild')
    )
    op.execute("INSERT INTO proxy_tips (uid, guild_id) SELECT DISTINCT uid, guild_id FROM proxy_messages")


def downgrade() -> None:
    op.drop_table('proxy_tips')
