"""The organization: business units, their departments and advisors, and the expert for each consult area.

It used to live in the rules. It is kept apart now, because it describes the company rather than how
cases are judged: a rules file can move to another company, and a company's organization can be set
up again without touching its rules.

Shape (``store.data["org"]``)::

    {"units": [{"id": "bu_x", "label": "Laars", "enabled": True,
                "depts": [{"id": "u_x", "label": "At large", "atLarge": True, "advisorId": "p_1", "enabled": True},
                          {"id": "d_y", "label": "Marketing", "atLarge": False, "advisorId": "", "enabled": True}]}],
     "experts": [{"areaId": "ca_cyber", "personId": "p_2"}]}

Every unit has one At large department that cannot be removed; it holds the unit's advisor, and it
can be renamed. The rows people pick from on forms are the departments, labeled "Unit - Department",
or just "Unit" for an At large row that keeps that name. A department with no advisor of its own uses
its unit's At large advisor. Cases and people point to a row by its id, so renaming never breaks them.

Expert assignments are keyed by consult area id, which comes from the rules. An assignment whose area
is not in the current rules is kept, so it links up again when rules with that area are imported.
"""

from __future__ import annotations

import json
import re

from aura_engine import constants
from aura_engine.errors import EngineError

AT_LARGE = "At large"
ORG_FILE_KIND = "aura-organization"


def blank() -> dict:
    return {"units": [], "experts": []}


def from_rules(rules: dict) -> dict:
    """The organization held in older rules: each business unit becomes a unit with one At large row
    that keeps the old unit id, so cases and people still point to the right place."""
    units = []
    for u in rules.get("units") or []:
        units.append({"id": _bu_id(u["id"]), "label": u.get("label") or u["id"], "enabled": u.get("enabled") is not False,
                      "depts": [{"id": u["id"], "label": AT_LARGE, "atLarge": True, "advisorId": u.get("advisorId") or "", "enabled": True}]})
    experts = [{"areaId": a["id"], "personId": a["personId"]} for a in rules.get("consultAreas") or [] if a.get("personId")]
    return {"units": units, "experts": experts}


def _bu_id(unit_id: str) -> str:
    return "bu_" + re.sub(r"^u_", "", unit_id)


def rows(org: dict) -> list[dict]:
    """The pick list: one row per department, with its label and its advisor (own or the unit's At large)."""
    out = []
    for u in org.get("units") or []:
        lead_dept = next((d for d in u["depts"] if d.get("atLarge")), None)
        unit_advisor = (lead_dept or {}).get("advisorId") or ""
        for d in u["depts"]:
            plain = d.get("atLarge") and d["label"].strip().lower() == AT_LARGE.lower()
            out.append({"id": d["id"], "label": u["label"] if plain else u["label"] + " - " + d["label"],
                        "advisorId": d.get("advisorId") or unit_advisor, "ownAdvisor": bool(d.get("advisorId")),
                        "buId": u["id"], "buLabel": u["label"], "deptLabel": d["label"], "atLarge": bool(d.get("atLarge")),
                        "enabled": u.get("enabled") is not False and d.get("enabled") is not False})
    return out


def expert_for(org: dict, area_id: str) -> str:
    return next((x["personId"] for x in org.get("experts") or [] if x["areaId"] == area_id), "")


def merged_rules(saved: dict, org: dict) -> dict:
    """The rules the engine works with: the saved rules plus the organization's rows and experts."""
    r = dict(saved)
    r["units"] = [{"id": x["id"], "label": x["label"], "advisorId": x["advisorId"], "enabled": x["enabled"]} for x in rows(org)]
    r["consultAreas"] = [{**a, "personId": expert_for(org, a["id"])} for a in saved.get("consultAreas") or []]
    return r


def strip_org(rules: dict) -> dict:
    """Rules without the organization in them, for the Rules page, versions and exports."""
    r = dict(rules)
    r.pop("units", None)
    r["consultAreas"] = [{k: v for k, v in a.items() if k != "personId"} for a in rules.get("consultAreas") or []]
    return r


# ---- checks ----

