# AURA code guide

This guide explains how the Python engine is organized, how one action flows through it, and what you
need to know to read, run and change it. It assumes you know the AURA workflow from the wireframe, and
some basic Python.

## 1. The big picture

```
React app (web/)        --HTTP-->  API (api/)        --function calls-->  engine (engine/aura_engine)
   screens, forms                    sign-in, load/save data                 all governance logic
```

The engine is a library of **pure functions**: give it plain data, get plain data back. It never reads a
database, the network or the clock. That is why it is easy to test, and why the API and React layers can
change without touching governance logic. It is the same split build 27 had between `engine.js` and `ui.js`.

Everything the engine works on is a dictionary:

| Thing | Shape (the main keys) |
| --- | --- |
| Use case ("case") | `id`, `title`, `stage`, `tier`, `form` (all the answers), `submitterId`, `advisorId`, `consults`, `votes`, `attestations`, `audit`, `outbox` |
| Person | `id`, `name`, `email`, `role`, `unit`, `title` (the active list is `constants.PEOPLE`; the store loads it from saved data, starting from the 24 samples) |
| Rules | questions, scoring and guardrail rules, controls, tiers, quorums, review days (`rules.default_rules()`) |
| Context (`ctx`) | `rules`, `now` (milliseconds since 1970), `rv` (rules version), `training` (who finished training) |

Keys keep their JavaScript camelCase names (`submitterId`, `panelNotes`) so the API can hand them to React
unchanged. Python names (functions, variables) are snake_case.

## 2. The two functions everything goes through

1. **`actions_for(case, person, ctx)`** (`actions.py`) answers "what can this person do with this case
   right now?" It returns a list of actions. Each has an `id` (such as `submit`), a `label` for the button,
   and `fields` describing the form the UI should show. The React app draws its buttons and dialogs
   from this list, so the rules about who may do what live in exactly one place.
2. **`perform(case, action_id, inputs, person, ctx)`** (`perform.py`) carries an action out and returns
   the **new** case. The case passed in is never changed.

### One action, step by step

Dana asks her advisor for help on sample case UC-1008:

```python
import aura_engine as E
NOW = 1793804400000
data = E.build_seed(NOW)
case = next(c for c in data["cases"] if c["id"] == "UC-1008")
dana = E.by_id("p_dana")
ctx = {"rules": E.default_rules(), "now": NOW, "rv": 1, "training": data["meta"]["training"]}

new = E.perform(case, "ask_advisor", {"message": "Where do I start?"}, dana, ctx)
new["audit"][-1]["action"]     # 'Help requested'
new["outbox"][-1]["subject"]   # 'Help requested: Supplier negotiation assistant', to Jordan Ellis
E.verify_audit(new)            # {'ok': True, 'entries': 5}
```

Inside `perform`:

1. **Is it allowed?** It calls `actions_for` and looks for `ask_advisor`. If the person does not have
   it, it raises `EngineError("This action is not available to ... right now.")`.
2. **Are required fields filled?** Each field marked `required` must have a value, otherwise
   `"<label> is required."`.
3. **Apply it.** A `_Run` object is made with a copy of the case. `_Run.apply()` calls the method named
   after the action, here `do_ask_advisor`. Methods such as `log()` (add an audit entry) and `mail()`
   (add an email to the outbox) are shared by all actions.
4. **Follow-ups.** `_Run.follow_ups()` does what every action needs afterwards, such as telling reviewers
   when nothing is holding a decision any more.
5. **Seal the audit trail.** `seal_audit` (`audit.py`) gives every new audit entry a SHA-256 hash that
   includes the previous entry's hash. Changing any old entry breaks the chain, which `verify_audit` detects.

Errors meant for people are always `EngineError`, and `error.message` is the text to show. The API turns
them into a 400 response with that message.

## 3. The modules, in reading order

Start at the top; each module only uses the ones above it.

| Module | What it does |
| --- | --- |
| `jsx.py` | Small helpers that copy JavaScript behavior exactly (see section 5). Read this first. |
| `errors.py` | `EngineError`, the one error type for messages shown to people. |
| `constants.py` | Stages, tiers, the 24 sample people, role names, answer options. `by_id` looks people up; `use_people` swaps in the saved list (not in build 27). |
| `rules.py` | The default rules, migrating older saved rules (`norm_rules`), tier from score. |
| `matching.py` | Does a rule's condition match a form's answers? Which controls a form needs. Readiness gaps. |
| `people.py` | Owner and advisor, training records, conflict of duty (`duty_block`), the AI tool catalog matcher. |
| `audit.py` | The hash chain on the audit trail. |
| `forms.py` | The blank form, new cases, what changed between two versions of a form, budget and ROI. |
| `controls.py` | Control evidence and confirmation status, "loose threads" (open items to accept), KPIs and stop limits. |
| `triage.py` | Guardrails (`run_triage`), risk scoring (`run_scoring`), review time estimates, rescoring. |
| `consults.py` | Which experts and stakeholders a case should consult, and second looks after a return. |
| `review.py` | Panel and executive voting: quorum, readiness, deadlocks, approval terms, reminders. |
| `actions.py` | `actions_for`: the full list of actions per stage and role. |
| `perform.py` | `perform`: carrying out each action. The biggest module; one `do_<action>` method per action. |
| `tools.py` | The AI tool catalog (report a tool, change its status). |
| `rules_editor.py` | Checking and comparing edited rules, "where is this question used", what-if scoring. |
| `derived.py` | Read-only views: who a case is waiting on, the exceptions report, CSV export. |
| `seed.py` | The 18 sample use cases, sample tools, evidence file and training records. |

