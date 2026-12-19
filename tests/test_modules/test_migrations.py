"""Runs the alembic migrations against the databases they meet in real life.

The bot builds its tables with Base.metadata.create_all() when it starts, and update.sh runs `alembic upgrade head`
before it restarts the bot. So a migration can find its table or column already there (the bot built the database, or
was restarted before the migration ran), and a migration that creates without looking fails with "already exists" and
blocks every migration after it. Two migrations with the same parent also break `alembic upgrade head` outright.

Each test gets a scratch database of its own, next to the test database, so the migrations never touch the tables
the other tests use.
"""
import os
import re
import unittest

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import NullPool
from sqlalchemy_utils import create_database, drop_database

from database.database import Base, engine

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VERSIONS = os.path.join(ROOT, "alembic", "versions")
# The last migration before the two 0030s, which production ran before the bot was restarted with the newer models.
BEFORE_0030 = "0029_economy_spending"


def alembic_config(url) -> Config :
	# No ini file: env.py would hand it to logging.config.fileConfig, which switches off the loggers other tests use.
	config = Config()
	config.set_main_option("script_location", os.path.join(ROOT, "alembic"))
	config.set_main_option("sqlalchemy.url", url.render_as_string(hide_password=False).replace("%", "%%"))
	return config


class MigrationTests(unittest.TestCase) :
	"""alembic upgrade head works whether the bot or the migrations built the tables first."""

	def setUp(self) :
		self.url = engine.url.set(database=f"{engine.url.database}_{self._testMethodName[5:20]}")
		create_database(self.url)
		self.engine = create_engine(self.url, poolclass=NullPool)
		self.config = alembic_config(self.url)

	def tearDown(self) :
		self.engine.dispose()
		drop_database(self.url)

	def bot_starts(self) :
		Base.metadata.create_all(self.engine)

	def assert_at_head(self) :
		heads = ScriptDirectory.from_config(self.config).get_heads()
		with self.engine.connect() as connection :
			applied = {row[0] for row in connection.execute(text("SELECT version_num FROM alembic_version"))}
		self.assertEqual(applied, set(heads))

	def assert_has_every_model_table(self) :
		tables = set(inspect(self.engine).get_table_names())
		self.assertEqual(set(Base.metadata.tables) - tables, set())

	def test_single_head(self) :
		heads = ScriptDirectory.from_config(self.config).get_heads()
		self.assertEqual(len(heads), 1, f"alembic has {len(heads)} heads ({', '.join(heads)}): add a merge migration")

	def test_migrations_use_the_checked_op(self) :
		plain = [name for name in sorted(os.listdir(VERSIONS)) if name.endswith(".py")
		         and re.search(r"^from alembic import op\b", open(os.path.join(VERSIONS, name), encoding="utf-8").read(),
		                       re.MULTILINE)]
		self.assertEqual(plain, [], "migrations must import op from database.migration_ops")

	def test_migrations_on_an_empty_database_then_bot(self) :
		command.upgrade(self.config, "head")
		self.bot_starts()
		self.assert_at_head()
		self.assert_has_every_model_table()

	def test_bot_built_the_database_first(self) :
		self.bot_starts()
		command.upgrade(self.config, "head")
		self.assert_at_head()
		self.assert_has_every_model_table()

	def test_bot_restarted_before_the_new_migrations(self) :
		command.upgrade(self.config, BEFORE_0030)
		with self.engine.begin() as connection :
			connection.execute(text(
				"INSERT INTO proxy_messages (message_id, first_message_id, uid, guild_id, channel_id, length, counted, "
				"xp_awarded, currency_awarded, deleted) "
				"VALUES (4, 4, 1, 2, 3, 0, false, 0, 0, false), (6, 6, 5, 2, 3, 0, false, 0, 0, false)"))
		self.bot_starts()  # makes proxy_tips and character_schools before their migrations run
		with self.engine.begin() as connection :
			connection.execute(text("INSERT INTO proxy_tips (uid, guild_id) VALUES (1, 2)"))
		command.upgrade(self.config, "head")
		self.assert_at_head()
		with self.engine.connect() as connection :
			tips = set(connection.execute(text("SELECT uid, guild_id FROM proxy_tips")).all())
		self.assertEqual(tips, {(1, 2), (5, 2)})

