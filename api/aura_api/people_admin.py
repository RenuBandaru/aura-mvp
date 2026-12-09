"""People, imports and backups for the demo admin. Not in build 27, where the people were fixed.

The people behind "Viewing as" live in the data file (``store.people``), so the demo admin can add the
real team on the deployed site. Real names therefore never enter this repository: the templates here
hold invented example rows only.

* :func:`people_page`, :func:`save_person`, :func:`delete_person`, :func:`unlink_sign_in`: the People page.
* :func:`signed_in_person`: the person a Microsoft Entra sign-in belongs to (see :mod:`aura_api.auth`).
* :func:`import_people` and :func:`import_cases`: CSV imports on the Data page. A file with any bad row
  changes nothing; the answer lists the rows to fix.
* :func:`backup` and :func:`restore`: the whole data set as one JSON file.
* :func:`clear_samples`: remove the sample use cases and AI tools before loading real ones.
"""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import datetime, timezone

from aura_engine import constants
from aura_engine.errors import EngineError
from aura_engine.jsx import js_json
from aura_engine.controls import parse_measures
from aura_engine.forms import ONGOING_BASIS
from aura_engine.rules import norm_rules

from . import org, views
from .store import Store, clock_ms

ADMIN_ID = "p_admin"  # the demo admin is kept by every import and cannot be deleted
MAX_ERRORS = 15

# Words people may write in the Role column, mapped to AURA's roles. Labels from ROLE_LABEL count too.
ROLE_WORDS = {
    "submitter": "submitter", "advisor": "advisor", "adviser": "advisor", "ai advisor": "advisor", "ai adviser": "advisor",
    "lead": "lead", "governance lead": "lead", "panel": "panel", "panel reviewer": "panel", "reviewer": "panel",
    "sme": "sme", "expert": "sme", "stakeholder": "stakeholder", "exec": "exec", "executive": "exec", "ai governance team": "exec", "ai governance team member": "exec",
    "auditor": "auditor", "admin": "admin",
}
# Column headings accepted in the people CSV, mapped to fields.
PEOPLE_COLUMNS = {
    "name": "name", "full name": "name", "email": "email", "work email": "email", "e-mail": "email",
    "role": "role", "aura role": "role", "business unit": "unit", "unit": "unit", "bu": "unit",
    "title": "title", "job title": "title", "title or area": "title", "area": "title", "area covered": "title",
    "entra id": "entraId", "entra object id": "entraId", "object id": "entraId",
}
# Column headings accepted in the use case CSV. Besides the suggestion itself (ID, title, description,
# submitter, unit), a row can fill fields of the use case form. Risk answers (one column per question,
# headed by its short label or id) and claimed controls can be given too, for loading a prepared set of
# scenarios; readiness checks are left to the form. Answer columns come from the rules in use (see
# _answer_columns).
CASE_COLUMNS = {
    "id": "id", "uc": "id", "uc id": "id", "use case id": "id", "ref": "id", "reference": "id",
    "title": "title", "heading": "title", "use case": "title", "name": "title", "description": "idea", "idea": "idea", "summary": "idea",
    "submitter": "submitter", "submitter email": "submitter", "submitted by": "submitter",
    "business unit": "unit", "unit": "unit",
    "problem": "problem", "problem to solve": "problem",
    "solution": "solution", "proposed solution": "solution",
    "business case": "businessCase",
    "success metric": "successMetric",
    "business process": "process", "business process affected": "process", "process": "process",
    "who will use it": "users", "users": "users",
    "data required": "dataRequired",
    "alternatives": "alternatives", "alternatives considered": "alternatives",
    "cost of doing nothing": "costOfNothing", "if not approved": "costOfNothing",
    "cost and/or risk if not approved": "costOfNothing", "estimated annual benefit value (usd)": "valueUSD",
    "executive sponsor": "sponsor", "sponsor": "sponsor",
    "budget source": "budgetSource", "budget": "budgetSource",
    "expected value per year (usd)": "valueUSD", "expected value per year": "valueUSD", "value per year": "valueUSD",
    "one-time cost (usd)": "costUSD", "one-time cost": "costUSD",
    "running cost (usd)": "ongoingCostUSD", "running cost": "ongoingCostUSD", "ongoing cost": "ongoingCostUSD",
    "running cost is": "ongoingBasis", "running cost basis": "ongoingBasis",
    "type of ai use case": "ucType", "type": "ucType", "use case type": "ucType",
    "who it reaches": "scope", "reach": "scope",
    "what it can do on its own": "autonomy", "autonomy": "autonomy",
    "owner": "owner", "owner email": "owner",
    "kpi": "kpiName", "kpi name": "kpiName", "better when": "kpiDir", "kpi better when": "kpiDir",
    "target": "kpiTarget", "kpi target": "kpiTarget", "pilot target": "kpiTarget", "kpi pilot target": "kpiTarget",
    "scale-up target": "kpiScaleUp", "kpi scale-up target": "kpiScaleUp", "full target": "kpiScaleUp",
    "full target (optional)": "kpiScaleUp", "kpi full target": "kpiScaleUp",
    "warning threshold": "kpiStop", "kpi warning threshold": "kpiStop", "stop limit": "kpiStop", "kpi stop limit": "kpiStop",
    "unit": "kpiUnit", "kpi unit": "kpiUnit",
}
TEXT_FIELDS = ("problem", "solution", "businessCase", "successMetric", "process", "users", "dataRequired", "alternatives",
               "costOfNothing", "sponsor", "budgetSource")
