"""The API end to end, through the same ``dispatch`` function both web hosts use.

Each test gets a fresh in-memory store built at a fixed time, so results never depend on the clock.
"""

import base64
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "api"))

from aura_api.routes import dispatch  # noqa: E402

from .stores import KINDS, new_store  # noqa: E402
from aura_api.store import Store  # noqa: E402

NOW = "1793804400000"


@pytest.fixture(params=KINDS)
def api(monkeypatch, request, tmp_path):
    monkeypatch.setenv("AURA_FIXED_NOW", NOW)
    store = new_store(request.param, tmp_path)

    def call(method, path, pid="p_elena", body=None, **query):
        return dispatch(store, method, path, query, body, {"X-Aura-Person": pid} if pid else {})

    call.store = store
    return call


def test_bootstrap_lists_people_and_rules(api):
    status, out = api("GET", "/api/bootstrap", pid=None)
    assert status == 200 and len(out["people"]) == 24 and out["rules"]["questions"]


def test_unknown_person_is_refused(api):
    assert api("GET", "/api/cases", pid="p_nobody") == (400, {"error": "Choose who you are acting as."})


def test_unknown_case_and_endpoint_are_404(api):
    assert api("GET", "/api/cases/UC-9999")[0] == 404
    assert api("GET", "/api/nothing")[0] == 404


def test_queue_matches_the_people_who_can_act(api):
    _, q = api("GET", "/api/queue", pid="p_elena")
    assert "UC-1006" in [i["id"] for i in q["items"]]  # the lead vets UC-1006
    _, auditor = api("GET", "/api/queue", pid="p_auditor")
    assert auditor["items"] == []  # the auditor only reads


def test_suggestion_to_use_case_and_mail_to_advisor(api):
    status, made = api("POST", "/api/cases", pid="p_priya", body={"title": "Pump failure alerts", "idea": "Predict pump failures from vibration data."})
    assert status == 200 and made["case"]["advisorId"] == "p_grant"
    cid = made["case"]["id"]
    assert made["case"]["outbox"][-1]["to"] == ["p_grant"]
    status, dev = api("POST", f"/api/cases/{cid}/actions/develop", pid="p_grant", body={"input": {}})
    assert status == 200 and dev["case"]["stage"] == "use_case"


def test_engine_refusals_come_back_as_400_with_the_message(api):
    status, out = api("POST", "/api/cases/UC-1012/actions/submit", pid="p_sam", body={"input": {}})
    assert status == 400 and out["error"] == "This action is not available to Sam Okafor right now."


def test_reviewer_notes_are_hidden_from_the_submitter(api):
    _, sam = api("POST", "/api/cases/UC-1012/actions/rv_vote", pid="p_sam", body={"input": {"decision": "approve", "strength": "leaning", "text": "Secret view"}})
    assert any(e["action"].startswith("Panel note") for e in sam["case"]["audit"])
    sub = sam["case"]["submitterId"]
    _, seen = api("GET", "/api/cases/UC-1012", pid=sub)
    assert not any(e["action"].startswith("Panel note") for e in seen["case"]["audit"])
    assert any(e["action"] == "Reviewer note recorded" for e in seen["case"]["audit"])


def test_form_preview_shows_required_consults(api):
    _, out = api("POST", "/api/cases/UC-1008/preview", pid="p_dana", body={"form": {"ucType": "use", "answers": {"q_pii": True}, "scope": "team", "autonomy": "advice", "controls": []}})
    assert out["consultNeeds"]["ca_data"]["level"] == "required"


def test_evidence_upload_is_stored_with_the_case(api):
    _, c = api("GET", "/api/cases/UC-1012", pid="p_dana")
    owner = c["case"]["submitterId"]
    _, c = api("GET", "/api/cases/UC-1012", pid=owner)
    add = next((a for a in c["actions"] if a["id"] == "add_evidence"), None)
    assert add, [a["id"] for a in c["actions"]]
    control = c["case"]["form"]["controls"][0]
    data = "data:text/plain;base64," + base64.b64encode(b"evidence text").decode()
    status, out = api("POST", "/api/cases/UC-1012/actions/add_evidence", pid=owner,
                      body={"input": {"controlId": control, "note": "", "upload": {"name": "notes.txt", "type": "text/plain", "dataUrl": data}}})
    assert status == 200, out
    file_id = next(f["id"] for f in api.store.data["files"] if f["name"] == "notes.txt")
    assert api("GET", f"/api/files/{file_id}")[1]["data"] == data


