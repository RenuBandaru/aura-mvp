"""AURA's data in a SQL database (Azure SQL in Azure, SQLite in the tests).

:class:`SqlStore` has the same methods as :class:`aura_api.store.Store`, so nothing else changes. The data
keeps the same shape (one dictionary, camelCase keys); only where it is saved differs:

========================  =====================================================================
Table                     What one row holds
========================  =====================================================================
``aura_cases``            a use case (``item_id`` is ``UC-1003``)
``aura_tools``            an AI tool
``aura_files``            an uploaded file
``aura_people``           a person, with ``email`` and ``entra_id`` as columns for lookups
``aura_versions``         a saved rules version (``item_id`` is its number)
``aura_settings``         everything else, one row per top-level key: ``rules``, ``meta``, ``org``
``aura_state``            one row: the revision number, raised by every save
========================  =====================================================================

Each row's ``body`` is the item as JSON text, written with ``js_json`` like the JSON file, so audit hashes
are the same. New fields on a use case, the form, the rules or the organization need no schema change.
``sort_order`` keeps list order, which matters (the first Governance lead on the list chairs the panel).

**Several copies of the API.** Azure can run more than one, so every request starts with :meth:`begin`,
which reads the revision and reloads the data only if another copy saved since. :meth:`save` writes only
the rows that changed, in one transaction, and only if the revision is still the one this copy loaded.
Otherwise nothing is written and :class:`~aura_api.store.Conflict` is raised; the API answers 409 and the
person tries again, with fresh data.
"""

from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from typing import Callable

import aura_engine as E

from .store import Conflict, Store, migrate

# Lists in the data, saved one item per row: (data key, table, field that identifies an item).
ROW_TABLES = [("cases", "aura_cases", "id"), ("tools", "aura_tools", "id"), ("files", "aura_files", "id"),
              ("people", "aura_people", "id"), ("versions", "aura_versions", "n")]
SETTINGS = "aura_settings"
STATE = "aura_state"


def schema(dialect: str = "mssql") -> list[str]:
    """The CREATE TABLE statements. ``dialect`` is ``mssql`` (Azure SQL) or ``sqlite`` (tests, local tries).

    ``api/sql/schema.sql`` is the ``mssql`` version; a test checks the two stay the same.
    """
    text, key = ("NVARCHAR(MAX)", "NVARCHAR(200)") if dialect == "mssql" else ("TEXT", "TEXT")
    out = [f"CREATE TABLE {STATE} (id INT NOT NULL PRIMARY KEY, revision INT NOT NULL)",
           f"CREATE TABLE {SETTINGS} (name {key} NOT NULL PRIMARY KEY, body {text} NOT NULL)"]
    for _, table, _ in ROW_TABLES:
        extra = f", email {key} NULL, entra_id {key} NULL" if table == "aura_people" else ""
        out.append(f"CREATE TABLE {table} (item_id {key} NOT NULL PRIMARY KEY, sort_order INT NOT NULL, body {text} NOT NULL{extra})")
    out += ["CREATE INDEX ix_aura_people_email ON aura_people (email)",
            "CREATE INDEX ix_aura_people_entra_id ON aura_people (entra_id)"]
    return out


def schema_script() -> str:
    """``api/sql/schema.sql``: run once on a new Azure SQL database, before the API first starts."""
    return ("-- AURA tables for Azure SQL. Run once on an empty database (see docs/code-guide.md, \"Azure SQL\").\n"
            "-- Made by aura_api.sql_store.schema(\"mssql\"); change that function, not this file.\n\n"
            + "".join(s + ";\nGO\n" for s in schema("mssql")))


def create_schema(conn, dialect: str) -> None:
    """Create the tables on an empty database (the tests and local tries; Azure uses schema.sql)."""
    cur = conn.cursor()
    for s in schema(dialect):
        cur.execute(s)
    conn.commit()