MONEY_FIELDS = ("valueUSD", "costUSD", "ongoingCostUSD")
OWNER_ROLES = ("submitter", "stakeholder", "exec")  # who the form lets you pick as owner
KPI_KEYS = ("kpiName", "kpiUnit", "kpiDir", "kpiTarget", "kpiScaleUp", "kpiStop")

PEOPLE_TEMPLATE = [
    ["Name", "Email", "Role", "Business unit", "Title or area"],
    ["Jane Example", "jane.example@example.com", "Subject matter expert", "Finance, HR and IT", "Cybersecurity"],
    ["Sam Placeholder", "sam.placeholder@example.com", "Panel reviewer", "Finance, HR and IT", "Panel reviewer, finance"],
    ["Alex Sample", "alex.sample@example.com", "Submitter", "Plant operations and manufacturing", "Line supervisor"],
]
CASES_TEMPLATE = [
    ["ID", "Title", "Description", "Submitter email", "Business unit", "Owner email", "Executive sponsor",
     "Type of AI use case", "Who it reaches", "What it can do on its own", "Problem to solve", "Proposed solution",
     "Business case", "Success metric", "Business process affected", "Data required",
     "Alternatives considered", "Cost and/or risk if not approved", "Estimated annual benefit value (USD)", "One-time cost (USD)",
     "Running cost (USD)", "Running cost is", "Budget source", "KPI name", "Unit", "Better when", "Pilot target",
     "Full target", "Warning threshold"],
    ["UC-90", "Example: draft maintenance summaries", "Summarize technician notes into a weekly report for the plant manager.",
     "alex.sample@example.com", "Plant operations and manufacturing", "alex.sample@example.com", "Example sponsor",
     "Using an AI tool to analyze, write or research", "One department", "Gives advice only",
     "Weekly summaries take a supervisor about two hours.", "An approved AI assistant drafts the summary from the notes.",
     "Saves about 100 supervisor hours a year.", "Time to produce the weekly summary.", "Maintenance reporting",
     "Technician notes from the maintenance log", "Keep writing them by hand",
     "Supervisor time stays on reports", "12000", "0", "1200", "total, per year", "Operations budget",
     "Minutes to produce the summary", "", "lower", "20", "10", "90"],
    # A row with no ID and no title adds another KPI to the use case above it.
    ["", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "",
     "Edits needed per summary", "Count", "lower", "5", "", "15"],
    ["", "Example: answer questions about product manuals"] + [""] * 27,
]
CASE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,19}$")


def _admin(pid: str | None) -> dict:
    p = next((x for x in constants.PEOPLE if x["id"] == pid), None)
    if not p:
        raise EngineError("Choose who you are acting as.")
    if p["role"] != "admin":
        raise EngineError("Only the demo admin can manage people and data.")
    return p


def _norm(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _unit_id(rules: dict, text: str) -> str | None:
    """A business unit by id or name (any case); '' for blank; None when it matches nothing."""
    t = _norm(text).lower()
    if not t:
        return ""
    return next((u["id"] for u in rules.get("units") or [] if t in (u["id"].lower(), u["label"].lower())), None)


def _role(text: str) -> str | None:
    t = _norm(text).lower()
    labels = {v.lower(): k for k, v in constants.ROLE_LABEL.items()}
    return ROLE_WORDS.get(t) or labels.get(t)


def _new_id(name: str, taken: set[str]) -> str:
    base = "p_" + (re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:30] or "person")
    pid, n = base, 2
    while pid in taken:
        pid, n = base + "_" + str(n), n + 1
    return pid


