"""Fixed names and lists the whole engine shares: stages, tiers, roles, and the sample people.

Nothing here changes while the app runs. The editable policy (questions, rules, points,
deadlines) lives in the rules object built by :func:`aura_engine.rules.default_rules`.

The sample people are invented. Their ids, such as ``p_elena``, appear in every sample case and in
the tests, so they must not change. :data:`PEOPLE` starts as the sample people; the API swaps in the
people its data holds with :func:`use_people`, so an admin can add real people on the deployed site
without any names entering this repository.
"""

from __future__ import annotations

from .jsx import truthy

APP_VERSION = "0.3"
APP_BUILD = 27

# One day in milliseconds. All engine times are milliseconds since 1 January 1970 (UTC), as in JavaScript.
DAY = 86400000

TIERS = ["low", "moderate", "high", "critical"]
TIER_LABEL = {"low": "Low", "moderate": "Moderate", "high": "High", "critical": "Critical"}

# The order a case moves through. "closed" is the end for rejected cases.
STAGES = ["suggestion", "use_case", "vetting", "panel", "exec", "pilot", "production", "closed"]
STAGE_LABEL = {
    "suggestion": "Suggestion", "use_case": "Use case", "vetting": "Vetting", "panel": "Panel review",
    "exec": "AI Governance Team review", "pilot": "Pilot", "production": "Production", "closed": "Closed",
}
ROLE_LABEL = {
    "submitter": "Submitter", "advisor": "Adoption advisor", "lead": "Governance lead", "panel": "Panel reviewer",
    "sme": "Subject matter expert", "stakeholder": "Process stakeholder", "exec": "AI Governance Team member",
    "auditor": "Auditor (read-only)", "admin": "Demo admin",
}


def _p(pid: str, unit: str, name: str, role: str, title: str) -> dict:
    return {"id": pid, "unit": unit, "name": name, "role": role, "title": title}


# The sample people, in the same order as build 27 (the order matters: "the first lead" is used in places).
PEOPLE = [
    _p("p_dana", "u_ops", "Dana Whitfield", "submitter", "Plant operations"),
    _p("p_marcus", "u_eng", "Marcus Lee", "submitter", "Product engineering"),
    _p("p_priya", "u_cs", "Priya Nair", "submitter", "Customer service"),
    _p("p_jordan", "u_corp", "Jordan Ellis", "advisor", "AI adoption team"),
    _p("p_elena", "u_legal", "Elena Duarte", "lead", "Governance lead, panel chair"),
    _p("p_sam", "u_corp", "Sam Okafor", "panel", "Panel reviewer, finance"),
    _p("p_naomi", "u_corp", "Naomi Park", "panel", "Panel reviewer, IT"),
    _p("p_ravi", "u_corp", "Ravi Menon", "sme", "Cybersecurity"),
    _p("p_claire", "u_legal", "Claire Dubois", "sme", "Legal"),
    _p("p_jack", "u_ops", "Jack Tran", "sme", "Operations"),
    _p("p_hannah", "u_ops", "Hannah Cole", "stakeholder", "Production manager"),
    _p("p_luis", "u_cs", "Luis Garcia", "stakeholder", "Field service lead"),
    _p("p_tamika", "u_ops", "Tamika Rowe", "stakeholder", "Quality manager"),
    _p("p_margaret", "u_ops", "Margaret Hale", "exec", "Chief operating officer"),
    _p("p_victor", "u_corp", "Victor Shaw", "exec", "Chief financial officer"),
    _p("p_ines", "u_eng", "Ines Alvarez", "exec", "Chief technology officer"),
    _p("p_auditor", "u_legal", "Rhea Callahan", "auditor", "Internal audit, read-only"),
    _p("p_admin", "u_corp", "Demo admin", "admin", "Manages rules and sample data"),
    _p("p_noor", "u_eng", "Noor Haddad", "advisor", "AI adoption team"),
    _p("p_grant", "u_cs", "Grant Mercer", "advisor", "AI adoption team"),
    _p("p_mei", "u_corp", "Mei Lin", "sme", "IT standards"),
    _p("p_omar", "u_corp", "Omar Reyes", "sme", "Data steward"),
    _p("p_mina", "u_eng", "Mina Kowalski", "sme", "AI safety"),
    _p("p_tomas", "u_ops", "Tomas Brandt", "submitter", "New hire, plant operations"),
]