def test_ai_tool_report_flow(api):
    _, t = api("POST", "/api/tools", pid="p_dana")
    assert t["status"] == "draft"
    _, others = api("GET", "/api/tools", pid="p_sam")
    assert t["id"] not in [x["id"] for x in others]  # a draft is private
    form = {"name": "Meeting notes bot", "purpose": "Summarize meetings", "ownerId": "p_dana"}
    status, rep = api("POST", f"/api/tools/{t['id']}/actions/report_tool", pid="p_dana", body={"input": {"form": form}})
    assert status == 200 and rep["status"] == "reported"


def test_sweep_and_reset_are_restricted(api):
    assert api("POST", "/api/admin/sweep", pid="p_dana")[0] == 400
    assert api("POST", "/api/admin/sweep", pid="p_elena")[0] == 200
    assert api("POST", "/api/admin/reset", pid="p_elena")[0] == 400
    assert api("POST", "/api/admin/reset", pid="p_admin")[0] == 200


def test_outbox_filters_by_person(api):
    _, mails = api("GET", "/api/outbox", who="p_grant")
    assert mails and all("p_grant" in m["to"] for m in mails)


def test_audit_log_is_newest_first_and_filters_by_case(api):
    status, out = api("GET", "/api/audit", who="UC-1012")
    assert status == 200 and out["total"] == len(out["entries"]) > 0
    assert {e["caseId"] for e in out["entries"]} == {"UC-1012"}
    times = [e["ts"] for e in out["entries"]]
    assert times == sorted(times, reverse=True)


def test_tamper_is_caught_by_verify(api):
    _, before = api("POST", "/api/audit/verify")
    assert all(r["ok"] for r in before["results"])
    assert api("POST", "/api/admin/tamper", pid="p_dana")[0] == 400   # only the admin may
    status, t = api("POST", "/api/admin/tamper", pid="p_admin")
    assert status == 200
    _, after = api("POST", "/api/audit/verify")
    bad = [r for r in after["results"] if not r["ok"]]
    assert len(bad) == 1 and bad[0]["id"] == t["caseId"] and bad[0]["brokenAt"] == t["entry"]


def test_audit_export_is_csv_oldest_first(api):
    status, out = api("GET", "/api/audit/export")
    lines = out["csv"].split("\n")
    assert status == 200 and out["filename"] == "audit-log.csv"
    assert lines[0].startswith("Time,Case,Title,Actor")
    assert lines[1] < lines[-1]  # ISO times sort as text, so the first row is the oldest


# ---- training ----

def test_completing_training_clears_what_is_due(api):
    _, before = api("GET", "/api/training", pid="p_hannah")
    due = [t for t in before["mine"] if t["state"] in ("due", "overdue")]
    assert before["dueCount"] == len(due) == 1 and before["canMark"]
    status, after = api("POST", "/api/training/" + due[0]["id"] + "/complete", pid="p_hannah")
    assert status == 200 and after["dueCount"] == 0
    done = next(t for t in after["mine"] if t["id"] == due[0]["id"])
    assert done["state"] == "current" and done["completedAt"] == int(NOW) and done["completedVersion"] == due[0]["version"]


def test_completing_keeps_other_courses_and_refuses_admin(api):
    _, before = api("GET", "/api/training", pid="p_dana")
    first = before["mine"][0]
    api("POST", "/api/training/" + before["mine"][1]["id"] + "/complete", pid="p_dana")
    _, after = api("GET", "/api/training", pid="p_dana")
    assert after["mine"][0]["completedAt"] == first["completedAt"]  # the other record is untouched
    assert api("POST", "/api/training/t_intro/complete", pid="p_admin")[0] == 400
    assert api("POST", "/api/training/t_nope/complete", pid="p_dana")[0] == 404


