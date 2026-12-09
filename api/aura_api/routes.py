"""Maps HTTP requests to :mod:`aura_api.service` functions, independent of the web host.

:func:`dispatch` takes the method, the path, the query string values, the JSON body and the headers,
and returns ``(status, json_body)``. Both hosts (``dev_server.py`` and ``function_app.py``) call it.

Endpoints (all under ``/api``; every one needs the ``X-Aura-Person`` header naming the person acting,
except ``GET /api/bootstrap``)::

    GET  /api/bootstrap                          people, rules and labels
    GET  /api/queue                              cases waiting for me
    GET  /api/cases                              all cases (list rows)
    POST /api/cases                              log a suggestion {title, idea, unitId?}
    GET  /api/cases/export                       every use case as CSV text
    GET  /api/cases/{id}                         the case page
    POST /api/cases/{id}/actions/{action}        carry out an action {input}
    POST /api/cases/{id}/preview                 live checks for a form being edited {form}
    GET  /api/similar?text=...&exclude=UC-1001   look-alike tools and cases
    GET  /api/outbox?who=p_dana                  simulated emails
    GET  /api/files/{id}                         an uploaded evidence file
    GET  /api/audit?who=p_sam&q=vote             the audit log, newest first (who: auto, a case or a person)
    POST /api/audit/verify                       check the hash chain on every case
    GET  /api/audit/export                       the whole audit log as CSV text
    GET  /api/dashboard?exDays=180               the dashboard (exDays: the accepted-exceptions period)
    GET  /api/training                           my training, and everyone's for the lead, auditor and admin
    POST /api/training/{id}/complete             record that I finished a course
    POST /api/training/remind                    email everyone with training due (lead or admin)
    GET  /api/tools                              the AI tool catalog
    POST /api/tools                              start reporting a tool (a private draft)
    GET  /api/tools/{id}                         one tool
    POST /api/tools/{id}/actions/{action}        act on a tool {input}
    GET  /api/rules                              the saved rules, versions and editor labels (demo admin)
    POST /api/rules/inspect                      facts about each item in a draft {draft}
    POST /api/rules/item                         check one edited item into the draft {draft, kind, item, isNew, area?, index?}
    POST /api/rules/check                        errors and warnings before saving {draft}
    POST /api/rules/whatif                       score imaginary answers under a draft {draft, input, rule?}
    GET  /api/rules/versions/{n}                 one saved version, to load into the draft
    POST /api/rules/import                       read a rules file into a draft {json}; nothing is saved
    POST /api/rules/save                         save the draft as a new version {draft, reason, acceptWarnings}
    POST /api/rules/rescore                      re-score open cases under the saved rules (lead or admin)
    POST /api/admin/sweep                        reminder sweep (lead or admin)
    POST /api/admin/reset                        reset to the sample data (admin)
    POST /api/admin/tamper                       demo: alter one audit entry so Verify catches it (admin)
    GET  /api/org                                the Organization page: units, departments, advisors, experts (admin)
    POST /api/org/save                           save the organization {org}; returns new advisors to notify
    POST /api/org/notify                         email chosen new advisors a link to AURA {personIds}
    GET  /api/org/export                         the organization as a JSON file
    POST /api/org/import                         add an organization file to the current one {json}
    POST /api/admin/rules/reset                  replace the rules with the default rules, as a new version (admin)
    GET  /api/people                             the People page (admin)
    POST /api/people                             add or change a person {person}
    POST /api/people/{id}/delete                 delete a person no case or rule names
    GET  /api/admin/people/template              people CSV template, invented rows
    GET  /api/admin/people/export                the people list as CSV
    POST /api/admin/people/import                add or update people from CSV {csv, mode: merge|replace}
    GET  /api/admin/cases/template               use case CSV template, invented rows
    POST /api/admin/cases/import                 log a suggestion per CSV row {csv, defaultSubmitter?}
    POST /api/admin/clear                        remove every use case, AI tool and file (admin)
    GET  /api/admin/backup                       the whole data set as JSON text
    POST /api/admin/restore                      replace everything with a backup {data}
    GET  /api/admin/info                         demo clock offset, recent admin events, storage (admin)
    POST /api/admin/clock                        move the demo clock {days}; 0 resets it (admin)

Errors come back as ``{"error": message}``: 400 when the engine refuses (the message is for people),
404 when something does not exist.

Email: every email is recorded in an outbox. With ``AURA_MAIL=graph``, the emails a request added are
also sent through Microsoft Graph after it saves (see :mod:`aura_api.mailer`).

Who is acting: for the local demo the React app sends the person picked in its "Viewing as" menu in
``X-Aura-Person``. With Microsoft sign-in on (app setting ``AURA_AUTH=entra``), that header is ignored:
the signed-in user comes from ``X-MS-CLIENT-PRINCIPAL`` and is matched to a person on the People list
(see :mod:`aura_api.auth` and :func:`aura_api.people_admin.signed_in_person`). A request without a
sign-in then gets 401.
"""

