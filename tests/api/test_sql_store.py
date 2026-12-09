"""The SQL store (Azure SQL in Azure), tested on SQLite: saving, reloading, two copies of the API, conflicts.

The other API tests already run every endpoint on this store too (see stores.py).
"""

import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "api"))

from aura_api.routes import dispatch  # noqa: E402
from aura_api.sql_store import SqlStore, schema_script  # noqa: E402
from aura_api.store import Conflict  # noqa: E402
from aura_engine.jsx import js_json  # noqa: E402

from .stores import new_sql_store, sqlite_connect  # noqa: E402

NOW = "1793804400000"
ROOT = Path(__file__).resolve().parents[2]
NEW_CASE = {"title": "Pump failure alerts", "idea": "Predict pump failures from vibration data."}


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setenv("AURA_FIXED_NOW", NOW)


def call(store, method, path, pid="p_admin", body=None):
    return dispatch(store, method, path, {}, body, {"X-Aura-Person": pid})


def fresh_copy(path) -> SqlStore:
    """A second copy of the API on the same database, as Azure runs when it scales out."""
    return new_sql_store(path)


def test_schema_sql_matches_the_code():
    assert (ROOT / "api" / "sql" / "schema.sql").read_text(encoding="utf-8") == schema_script()


def test_an_empty_database_starts_with_the_sample_data(tmp_path):
    store = new_sql_store(tmp_path / "aura.db")
    db = sqlite3.connect(tmp_path / "aura.db")
    assert db.execute("SELECT revision FROM aura_state").fetchone() == (1,)
    assert db.execute("SELECT COUNT(*) FROM aura_cases").fetchone() == (18,)
    assert db.execute("SELECT COUNT(*) FROM aura_people").fetchone() == (len(store.people),)
    assert {r[0] for r in db.execute("SELECT name FROM aura_settings")} == {"rules", "meta", "org"}
    assert call(store, "GET", "/api/admin/info")[1]["storage"] == "sql"


def test_data_reloads_exactly_as_saved(tmp_path):
    a = new_sql_store(tmp_path / "aura.db")
    assert call(a, "POST", "/api/cases", pid="p_priya", body=NEW_CASE)[0] == 200
    assert call(a, "POST", "/api/admin/clock", body={"days": 2})[0] == 200
    b = fresh_copy(tmp_path / "aura.db")
    assert js_json(b.data) == js_json(a.data)  # same text, so the same audit hashes
    assert [p["id"] for p in b.people] == [p["id"] for p in a.people]  # list order is kept
    _, checked = call(b, "POST", "/api/audit/verify")
    assert all(r["ok"] for r in checked["results"])


def test_a_second_copy_sees_changes_on_its_next_request(tmp_path):
    a = new_sql_store(tmp_path / "aura.db")
    b = fresh_copy(tmp_path / "aura.db")
    _, made = call(a, "POST", "/api/cases", pid="p_priya", body=NEW_CASE)
    status, seen = call(b, "GET", "/api/cases/" + made["case"]["id"], pid="p_priya")
    assert status == 200 and seen["case"]["title"] == "Pump failure alerts"


def test_saving_on_stale_data_is_refused_and_the_next_request_reloads(tmp_path):
    a = new_sql_store(tmp_path / "aura.db")
    b = fresh_copy(tmp_path / "aura.db")
    assert call(b, "POST", "/api/admin/clock", body={"days": 5})[0] == 200  # b saves first (revision 2)
    a.data["meta"]["clockOffsetMs"] = 86400000  # a still has revision 1 and must not overwrite b
    with pytest.raises(Conflict):
        a.save()
    assert a.revision is None  # a reloads on its next request
    assert call(a, "GET", "/api/bootstrap")[1]["clockOffsetMs"] == 5 * 86400000
    assert call(a, "POST", "/api/admin/clock", body={"days": 1})[0] == 200
    assert call(b, "GET", "/api/bootstrap")[1]["clockOffsetMs"] == 6 * 86400000  # b sees a's change


def test_dispatch_answers_409_on_a_conflict(tmp_path, monkeypatch):
    a = new_sql_store(tmp_path / "aura.db")
    b = fresh_copy(tmp_path / "aura.db")
    real_begin = a.begin

    def begin_then_b_saves():
        real_begin()
        call(b, "POST", "/api/admin/clock", body={"days": 4})  # lands between a's load and a's save

    monkeypatch.setattr(a, "begin", begin_then_b_saves)
    status, out = call(a, "POST", "/api/admin/clock", body={"days": 1})
    assert status == 409 and "Reload the page and try again" in out["error"]
    monkeypatch.setattr(a, "begin", real_begin)
    assert call(a, "GET", "/api/bootstrap")[1]["clockOffsetMs"] == 4 * 86400000  # a reloaded b's change


def test_a_change_writes_only_the_rows_that_changed(tmp_path):
    store = new_sql_store(tmp_path / "aura.db")
    seen = []
    connect = sqlite_connect(tmp_path / "aura.db")

    class Recording:
        def __init__(self):
            self.conn = connect()

        def cursor(self):
            cur = self.conn.cursor()

            class Cur:
                rowcount = property(lambda s: cur.rowcount)

                def execute(self, sql, params=()):
                    seen.append(sql)
                    return cur.execute(sql, params)

                def fetchone(self):
                    return cur.fetchone()

                def fetchall(self):
                    return cur.fetchall()
            return Cur()

        def __getattr__(self, name):
            return getattr(self.conn, name)

    store._connect, store._conn = Recording, None
    call(store, "POST", "/api/admin/clock", body={"days": 1})
    writes = [s for s in seen if not s.startswith("SELECT")]
    assert all("aura_people" not in s and "aura_cases" not in s and "aura_versions" not in s for s in writes)
    assert any("aura_settings" in s for s in writes)


def test_people_columns_hold_email_and_entra_id(tmp_path):
    store = new_sql_store(tmp_path / "aura.db")
    p = store.person("p_sam")
    p["email"], p["entraId"] = "Sam.Example@Example.com", "oid-sam"
    with store.request():
        store.save()
    row = sqlite3.connect(tmp_path / "aura.db").execute("SELECT email, entra_id FROM aura_people WHERE item_id = 'p_sam'").fetchone()
    assert row == ("sam.example@example.com", "oid-sam")


def test_a_backup_from_the_file_store_restores_into_sql(tmp_path):
    from aura_api.store import Store
    old = Store(tmp_path / "aura.json")
    call(old, "POST", "/api/cases", pid="p_priya", body=NEW_CASE)
    backup = call(old, "GET", "/api/admin/backup")[1]["json"]
    sql = new_sql_store(tmp_path / "aura.db")
    assert call(sql, "POST", "/api/admin/restore", body={"data": backup})[0] == 200
    again = fresh_copy(tmp_path / "aura.db")
    assert [c["id"] for c in again.cases] == [c["id"] for c in old.cases]
    assert js_json(again.cases) == js_json(old.cases)