def test_only_managers_see_who_has_completed_what(api):
    assert api("GET", "/api/training", pid="p_dana")[1]["matrix"] is None
    _, lead = api("GET", "/api/training", pid="p_elena")
    assert len(lead["matrix"]["rows"]) == 22 and lead["canRemind"]
    assert all(set(r["states"]) == {t["id"] for t in lead["matrix"]["trainings"]} for r in lead["matrix"]["rows"])


def test_training_reminders_go_to_the_outbox(api):
    assert api("POST", "/api/training/remind", pid="p_dana")[0] == 400
    status, out = api("POST", "/api/training/remind", pid="p_elena")
    assert status == 200 and out["peopleReminded"] > 0
    _, mails = api("GET", "/api/outbox", pid="p_elena")
    reminders = [m for m in mails if m["subject"] == "Reminder: training due"]
    assert len(reminders) == out["peopleReminded"] and reminders[0]["ref"]["id"] == "TRAINING"
    assert reminders[0]["body"].startswith("Please complete: ")


# ---- dashboard ----

def test_dashboard_figures_from_the_sample_data(api):
    status, d = api("GET", "/api/dashboard")
    assert status == 200
    k = d["kpis"]
    assert k["open"] == 14 and k["overdue"]["count"] == 5 and k["overdue"]["pct"] == 36
    assert k["overdue"]["goal"] == {"text": "25%", "met": False} and k["value"]["text"] == "$829K"
    assert sum(s["total"] for s in d["pipeline"]) == 18
    assert [c["id"] for c in d["mostOverdue"]][:2] == ["UC-1007", "UC-1005"]
    assert {a["id"] for a in d["alerts"]} == {"UC-1001", "UC-1005"}
    assert d["exceptions"]["days"] == 180 and d["exceptions"]["rows"]


def test_dashboard_training_summary_is_for_managers_only(api):
    assert api("GET", "/api/dashboard", pid="p_dana")[1]["training"] is None
    rows = api("GET", "/api/dashboard", pid="p_elena")[1]["training"]
    assert rows and all(r["ok"] + r["notDone"] == r["applies"] for r in rows)


def test_dashboard_exceptions_period(api):
    _, everything = api("GET", "/api/dashboard", exDays="0")
    _, month = api("GET", "/api/dashboard", exDays="30")

    def total(d):
        return sum(r["total"] for r in d["exceptions"]["rows"])
    assert total(month) <= total(everything)
    assert api("GET", "/api/dashboard", exDays="7")[0] == 400


def test_cases_export_is_csv_by_id(api):
    status, out = api("GET", "/api/cases/export")
    lines = out["csv"].split("\n")
    assert status == 200 and out["filename"] == "use-cases.csv"
    assert lines[0].startswith("ID,Title,Proposed solution,Stage") and lines[1].startswith("UC-1001,")


# ---- rules editor ----

def _rules(api):
    return api("GET", "/api/rules", pid="p_admin")[1]


def test_only_the_admin_edits_rules(api):
    assert api("GET", "/api/rules", pid="p_elena")[0] == 400
    page = _rules(api)
    assert page["version"] == 1 and page["versions"][0]["n"] == 1 and page["labels"]["kindOrder"][0] == "guardrail"


def test_inspect_explains_what_each_item_is_used_by(api):
    draft = _rules(api)["rules"]
    status, info = api("POST", "/api/rules/inspect", pid="p_admin", body={"draft": draft})
    assert status == 200 and info["changes"] == [] and info["dirtyTabs"] == []
    assert info["questions"]["q_us"]["deleteBlock"].startswith("Used by")
    assert info["rules"]["g_enc"]["when"] == '"Unencrypted data" is Yes or Not known'