# A frozen copy of the sample people, for resets and tests. PEOPLE itself may be swapped (use_people).
SAMPLE_PEOPLE = tuple(dict(p) for p in PEOPLE)

# Every role a person can have, in the order screens list them.
ROLES = list(ROLE_LABEL)


def sample_people() -> list[dict]:
    """A fresh, editable copy of the sample people."""
    return [dict(p) for p in SAMPLE_PEOPLE]


def use_people(people: list[dict]) -> None:
    """Make ``people`` the list every engine function reads (``by_id``, ``with_role``, queues, seed).

    The list is replaced in place, so modules that imported :data:`PEOPLE` see the change. Not in
    build 27, where the people were fixed; the engine still only reads the list and never changes it.
    """
    PEOPLE[:] = people


# The actor recorded for automated steps, such as triage and reminders.
SYSTEM = {"id": "system", "name": "System (automated)", "role": "system", "title": ""}


def by_id(pid) -> dict:
    """Look a person up by id. Unknown ids get a stand-in record, so callers never get None.

    JavaScript ``byId``. ``by_id('system')`` gives :data:`SYSTEM`.
    """
    for p in PEOPLE:
        if p["id"] == pid:
            return p
    if pid == "system":
        return SYSTEM
    return {"id": pid, "name": pid if truthy(pid) else "Unknown", "role": "unknown", "title": ""}


def with_role(role: str) -> list[dict]:
    """Everyone with this role, in list order. JavaScript ``withRole``."""
    return [p for p in PEOPLE if p["role"] == role]


def lead_id() -> str | None:
    """The id of the first governance lead. JavaScript ``leadId``."""
    leads = with_role("lead")
    return leads[0]["id"] if leads else None


def unit_of(pid) -> str:
    """The business unit of a person, or '' if unknown. JavaScript ``unitOf``."""
    return by_id(pid).get("unit") or ""


# How bias was checked at a production review.
BIAS_OPTS = [
    ["none", "Not reviewed this period"], ["informal", "Informal check"], ["structured", "Structured test"],
    ["audit", "Independent audit"], ["na", "Not applicable: does not affect individuals"],
]

# Answer options shared by many questions.
YN_OPTS = [{"id": "yes", "label": "Yes"}, {"id": "no", "label": "No"}]
UNKNOWN_OPT = {"id": "unknown", "label": "Not known"}
SCOPE_OPTS = [
    {"id": "team", "label": "One department", "help": "One department within a business unit."},
    {"id": "site", "label": "Several departments, or an entire business unit",
     "help": "More than one department, or all of one business unit."},
    {"id": "company", "label": "Whole company", "help": "The whole company, including every business unit."},
    {"id": "customer", "label": "Customers or the public",
     "help": "Customers, installers, the public, or anyone outside the company."},
]
AUTONOMY_OPTS = [
    {"id": "advice", "label": "Gives advice only"}, {"id": "assist", "label": "Assists a person who decides"},
    {"id": "automate", "label": "Acts on its own"},
]

RULE_KINDS = {"guardrail": "Guardrail", "condition": "Condition to clear", "require": "Required control", "override": "Minimum tier rule", "points": "Points"}
RULE_PLURAL = {"guardrail": "Guardrails", "condition": "Conditions to clear", "require": "Required controls", "override": "Minimum tier rules", "points": "Points"}
KIND_ORDER = ["guardrail", "condition", "require", "override", "points"]


def t_idx(tier) -> int:
    """Position of a tier, low = 0. Unknown tiers count as low. JavaScript ``tIdx``."""
    return TIERS.index(tier) if tier in TIERS else 0


def max_tier(a, b):
    """The higher of two tiers (the first one when equal). JavaScript ``maxTier``."""
    return a if t_idx(a) >= t_idx(b) else b