def setup_gaps(org: dict, rules: dict, people: list[dict]) -> list[str]:
    """What is left to finish setting up, in plain words. Shown on Organization and the Rules page."""
    ids = {p["id"] for p in people}
    out = []
    if not org.get("units"):
        out.append("Add at least one business unit, so submitters can say where an idea comes from.")
    for u in org.get("units") or []:
        if u.get("enabled") is False:
            continue
        al = next((d for d in u["depts"] if d.get("atLarge")), None)
        # A unit whose At large row is off needs no unit advisor, as long as each department it offers has one.
        need_unit = (al and al.get("enabled") is not False) or any(
            d.get("enabled") is not False and not d.get("advisorId") for d in u["depts"] if not d.get("atLarge"))
        if need_unit and (not al or not al.get("advisorId") or al["advisorId"] not in ids):
            out.append(f"Choose an adoption advisor for {u['label']}.")
        for d in u["depts"]:
            if not d.get("atLarge") and d.get("advisorId") and d["advisorId"] not in ids:
                out.append(f"Choose an adoption advisor for {u['label']} - {d['label']}.")
    areas = {a["id"]: a for a in rules.get("consultAreas") or [] if a.get("enabled") is not False}
    for aid, a in areas.items():
        pid = expert_for(org, aid)
        if not pid or pid not in ids:
            out.append(f"Choose an expert for {a['label']}.")
    for x in org.get("experts") or []:
        if x["areaId"] not in areas:
            name = next((p["name"] for p in people if p["id"] == x["personId"]), x["personId"])
            out.append(f"{name} is the expert for {x.get('areaLabel') or x['areaId']}, which the current rules do not have. "
                       "It links up again if rules with that area are imported.")
    if not any(p.get("role") == "lead" for p in people):
        out.append("Give someone the Governance lead role. AURA needs one to triage and chair the panel.")
    return out


def _clean(org0: dict, people: list[dict], old: dict, cases: list[dict]) -> dict:
    """Check an organization sent from the browser and return it tidied. Raises EngineError."""
    if not isinstance(org0, dict) or not isinstance(org0.get("units"), list):
        raise EngineError("The organization is missing its business units.")
    ids = {p["id"] for p in people}
    used = {c.get("unitId") for c in cases} | {p.get("unit") for p in people}
    units, seen_ids, seen_labels = [], set(), set()
    for u0 in org0["units"]:
        label = str(u0.get("label") or "").strip()
        if not label:
            raise EngineError("Every business unit needs a name.")
        if label.lower() in seen_labels:
            raise EngineError(f'There are two business units called "{label}".')
        seen_labels.add(label.lower())
        uid = str(u0.get("id") or "").strip() or _new_id("bu_", label, seen_ids)
        depts, dlabels = [], set()
        for d0 in u0.get("depts") or []:
            dl = str(d0.get("label") or "").strip()
            if not dl:
                raise EngineError(f"Every department in {label} needs a name.")
            if dl.lower() in dlabels:
                raise EngineError(f'{label} has two departments called "{dl}".')
            dlabels.add(dl.lower())
            adv = str(d0.get("advisorId") or "")
            if adv and adv not in ids:
                raise EngineError(f"The advisor for {label} - {dl} is not in the people list.")
            did = str(d0.get("id") or "").strip() or _new_id("d_", label + " " + dl, seen_ids)
            depts.append({"id": did, "label": dl, "atLarge": bool(d0.get("atLarge")), "advisorId": adv,
                          "enabled": d0.get("enabled") is not False})
        if not any(d["atLarge"] for d in depts):
            depts.insert(0, {"id": _new_id("d_", label + " at large", seen_ids), "label": AT_LARGE, "atLarge": True,
                             "advisorId": "", "enabled": True})
        if sum(d["atLarge"] for d in depts) > 1:
            raise EngineError(f"{label} can have only one At large department.")
        units.append({"id": uid, "label": label, "enabled": u0.get("enabled") is not False, "depts": depts})
    # Removing is refused for anything in use; turning it off is always allowed.
    new_dept_ids = {d["id"] for u in units for d in u["depts"]}
    for r in rows(old):
        if r["id"] not in new_dept_ids and r["id"] in used:
            raise EngineError(f"{r['label']} is used by a case or a person, so it cannot be removed. Turn it off instead.")
    experts = []
    for x in org0.get("experts") or []:
        if not x.get("personId"):
            continue
        if x["personId"] not in ids:
            raise EngineError("An expert is not in the people list.")
        experts.append({k: x[k] for k in ("areaId", "personId", "areaLabel") if x.get(k)})
    return {"units": units, "experts": experts}


