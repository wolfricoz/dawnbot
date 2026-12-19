"""Schema operations for alembic migrations that check the database before they change it.

The bot runs Base.metadata.create_all() when it starts, so a table, column or index a migration adds may already be
there: on a database the bot built itself, on production where the bot was restarted before `alembic upgrade head`
ran, or after a migration run that stopped halfway. A plain op.create_table() or op.add_column() then fails with
"already exists" and blocks every migration after it.

Every migration imports op from here instead of from alembic:

	from database.migration_ops import op

It works like alembic's op, but:
  * create_table on a table that exists leaves the table alone (the bot built it from the current models, which
    already hold what the migration would add); add_column, create_index, create_foreign_key and
    create_unique_constraint skip what is already there.
  * drop_table, drop_column, drop_index and drop_constraint skip what is already gone.
  * alter_column skips a column that is not there, and a rename whose new name already exists.
  * execute, get_bind, f and everything else go straight to alembic.

Data changes (op.execute) are not checked: write them so they can run twice, or guard them with has_table and
has_column, which this module also exports.

When alembic only writes SQL (`alembic upgrade --sql`) there is no database to look at, so every operation is passed
through unchanged.
"""
import logging

import sqlalchemy as sa
from alembic import context
from alembic import op as _op

log = logging.getLogger("alembic.runtime.migration")


def _offline() -> bool :
	return context.is_offline_mode()


def _inspector() :
	# A new inspector every time: inspectors cache what they read, and the schema changes as the migration runs.
	return sa.inspect(_op.get_bind())


def _name(name) -> str | None :
	return None if name is None else str(name)


def _column_names(columns) -> tuple | None :
	"""The plain column names, or None when an entry is an expression such as lower(name)."""
	names = []
	for column in columns :
		if not isinstance(column, str) :
			return None
		names.append(column)
	return tuple(names)


def has_table(table: str) -> bool :
	return _inspector().has_table(table)


def has_column(table: str, column: str) -> bool :
	inspector = _inspector()
	return inspector.has_table(table) and column in {entry["name"] for entry in inspector.get_columns(table)}


def _indexes(table: str) -> list[dict] :
	"""Indexes and unique constraints of a table; Postgres backs both with an index."""
	inspector = _inspector()
	if not inspector.has_table(table) :
		return []
	return inspector.get_indexes(table) + inspector.get_unique_constraints(table)


def _has_index(table: str, name, columns=None) -> bool :
	columns = _column_names(columns or [])
	for index in _indexes(table) :
		if _name(name) is not None and index.get("name") == _name(name) :
			return True
		if columns and tuple(index.get("column_names") or ()) == columns :
			return True
	return False


def _constraint_names(table: str) -> set[str] :
	inspector = _inspector()
	if not inspector.has_table(table) :
		return set()
	names = {entry.get("name") for entry in inspector.get_foreign_keys(table)}
	names |= {entry.get("name") for entry in inspector.get_unique_constraints(table)}
	names |= {entry.get("name") for entry in inspector.get_check_constraints(table)}
	names.add(inspector.get_pk_constraint(table).get("name"))
	return {name for name in names if name}


def _skip(message: str, *args) -> None :
	log.info("Skipped: " + message, *args)


class _SafeOperations :
	"""alembic's op, with checks before each schema change (see the module docstring)."""

	def __getattr__(self, attribute) :
		return getattr(_op, attribute)

	@staticmethod
	def create_table(table_name: str, *columns, **kw) :
		if not _offline() and has_table(table_name) :
			_skip("table %s already exists", table_name)
			return None
		return _op.create_table(table_name, *columns, **kw)

	@staticmethod
	def drop_table(table_name: str, **kw) :
		if not _offline() and not has_table(table_name) :
			_skip("table %s is already gone", table_name)
			return None
		return _op.drop_table(table_name, **kw)

	@staticmethod
	def add_column(table_name: str, column: sa.Column, **kw) :
		if not _offline() and has_column(table_name, column.name) :
			_skip("column %s.%s already exists", table_name, column.name)
			return None
		return _op.add_column(table_name, column, **kw)

	@staticmethod
	def drop_column(table_name: str, column_name: str, **kw) :
		if not _offline() and not has_column(table_name, column_name) :
			_skip("column %s.%s is already gone", table_name, column_name)
			return None
		return _op.drop_column(table_name, column_name, **kw)

	@staticmethod
	def alter_column(table_name: str, column_name: str, **kw) :
		if not _offline() :
			new_name = kw.get("new_column_name")
			if new_name and has_column(table_name, new_name) and not has_column(table_name, column_name) :
				_skip("column %s.%s is already named %s", table_name, column_name, new_name)
				return None
			if not has_column(table_name, column_name) :
				_skip("column %s.%s is not there to alter", table_name, column_name)
				return None
		return _op.alter_column(table_name, column_name, **kw)

	@staticmethod
	def create_index(index_name, table_name: str, columns, **kw) :
		if not _offline() and _has_index(table_name, index_name, columns) :
			_skip("index %s on %s already exists", index_name, table_name)
			return None
		return _op.create_index(index_name, table_name, columns, **kw)

	@staticmethod
	def drop_index(index_name, table_name: str | None = None, **kw) :
		if not _offline() and table_name is not None and not _has_index(table_name, index_name) :
			_skip("index %s on %s is already gone", index_name, table_name)
			return None
		return _op.drop_index(index_name, table_name=table_name, **kw)

	@staticmethod
	def create_unique_constraint(constraint_name, table_name: str, columns, **kw) :
		if not _offline() and _has_index(table_name, constraint_name, columns) :
			_skip("unique constraint %s on %s already exists", constraint_name, table_name)
			return None
		return _op.create_unique_constraint(constraint_name, table_name, columns, **kw)

	@staticmethod
	def create_foreign_key(constraint_name, source_table: str, referent_table: str, local_cols, remote_cols, **kw) :
		if not _offline() and has_table(source_table) :
			for key in _inspector().get_foreign_keys(source_table) :
				same_name = constraint_name is not None and key.get("name") == _name(constraint_name)
				same_link = (key.get("referred_table") == referent_table
				             and list(key.get("constrained_columns") or []) == list(local_cols))
				if same_name or same_link :
					_skip("foreign key %s on %s already exists", constraint_name, source_table)
					return None
		return _op.create_foreign_key(constraint_name, source_table, referent_table, local_cols, remote_cols, **kw)

	@staticmethod
	def drop_constraint(constraint_name, table_name: str, type_: str | None = None, **kw) :
		if not _offline() and _name(constraint_name) not in _constraint_names(table_name) :
			_skip("constraint %s on %s is already gone", constraint_name, table_name)
			return None
		return _op.drop_constraint(constraint_name, table_name, type_=type_, **kw)


op = _SafeOperations()