def test_adding_a_rule_then_saving_makes_a_new_version(api):
    draft = _rules(api)["rules"]
    item = {"kind": "points", "label": "Test rule", "enabled": True, "when": [{"src": "q:q_us", "in": ["yes"]}], "points": 2}
    status, out = api("POST", "/api/rules/item", pid="p_admin", body={"draft": draft, "kind": "rule", "item": item, "isNew": True})
    assert status == 200 and out["draft"]["rules"][-1]["id"] == "pt_test_rule"
    _, info = api("POST", "/api/rules/inspect", pid="p_admin", body={"draft": out["draft"]})
    assert info["changes"] == ["Rule added: Test rule."] and info["dirtyTabs"] == ["rules"]
    assert api("POST", "/api/rules/save", pid="p_admin", body={"draft": out["draft"], "reason": " "})[0] == 400
    status, saved = api("POST", "/api/rules/save", pid="p_admin", body={"draft": out["draft"], "reason": "Testing"})
    assert saved == {"saved": True, "version": 2}
    page = _rules(api)
    assert page["version"] == 2 and page["versions"][0]["summary"] == ["Rule added: Test rule."]
    assert api("GET", "/api/bootstrap", pid=None)[1]["rules"]["rules"][-1]["id"] == "pt_test_rule"


def test_an_edit_with_a_blank_condition_is_refused(api):
    draft = _rules(api)["rules"]
    item = {"kind": "points", "label": "x", "when": [{"src": "q:q_us", "in": []}]}
    assert api("POST", "/api/rules/item", pid="p_admin", body={"draft": draft, "kind": "rule", "item": item, "isNew": True}) == \
        (400, {"error": "Condition 1 needs at least one answer ticked."})


def test_save_refuses_errors_and_waits_for_warnings(api):
    draft = _rules(api)["rules"]
    used = dict(draft, questions=[q for q in draft["questions"] if q["id"] != "q_us"])  # deleting an answered question
    _, out = api("POST", "/api/rules/save", pid="p_admin", body={"draft": used, "reason": "x", "acceptWarnings": True})
    assert out["saved"] is False and out["errors"]
    assert _rules(api)["version"] == 1
    assert api("POST", "/api/rules/save", pid="p_admin", body={"draft": {"nope": 1}, "reason": "x"}) == \
        (400, {"error": "The rules are missing required sections."})


def test_what_if_scores_imaginary_answers(api):
    draft = _rules(api)["rules"]
    _, calm = api("POST", "/api/rules/whatif", pid="p_admin", body={"draft": draft, "input": {}})
    _, risky = api("POST", "/api/rules/whatif", pid="p_admin", body={"draft": draft, "input": {"answers": {"q_enc": "unknown"}}})
    assert calm["stops"] == [] and [s["id"] for s in risky["stops"]] == ["g_enc"]
    assert calm["questions"] and all({"id", "text", "options"} <= set(q) for q in calm["questions"])


def test_loading_an_old_version_and_rescoring(api):
    assert api("GET", "/api/rules/versions/1", pid="p_admin")[1]["rules"]["questions"]
    assert api("GET", "/api/rules/versions/9", pid="p_admin")[0] == 404
    assert api("POST", "/api/rules/rescore", pid="p_dana")[0] == 400
    status, out = api("POST", "/api/rules/rescore", pid="p_elena")
    assert status == 200 and out["rescored"] > 0


def test_demo_clock_and_admin_events(api):
    assert api("POST", "/api/admin/clock", pid="p_elena", body={"days": 3})[0] == 400
    assert api("POST", "/api/admin/clock", pid="p_admin", body={"days": "soon"}) == (400, {"error": "Give a whole number of days."})
    assert api("POST", "/api/admin/clock", pid="p_admin", body={"days": 3})[1]["clockOffsetMs"] == 3 * 86400000
    assert api("GET", "/api/bootstrap")[1]["clockOffsetMs"] == 3 * 86400000
    info = api("GET", "/api/admin/info", pid="p_admin")[1]
    assert info["clockOffsetMs"] == 3 * 86400000 and info["sampleCases"] == 18 and info["storage"] in ("memory", "sql")
    assert api("GET", "/api/admin/info", pid="p_elena")[0] == 400
    saved = api("GET", "/api/admin/backup", pid="p_admin")[1]["json"]
    api("POST", "/api/admin/clock", pid="p_admin", body={"days": 0})
    assert api("GET", "/api/admin/info", pid="p_admin")[1]["clockOffsetMs"] == 0
    assert api("POST", "/api/admin/restore", pid="p_admin", body={"data": saved})[1]["cases"] == 18
    api("POST", "/api/admin/reset", pid="p_admin")
    log = api("GET", "/api/admin/info", pid="p_admin")[1]["adminLog"]
    assert [x["what"] for x in log] == ["Reset to sample data", "Restored a backup (18 use cases)"]
    assert api("GET", "/api/admin/info", pid="p_admin")[1]["clockOffsetMs"] == 0