class SqlStore(Store):
    """The app's data in SQL. ``connect`` returns a new DB-API connection (``?`` parameters)."""

    kind = "sql"  # shown on the Data and demo page

    def __init__(self, connect: Callable[[], object]):
        # Not Store.__init__: nothing is loaded or built until the first request calls begin().
        self.path = None
        self.lock = threading.RLock()
        self.data = {}
        self._connect = connect
        self._conn = None
        self.revision: int | None = None  # the revision self.data was loaded at; None means load again
        self._saved: dict[str, dict[str, tuple]] = {}  # table -> item_id -> (position, body), as last read or written

    # ---- connection ----

    def _cursor(self):
        if self._conn is None:
            self._conn = self._connect()
        return self._conn.cursor()

    def _drop_connection(self) -> None:
        try:
            if self._conn is not None:
                self._conn.close()
        except Exception:
            pass
        self._conn = None

    # ---- one request ----

    @contextmanager
    def request(self):
        """Run one API request: one at a time in this copy, on data as fresh as the database's."""
        with self.lock:
            self.begin()
            yield

    def begin(self) -> None:
        """Reload the data if another copy of the API saved since this one last loaded or saved it."""
        try:
            rev = self._read_revision()
        except Exception:  # the connection may have dropped while idle: connect again, once
            self._drop_connection()
            rev = self._read_revision()
        if rev is None:  # a new, empty database: start from the sample data, like a missing JSON file
            self.revision = None
            self.reset()  # saves, which writes every row and revision 1
        elif rev != self.revision:
            self._load(rev)
        self.activate()

    def _read_revision(self) -> int | None:
        cur = self._cursor()
        cur.execute(f"SELECT revision FROM {STATE} WHERE id = 1")
        row = cur.fetchone()
        self._conn.commit()  # end the read, so no transaction stays open between requests
        return int(row[0]) if row else None

    def _load(self, rev: int) -> None:
        cur = self._cursor()
        data: dict = {}
        saved: dict[str, dict[str, tuple]] = {}
        cur.execute(f"SELECT name, body FROM {SETTINGS}")
        saved[SETTINGS] = {}
        for name, body in cur.fetchall():
            data[name] = json.loads(body)
            saved[SETTINGS][name] = (0, body)
        for key, table, _ in ROW_TABLES:
            cur.execute(f"SELECT item_id, sort_order, body FROM {table} ORDER BY sort_order")
            rows = cur.fetchall()
            data[key] = [json.loads(body) for _, _, body in rows]
            saved[table] = {item_id: (position, body) for item_id, position, body in rows}
        self._conn.commit()
        order = ["cases", "tools", "files", "rules", "versions", "meta", "people", "org"]  # as the JSON file has them
        data = {k: data[k] for k in order if k in data} | {k: v for k, v in data.items() if k not in order}
        self.data = migrate(data)
        self._saved = saved
        self.revision = rev  # anything migrate() changed differs from self._saved, so the next save writes it

    # ---- saving ----

    def _rows(self) -> dict[str, dict[str, tuple]]:
        """What should be in each table now: table -> item_id -> (position, body, extra columns)."""
        out: dict[str, dict[str, tuple]] = {}
        for key, table, field in ROW_TABLES:
            rows = {}
            for i, item in enumerate(self.data.get(key) or []):
                extra = ((item.get("email") or "").lower() or None, item.get("entraId") or None) if table == "aura_people" else ()
                rows[str(item[field])] = (i, E.js_json(item), *extra)
            out[table] = rows
        listed = {key for key, _, _ in ROW_TABLES}
        out[SETTINGS] = {name: (0, E.js_json(v)) for name, v in self.data.items() if name not in listed}
        return out

    def save(self) -> None:
        """Write the rows that changed, and raise the revision, in one transaction. Raises Conflict if
        another copy of the API saved since this one loaded."""
        want = self._rows()
        cur = self._cursor()
        try:
            if self.revision is None:  # the first save on an empty database (fails if another copy got there first)
                cur.execute(f"INSERT INTO {STATE} (id, revision) VALUES (1, 1)")
                new_rev = 1
            else:
                cur.execute(f"UPDATE {STATE} SET revision = revision + 1 WHERE id = 1 AND revision = ?", (self.revision,))
                if cur.rowcount != 1:
                    raise Conflict()
                new_rev = self.revision + 1
            for table, rows in want.items():
                had = self._saved.get(table, {}) if self.revision is not None else None
                self._write_table(cur, table, rows, had)
            self._conn.commit()
        except BaseException:
            try:
                self._conn.rollback()
            except Exception:
                self._drop_connection()
            self.revision = None  # this copy's data no longer matches the database: load it again next time
            self._saved = {}
            raise
        self.revision = new_rev
        self._saved = {t: {k: r[:2] for k, r in rows.items()} for t, rows in want.items()}

    def _write_table(self, cur, table: str, rows: dict[str, tuple], had: dict[str, tuple] | None) -> None:
        """Bring one table to ``rows``. ``had`` is what it held after the last load or save (None: unknown, rewrite it)."""
        key = "name" if table == SETTINGS else "item_id"
        if had is None:
            cur.execute(f"DELETE FROM {table}")
            had = {}
        for item_id in had.keys() - rows.keys():
            cur.execute(f"DELETE FROM {table} WHERE {key} = ?", (item_id,))
        for item_id, row in rows.items():
            if had.get(item_id) == row[:2]:
                continue  # unchanged
            if item_id in had:
                cur.execute(f"DELETE FROM {table} WHERE {key} = ?", (item_id,))
            if table == SETTINGS:
                cur.execute(f"INSERT INTO {table} (name, body) VALUES (?, ?)", (item_id, row[1]))
            elif table == "aura_people":
                cur.execute(f"INSERT INTO {table} (item_id, sort_order, body, email, entra_id) VALUES (?, ?, ?, ?, ?)", (item_id, *row))
            else:
                cur.execute(f"INSERT INTO {table} (item_id, sort_order, body) VALUES (?, ?, ?)", (item_id, *row))