def _references(store: Store) -> dict[str, dict]:
    """For each person id: how many cases and tools name them, and which rules do."""
    out: dict[str, dict] = {}
    texts = [("case", json.dumps(c)) for c in store.cases] + [("tool", json.dumps(t)) for t in store.tools]
    for p in store.people:
        key = json.dumps(p["id"])
        r = {"cases": sum(1 for kind, t in texts if kind == "case" and key in t),
             "tools": sum(1 for kind, t in texts if kind == "tool" and key in t),
             "rules": [r["label"] + " (advisor)" for r in org.rows(store.org) if r["ownAdvisor"] and r["advisorId"] == p["id"]]
             + [a["label"] + " (expert)" for a in store.rules.get("consultAreas") or [] if a.get("personId") == p["id"]]}
        out[p["id"]] = r
    return out


def rule_gaps(store: Store) -> list[str]:
    """What is left to finish setting up: advisors, experts and a governance lead (see org.setup_gaps)."""
    return org.setup_gaps(store.org, store.rules, store.people)


# ---- People page ----

def _row(p: dict, refs: dict, units: dict) -> dict:
    r = refs.get(p["id"], {"cases": 0, "tools": 0, "rules": []})
    used = r["cases"] or r["tools"] or r["rules"]
    block = ""
    if p["id"] == ADMIN_ID:
        block = "The demo admin is always kept."
    elif used:
        parts = ([str(r["cases"]) + " use case(s)"] if r["cases"] else []) + ([str(r["tools"]) + " AI tool(s)"] if r["tools"] else []) + r["rules"]
        block = "Named on " + ", ".join(parts) + "."
    return {**views.person_view(p), "email": p.get("email", ""), "unitLabel": units.get(p.get("unit") or "", ""),
            "signedIn": bool(p.get("entraId")), "addedAtSignIn": bool(p.get("addedAtSignIn")),
            "cases": r["cases"], "tools": r["tools"], "rules": r["rules"], "deleteBlock": block}


def people_page(store: Store, pid: str) -> dict:
    _admin(pid)
    refs = _references(store)
    units = {u["id"]: u["label"] for u in store.rules.get("units") or []}
    return {"people": [_row(p, refs, units) for p in store.people],
            "roles": [{"id": r, "label": constants.ROLE_LABEL[r]} for r in constants.ROLES],
            "units": [{"id": u["id"], "label": u["label"]} for u in store.rules.get("units") or []],
            "ruleGaps": rule_gaps(store)}


def _clean_person(people: list[dict], rules: dict, raw: dict, existing: dict | None) -> dict:
    """A person from the form or a CSV row, checked against ``people``. Raises EngineError with a message meant for people."""
    name = _norm(raw.get("name"))
    email = _norm(raw.get("email")).lower()
    role = raw.get("role") if raw.get("role") in constants.ROLES else _role(raw.get("role") or "")
    unit = _unit_id(rules, raw.get("unit") or "")
    if not name:
        raise EngineError("Give the person a name.")
    if not role:
        raise EngineError("Pick a role for " + name + ".")
    if unit is None:
        raise EngineError("\"" + _norm(raw.get("unit")) + "\" is not one of the business units.")
    if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise EngineError("\"" + email + "\" does not look like an email address.")
    pid = existing["id"] if existing else None
    if email and any(p.get("email", "").lower() == email and p["id"] != pid for p in people):
        raise EngineError("Someone else already has the email " + email + ".")
    if existing and existing["id"] == ADMIN_ID and role != "admin":
        raise EngineError("The demo admin keeps the admin role.")
    entra_id = _norm(raw.get("entraId")) or (existing or {}).get("entraId")  # kept when the form or a file has none
    if entra_id and any(p.get("entraId") == entra_id and p["id"] != pid for p in people):
        raise EngineError("Someone else is already linked to the Entra ID " + entra_id + ".")
    out = {"id": pid or "", "unit": unit, "name": name, "role": role, "title": _norm(raw.get("title"))}
    if email:
        out["email"] = email
    if entra_id:
        out["entraId"] = entra_id
    # "addedAtSignIn" is dropped here: once the admin has saved the person, they have been reviewed.
    return out


def save_person(store: Store, pid: str, raw: dict) -> dict:
    """Add a person (no id) or change one (with id)."""
    _admin(pid)
    raw = raw or {}
    with store.lock:
        existing = store.person(raw.get("id")) if raw.get("id") else None
        if raw.get("id") and not existing:
            raise EngineError("That person is no longer in the list. Reload the page.")
        p = _clean_person(store.people, store.rules, raw, existing)
        if existing:
            existing.clear()
            existing.update(p)
        else:
            p["id"] = _new_id(p["name"], {x["id"] for x in store.people})
            store.people.append(p)
        store.save()
    return people_page(store, pid)


