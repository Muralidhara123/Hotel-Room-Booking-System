from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event, text
from sqlalchemy.engine import Engine

db = SQLAlchemy()


@event.listens_for(Engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    """Enable foreign key enforcement (including ON DELETE CASCADE) on SQLite connections."""
    module_name = type(dbapi_connection).__module__
    if "sqlite3" in module_name:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def execute_query(query, params=None):
    """
    Run a SQL statement. Commits on success, rolls back on error and re-raises.
    """
    try:
        result = db.session.execute(text(query), params or {})
        db.session.commit()
        return result
    except Exception as e:
        db.session.rollback()
        raise e


def insert_record(query, params=None):
    """
    Insert a row. Commits on success, rolls back on error and re-raises.
    """
    try:
        result = db.session.execute(text(query), params or {})
        db.session.commit()
        return result.lastrowid
    except Exception as e:
        db.session.rollback()
        raise e


def update_record(query, params=None):
    """
    Update existing rows. Commits on success, rolls back on error and re-raises.
    """
    try:
        result = db.session.execute(text(query), params or {})
        db.session.commit()
        return result.rowcount
    except Exception as e:
        db.session.rollback()
        raise e


def delete_record(query, params=None):
    """
    Delete rows. Commits on success, rolls back on error and re-raises.
    """
    try:
        result = db.session.execute(text(query), params or {})
        db.session.commit()
        return result.rowcount
    except Exception as e:
        db.session.rollback()
        raise e


def fetch_records(query, params=None):
    """
    Fetch rows for a read query.
    Returns all matching rows as a list of positional rows (tuples), NOT dictionaries.
    First column at index 0, second at index 1, etc.
    """
    result = db.session.execute(text(query), params or {})
    return [tuple(row) for row in result.fetchall()]
