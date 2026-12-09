"""Microsoft Entra sign-in: matching the signed-in user to the People list. Every name and email is invented."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "api"))

from aura_api import auth  # noqa: E402
from aura_api.routes import dispatch  # noqa: E402

from .stores import KINDS, new_store  # noqa: E402
from aura_api.store import Store  # noqa: E402

NOW = "1793804400000"


@pytest.fixture(params=KINDS)
def api(monkeypatch, request, tmp_path):
    monkeypatch.setenv("AURA_FIXED_NOW", NOW)
    monkeypatch.setenv("AURA_AUTH", "entra")
    store = new_store(request.param, tmp_path)

    def call(method, path, email=None, entra_id=None, name="", body=None, headers=None, **query):
        h = dict(headers or {})
        if email or entra_id:
            h["X-MS-CLIENT-PRINCIPAL"] = auth.encode(email or "", name, entra_id)
        return dispatch(store, method, path, query, body, h)

    call.store = store
    return call


def admin_with_email(api, email="admin@example.com"):
    """Give the demo admin a work email, as the setup steps say, so they can sign in."""
    api.store.person("p_admin")["email"] = email


def test_principal_reads_the_azure_header():
    who = auth.principal({"X-MS-CLIENT-PRINCIPAL": auth.encode("Jane.Example@Example.com", "Jane Example", "oid-1")})
    assert who == {"entraId": "oid-1", "email": "jane.example@example.com", "name": "Jane Example"}
    assert auth.principal({}) is None
    assert auth.principal({"x-ms-client-principal": "not base64 json"}) is None


def test_without_a_sign_in_the_api_answers_401(api):
    st, out = api("GET", "/api/bootstrap")
    assert st == 401 and out["signIn"] == "/.auth/login/aad"


def test_viewing_as_is_ignored_when_sign_in_is_on(api):
    assert api("GET", "/api/people", headers={"X-Aura-Person": "p_admin"})[0] == 401
    st, out = api("GET", "/api/people", email="someone.new@example.com", headers={"X-Aura-Person": "p_admin"})
    assert st == 400 and out["error"] == "Only the demo admin can manage people and data."


def test_first_sign_in_matches_by_email_and_saves_the_entra_id(api):
    admin_with_email(api)
    st, boot = api("GET", "/api/bootstrap", email="ADMIN@example.com", entra_id="oid-admin")
    assert st == 200 and boot["authMode"] == "entra" and boot["me"] == "p_admin" and boot["logoutUrl"].startswith("/.auth/logout")
    assert api.store.person("p_admin")["entraId"] == "oid-admin"
    # Later sign-ins match by Entra ID, even after the email changes in Entra.
    assert api("GET", "/api/bootstrap", email="renamed@example.com", entra_id="oid-admin")[1]["me"] == "p_admin"


def test_an_unknown_person_is_added_as_a_submitter(api):
    admin_with_email(api)
    st, boot = api("GET", "/api/bootstrap", email="new.person@example.com", name="New Person", entra_id="oid-new")
    me = api.store.person(boot["me"])
    assert st == 200 and me["role"] == "submitter" and me["addedAtSignIn"] and me["entraId"] == "oid-new"
    assert me["email"] == "new.person@example.com" and me["name"] == "New Person"
    assert any("at first sign-in" in e["what"] for e in api.store.data["meta"]["adminLog"])
    # The admin sees them flagged; saving them (for example with a new role) clears the flag and keeps the link.
    rows = api("GET", "/api/people", email="admin@example.com")[1]["people"]
    row = next(r for r in rows if r["id"] == me["id"])
    assert row["addedAtSignIn"] and row["signedIn"]
    st, _ = api("POST", "/api/people", email="admin@example.com",
                body={"person": {"id": me["id"], "name": "New Person", "email": "new.person@example.com", "role": "panel", "unit": "", "title": ""}})
    assert st == 200
    p = api.store.person(me["id"])
    assert p["role"] == "panel" and p["entraId"] == "oid-new" and "addedAtSignIn" not in p


def test_an_email_linked_to_another_account_is_refused_until_unlinked(api):
    admin_with_email(api)
    api("GET", "/api/bootstrap", email="admin@example.com", entra_id="oid-admin")
    st, out = api("GET", "/api/bootstrap", email="admin@example.com", entra_id="oid-other")
    assert st == 400 and "different Microsoft account" in out["error"]
    assert api("POST", "/api/people/p_admin/unlink", email="admin@example.com", entra_id="oid-admin")[0] == 200
    assert api("GET", "/api/bootstrap", email="admin@example.com", entra_id="oid-other")[1]["me"] == "p_admin"


def test_people_import_and_export_keep_the_entra_id(api):
    admin_with_email(api)
    api("GET", "/api/bootstrap", email="admin@example.com", entra_id="oid-admin")
    sam = api.store.person("p_sam")
    sam["email"], sam["entraId"] = "sam.placeholder@example.com", "oid-sam"
    csv = "Name,Email,Role,Business unit,Title or area\r\nSam Placeholder,sam.placeholder@example.com,Panel reviewer,u_corp,Finance\r\n"
    st, out = api("POST", "/api/admin/people/import", email="admin@example.com", body={"csv": csv})
    assert st == 200 and out["applied"] and out["updated"] == 1
    assert api.store.person("p_sam")["entraId"] == "oid-sam"  # the file had no Entra ID column
    # A file with an Entra ID column matches on it first, even when the email changed.
    csv = "Name,Email,Role,Business unit,Title or area,Entra ID\r\nSam Placeholder,sam.new@example.com,Panel reviewer,u_corp,Finance,oid-sam\r\n"
    st, out = api("POST", "/api/admin/people/import", email="admin@example.com", body={"csv": csv})
    assert out["applied"] and out["updated"] == 1 and api.store.person("p_sam")["email"] == "sam.new@example.com"
    exported = api("GET", "/api/admin/people/export", email="admin@example.com")[1]["csv"]
    assert exported.startswith("Name,Email,Role,Business unit,Title or area,Entra ID") and "oid-sam" in exported


def test_sign_in_off_keeps_viewing_as(api, monkeypatch):
    monkeypatch.delenv("AURA_AUTH")
    st, boot = api("GET", "/api/bootstrap", headers={"X-Aura-Person": "p_dana"})
    assert st == 200 and boot["authMode"] == "demo" and boot["me"] is None


def test_a_sign_in_without_an_entra_id_matches_by_email(api):
    admin_with_email(api)
    api("GET", "/api/bootstrap", email="admin@example.com", entra_id="oid-admin")
    st, boot = api("GET", "/api/bootstrap", email="admin@example.com")
    assert st == 200 and boot["me"] == "p_admin" and api.store.person("p_admin")["entraId"] == "oid-admin"