def unlink_sign_in(store: Store, pid: str, target: str) -> dict:
    """Forget the Entra ID saved on a person, so their next sign-in is matched by email again."""
    _admin(pid)
    with store.lock:
        p = store.person(target)
        if not p:
            raise EngineError("That person is no longer in the list. Reload the page.")
        if p.pop("entraId", None):
            store.log_admin(pid, "Unlinked " + p["name"] + " from Microsoft sign-in")
            store.save()
    return people_page(store, pid)


def signed_in_person(store: Store, who: dict) -> str:
    """The id of the person a Microsoft Entra sign-in belongs to. ``who`` comes from :func:`aura_api.auth.principal`.

    Roles always come from the People list, never from Entra:

    1. A person with this Entra ID.
    2. Otherwise a person with this email (ignoring case), the same match the people and organization
       imports use. Their Entra ID is saved, so later sign-ins match by ID even if the email changes.
    3. Otherwise a new person with the Submitter role, marked ``addedAtSignIn`` for the admin to review.
    """
    entra_id, email = who.get("entraId"), (who.get("email") or "").lower()
    with store.lock:
        p = next((x for x in store.people if entra_id and x.get("entraId") == entra_id), None)
        if p:
            return p["id"]
        p = next((x for x in store.people if email and x.get("email", "").lower() == email), None)
        if p:
            if entra_id and p.get("entraId"):  # this email is linked to a different Microsoft account
                raise EngineError("Your email is linked to a different Microsoft account in AURA. Ask the AURA admin to unlink it.")
            if entra_id:
                p["entraId"] = entra_id
                store.log_admin(p["id"], "Linked " + p["name"] + " to Microsoft sign-in")
                store.save()
            return p["id"]
        if not email:
            raise EngineError("Your Microsoft sign-in did not include an email address, so AURA cannot find you. Ask the AURA admin to add you.")
        name = _norm(who.get("name")) or email
        p = {"id": _new_id(name, {x["id"] for x in store.people}), "unit": "", "name": name, "role": "submitter",
             "title": "", "email": email, "addedAtSignIn": True}
        if entra_id:
            p["entraId"] = entra_id
        store.people.append(p)
        store.activate()
        store.log_admin(p["id"], "Added " + name + " as a Submitter at first sign-in")
        store.save()
        return p["id"]


def delete_person(store: Store, pid: str, target: str) -> dict:
    _admin(pid)
    with store.lock:
        p = store.person(target)
        if not p:
            raise EngineError("That person is no longer in the list. Reload the page.")
        row = _row(p, _references(store), {})
        if row["deleteBlock"]:
            raise EngineError(p["name"] + " cannot be deleted. " + row["deleteBlock"] + " Change their role instead.")
        store.data["people"] = [x for x in store.people if x["id"] != target]
        store.activate()
        store.save()
    return people_page(store, pid)


# ---- CSV ----

def _read_csv(text: str, columns: dict) -> tuple[list[tuple[int, dict]], list[str], list[str]]:
    """Rows as {field: value} with their line numbers, problems with the file, and the headings that
    match no field (their columns are skipped, and the import says so)."""
    text = (text or "").lstrip("﻿")
    if not text.strip():
        return [], ["The file is empty."], []
    reader = csv.reader(io.StringIO(text))
    head = next(reader, [])
    fields = [columns.get(_norm(h).lower()) for h in head]
    skipped = [_norm(h) for h, f in zip(head, fields) if not f and _norm(h)]
    rows = []
    for line, cells in enumerate(reader, start=2):
        if not any(_norm(c) for c in cells):
            continue
        row = {}
        for f, c in zip(fields, cells):
            if f and not row.get(f):
                row[f] = _norm(c)
        rows.append((line, row))
    return rows, [], skipped


def _csv_text(rows: list[list[str]]) -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\r\n").writerows(rows)
    return buf.getvalue()


def people_template(store: Store, pid: str) -> dict:
    _admin(pid)
    return {"filename": "aura-people-template.csv", "csv": _csv_text(PEOPLE_TEMPLATE)}


def cases_template(store: Store, pid: str) -> dict:
    _admin(pid)
    return {"filename": "aura-use-cases-template.csv", "csv": _csv_text(CASES_TEMPLATE)}


