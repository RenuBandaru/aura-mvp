"""Sending AURA's emails through Microsoft Graph. Off unless the app setting ``AURA_MAIL`` is ``graph``.

The engine never sends anything: it records each email in an outbox (on the use case, the AI tool, or in
``meta`` for training and organization emails), and the Outbox page shows them. That stays true whether
sending is on or off. When it is on, the API sends each email that a request added, after the request
has saved, and notes what happened in ``meta.mailLog`` (shown on the Outbox page). A failed send never
fails the request.

Settings (Function App configuration):

* ``AURA_MAIL=graph``: send. Anything else, or unset: record only, as before.
* ``AURA_MAIL_FROM``: the mailbox the emails come from, for example a shared mailbox ``aura@...``.
* ``AURA_MAIL_REDIRECT``: optional. Send every email to this one address instead of the real recipients,
  with a line saying who it was for. Use it in UAT so testing never emails colleagues.
* ``AURA_APP_URL``: optional. The site's address, for the "Open in AURA" link.

The Function App signs in to Graph with its managed identity, which needs the ``Mail.Send`` application
permission (see docs/code-guide.md, "Email").

Recipients in the outbox are person ids; their work emails come from the People list. People without an
email are skipped and noted in the log.
"""

from __future__ import annotations

import html
import json
import os
import traceback
import urllib.error
import urllib.parse
import urllib.request

from . import views
from .store import Conflict

GRAPH = "https://graph.microsoft.com/v1.0"
LOG_KEEP = 500
# Requests that load or rebuild data in bulk. Emails they add are old or sample emails, so none are sent.
NO_SEND_PATHS = ("/api/admin/reset", "/api/admin/restore", "/api/admin/clear", "/api/admin/cases/import",
                 "/api/admin/rules/reset", "/api/admin/tamper")


def settings() -> dict:
    return {"on": (os.environ.get("AURA_MAIL") or "").strip().lower() == "graph",
            "from": (os.environ.get("AURA_MAIL_FROM") or "").strip(),
            "redirect": (os.environ.get("AURA_MAIL_REDIRECT") or "").strip(),
            "appUrl": (os.environ.get("AURA_APP_URL") or "").strip().rstrip("/")}


def status() -> dict:
    """What the Data and demo page shows about email."""
    s = settings()
    return {"sending": s["on"] and bool(s["from"]), "from": s["from"] if s["on"] else "", "redirect": s["redirect"] if s["on"] else ""}


def mail_key(m: dict) -> str:
    """One email's identity: where it is recorded, its number there, and when."""
    return m["ref"]["id"] + "#" + str(m.get("n", 0)) + "#" + str(m["ts"])


def keys(data: dict) -> set[str]:
    """The keys of every email recorded so far."""
    return {mail_key(m) for m in views.outbox_for(data)} if data else set()


# ---- the message ----

def render(m: dict, redirected_from: list[str], app_url: str) -> str:
    """The email as HTML: the AURA header, the subject, the text, and a link to the use case."""
    ref = m.get("ref") or {}
    is_case = str(ref.get("id", "")).startswith("UC-")
    paras = "".join('<p style="margin:0 0 10px">' + html.escape(line) + "</p>" for line in str(m.get("body") or "").split("\n") if line.strip())
    link = ""
    if app_url:
        href = app_url + ("/#/case/" + ref["id"] if is_case else "/")
        link = ('<p style="margin:22px 0 0"><a href="' + html.escape(href, quote=True) + '" style="background:#004677;color:#fff;'
                'text-decoration:none;font-weight:700;padding:11px 20px;border-radius:7px;display:inline-block">Open in AURA</a></p>')
    note = ""
    if redirected_from:
        note = ('<p style="background:#fff3cf;border-left:5px solid #ffc20e;padding:10px 14px;margin:0 0 16px">Test copy. In use this '
                "would go to: " + html.escape(", ".join(redirected_from)) + "</p>")
    sub = (html.escape(ref["id"]) + " " if is_case else "") + html.escape(ref.get("title") or "")
    return ('<!doctype html><html><body style="margin:0;font:14px/1.5 -apple-system,\'Segoe UI\',sans-serif;color:#13222f">'
            '<div style="background:#004677;color:#fff;padding:14px 22px"><b style="letter-spacing:.16em;font-size:17px">AURA</b>'
            '<div style="font-size:11px;opacity:.8">AI Use, Risk, and Assurance</div></div>'
            '<div style="padding:22px">' + note + '<p style="font-size:19px;font-weight:700;margin:0 0 2px">' + html.escape(m.get("subject") or "")
            + '</p><p style="color:#52667a;margin:0 0 16px">' + sub + "</p>" + paras + link + "</div>"
            '<div style="padding:12px 22px;background:#f4f7fa;border-top:1px solid #aaaaaa;font-size:12px;color:#52667a">'
            "Sent by AURA. Reply to your AURA contact rather than to this message.</div></body></html>")