from __future__ import annotations

import re
import traceback

from aura_engine.errors import EngineError

from . import auth, mailer
from . import people_admin as P
from . import service as S
from .service import NotFound
from .store import Conflict

PERSON_HEADER = "x-aura-person"

# (method, path pattern, handler(store, pid, match, query, body)). The first match wins.
ROUTES = [
    ("GET", r"/api/bootstrap", lambda st, pid, m, q, b: S.bootstrap(st, pid if auth.enabled() else None)),
    ("GET", r"/api/queue", lambda st, pid, m, q, b: S.queue(st, pid)),
    ("GET", r"/api/cases", lambda st, pid, m, q, b: S.list_cases(st, pid)),
    ("POST", r"/api/cases", lambda st, pid, m, q, b: S.create_case(st, pid, b.get("title"), b.get("idea"), b.get("unitId"))),
    ("GET", r"/api/cases/export", lambda st, pid, m, q, b: S.cases_export(st, pid)),  # above cases/{id}, which would match it too
    ("GET", r"/api/cases/(?P<id>[\w-]+)", lambda st, pid, m, q, b: S.get_case(st, pid, m["id"])),
    ("POST", r"/api/cases/(?P<id>[\w-]+)/actions/(?P<action>\w+)", lambda st, pid, m, q, b: S.perform(st, pid, m["id"], m["action"], b.get("input"))),
    ("POST", r"/api/cases/(?P<id>[\w-]+)/preview", lambda st, pid, m, q, b: S.preview_form(st, pid, m["id"], b.get("form"))),
    ("GET", r"/api/similar", lambda st, pid, m, q, b: S.similar(st, pid, q.get("text", ""), q.get("exclude"))),
    ("GET", r"/api/outbox", lambda st, pid, m, q, b: S.outbox(st, pid, q.get("who"))),
    ("GET", r"/api/files/(?P<id>[\w-]+)", lambda st, pid, m, q, b: S.file_content(st, pid, m["id"])),
    ("GET", r"/api/audit", lambda st, pid, m, q, b: S.audit_log(st, pid, q.get("who"), q.get("q"))),
    ("POST", r"/api/audit/verify", lambda st, pid, m, q, b: S.verify_audit_trail(st, pid)),
    ("GET", r"/api/audit/export", lambda st, pid, m, q, b: S.audit_export(st, pid)),
    ("GET", r"/api/dashboard", lambda st, pid, m, q, b: S.dashboard(st, pid, q.get("exDays"))),
    ("GET", r"/api/training", lambda st, pid, m, q, b: S.training(st, pid)),
    ("POST", r"/api/training/remind", lambda st, pid, m, q, b: S.training_reminders(st, pid)),
    ("POST", r"/api/training/(?P<id>[\w-]+)/complete", lambda st, pid, m, q, b: S.complete_training(st, pid, m["id"])),
    ("GET", r"/api/tools", lambda st, pid, m, q, b: S.list_tools(st, pid)),
    ("POST", r"/api/tools", lambda st, pid, m, q, b: S.new_tool(st, pid)),
    ("GET", r"/api/tools/(?P<id>[\w-]+)", lambda st, pid, m, q, b: S.get_tool(st, pid, m["id"])),
    ("POST", r"/api/tools/(?P<id>[\w-]+)/actions/(?P<action>\w+)", lambda st, pid, m, q, b: S.tool_action(st, pid, m["id"], m["action"], b.get("input"))),
    ("GET", r"/api/rules", lambda st, pid, m, q, b: S.rules_page(st, pid)),
    ("POST", r"/api/rules/inspect", lambda st, pid, m, q, b: S.rules_inspect(st, pid, b.get("draft"))),
    ("POST", r"/api/rules/item", lambda st, pid, m, q, b: S.rules_apply_item(st, pid, b)),
    ("POST", r"/api/rules/check", lambda st, pid, m, q, b: S.rules_check(st, pid, b.get("draft"))),
    ("POST", r"/api/rules/whatif", lambda st, pid, m, q, b: S.rules_what_if(st, pid, b)),
    ("GET", r"/api/rules/versions/(?P<n>\d+)", lambda st, pid, m, q, b: S.rules_version(st, pid, m["n"])),
    ("POST", r"/api/rules/import", lambda st, pid, m, q, b: S.rules_import(st, pid, b.get("json"))),
    ("POST", r"/api/rules/save", lambda st, pid, m, q, b: S.save_rules(st, pid, b.get("draft"), b.get("reason"), bool(b.get("acceptWarnings")))),
    ("POST", r"/api/rules/rescore", lambda st, pid, m, q, b: S.rescore_open_cases(st, pid)),
    ("POST", r"/api/admin/sweep", lambda st, pid, m, q, b: S.reminder_sweep(st, pid)),
    ("POST", r"/api/admin/reset", lambda st, pid, m, q, b: S.reset(st, pid, b.get("dataset") or "sample")),
    ("POST", r"/api/admin/rules/reset", lambda st, pid, m, q, b: S.reset_rules(st, pid)),
    ("GET", r"/api/org", lambda st, pid, m, q, b: P.org_page(st, pid)),
    ("POST", r"/api/org/save", lambda st, pid, m, q, b: P.org_save(st, pid, b.get("org"))),
    ("POST", r"/api/org/notify", lambda st, pid, m, q, b: P.org_notify(st, pid, b.get("personIds"))),
    ("GET", r"/api/org/export", lambda st, pid, m, q, b: P.org_export(st, pid)),
    ("POST", r"/api/org/import", lambda st, pid, m, q, b: P.org_import(st, pid, b.get("json"))),
    ("POST", r"/api/admin/tamper", lambda st, pid, m, q, b: S.tamper(st, pid)),
    ("GET", r"/api/people", lambda st, pid, m, q, b: P.people_page(st, pid)),
    ("POST", r"/api/people", lambda st, pid, m, q, b: P.save_person(st, pid, b.get("person"))),
    ("POST", r"/api/people/(?P<id>[\w-]+)/unlink", lambda st, pid, m, q, b: P.unlink_sign_in(st, pid, m["id"])),
    ("POST", r"/api/people/(?P<id>[\w-]+)/delete", lambda st, pid, m, q, b: P.delete_person(st, pid, m["id"])),
    ("GET", r"/api/admin/people/template", lambda st, pid, m, q, b: P.people_template(st, pid)),
    ("GET", r"/api/admin/people/export", lambda st, pid, m, q, b: P.people_export(st, pid)),
    ("POST", r"/api/admin/people/import", lambda st, pid, m, q, b: P.import_people(st, pid, b.get("csv"), b.get("mode") or "merge")),
    ("GET", r"/api/admin/cases/template", lambda st, pid, m, q, b: P.cases_template(st, pid)),
    ("POST", r"/api/admin/cases/import", lambda st, pid, m, q, b: P.import_cases(st, pid, b.get("csv"), b.get("defaultSubmitter"))),
    ("POST", r"/api/admin/clear", lambda st, pid, m, q, b: P.clear_samples(st, pid)),
    ("GET", r"/api/admin/backup", lambda st, pid, m, q, b: P.backup(st, pid)),
    ("POST", r"/api/admin/restore", lambda st, pid, m, q, b: P.restore(st, pid, b.get("data"))),
    ("GET", r"/api/admin/info", lambda st, pid, m, q, b: S.admin_info(st, pid)),
    ("POST", r"/api/admin/clock", lambda st, pid, m, q, b: S.set_clock(st, pid, b.get("days"))),
]
_COMPILED = [(method, re.compile(pattern + r"/?\Z"), fn) for method, pattern, fn in ROUTES]