def people_export(store: Store, pid: str) -> dict:
    _admin(pid)
    units = {u["id"]: u["label"] for u in store.rules.get("units") or []}
    rows = [PEOPLE_TEMPLATE[0] + ["Entra ID"]] + [[p["name"], p.get("email", ""), constants.ROLE_LABEL.get(p["role"], p["role"]),
                                    units.get(p.get("unit") or "", ""), p.get("title", ""), p.get("entraId", "")] for p in store.people]
    return {"filename": "aura-people.csv", "csv": _csv_text(rows)}


def import_people(store: Store, pid: str, text: str, mode: str = "merge") -> dict:
    """Add or update people from a CSV. ``mode`` ``"replace"`` also removes everyone not in the file.

    People are matched by Entra ID (when the file has that column), then email, then name. A saved
    Entra ID is kept when the row has none. Nothing changes unless every row is valid.
    """
    _admin(pid)
    rows, errors, skipped = _read_csv(text, PEOPLE_COLUMNS)
    if not errors and not rows:
        errors.append("The file has headings but no people.")
    with store.lock:
        people = [dict(p) for p in store.people]
        seen, added, updated = set(), 0, 0
        for line, raw in rows:
            match = next((p for p in people if raw.get("entraId") and p.get("entraId") == raw["entraId"]), None) \
                or next((p for p in people if raw.get("email") and p.get("email", "").lower() == raw["email"].lower()), None) \
                or next((p for p in people if p["name"].lower() == raw.get("name", "").lower()), None)
            try:
                p = _clean_person(people, store.rules, raw, match)  # checked against the list being built
            except EngineError as e:
                errors.append("Row " + str(line) + ": " + e.message)
                continue
            if match:
                if match["id"] in seen:
                    errors.append("Row " + str(line) + ": " + p["name"] + " appears twice in the file.")
                    continue
                match.clear()
                match.update(p)
                updated += 1
            else:
                p["id"] = _new_id(p["name"], {x["id"] for x in people})
                people.append(p)
                added += 1
            seen.add(p["id"])
        removed = []
        if mode == "replace" and not errors:
            refs = _references(store)
            for p in people:
                if p["id"] in seen or p["id"] == ADMIN_ID:
                    continue
                r = refs.get(p["id"], {"cases": 0, "tools": 0})
                if r["cases"] or r["tools"]:
                    errors.append(p["name"] + " is not in the file but is named on use cases or AI tools. "
                                  "Use \"Remove sample use cases and tools\" first, or add them to the file.")
                else:
                    removed.append(p["id"])
            people = [p for p in people if p["id"] not in removed]
        if errors:
            return {"applied": False, "errors": errors[:MAX_ERRORS], "moreErrors": max(0, len(errors) - MAX_ERRORS), "skippedColumns": skipped}
        store.data["people"] = people
        store.activate()
        store.log_admin(pid, "Imported people (" + str(added) + " added, " + str(updated) + " updated, " + str(len(removed)) + " removed)")
        store.save()
    return {"applied": True, "added": added, "updated": updated, "removed": len(removed), "ruleGaps": rule_gaps(store), "skippedColumns": skipped}


def unique_labels(opts: list[dict]) -> list[str]:
    """Option labels for an error message, listing each id once (old labels accepted on import are left out)."""
    seen, out = set(), []
    for o in opts:
        if o["id"] not in seen:
            seen.add(o["id"])
            out.append(o["label"])
    return out


def _pick(text: str, options: list[dict]) -> str | None:
    """An option's id from its id or its label (any case); '' for blank; None when it matches nothing."""
    t = _norm(text).lower()
    if not t:
        return ""
    return next((o["id"] for o in options if t in (o["id"].lower(), o["label"].lower())), None)


def _find_person(people: list[dict], text: str) -> dict | None:
    t = text.lower()
    return next((x for x in people if t and (x.get("email", "").lower() == t or x["name"].lower() == t)), None)