def test_form_preview_counts_section_gaps_and_the_before_you_submit_check(api):
    form = {"ucType": "vendor", "scope": "customer", "autonomy": "automate", "controls": ["c_log"], "attesters": {},
            "evidence": {}, "problem": "", "measures": []}
    _, out = api("POST", "/api/cases/UC-1008/preview", pid="p_dana", body={"form": form})
    # Two required controls (human review, escalation) are not claimed; the problem and a KPI are missing.
    assert out["sectionGaps"] == {"about": 1, "cost": 0, "measures": 1, "risk": 0, "ready": 0, "controls": 2}
    assert out["softGaps"] == {"noConf": ["Inputs and outputs are logged"],
                               "unclaimed": ["Role-based access to the tool and its data", "Can be switched off within an hour"]}
    # Naming a confirmer, or giving evidence, takes a claimed control off the list.
    _, out = api("POST", "/api/cases/UC-1008/preview", pid="p_dana", body={"form": {**form, "evidence": {"c_log": "Log settings page"}}})
    assert out["softGaps"]["noConf"] == []


def test_case_lists_only_eligible_confirmers(api):
    _, d = api("GET", "/api/cases/UC-1003")
    ok = d["confirmers"]
    assert "p_grant" in ok  # the case's adoption advisor may confirm
    assert "p_ravi" not in ok and "p_claire" not in ok  # consulted as experts on UC-1003
    assert "p_elena" not in ok and "p_sam" not in ok  # the lead and panel reviewers review, so they cannot confirm
    assert ok == ["p_jack", "p_hannah", "p_luis", "p_tamika", "p_mei", "p_omar", "p_mina", "p_grant"]


def test_reviewer_sees_why_separation_of_duties_rules_them_out(api):
    _, d = api("GET", "/api/cases/UC-1003", pid="p_sam")
    assert d["dutyBlock"] == ""
    next(c for c in api.store.cases if c["id"] == "UC-1003")["submitterId"] = "p_sam"
    _, d = api("GET", "/api/cases/UC-1003", pid="p_sam")
    assert d["dutyBlock"] == "Sam Okafor is the submitter or owner of this use case and cannot review as a panel member on it."
    _, lead = api("GET", "/api/cases/UC-1003", pid="p_elena")
    assert lead["dutyBlock"] == ""  # only panel reviewers and executives get the reason


def test_approved_kpis_count_as_differing_from_the_proposal_as_in_build_27(api):
    _, d = api("GET", "/api/cases/UC-1001")
    assert d["kpis"]["approved"] and d["kpis"]["proposedDiffers"]


def test_tool_page_links_the_use_case_it_came_from(api):
    _, t = api("GET", "/api/tools/T-1001")
    assert t["linkedCase"]["id"] == "UC-1001" and t["linkedCase"]["ownerName"] == "Dana Whitfield"
    assert "validUntil" in t["linkedCase"] and "nextReviewAt" in t["linkedCase"]
    _, other = api("GET", "/api/tools/T-1005")
    assert "linkedCase" not in other  # reported tools have no use case


def test_most_overdue_rows_carry_their_stage(api):
    _, d = api("GET", "/api/dashboard")
    assert d["mostOverdue"][0]["id"] == "UC-1007" and d["mostOverdue"][0]["stage"] == "exec"