def _new_id(prefix: str, label: str, taken: set) -> str:
    base = prefix + (re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_") or "x")[:24]
    i, cand = 1, base
    while cand in taken:
        i += 1
        cand = f"{base}_{i}"
    taken.add(cand)
    return cand


def new_advisors(old: dict, new: dict) -> list[str]:
    """People who now advise a row they did not advise before: the checklist for the welcome email."""
    before = {(r["id"], r["advisorId"]) for r in rows(old)}
    out = []
    for r in rows(new):
        if r["advisorId"] and (r["id"], r["advisorId"]) not in before and r["advisorId"] not in out:
            out.append(r["advisorId"])
    return out


def changes(old: dict, new: dict, people: list[dict]) -> list[str]:
    """What changed, in words, for the audit log."""
    name = {p["id"]: p["name"] for p in people}
    a = {r["id"]: r for r in rows(old)}
    b = {r["id"]: r for r in rows(new)}
    out = [f"Added {b[i]['label']}." for i in b if i not in a] + [f"Removed {a[i]['label']}." for i in a if i not in b]
    for i in a.keys() & b.keys():
        if a[i]["label"] != b[i]["label"]:
            out.append(f"Renamed {a[i]['label']} to {b[i]['label']}.")
        if a[i]["advisorId"] != b[i]["advisorId"]:
            out.append(f"{b[i]['label']}: advisor {name.get(a[i]['advisorId'], 'none')} to {name.get(b[i]['advisorId'], 'none')}.")
        if a[i]["enabled"] != b[i]["enabled"]:
            out.append(f"{b[i]['label']} turned {'on' if b[i]['enabled'] else 'off'}.")
    ea = {x["areaId"]: x["personId"] for x in old.get("experts") or []}
    eb = {x["areaId"]: x["personId"] for x in new.get("experts") or []}
    for k in ea.keys() | eb.keys():
        if ea.get(k) != eb.get(k):
            out.append(f"Expert for {k}: {name.get(ea.get(k), 'none')} to {name.get(eb.get(k), 'none')}.")
    return out


# ---- file export and import ----

def export(org: dict, rules: dict, people: list[dict]) -> dict:
    """The organization as a JSON file. People are named by email, so the file works in a new database."""
    by = {p["id"]: p for p in people}
    def who(pid):
        if pid not in by:
            return None
        p = by[pid]
        out = {"name": p["name"], "email": p.get("email", ""), "title": p.get("title", "")}
        if p.get("entraId"):
            out["entraId"] = p["entraId"]  # Microsoft Entra ID, once the person has signed in
        return out
    areas = {a["id"]: a["label"] for a in rules.get("consultAreas") or []}
    data = {"kind": ORG_FILE_KIND, "version": 1,
            "units": [{"label": u["label"], "enabled": u.get("enabled") is not False,
                       "departments": [{"label": d["label"], "atLarge": bool(d.get("atLarge")), "enabled": d.get("enabled") is not False,
                                        "advisor": who(d.get("advisorId"))} for d in u["depts"]]} for u in org.get("units") or []],
            "experts": [{"areaId": x["areaId"], "area": areas.get(x["areaId"], x.get("areaLabel", "")), "expert": who(x["personId"])}
                        for x in org.get("experts") or [] if x["personId"] in by]}
    return {"filename": "AURA organization.json", "json": json.dumps(data, indent=2, ensure_ascii=False)}


def read_file(text) -> dict:
    try:
        o = json.loads(text) if isinstance(text, str) else text
    except ValueError as e:
        raise EngineError("That is not valid JSON: " + str(e))
    if not isinstance(o, dict) or o.get("kind") != ORG_FILE_KIND or not isinstance(o.get("units"), list):
        raise EngineError("This is not an AURA organization file. Use a file made with Export organization.")
    return o


def import_into(org: dict, people: list[dict], o: dict, new_person) -> tuple[dict, dict]:
    """Merge an organization file into the current organization.

    People are matched by Entra ID when the file has one, then by email (ignoring case), and added
    when missing (``new_person(name, email, title, role)`` makes one). Units and departments are matched by name: new ones are added, and a matching department
    takes the advisor in the file. Expert assignments are set by consult area id. Returns the new
    organization and counts for the report."""
    out = json.loads(json.dumps(org))
    counts = {"unitsAdded": 0, "deptsAdded": 0, "advisorsChanged": 0, "peopleAdded": 0, "expertsSet": 0}
    by_email = {p.get("email", "").lower(): p for p in people if p.get("email")}
    by_entra = {p["entraId"]: p for p in people if p.get("entraId")}

    by_name = {p["name"].lower(): p for p in people}
    made: set = set()

    def person_for(x: dict | None, role: str) -> str:
        if not x:
            return ""
        if x.get("entraId") and x["entraId"] in by_entra:
            return by_entra[x["entraId"]]["id"]
        if not x.get("email"):  # without an email, only someone already listed under that exact name matches
            p = by_name.get(str(x.get("name") or "").lower())
            return p["id"] if p else ""
        email = x["email"].strip().lower()
        if email not in by_email:
            by_email[email] = new_person(x.get("name") or email, x["email"].strip(), x.get("title") or "", role)
            if x.get("entraId"):
                by_email[email]["entraId"] = x["entraId"]
                by_entra[x["entraId"]] = by_email[email]
            counts["peopleAdded"] += 1
            made.add(by_email[email]["id"])
        return by_email[email]["id"]

    taken = {u["id"] for u in out["units"]} | {d["id"] for u in out["units"] for d in u["depts"]}
    for u0 in o["units"]:
        label = str(u0.get("label") or "").strip()
        if not label:
            continue
        u = next((x for x in out["units"] if x["label"].lower() == label.lower()), None)
        if not u:
            u = {"id": _new_id("bu_", label, taken), "label": label, "enabled": u0.get("enabled") is not False, "depts": []}
            out["units"].append(u)
            counts["unitsAdded"] += 1
        for d0 in u0.get("departments") or []:
            dl = str(d0.get("label") or "").strip()
            if not dl:
                continue
            at = bool(d0.get("atLarge"))
            d = next((x for x in u["depts"] if (at and x.get("atLarge")) or x["label"].lower() == dl.lower()), None)
            adv = person_for(d0.get("advisor"), "advisor")
            if not d:
                d = {"id": _new_id("d_", label + " " + dl, taken), "label": dl, "atLarge": at, "advisorId": adv,
                     "enabled": d0.get("enabled") is not False}
                u["depts"].append(d)
                counts["deptsAdded"] += 1
            elif adv and d.get("advisorId") != adv:
                d["advisorId"] = adv
                counts["advisorsChanged"] += 1
            added = next((p for p in by_email.values() if p["id"] == adv and p["id"] in made), None)
            if added and not added.get("unit"):
                added["unit"] = d["id"]  # a new advisor belongs to the department they advise
        if not any(d.get("atLarge") for d in u["depts"]):
            u["depts"].insert(0, {"id": _new_id("d_", label + " at large", taken), "label": AT_LARGE, "atLarge": True,
                                  "advisorId": "", "enabled": True})
    for x in o.get("experts") or []:
        pid = person_for(x.get("expert"), "sme")
        if x.get("areaId") and pid:
            out["experts"] = [e for e in out["experts"] if e["areaId"] != x["areaId"]] + [
                {"areaId": x["areaId"], "personId": pid, **({"areaLabel": x["area"]} if x.get("area") else {})}]
            counts["expertsSet"] += 1
    return out, counts


def role_label(role: str) -> str:
    return constants.ROLE_LABEL.get(role, role)