def _case_form(store: Store, raw: dict, problems: list[str]) -> dict:
    """The use case form fields a row fills. Anything wrong goes into ``problems``."""
    form: dict = {k: raw[k] for k in TEXT_FIELDS if raw.get(k)}
    for k in MONEY_FIELDS:
        if raw.get(k):
            n = re.sub(r"[$,\s]", "", raw[k])
            try:
                v = float(n)
                if v < 0:
                    raise ValueError
                form[k] = int(v) if v.is_integer() else v
            except ValueError:
                problems.append("\"" + raw[k] + "\" is not an amount in dollars")
    picks = [("ucType", store.rules.get("ucTypes") or [], "Type of AI use case"),
             ("scope", constants.SCOPE_OPTS + [{"id": "team", "label": "One team"}, {"id": "site", "label": "One site"}], "Who it reaches"),
             ("autonomy", constants.AUTONOMY_OPTS, "What it can do on its own"),
             ("ongoingBasis", [{"id": k, "label": v} for k, v in ONGOING_BASIS.items()], "Running cost is")]
    for k, opts, label in picks:
        if raw.get(k):
            v = _pick(raw[k], opts)
            if v:
                form[k] = v
            else:
                problems.append(label + " \"" + raw[k] + "\" is not one of: " + "; ".join(unique_labels(opts)))
    answers = {}
    for k, v in raw.items():
        if not k.startswith("q:") or not v:
            continue
        q = next(x for x in store.rules["questions"] if x["id"] == k[2:])
        opts = (q.get("options") or [{"id": "yes", "label": "Yes"}, {"id": "no", "label": "No"}]) + [{"id": "unknown", "label": "Not known"}]
        a = _pick(v, opts)
        if a:
            answers[q["id"]] = {"yes": True, "no": False}.get(a, a) if q["type"] == "yesno" else a  # as the form stores them
        else:
            problems.append(q["short"] + " \"" + v + "\" is not one of: " + "; ".join(o["label"] for o in opts))
    if answers:
        form["answers"] = answers
    if raw.get("controls"):
        ids = []
        for t in raw["controls"].split(";"):
            t = _norm(t).lower()
            c = next((x for x in store.rules["controls"] if t and t in (x["id"].lower(), str(x.get("short", "")).lower(), x["text"].lower())), None)
            if c:
                ids.append(c["id"])
            elif t:
                problems.append("\"" + _norm(t) + "\" is not one of the controls")
        if ids:
            form["controls"] = ids
    if raw.get("owner"):
        o = _find_person(store.people, raw["owner"])
        if not o:
            problems.append("no one in the people list has the owner email or name \"" + raw["owner"] + "\"")
        elif o["role"] not in OWNER_ROLES:
            problems.append(o["name"] + " cannot be the owner (" + constants.ROLE_LABEL.get(o["role"], o["role"]) + ")")
        else:
            form["owner"], form["ownerId"] = o["name"], o["id"]
    return form


def _answer_columns(rules: dict) -> dict:
    """Headings for risk answers (a question's short label, id or full wording) and claimed controls."""
    cols = {"claimed controls": "controls", "controls": "controls", "controls claimed": "controls"}
    for q in rules.get("questions") or []:
        for h in (q["id"], q.get("short", ""), q.get("text", "")):
            if h:
                cols.setdefault(_norm(h).lower(), "q:" + q["id"])
    return cols


def _kpi(raw: dict, problems: list[str]) -> dict | None:
    """The KPI a row gives, checked the way the form checks it, or None when the row has no KPI."""
    if not any(raw.get(k) for k in KPI_KEYS):
        return None
    if not raw.get("kpiName"):
        problems.append("a KPI needs a name")
        return None
    d = _norm(raw.get("kpiDir")).lower()
    direction = "higher" if d in ("higher", "higher is better", "up") else "lower" if d in ("lower", "lower is better", "down") else None
    if direction is None:
        problems.append("Better when must be higher or lower for KPI \"" + raw["kpiName"] + "\"")
        return None
    try:
        m = parse_measures([{"name": raw["kpiName"], "dir": direction, "target": raw.get("kpiTarget", ""),
                             "scaleUp": raw.get("kpiScaleUp", ""), "stop": raw.get("kpiStop", ""),
                             "unit": raw.get("kpiUnit", "")}], True)
    except EngineError as e:
        problems.append(e.message)
        return None
    return m[0]


