"""character schools: the school path for spellcasters

A spellcaster either picks spells one by one or takes whole magic schools (up to SCHOOL_LIMIT) and knows every
approved active spell in them. character_schools links a character to the schools it casts from.

Revision ID: 0030_character_schools
Revises: 0029_economy_spending
Create Date: 2026-11-27 12:00:00.000000

"""
from typing import Sequence, Union

from database.migration_ops import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0030_character_schools'
down_revision: Union[str, None] = '0029_economy_spending'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('character_schools',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('character_id', sa.BigInteger(), nullable=False),
    sa.Column('school_id', sa.BigInteger(), nullable=False),
    sa.Column('event', sa.Boolean(), nullable=False),
    sa.Column('granted_by', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['character_id'], ['characters.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['school_id'], ['magic_schools.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('character_id', 'school_id', name='uq_character_school')
    )
    op.create_index(op.f('ix_character_schools_character_id'), 'character_schools', ['character_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_character_schools_character_id'), table_name='character_schools')
    op.drop_table('character_schools')