def actor_id(headers: dict) -> str | None:
    """The person picked in "Viewing as", from the request headers (case-insensitive). Used only while sign-in is off."""
    return next((v for k, v in headers.items() if k.lower() == PERSON_HEADER), None)


class NotSignedIn(Exception):
    """Sign-in is on and the request has no signed-in user."""


def acting_person(store, headers: dict) -> str | None:
    """The id of the person acting: the signed-in user when sign-in is on, otherwise "Viewing as"."""
    if not auth.enabled():
        return actor_id(headers)
    who = auth.principal(headers)
    if not who:
        raise NotSignedIn()
    return P.signed_in_person(store, who)


def dispatch(store, method: str, path: str, query: dict, body: dict | None, headers: dict) -> tuple[int, object]:
    """Handle one API request. Never raises: every failure becomes an error response."""
    for m, pattern, fn in _COMPILED:
        match = pattern.match(path)
        if match and m == method:
            try:
                with store.request():  # fresh data, and the engine reads this store's people
                    before = mailer.keys(store.data) if mailer.settings()["on"] else set()
                    out = fn(store, acting_person(store, headers), match.groupdict(), query or {}, body or {})
                    mailer.send_new(store, before, path, store.now())  # only when AURA_MAIL=graph
                    return 200, out
            except Conflict:
                return 409, {"error": "Someone else changed AURA at the same moment, so this was not saved. Reload the page and try again."}
            except NotSignedIn:
                return 401, {"error": "Sign in to use AURA.", "signIn": auth.LOGIN_URL}
            except EngineError as e:
                return 400, {"error": e.message}
            except NotFound as e:
                return 404, {"error": str(e)}
            except Exception:  # a bug: log it, and do not leak details to the browser
                traceback.print_exc()
                return 500, {"error": "Something went wrong on the server. The details are in the server log."}
    return 404, {"error": "No such endpoint: " + method + " " + path}