def import_cases(store: Store, pid: str, text: str, default_submitter: str | None = None) -> dict:
    """Log each row as a new suggestion from its submitter, exactly as if they used "New suggestion",
    with any use case form fields the row gives already filled in.

    Only a title is required. A blank description uses the title; a blank submitter uses
    ``default_submitter``; a given ID (such as ``UC-03``) is kept when no other case has it. A row with
    no ID and no title adds one more KPI to the use case above it. Nothing changes unless every row is valid.
    """
    _admin(pid)
    rows, errors, skipped = _read_csv(text, {**CASE_COLUMNS, **_answer_columns(store.rules)})
    if not errors and not rows:
        errors.append("The file has headings but no use cases.")
    fallback = store.person(default_submitter) if default_submitter else None
    taken = {c["id"].lower() for c in store.cases}
    plan: list[dict] = []
    for line, raw in rows:
        row = "Row " + str(line) + ": "
        problems: list[str] = []
        if not raw.get("title") and not raw.get("id") and any(raw.get(k) for k in KPI_KEYS):
            kpi = _kpi(raw, problems)
            if not plan and not errors:
                errors.append(row + "a KPI row must come after the use case it belongs to.")
            elif problems:
                errors += [row + x.rstrip(".") + "." for x in problems]
            elif kpi and plan:
                plan[-1]["form"].setdefault("measures", []).append(kpi)
            continue
        who = raw.get("submitter", "").lower()
        p = _find_person(store.people, who) if who else fallback
        unit = _unit_id(store.rules, raw.get("unit", ""))
        cid = raw.get("id", "")
        if not raw.get("title"):
            errors.append(row + "add a title.")
            continue
        if cid and not CASE_ID.match(cid):
            problems.append("\"" + cid + "\" cannot be used as an ID. Use letters, numbers and dashes, such as UC-03")
        elif cid and cid.lower() in taken:
            problems.append("another use case already has the ID " + cid)
        if not p and who:
            problems.append("no one in the people list has the email or name \"" + raw.get("submitter", "") + "\". Import the people first")
        elif not p:
            problems.append("no submitter. Pick who logs rows without one")
        elif p["role"] in ("admin", "auditor"):
            problems.append(p["name"] + " has a role that cannot log suggestions")
        if unit is None:
            problems.append("\"" + raw.get("unit", "") + "\" is not one of the business units")
        form = _case_form(store, raw, problems)
        kpi = _kpi(raw, problems)
        if problems:
            errors += [row + x.rstrip(".") + "." for x in problems]
            plan.append({"form": {}})  # keeps KPI rows under this one from attaching to the case before it
            continue
        if cid:
            taken.add(cid.lower())
        if kpi:
            form["measures"] = [kpi]
        plan.append({"id": cid or None, "who": p, "title": raw["title"], "idea": raw.get("idea") or raw["title"], "unit": unit, "form": form})
    if errors:
        return {"applied": False, "errors": errors[:MAX_ERRORS], "moreErrors": max(0, len(errors) - MAX_ERRORS), "skippedColumns": skipped}
    from .service import new_suggestion  # here, not at the top: service imports this module
    ids = []
    for x in plan:
        for i, m in enumerate(x["form"].get("measures") or []):
            m["id"] = "m" + str(i + 1)
        ids.append(new_suggestion(store, x["who"], x["title"], x["idea"], x["unit"], x["id"], x["form"])["id"])
    with store.lock:
        store.log_admin(pid, "Imported " + str(len(ids)) + " use case(s)")
        store.save()
    return {"applied": True, "added": len(ids), "ids": ids, "skippedColumns": skipped}


# ---- whole data set ----

def backup(store: Store, pid: str) -> dict:
    _admin(pid)
    day = datetime.fromtimestamp(clock_ms() / 1000, timezone.utc).strftime("%Y-%m-%d")
    return {"filename": "aura-backup-" + day + ".json", "json": js_json(store.data)}


def restore(store: Store, pid: str, data) -> dict:
    """Replace everything with a backup made by :func:`backup`."""
    _admin(pid)
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            raise EngineError("That file is not an AURA backup (it is not readable JSON).")
    if not isinstance(data, dict) or not all(isinstance(data.get(k), list) for k in ("cases", "tools", "versions")) \
            or not isinstance(data.get("rules"), dict) or not isinstance(data.get("meta"), dict):
        raise EngineError("That file is not an AURA backup (cases, tools, rules, versions or meta are missing).")
    data.setdefault("files", [])
    data.setdefault("people", constants.sample_people())
    if not any(p.get("id") == ADMIN_ID and p.get("role") == "admin" for p in data["people"]):
        raise EngineError("That backup has no demo admin, so nobody could manage it after restoring.")
    try:
        norm_rules(data["rules"])
    except Exception:
        raise EngineError("The rules in that backup cannot be read.")
    prev = store.data["meta"].get("adminLog") or []
    store.replace_all(data)
    with store.lock:
        store.log_admin(pid, "Restored a backup (" + str(len(data["cases"])) + " use cases)", prev)
        store.save()
    return {"ok": True, "cases": len(data["cases"]), "people": len(data["people"])}


def clear_samples(store: Store, pid: str) -> dict:
    """Remove every use case, AI tool and uploaded file, keeping the people, rules and training records."""
    _admin(pid)
    with store.lock:
        n = len(store.cases)
        store.data["cases"], store.data["tools"], store.data["files"] = [], [], []
        store.log_admin(pid, "Removed " + str(n) + " use case(s) and every AI tool")
        store.save()
    return {"ok": True, "removed": n}


# ---- Organization page: business units, departments, advisors and experts ----