def test_outbox_returns_every_message_and_similar_returns_up_to_ten(api):
    _, o = api("GET", "/api/outbox")
    assert len(o) == sum(len(c.get("outbox") or []) for c in api.store.cases) + sum(len(t.get("outbox") or []) for t in api.store.tools)
    _, sim = api("GET", "/api/similar", text="customer service chat email summary forecast maintenance")
    assert len(sim) == 10


def test_waiting_for_leaves_out_reviewers_who_decided(api):
    before = api("GET", "/api/cases/UC-1012", pid="p_elena")[1]["waitingOn"]
    assert "p_sam" in before
    st, out = api("POST", "/api/cases/UC-1012/actions/rv_vote", pid="p_sam",
                  body={"input": {"decision": "remediate", "strength": "firm", "text": "Fix the data first."}})
    assert st == 200, out
    after = api("GET", "/api/cases/UC-1012", pid="p_elena")[1]["waitingOn"]
    assert "p_sam" not in after


def test_respond_label_says_required_only_for_required_consults(api):
    acts = {a["id"]: a for a in api("GET", "/api/cases/UC-1017", pid="p_claire")[1]["actions"]}
    assert acts["respond"]["label"] == "Respond to consult"
    acts = {a["id"]: a for a in api("GET", "/api/cases/UC-1017", pid="p_mina")[1]["actions"]}
    assert acts["respond"]["label"] == "Respond to consult (required)"


def test_decision_dialog_lists_what_a_firm_approval_still_needs(api):
    acts = {a["id"]: a for a in api("GET", "/api/cases/UC-1003", pid="p_sam")[1]["actions"]}
    tg = next(f for f in acts["rv_vote"]["fields"] if f["name"] == "termgaps")
    assert any(g.startswith("Risks tab: accept or resolve ") for g in tg["gaps"]["approve"])


def test_every_default_question_and_check_has_guidance():
    from aura_engine import default_rules
    r = default_rules()
    assert all(q.get("guidance") for q in r["questions"]) and all(x.get("guidance") for x in r["readiness"])


def test_guidance_shows_on_the_case_and_can_be_edited(api):
    rows = api("GET", "/api/cases/UC-1003", pid="p_elena")[1]["answerRows"]
    assert all("guidance" in q for q in rows["questions"]) and rows["readiness"][0]["guidance"]
    from aura_api.rules_admin import apply_item
    from aura_engine import default_rules
    d = apply_item(default_rules(), "readiness", {"id": "r_access", "text": "Access", "guidance": "  New help.  "}, False)
    assert next(x for x in d["readiness"] if x["id"] == "r_access")["guidance"] == "New help."
    d = apply_item(d, "readiness", {"id": "r_access", "text": "Access", "guidance": " "}, False)
    assert "guidance" not in next(x for x in d["readiness"] if x["id"] == "r_access")


def test_rules_import_reads_exported_rules_backups_and_versions(api):
    st, page = api("GET", "/api/rules", pid="p_admin")
    rules = page["rules"]
    rules2 = json.loads(json.dumps(rules))
    rules2["minReady"] = 1
    for body in (json.dumps(rules2), json.dumps({"app": "aura", "rules": rules2}), json.dumps({"json": json.dumps(rules2)})):
        st, out = api("POST", "/api/rules/import", pid="p_admin", body={"json": body})
        assert st == 200, out
        assert out["rules"]["minReady"] == 1 and out["check"]["errors"] == []
        assert any("minReady" in c for c in out["check"]["changes"])
    assert api("GET", "/api/rules", pid="p_admin")[1]["rules"]["minReady"] == rules["minReady"]  # nothing saved
    st, out = api("POST", "/api/rules/import", pid="p_admin", body={"json": "{not json"})
    assert st == 400 and "not valid JSON" in out["error"]
    st, out = api("POST", "/api/rules/import", pid="p_admin", body={"json": "{}"})
    assert st == 400 and "not AURA rules" in out["error"]
    assert api("POST", "/api/rules/import", pid="p_dana", body={"json": json.dumps(rules)})[0] == 400