# ---- sending ----

def _token() -> str:
    """A Graph access token for the Function App's managed identity (or your az login when run locally)."""
    from azure.identity import DefaultAzureCredential  # installed with the Azure packages in requirements.txt
    return DefaultAzureCredential().get_token("https://graph.microsoft.com/.default").token


def graph_send(sender: str, to: list[str], subject: str, body_html: str) -> None:
    """POST /users/{sender}/sendMail. Raises on failure. Tests replace this function."""
    msg = {"message": {"subject": subject, "body": {"contentType": "HTML", "content": body_html},
                       "toRecipients": [{"emailAddress": {"address": a}} for a in to]},
           "saveToSentItems": False}
    req = urllib.request.Request(GRAPH + "/users/" + urllib.parse.quote(sender) + "/sendMail", data=json.dumps(msg).encode("utf-8"),
                                 headers={"Authorization": "Bearer " + _token(), "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            res.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        raise RuntimeError("Graph answered " + str(e.code) + ": " + detail) from None


def send_new(store, before: set[str], path: str, now: int) -> None:
    """Send the emails this request added, if sending is on, and note each result in meta.mailLog."""
    s = settings()
    if not s["on"] or path.startswith(NO_SEND_PATHS):
        return
    new = [m for m in views.outbox_for(store.data) if mail_key(m) not in before]
    if not new:
        return
    people = {p["id"]: p for p in store.people}
    log = []
    for m in sorted(new, key=lambda x: (x["ts"], x.get("n", 0))):
        found = [people[pid] for pid in m["to"] if pid in people and people[pid].get("email")]
        missing = [people[pid]["name"] if pid in people else pid for pid in m["to"] if pid not in people or not people[pid].get("email")]
        to = [p["email"] for p in found]
        entry = {"key": mail_key(m), "at": now, "to": to, "missing": missing}
        if not s["from"]:
            entry.update(status="failed", error="AURA_MAIL_FROM is not set.")
        elif not to:
            entry.update(status="skipped", error="No recipient has an email on the People list.")
        else:
            send_to = [s["redirect"]] if s["redirect"] else to
            subject = ("[TEST] " if s["redirect"] else "") + (m.get("subject") or "")
            body = render(m, [p["name"] + " <" + p["email"] + ">" for p in found] if s["redirect"] else [], s["appUrl"])
            try:
                graph_send(s["from"], send_to, subject, body)
                entry.update(status="sent", sentTo=send_to)
            except Exception as e:  # a failed send is noted, never raised: the change itself was saved
                traceback.print_exc()
                entry.update(status="failed", error=str(e)[:300])
        log.append(entry)
    try:
        meta = store.data["meta"]
        meta["mailLog"] = (list(meta.get("mailLog") or []) + log)[-LOG_KEEP:]
        store.save()
    except Conflict:
        pass  # another copy saved first; the emails went out, only the note is lost