def _people_brief(store: Store) -> list[dict]:
    return [{"id": p["id"], "name": p["name"], "email": p.get("email", ""), "role": p["role"], "title": p.get("title", "")}
            for p in store.people if p["id"] != ADMIN_ID]


def org_page(store: Store, pid: str) -> dict:
    """The organization as the admin edits it, with the pick-list rows, people, consult areas and what is left to set up."""
    _admin(pid)
    used = {c.get("unitId") for c in store.cases} | {p.get("unit") for p in store.people}
    areas = [{"id": a["id"], "label": a["label"], "enabled": a.get("enabled") is not False} for a in store.saved_rules.get("consultAreas") or []]
    return {"org": json.loads(json.dumps(store.org)), "rows": [{**r, "used": r["id"] in used} for r in org.rows(store.org)], "people": _people_brief(store),
            "areas": areas, "gaps": rule_gaps(store)}


def _org_audit(store: Store, pid: str, action: str, note: str) -> None:
    """Organization changes go in the audit log, under Organization."""
    log = store.data["meta"].setdefault("orgAudit", [])
    log.append({"ts": store.now(), "actor": pid, "auto": False, "action": action, "note": note, "from": "", "to": "", "tag": ""})


def org_save(store: Store, pid: str, org0: dict) -> dict:
    """Save the edited organization. Returns what changed and the people who became advisors of a row,
    so the admin can choose whom to email a link to AURA."""
    _admin(pid)
    with store.lock:
        old = store.org
        new = org._clean(org0, store.people, old, store.cases)
        changed = org.changes(old, new, store.people)
        fresh = org.new_advisors(old, new)
        store.data["org"] = new
        if changed:
            _org_audit(store, pid, "Organization changed", " ".join(changed))
        store.save()
    rows = org.rows(new)
    by = {p["id"]: p for p in store.people}
    return {"saved": True, "changes": changed, "gaps": rule_gaps(store),
            "newAdvisors": [{"id": a, "name": by[a]["name"], "email": by[a].get("email", ""),
                             "rows": [r["label"] for r in rows if r["advisorId"] == a]} for a in fresh if a in by]}


def org_notify(store: Store, pid: str, person_ids) -> dict:
    """Email the chosen new advisors a link to AURA and where to find their use cases (simulated, like every email here)."""
    _admin(pid)
    rows = org.rows(store.org)
    with store.lock:
        mails = store.data["meta"].setdefault("orgMail", [])
        n = 0
        for x in person_ids or []:
            p = store.person(x)
            mine = [r["label"] for r in rows if r["advisorId"] == x]
            if not p or not mine:
                continue
            mails.append({"ts": store.now(), "n": len(mails), "to": [x], "subject": "You are an adoption advisor in AURA",
                          "body": "You are now the adoption advisor for " + ", ".join(mine) + ". Sign in to AURA to see the ideas and "
                                  "use cases from " + ("this area" if len(mine) == 1 else "these areas") + " in your queue.",
                          "kind": "info", "auto": False})
            n += 1
        if n:
            _org_audit(store, pid, "Advisors notified", str(n) + " new advisor(s) emailed a link to AURA.")
        store.save()
    return {"sent": n}


def org_export(store: Store, pid: str) -> dict:
    _admin(pid)
    return org.export(store.org, store.saved_rules, store.people)


def org_import(store: Store, pid: str, text) -> dict:
    """Add an organization file to the current organization: missing people are added (matched by email),
    units and departments are added or matched by name, and experts are set by consult area."""
    _admin(pid)
    o = org.read_file(text)
    with store.lock:
        taken = {p["id"] for p in store.people}
        added: list[dict] = []

        def new_person(name: str, email: str, title: str, role: str) -> dict:
            p = {"id": _new_id(name, taken), "name": name, "email": email, "role": role, "title": title, "unit": ""}
            taken.add(p["id"])
            added.append(p)
            return p

        old = store.org
        new, counts = org.import_into(old, store.people, o, new_person)
        new = org._clean(new, store.people + added, old, store.cases)
        store.people.extend(added)
        store.activate()
        changed = org.changes(old, new, store.people)
        fresh = org.new_advisors(old, new)
        store.data["org"] = new
        _org_audit(store, pid, "Organization imported", " ".join(changed) or "No change.")
        store.save()
    by = {p["id"]: p for p in store.people}
    rows = org.rows(new)
    return {**counts, "gaps": rule_gaps(store),
            "newAdvisors": [{"id": a, "name": by[a]["name"], "email": by[a].get("email", ""),
                             "rows": [r["label"] for r in rows if r["advisorId"] == a]} for a in fresh if a in by]}
