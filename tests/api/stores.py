"""The stores the API tests run against: the in-memory store, and the SQL store on a SQLite file.

Every API test runs on both, so the SQL store is held to the same behavior as the JSON file store.
"""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "api"))

from aura_api.sql_store import SqlStore, create_schema  # noqa: E402
from aura_api.store import Store  # noqa: E402

KINDS = ["memory", "sql"]


def sqlite_connect(path):
    """A connect function for SqlStore on a SQLite file."""
    return lambda: sqlite3.connect(str(path), check_same_thread=False)


def new_sql_store(path) -> SqlStore:
    """A SqlStore on a new SQLite database at ``path``, loaded the way the first API request loads it."""
    connect = sqlite_connect(path)
    if not Path(path).exists():
        create_schema(connect(), "sqlite")
    store = SqlStore(connect)
    with store.request():
        pass
    return store


def new_store(kind: str, tmp_path) -> Store:
    return new_sql_store(tmp_path / "aura.db") if kind == "sql" else Store(None)
