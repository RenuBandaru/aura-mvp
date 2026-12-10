"""Sending emails through Microsoft Graph (AURA_MAIL=graph). Graph is replaced by a recorder; nothing leaves the test."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "api"))

from aura_api import mailer  # noqa: E402
from aura_api.routes import dispatch  # noqa: E402

from .stores import KINDS, new_store  # noqa: E402

NOW = "1793804400000"
NEW_CASE = {"title": "Pump failure alerts", "idea": "Predict pump failures from vibration data."}


@pytest.fixture(params=KINDS)
def api(monkeypatch, request, tmp_path):
    monkeypatch.setenv("AURA_FIXED_NOW", NOW)
    for k in ("AURA_MAIL", "AURA_MAIL_FROM", "AURA_MAIL_REDIRECT", "AURA_APP_URL"):
        monkeypatch.delenv(k, raising=False)
    store = new_store(request.param, tmp_path)
    sent = []

    def fake_send(sender, to, subject, body_html):
        if "boom" in subject:
            raise RuntimeError("Graph answered 403: Access denied")
        sent.append({"from": sender, "to": to, "subject": subject, "html": body_html})

    monkeypatch.setattr(mailer, "graph_send", fake_send)

    def call(method, path, pid="p_priya", body=None, **query):
        return dispatch(store, method, path, query, body, {"X-Aura-Person": pid})

    call.store, call.sent = store, sent
    return call


def turn_on(monkeypatch, redirect=""):
    monkeypatch.setenv("AURA_MAIL", "graph")
    monkeypatch.setenv("AURA_MAIL_FROM", "aura@example.com")
    monkeypatch.setenv("AURA_APP_URL", "https://aura.example.com")
    if redirect:
        monkeypatch.setenv("AURA_MAIL_REDIRECT", redirect)


def new_mails(api, before):
    return [m for m in api("GET", "/api/outbox")[1] if mailer.mail_key(m) not in before]


def test_off_by_default_nothing_is_sent(api):
    before = mailer.keys(api.store.data)
    assert api("POST", "/api/cases", body=NEW_CASE)[0] == 200
    assert new_mails(api, before) and api.sent == []
    assert "mailLog" not in api.store.data["meta"]
    assert api("GET", "/api/bootstrap")[1]["mailSending"] is False


def test_on_sends_each_new_email_to_the_people_list_emails(api, monkeypatch):
    turn_on(monkeypatch)
    before = mailer.keys(api.store.data)
    assert api("POST", "/api/cases", body=NEW_CASE)[0] == 200
    mails = new_mails(api, before)
    assert mails and len(api.sent) == len(mails)  # only the new emails, not the 150 sample ones
    m = mails[0]
    emails = [api.store.person(pid)["email"] for pid in m["to"]]
    sent = next(x for x in api.sent if x["subject"] == m["subject"])
    assert sent["from"] == "aura@example.com" and sent["to"] == emails
    assert "https://aura.example.com/#/case/" + m["ref"]["id"] in sent["html"]
    assert m["delivery"]["status"] == "sent" and m["delivery"]["sentTo"] == emails
    assert api("GET", "/api/bootstrap")[1]["mailSending"] is True
    info = api("GET", "/api/admin/info", pid="p_admin")[1]["mail"]
    assert info == {"sending": True, "from": "aura@example.com", "redirect": ""}


def test_redirect_sends_everything_to_the_test_address(api, monkeypatch):
    turn_on(monkeypatch, redirect="tester@example.com")
    before = mailer.keys(api.store.data)
    api("POST", "/api/cases", body=NEW_CASE)
    m = new_mails(api, before)[0]
    sent = api.sent[0]
    assert sent["to"] == ["tester@example.com"] and sent["subject"].startswith("[TEST] ")
    assert "Test copy" in sent["html"] and api.store.person(m["to"][0])["email"] in sent["html"]


def test_a_failed_send_is_noted_and_the_change_still_saves(api, monkeypatch):
    turn_on(monkeypatch)
    status, made = api("POST", "/api/cases", body={**NEW_CASE, "title": "boom alerts"})
    assert status == 200 and api.store.case(made["case"]["id"])
    m = next(x for x in api("GET", "/api/outbox")[1] if "boom" in x["subject"])
    assert m["delivery"]["status"] == "failed" and "403" in m["delivery"]["error"]


def test_people_without_an_email_are_skipped(api, monkeypatch):
    turn_on(monkeypatch)
    for p in api.store.people:
        p.pop("email", None)
    before = mailer.keys(api.store.data)
    api("POST", "/api/cases", body=NEW_CASE)
    m = new_mails(api, before)[0]
    assert api.sent == [] and m["delivery"]["status"] == "skipped" and m["delivery"]["missing"]


def test_no_sender_mailbox_means_nothing_is_sent(api, monkeypatch):
    turn_on(monkeypatch)
    monkeypatch.delenv("AURA_MAIL_FROM")
    before = mailer.keys(api.store.data)
    api("POST", "/api/cases", body=NEW_CASE)
    m = new_mails(api, before)[0]
    assert api.sent == [] and m["delivery"]["status"] == "failed" and "AURA_MAIL_FROM" in m["delivery"]["error"]
    assert api("GET", "/api/bootstrap")[1]["mailSending"] is False


def test_reset_and_restore_send_nothing(api, monkeypatch):
    backup = api("GET", "/api/admin/backup", pid="p_admin")[1]["json"]
    api("POST", "/api/admin/clear", pid="p_admin")
    turn_on(monkeypatch)
    assert api("POST", "/api/admin/restore", pid="p_admin", body={"data": backup})[0] == 200
    assert api("POST", "/api/admin/reset", pid="p_admin")[0] == 200
    assert api.sent == []


def test_reminders_from_the_sweep_are_sent(api, monkeypatch):
    turn_on(monkeypatch)
    api("POST", "/api/admin/clock", pid="p_admin", body={"days": 30})
    before = mailer.keys(api.store.data)
    assert api("POST", "/api/admin/sweep", pid="p_admin")[0] == 200
    assert len(api.sent) == len(new_mails(api, before)) > 0