Every function's docstring names the build 27 JavaScript function it replaces, for example
`"""... JavaScript ``revDeadlock``."""`. To understand a function, read the two side by side:
`engine/reference/engine.js` is the original.

## 4. The tests

```bash
python -m pytest                                # everything
python -m pytest tests/behavior                 # the 110 readable behavior tests
python -m pytest tests/behavior -k deadlock     # only tests with "deadlock" in the name
python -m pytest tests/equivalence -x           # golden checks, stop at the first failure
```

**Behavior tests** (`tests/behavior`) are the place to learn the workflow rules. Each test is a short
story, for example `test_high_tier_needs_three_firm_approvals`: take a sample case, have reviewers vote,
check that finalizing becomes possible only at the third firm approval. `helpers.py` explains the small
helpers they share (`get`, `run`, `vote`, `fresh`, `throws`).

**Golden tests** (`tests/equivalence`) prove the port matches build 27. `record.js` ran the JavaScript
engine on fixed inputs and saved a fingerprint of each result in `golden.json`; `test_golden.py` repeats
each one in Python. A failure names the check, for example `walk:UC-1012:4` step 7.

Since the port, every intended change has been rebaselined into `golden.json` from the Python engine, so
it no longer matches build 27 exactly, and running `record.js` again would undo those changes. The
steps for an intended change, and the rebaseline script, are in
[maintainer-guide.md, section 6](maintainer-guide.md#6-testing). To compare one check with build 27:

```bash
TZ=America/New_York node tests/equivalence/record.js --dump walk:UC-1012:4:7 > js.json
python tests/equivalence/test_golden.py walk:UC-1012:4:7 > py.json
diff js.json py.json
```

When behavior is changed on purpose, the golden checks it touches fail. That is expected. Never edit
the JavaScript reference to make them pass. Rebaseline instead, and note in the commit which checks
changed and why.

## 5. Why `jsx.py` exists

Build 27 is JavaScript, and a few JavaScript habits leak into results that people see or that are hashed:

| JavaScript | Python by default | Helper |
| --- | --- | --- |
| `[]` and `{}` count as true in `if (x)` | empty list and dict count as false | `truthy(x)` |
| `a \|\| b` returns `a` unless it is falsy | `a or b`, but with Python's falsiness | `js_or(a, b)` |
| `String(5.0)` is `"5"`, `String(null)` is `"null"` | `str(5.0)` is `"5.0"` | `js_str(v)` |
| `Math.round(2.5)` is 3 | `round(2.5)` is 2 | `js_round(x)` |
| `(12345).toLocaleString()` is `"12,345"` | | `to_locale(n)` |
| `JSON.stringify` (compact, drops `undefined`) | `json.dumps` spacing differs | `js_json(v)` |
| a missing key reads as `undefined` | `None` | the `UNDEF` marker |
| `new Date(t).toDateString()` in New York time | | `date_string(t)` |

Plain Python is fine for internal logic. Use the helpers wherever a value ends up in an email, an audit
note, an error message or a hash, because those must match build 27 character for character.

## 6. What to learn, and in what order

1. **Python dictionaries and lists**, including comprehensions (`[k["id"] for k in c["consults"]]`) and
   `dict.get(key, default)`. Almost every line of the engine is reading or building dictionaries.
2. **Modules and imports**: how `from .review import rev_ready` finds a function in the same package,
   and what `__init__.py` exports.
3. **pytest**: a test is any function named `test_...` that uses `assert`. Run one file, use `-k` to
   filter, read a failure report. Then read `tests/behavior/test_panel_voting.py` alongside the review
   screens of the wireframe.
4. **The action flow** in section 2: read `actions_for` for one stage (for example the panel branch in
   `actions.py`), then the matching `do_` methods in `perform.py`.
5. **The audit chain**: `audit.py` is short and shows how hashing makes the trail tamper evident.
6. **`jsx.py`**: only once the rest makes sense; you rarely need to change it.

A good first exercise: in a Python prompt, build the seed, take UC-1012 (at the panel), and call
`actions_for` for `p_sam`, `p_elena` and `p_dana`. Explain why each person sees what they see, then find
the code in `actions.py` that decided it.

## 7. The API and the screens

**The API** (`api/aura_api`) sits between the screens and the engine. Read it in this order:

| File | What it does |
| --- | --- |
| `store.py` | Holds the data (cases, tools, files, rules, people). Memory plus an optional JSON file locally. Every request runs inside `request()`, which hands the saved people to the engine. |
| `sql_store.py` | The same store, saved in Azure SQL (SQLite in the tests). See "Azure SQL" below. |
| `views.py` | Turns engine results into what a screen needs: the queue, list rows, the case page, live form checks. Ports of small helpers from build 27's `ui.js`. |
| `rules_admin.py` | The rules editor's questions about a draft: what each item is used by, whether it may be deleted, checks on one edited item, and What-if. Ports of build 27's `ui.js` rules section. |
| `people_admin.py` | The demo admin's People page and Data page: add, edit and delete people, CSV templates, people and use case imports (every row checked first; any bad row means nothing changes), backup and restore, and the rule gaps left after people change. |
| `service.py` | One function per thing the app can do: read the queue, perform an action, log a suggestion, upload evidence. Each change asks the engine for the new case, then saves it. |
| `routes.py` | Maps URLs (such as `POST /api/cases/UC-1012/actions/rv_vote`) to those functions. Lists every endpoint at the top. |
| `../dev_server.py` | Runs the API (and the built screens) on your laptop with only the Python standard library. The `Dockerfile` at the top of the repository runs it with `--host 0.0.0.0` and `--sqlite /data/aura.db`. |
| `../function_app.py` | The same routes as an Azure Functions app. |

The demo clock: `Store.now()` is the real clock plus the offset the demo admin sets on the Data and demo
page (`meta.clockOffsetMs`). Every server-side date uses it, and bootstrap sends the offset so the browser
counts days the same way. Resets, imports and restores are noted in `meta.adminLog`.

Live form checks: `views.form_preview` also returns `sectionGaps` (the counts on the form's section tabs)
and `softGaps` (the "Before you submit" check), so the screens only show them.

Who is acting: the React app sends the person picked in **Viewing as** in an `X-Aura-Person` header. With
Microsoft sign-in on, that header is ignored and the signed-in user is used instead (next section).

**Microsoft sign-in.** Off unless the API's app setting `AURA_AUTH` is `entra`. Azure signs people in
before a request reaches the API and passes the user in the `X-MS-CLIENT-PRINCIPAL` header;
`api/aura_api/auth.py` reads it. Entra only says who someone is. **Roles always come from AURA's People
list**, never from Entra groups. `people_admin.signed_in_person` finds the person:

1. by Entra object ID (`entraId` on the person), then
2. by email, ignoring case (the same match the people and organization imports use). The Entra ID is
   saved on that person, so later sign-ins match by ID even if their email changes;
3. otherwise it adds them as a **Submitter**, marked `addedAtSignIn`, for the admin to review on the
   People list. Saving the person there clears the mark.

If an email is already linked to a different Entra ID, sign-in is refused until the admin uses
**Unlink** on the People list. Edits and people imports keep a saved Entra ID; the people export has an
Entra ID column, and an import may include one. A request without a sign-in gets 401, and the React app
sends the browser to `/.auth/login/aad`. The header shows "Signed in as" and a Sign out link instead of
"Viewing as".

Try it locally: `python api/dev_server.py --sign-in-as someone@example.com` turns sign-in on and makes
every request as that user (add `--name` and `--entra-id` if wanted). Before turning it on anywhere, put
the admin's work email on the Demo admin person, or nobody will be able to manage people.

Turning it on in Azure (done in the portal, not by the pipeline):

1. Register an app in Entra ID for this tenant only, with the redirect URI
   `https://<website>/.auth/login/aad/callback`, and create a client secret.
2. On the Static Web App (Standard plan): add the settings `AZURE_CLIENT_ID` and `AZURE_CLIENT_SECRET`,
   and link the Function App as its API backend, so the API can only be reached through the website.
   Otherwise anyone could send their own `X-MS-CLIENT-PRINCIPAL` header.
3. Deploy the website with `deploy/staticwebapp.config.entra.json` copied into `web/dist` as
   `staticwebapp.config.json`, with `TENANT_ID` replaced by the tenant ID. Every page then needs a sign-in.
   The tenant ID is added at deploy time, not committed (maintainer guide, section 7).
4. Set `AURA_AUTH=entra` on the Function App.

**Azure SQL.** With the Function App setting `AURA_SQL_CONNECTION`, data is kept in Azure SQL by
`api/aura_api/sql_store.py`, which has the same methods as `Store`. The data keeps its shape; each use
case, AI tool, file, person and rules version is one row holding the item as JSON (`js_json`, so audit
hashes do not change), and `rules`, `meta` and `org` are rows of `aura_settings`. New fields on the form,
the rules or the organization therefore need no schema change. `aura_people` also has `email` and
`entra_id` columns for lookups.

Azure may run several copies of the API. Each request first reads the revision number in `aura_state` and
reloads only if another copy saved since. A save writes only the rows that changed, in one transaction,
and only if the revision has not moved; otherwise nothing is written and the API answers 409 ("Someone
else changed AURA at the same moment..."), and the next request starts from fresh data.

Try it locally: `python api/dev_server.py --sqlite api/.data/aura.db` runs the same code on SQLite. The
API tests run on both stores (`tests/api/stores.py`), and `tests/api/test_sql_store.py` covers reloads,
conflicts and what is written.

Turning it on in Azure (done in the portal, not by the pipeline):

1. Create an Azure SQL database and set a Microsoft Entra admin on its server. Allow Azure services
   through the server firewall.
2. Turn on the Function App's system-assigned managed identity.
3. In the database, as the Entra admin, run `api/sql/schema.sql`, then give the Function App access
   (use the Function App's name):
   `CREATE USER [aura-uat-api] FROM EXTERNAL PROVIDER; ALTER ROLE db_datareader ADD MEMBER [aura-uat-api]; ALTER ROLE db_datawriter ADD MEMBER [aura-uat-api];`
4. Before switching, download a backup on the Data and demo page.
5. Set `AURA_SQL_CONNECTION` on the Function App to
   `Server=tcp:<server>.database.windows.net,1433;Database=<database>;Encrypt=yes;Authentication=ActiveDirectoryDefault`
   (no password: it signs in as the managed identity). The first request fills the empty database with
   the sample data.
6. Restore the backup on the Data and demo page. The Storage card there now says Azure SQL.

**Email.** The engine records every email in an outbox and never sends anything. With the Function App
setting `AURA_MAIL=graph`, `api/aura_api/mailer.py` also sends the emails each request added, after the
request has saved, through Microsoft Graph from one mailbox (`AURA_MAIL_FROM`) to the work emails on the
People list. Each result (sent, failed, or skipped when nobody has an email) is noted in `meta.mailLog`
and shown on the Outbox page; a failed send never fails the request. Resets, restores, clearing and use
case imports send nothing. `AURA_MAIL_REDIRECT` sends every email to one test address instead, with a note
saying who it was for: use it in UAT. `AURA_APP_URL` adds an "Open in AURA" link. The Data and demo page
says whether email is on.

Turning it on in Azure (done in the portal, not by the pipeline):

1. Create a shared mailbox for AURA in Exchange Online, for example `aura@<your domain>`.
2. Let the Function App's managed identity send from that mailbox only, with Exchange Online's role based
   access control for applications (an Exchange admin, in Exchange Online PowerShell): register the
   identity with `New-ServicePrincipal`, make a management scope that matches only the AURA mailbox with
   `New-ManagementScope`, and assign the role `Application Mail.Send` with `New-ManagementRoleAssignment
   -CustomResourceScope`. Do not also grant `Mail.Send` in Entra ID: that would let it send as anyone.
   See Microsoft's "Role Based Access Control for Applications in Exchange Online".
3. Check it with `Test-ServicePrincipalAuthorization` against the AURA mailbox and against another one.
4. Set `AURA_MAIL_FROM`, `AURA_APP_URL` and, in UAT, `AURA_MAIL_REDIRECT`. Then set `AURA_MAIL=graph`.
5. Do something that sends an email and check the Outbox shows it as Sent.

**The screens** (`web/src`) are React components. Start with `App.tsx` (the frame and navigation), then
`pages/CasePage.tsx` (one use case). The case page asks the API for the case and the actions the person
has, shows each action as a button, and opens `components/ActionDialog.tsx`, which draws whatever fields
the engine asked for (`components/fields.tsx`). That is why a new action in the engine shows up in the UI
without new React code. The use case form (`components/FormEditor.tsx`) sends the form to the API as you
type and shows which questions apply and what is missing.

To learn React for this code: components and props, `useState` and `useEffect`, and how a list renders
with `.map`. The official tutorial at react.dev covers all three.

## 8. Where to go next

Every build 27 screen is in the React app, including the rules editor (`pages/RulesPage.tsx` and
`components/RuleEditors.tsx`). Microsoft sign-in, Azure SQL and email are built, and each one is turned on
by a setting (see above).

For making changes, testing, releasing and looking after a running copy, read
[maintainer-guide.md](maintainer-guide.md).
