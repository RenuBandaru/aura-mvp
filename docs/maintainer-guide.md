# AURA maintainer guide

*Last updated: December 2026*

This guide is for the team that runs and changes AURA after handover. It explains how the code is put
together, where each kind of change is made, how to test and release a change, and how to look after a
running copy.

For a first reading of the code, start with the code guide, [code-guide.md](code-guide.md). It walks
through one action step by step, lists the engine modules in the order to read them, and has the
step-by-step Azure setup for Microsoft sign-in, Azure SQL and email. This guide links to it rather than
repeating it. The [README](../README.md) covers running AURA on a laptop or in
Docker.

All data in this repository is invented sample data. The default rules (tiers, quorums, review days,
questions, controls) are placeholder values for the demo, not anyone's policy. Real people and use cases
belong only in a deployed copy's storage, never in the repository.

## Contents

1. [Architecture](#1-architecture)
2. [Folder map](#2-folder-map)
3. [Data model and storage](#3-data-model-and-storage)
4. [Configuration](#4-configuration)
5. [Making changes](#5-making-changes)
6. [Testing](#6-testing)
7. [Build and deploy](#7-build-and-deploy)
8. [Running it day to day](#8-running-it-day-to-day)
9. [Security notes](#9-security-notes)
10. [Known limits](#10-known-limits)
11. [Glossary](#11-glossary)
12. [History](#12-history)

## 1. Architecture

```
Browser: React app (web/)       screens only
   |  HTTP, JSON, /api/...
   v
API (api/aura_api)              who is acting, load and save, views, email
   |  plain function calls      host: api/dev_server.py or api/function_app.py
   v
Engine (engine/aura_engine)     all governance logic; no database, network or clock
```

There are three layers, and each one has a single job.

- **The engine** decides everything about the workflow: which actions a person can take on a case, what
  each action does, triage and scoring, quorums, deadlines, the audit hash chain, and the text of every
  email. It is a library of pure functions. It takes dictionaries in, returns new dictionaries, and never
  changes what it was given.
- **The API** knows who is acting, loads and saves the data, asks the engine for answers, and shapes them
  for the screens (`views.py`). It is the only layer that sends email, and only when it is turned on.
- **The React app** only shows things. It draws buttons and dialogs from the list of actions the API
  sends, and it never decides who may act or what is missing.

Two rules keep this split intact. They are also in `CLAUDE.md` and `AGENTS.md`:

1. Put no governance rules in React. If a screen needs a decision, add it to the engine or to
   `api/aura_api/views.py` and have the screen show the answer.
2. Give the engine no input or output. Time comes in as `ctx["now"]`, and emails go into the case's
   `outbox` list. The API does the rest.

### The two hosts

`api/aura_api/routes.py` has one function, `dispatch(store, method, path, query, body, headers)`. Both
hosts call it, so the laptop, Docker and Azure all run the same code:

| Host | Used for | Storage |
| --- | --- | --- |
| `api/dev_server.py` | Laptop and Docker. Uses only the Python standard library. Also serves the built React app from `web/dist`. | JSON file (`api/.data/aura.json`), or SQLite with `--sqlite`, or memory with `--memory` |
| `api/function_app.py` | Azure Functions (Python v2 model). One HTTP function catches every `/api/...` path. | Azure SQL with `AURA_SQL_CONNECTION`, a JSON file with `AURA_DATA_FILE`, or memory |

In Azure, the React app is served by an Azure Static Web App, and the Function App is its API.

### One request

1. The React app calls `/api/...` through `web/src/api.ts`. While sign-in is off, it sends the person
   picked in **Viewing as** in the `X-Aura-Person` header.
2. `routes.dispatch` finds the route, works out who is acting (`acting_person`), and runs the handler
   inside `store.request()`. On Azure SQL, this reloads the data if another copy of the API saved first.
3. The handler is a function in `service.py`, `people_admin.py` or `org.py`. A change asks the engine for
   the new case (`E.perform(...)`) and saves it. The engine refuses anything not allowed by raising
   `EngineError`.
4. If email is on, `mailer.send_new` sends the emails this request added to any outbox.
5. Errors become JSON: `400` with the engine's message, `404`, `401` when not signed in, `409` when
   another copy saved at the same moment, and `500` for a bug. A `500` prints the traceback to the
   server log and gives the browser no details.

## 2. Folder map

| Path | What it holds | Change it when |
| --- | --- | --- |
| `engine/aura_engine/` | The governance engine. Module list in [code-guide.md, section 3](code-guide.md#3-the-modules-in-reading-order). | Workflow behavior changes |
| `engine/aura_engine/data/default_rules.json` | The rules a new or reset copy starts with | The shipped defaults change |
| `engine/aura_engine/seed.py` | The invented sample cases, tools, files and training records | The demo data changes |
| `engine/reference/` | The engine of the earlier JavaScript prototype (see [History](#12-history)) | **Never.** Kept for reference only. |
| `api/aura_api/routes.py` | Every URL, listed at the top of the file | Adding an endpoint |
| `api/aura_api/service.py` | One function per thing the app can do | Adding or changing an endpoint |
| `api/aura_api/views.py` | Shapes engine data for screens: queue, list rows, case page, live form checks | A screen needs a new derived value |
| `api/aura_api/people_admin.py` | People page, CSV templates and imports, backup and restore, sign-in matching | People or data administration changes |
| `api/aura_api/org.py` | Business units, departments, advisors and consult-area experts | The organization model changes |
| `api/aura_api/rules_admin.py` | Rules page checks: usage, deletability, item checks, what-if | The rules editor changes |
| `api/aura_api/store.py` | In-memory and JSON-file store; `migrate()` for older saved data | The saved data shape changes |
| `api/aura_api/sql_store.py` | The same store on Azure SQL or SQLite; `schema()` makes the tables | The table layout changes (rare) |
| `api/aura_api/auth.py`, `mailer.py` | Reading the Entra sign-in header; sending through Microsoft Graph | Sign-in or email changes |
| `api/sql/schema.sql` | Generated from `sql_store.schema("mssql")`. A test checks they match. | Only by regenerating it |
| `api/requirements.txt` | Packages the Azure Functions host installs | Dependency upgrades |
| `web/src/App.tsx` | The frame: header, navigation, and the page switch | Adding a page |
| `web/src/pages/` | One file per page | Changing a page |
| `web/src/components/` | Shared pieces. `ActionDialog.tsx` and `fields.tsx` draw any action's form. `FormEditor.tsx` is the use case form. | Shared UI changes |
| `web/src/api.ts`, `state.ts`, `types.ts` | API calls, shared app state and hash routing, data shapes | Rarely |
| `web/src/styles.css` | All styling, with light and dark themes | Look and feel |
| `tests/behavior/` | Readable workflow tests, one short story each | With any engine change |
| `tests/equivalence/` | Golden fingerprints of engine results | When engine output changes on purpose |
| `tests/api/` | API tests through `dispatch`, run on both stores | With any API change |
| `azure-pipelines.yml` | Azure DevOps pipeline that tests, builds and deploys UAT | The release process changes |
| `Dockerfile`, `docker-compose.yml` | The whole app in one container with sample data | The local run changes |
| `deploy/staticwebapp.config.entra.json` | Static Web App config that requires sign-in | Turning on sign-in |
| `CLAUDE.md`, `AGENTS.md` | Standing rules for AI coding assistants working in this repository. Keep them the same. | The rules change |

## 3. Data model and storage

### The data set

The whole data set is one dictionary:

| Key | What it is |
| --- | --- |
| `cases` | Use cases (see below) |
| `tools` | The AI tool catalog: `id`, `name`, `vendor`, `status`, `purpose`, `ownerId`, `history`, `outbox` and more |
| `files` | Uploaded evidence files: `id`, `caseId`, `name`, `type`, `size`, `data` (the content) |
| `rules` | The current rules (see below) without the organization |
| `versions` | Every saved version of the rules: `n`, `at`, `by`, `reason`, `summary`, `json` |
| `org` | Business units with their departments and advisors, and the expert for each consult area (`org.py` describes the shape) |
| `people` | The People list. Roles come only from here, never from Entra. |
| `meta` | Demo clock offset (`clockOffsetMs`), training records (`training`), recent admin events (`adminLog`), email results (`mailLog`), and when the data was seeded |

Keys use camelCase (`submitterId`, `panelNotes`) so the API can send them to React unchanged. Python
names (functions, variables) are snake_case.

### A use case

The main keys, as built by `forms.new_case` and the actions:

| Key | Meaning |
| --- | --- |
| `id`, `title`, `idea` | `UC-1001` and up; the title and the original idea |
| `stage` | One of `suggestion`, `use_case`, `vetting`, `panel`, `exec`, `pilot`, `production`, `closed` (`constants.STAGES`) |
| `tier` | `low`, `moderate`, `high` or `critical`, set by scoring |
| `submitterId`, `advisorId`, `unitId` | People and the business unit row |
| `form` | Every answer on the use case form |
| `triage`, `scoring` | Guardrail results and the risk score, each stamped with the rules version (`rv`) used |
| `vetting`, `consults`, `panelNotes`, `panelDecision`, `execDecision` | Review records |
| `attestations`, `evidenceItems` | Control confirmations and evidence |
| `pilot`, `production`, `measurements`, `acceptance` | After approval: pilot, KPIs and accepted risks |
| `audit` | The audit trail. Each entry has `ts`, `actor`, `action`, `note`, and `prev` and `hash` for the chain. |
| `outbox` | Every email this case produced: `to`, `subject`, `body`, `ts` |

To see a real example, build the seed in a Python prompt (see the README) and print a case.

### The rules

`rules.default_rules()` returns the defaults from `default_rules.json`. Its main sections are
`questions`, `rules` (guardrails, conditions, required controls, minimum tier rules and points),
`controls`, `tiers`, `quorum`, `execQuorum`, `deadlines`, `pilotDays`, `reviewCadenceDays`, `readiness`,
`consultAreas`, `trainings` and `goals`. A rule's `when` is a list of terms that must all hold; the format
is described at the top of `rules.py` and in `matching.py`.

The rules a case is judged by are the saved rules plus the organization (`Store.rules`, which calls
`org.merged_rules`).

### Storage

| Store | Where the data goes | How it saves |
| --- | --- | --- |
| `Store` with a path | One JSON file | The whole file, written to a temporary file and then swapped in, so a crash never leaves half a file |
| `Store` without a path | Memory only | Lost when the process stops |
| `SqlStore` | Azure SQL, or SQLite locally | Only the rows that changed, in one transaction |

The SQL tables (`api/sql/schema.sql`) hold each case, tool, file, person and rules version as one row
with the item as JSON text. `rules`, `meta` and `org` are rows of `aura_settings`. `aura_state` holds a
revision number. A new field on a case, the form, the rules or the organization therefore needs no
schema change.

With several copies of the API running, each request first checks the revision. If another copy saved
since, it reloads. A save only goes through if the revision has not moved; otherwise the API answers
409 and the person tries again.

### Older saved data

Two functions bring older data up to date when it is loaded:

- `store.migrate()` (API) handles the data set. For example, it renamed `adviserId` to `advisorId` and
  moved business units from the rules into `org`.
- `rules.norm_rules()` (engine) handles saved rules. Each migration sets a `migN` flag so it runs only once.

Audit entries are never rewritten. Their hashes would no longer verify.

## 4. Configuration

All settings are environment variables (Function App application settings in Azure). Everything is off
until its setting is added.

| Setting | Effect | Default |
| --- | --- | --- |
| `AURA_SQL_CONNECTION` | Keep data in Azure SQL, signing in as the Function App's managed identity | Not set: JSON file or memory |
| `AURA_DATA_FILE` | Keep data in this JSON file (when SQL is not set) | Not set: memory |
| `AURA_AUTH=entra` | Microsoft sign-in. "Viewing as" is ignored. | Off |
| `AURA_MAIL=graph` | Send the recorded emails through Microsoft Graph | Off: record only |
| `AURA_MAIL_FROM` | The mailbox emails come from | |
| `AURA_MAIL_REDIRECT` | Send every email to this one address instead, marked [TEST] | |
| `AURA_APP_URL` | The site address, for the "Open in AURA" link in emails | |
| `AURA_FIXED_NOW` | A fixed clock in milliseconds. For tests only. | Real clock |
| `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET` | On the Static Web App: the Entra app registration it signs people in with | |

`dev_server.py` takes `--host`, `--port`, `--memory`, `--sqlite FILE`, `--sign-in-as EMAIL`, `--name` and
`--entra-id` (`python api/dev_server.py --help`). The Azure setup steps for each feature are in
[code-guide.md, section 7](code-guide.md#7-the-api-and-the-screens).

The **demo clock** on the Data and demo page moves the app's "now" forward so deadlines and reminders can
be shown. It is stored in `meta.clockOffsetMs`. Reset it to 0 before real use.

## 5. Making changes

Start every change the same way: run `python -m pytest`, make the change, then run the tests again.
Commit the tests with the code they cover.

### Change a rule, question, control, quorum or deadline for a running copy

You don't need a code change for this. The admin edits the rules on the **Rules** page. Each save checks
the draft (`rules_admin.check`), asks for a reason, and stores a new numbered version in `versions`, so
every earlier version can be viewed and loaded again. Open cases keep the score they had until the
governance lead or admin uses **Re-score**. Rules can be exported and imported as JSON on the same page.

Business units, departments, advisors and consult-area experts are on the **Organization** page.

### Change the defaults that ship with the code

Edit `engine/aura_engine/data/default_rules.json`. The defaults are used by a new installation and by
**Reset rules** on the Data and demo page, not by a running copy's saved rules. Then:

1. Run the tests. Golden checks that depend on the rules will fail, which is expected. Update them as
   described in [section 6](#6-testing).
2. If the change renames or restructures something that saved rules already contain, add a migration
   to `norm_rules` with a new `migN` flag, so existing copies are brought up to date when they load.

### Change what an action does, or who can take it

1. Find the action in `engine/aura_engine/actions.py` (`actions_for`). This decides who sees it, at
   which stage, and which fields its dialog has.
2. Find the matching `do_<action id>` method in `engine/aura_engine/perform.py`. This applies it. Use
   `self.log(...)` for the audit trail and `self.mail(...)` for emails.
3. Add or change a test in `tests/behavior/`. Use the helpers in `tests/behavior/helpers.py`
   (`get`, `run`, `vote`, `fresh`, `throws`).
4. Update the golden checks it affects (section 6), and say why in the commit message.

### Add a new action

Do the same as above, with a new `A("my_action", "Button label", fields=[...])` in `actions_for` and a
new `do_my_action` method. You don't need to change the API or React: the case page shows every action
the engine returns, and `components/ActionDialog.tsx` draws its fields. The field types React knows are
`hidden`, `note`, `termgaps`, `textarea`, `number`, `select`, `checks`, `measures`, `stkblock`,
`smetable`, `overrides`, `support` and `panelnotes` (`components/fields.tsx`). A new field type needs a
new `case` there.

### Add a field to the use case form

The form fields are listed in `forms.FORM_FIELDS` and `forms.blank_form`. The form screen is
`web/src/components/FormEditor.tsx`. If the field affects scoring or what is missing, put that logic in
the engine (`matching.py`, `triage.py`) or `views.py`, not in React. Check the use case CSV import and
template in `people_admin.py`. Older cases simply lack the key, so read it with `.get()`.

### Add an endpoint and a screen

1. Write the function in `service.py`, or `people_admin.py` for admin features. It takes
   `(store, pid, ...)`. Check the person's role there, and raise `EngineError` with a message for people
   when they can't do it. Wrap changes in `with store.lock:` and call `store.save()`.
2. Add the route to `ROUTES` in `routes.py`, and to the endpoint list at the top of that file. Put
   fixed paths above patterns that would also match (see `/api/cases/export`).
3. Add a test in `tests/api/`. API tests run on both the memory store and the SQL store.
4. In React, call it with `get<T>('/path')` or `post<T>('/path', body)` from `api.ts`, and add the
   response shape to `types.ts`. Add a page in `pages/`, a `case` in `page()` in `App.tsx`, and a
   navigation entry if needed. Call `changed()` from `useApp()` after a change, so lists reload.

### Change the saved data shape

Add the change to `store.migrate()` so data saved before the change still loads, including restored
backups. Add a test that loads old-shaped data. If a new field needs looking up in SQL, add a column in
`sql_store.schema()`, regenerate the script with
`python -c "import sys; sys.path[:0]=['engine','api']; from aura_api.sql_store import schema_script; open('api/sql/schema.sql','w').write(schema_script())"`,
and plan how to add the column to the existing database. Most changes need neither.

### Change the look

Use `web/src/styles.css`, and keep the project palette: navy `#004677`, yellow `#ffc20e`, light
blue-grey `#b2c7d6` and grey `#aaaaaa`. Check both the light and dark themes. There are no automated
screen tests, so click through the pages you changed.

### Writing rules

Use US spelling, plain words and sample data only. When a value ends up in an email, an audit entry, an
error message or a hash, use the helpers in `engine/aura_engine/jsx.py` (see
[code-guide.md, section 5](code-guide.md#5-why-jsxpy-exists)). Many engine docstrings name a JavaScript
function, such as "JavaScript `revDeadlock`". That is the prototype function it was ported from (see
[History](#12-history)). Leave those notes in place; new functions don't need one.

## 6. Testing

```bash
pip install -r requirements-dev.txt
python -m pytest                       # about 4,800 tests, about 30 seconds
python -m pytest tests/behavior        # workflow stories
python -m pytest tests/api             # the API, on both stores
python -m pytest tests/equivalence -x  # golden checks, stop at the first failure
cd web && npm run typecheck            # TypeScript check of the React app (npm run build also does it)
```

| Suite | What it proves |
| --- | --- |
| `tests/behavior/` | Workflow rules, as short readable stories. Start here to learn the rules. |
| `tests/api/` | Endpoints, permissions, imports, backup and restore, sign-in, email (never really sent: the tests replace `mailer.graph_send`), and the SQL store's reloads and conflicts |
| `tests/equivalence/` | 4,504 fingerprints of engine results: the sample data, engine functions on every sample case, and 90 repeatable walks of 24 workflow steps |

There are no browser or screen tests. Check UI changes by hand.

### The golden checks

`golden.json` holds a fingerprint of thousands of engine results. The checks catch unintended changes. Any change to an email's text, an audit entry, an error
message, a score or the sample data shows up as a failing check, named like `walk:UC-1012:4`.

When a change is intended:

1. Run the tests and read the failures. Make sure every failing check is one your change should affect.
   A failure you can't explain is a bug.
2. Rebaseline from the Python engine, from the repository root:

   ```bash
   python - <<'EOF'
   import json, sys
   sys.path[:0] = ["tests/equivalence", "engine"]
   import test_golden as G
   for ch in G.CHECKS:
       if ch["kind"] == "seed":
           ch["digest"] = G.digest(G.seed())
       elif ch["kind"] == "fn":
           got = G.run_fn_check(ch)
           ch.pop("error", None); ch.pop("digest", None)
           if "error" in got: ch["error"] = got["error"]
           else: ch["digest"] = G.digest(got["ok"])
       else:
           for i, st, out, _ in G.replay(ch):
               st.pop("error", None); st.pop("digest", None)
               st.update(out)
   with open("tests/equivalence/golden.json", "w", encoding="utf-8") as f:
       json.dump(G.GOLDEN, f, ensure_ascii=False, separators=(",", ":"))
   EOF
   ```

   On unchanged code this rewrites `golden.json` byte for byte, so `git diff` shows only the checks your
   change moved.
3. In the commit message, say which checks changed and why.

To see one check's full Python result, run `python tests/equivalence/test_golden.py walk:UC-1012:4:7`.

Don't run `tests/equivalence/record.js`. It records from the old prototype engine (see [History](#12-history)),
so it would throw away every change made since, which is 366 checks as of December 2026.

## 7. Build and deploy

### The pipeline

`azure-pipelines.yml` runs in Azure DevOps when `main` is pushed to the Azure Repos copy of this
repository. It:

1. runs `python -m pytest` on Python 3.13,
2. builds the React app (`npm ci && npm run build`) on Node.js 20,
3. copies `api/function_app.py`, `host.json`, `requirements.txt`, `aura_api` and `engine/aura_engine`
   into one folder, installs `api/requirements.txt` into it, and zips it,
4. waits for an approval on the `AURA-UAT` environment, then
5. deploys the zip to the Function App and `web/dist` to the Static Web App.

It signs in to Azure through a federated service connection and fetches the Static Web App's deploy token
during the run, so the repository holds no secrets. The names of the service connection, resource group,
Function App and Static Web App are variables at the top of the file. Change them for a new environment.

A deploy changes code only. The data in Azure SQL or the data file stays as it is.

### Releasing

1. Test on your development copy.
2. Merge to `main`.
3. Download a backup from the UAT site (**Data and demo**, as admin).
4. Push `main` to the Azure Repos copy and approve the run.
5. Check the site, then the Outbox if email is on.

### Rolling back

Revert the commit on `main` and release again. Deploys don't touch data, so this is usually enough. If
the release migrated saved data into a new shape that the old code doesn't understand, restore the
backup from step 3 as well. Cases changed since then would be lost, so note them first.

### Docker

`docker compose up --build` runs everything in one container with the sample data, on SQLite in a
volume. It is meant for demos and for trying changes. Production runs on Azure Functions and Static Web
Apps.

### Dependencies

| Part | Pinned in | Notes |
| --- | --- | --- |
| Engine | `pyproject.toml` | Python 3.11 or newer, standard library only |
| API on Azure | `api/requirements.txt` | `azure-functions`, `mssql-python`, `azure-identity` |
| Local server | nothing | Standard library only |
| Tests | `requirements-dev.txt` | `pytest` |
| React | `web/package.json`, `web/package-lock.json` | React 18, Vite 5, TypeScript 5, with exact versions |

To upgrade, change the version, run all the tests and `npm run build`, click through the main pages, and
release as usual. `azure-pipelines.yml` and the Function App use Python 3.13, and the `Dockerfile` uses
3.12. Change them together when you move Python versions.

## 8. Running it day to day

These tasks are done in the app, as the Demo admin. That person can't be deleted, and every people import keeps it.

| Task | Where |
| --- | --- |
| Back up everything, or restore a backup | Data and demo: Download backup, Restore backup |
| Add or change people, import people from CSV | Organization (People), Data and demo |
| Set up business units, advisors and experts | Organization |
| Change rules | Rules |
| Re-score open cases after a rules change | Rules (governance lead or admin) |
| Send reminders now | Outbox (governance lead or admin) |
| Check the audit trail has not been changed | Audit log: Verify audit trail |
| See whether email is on and what was sent | Data and demo, and Outbox |

Other things to know:

- **Backups.** The backup is the whole data set as one JSON file, including uploaded files. Take one
  before every release and before any import. Azure SQL also keeps its own automatic backups.
- **Errors.** A server error prints a traceback to the Function App's log. The browser shows only "Something
  went wrong on the server."
- **People who sign in for the first time** are added as Submitters and marked for the admin to review
  on the People list.
- **An email linked to a different Entra ID** blocks sign-in until the admin uses **Unlink** on the People list.
- **The Entra client secret** on the app registration expires. Before it does, create a new one and
  update `AZURE_CLIENT_SECRET` on the Static Web App.
- **Reset to sample data, Reset the rules and Remove sample use cases and tools** on the Data and demo
  page replace or remove data. Take a backup first.

## 9. Security notes

- **Roles come only from AURA's People list.** Entra only says who someone is.
- **With sign-in on, the API trusts the `X-MS-CLIENT-PRINCIPAL` header.** The Function App must be
  reachable only through the Static Web App (a linked backend), or anyone could send that header. With
  sign-in off, anyone who can reach the site can act as anyone, which is fine only for a demo.
- **No secrets in the repository.** Azure SQL and Graph use the Function App's managed identity. The
  pipeline uses a federated service connection.
- **Email** can only be sent from the one mailbox that Exchange's role-based access control allows
  (code-guide.md, section 7). Never grant `Mail.Send` across the whole tenant.
- **The audit trail** is hash-chained. **Verify** detects an edited entry, but it doesn't stop someone
  with database access from rewriting the whole chain. Protect the database.
- **Uploads** are limited to 2 MB by the API, and the engine applies its own evidence limit. Files are
  stored with the data, not scanned.

## 10. Known limits

- **Whole data set in memory.** Each copy of the API loads the whole data set, and the JSON store writes
  all of it on every save. This suits hundreds of cases. Much larger volumes would need the store to read
  and write per item.
- **One change at a time.** With several copies of the API, two saves at the same moment give the second
  person a 409 and ask them to try again.
- **No screen tests**, and no automated accessibility checks.
- **The demo features stay in the app.** Viewing as appears whenever sign-in is off. The demo clock, the
  tamper demo and Reset to sample data are admin-only. Decide whether to remove them before production use.
- **Email is one way.** Replies to AURA's emails are not read.
- **Defaults are placeholders.** Review every tier, quorum, deadline, question and control before real use.

## 11. Glossary

| Term | Meaning |
| --- | --- |
| Suggestion, use case | An idea, and the same idea once its owner develops it into a full form |
| Adoption advisor | The person assigned to a business unit who helps submitters |
| Governance lead | Vets cases, runs the queue, re-scores, sends reminders |
| Vetting | The lead's check before review. There is no reject at this step. |
| Triage, guardrail | Automatic checks on the answers. A guardrail cannot be waived. |
| Condition | Something that must be cleared before approval. Conditions can be cleared. |
| Scoring, tier | Points from the answers give Low, Moderate, High or Critical. Minimum tier rules can raise a tier, never lower it. |
| Panel, quorum | Reviewers who vote. The quorum is how many firm votes a tier needs. |
| AI Governance Team (`exec`) | Executives who decide every Critical case and any case the panel sends up |
| Consult | A question to a subject matter expert or process stakeholder |
| Control, attestation, evidence | A safeguard the case claims, someone's confirmation of it, and the files behind it |
| Pilot, production | After approval: a time-boxed trial with KPIs, then monitored use with scheduled reviews |
| Outbox | Every email AURA produced, recorded whether or not it was sent |
| Rules version (`rv`) | The numbered version of the rules a score or decision used |

## 12. History

AURA was first built as a browser-only JavaScript prototype. This repository ported that prototype's
engine to Python, line for line, and added the API, the React app and the Azure features. You don't need
to know the prototype to maintain AURA, but three traces of it remain in the code:

- `engine/reference/` holds the prototype's engine (`engine.js`, `seed.js`) and its original checks.
  Nothing runs it. Keep it unchanged.
- The golden checks started as a recording of that engine, which proved the port matched it. Every change
  since has been rebaselined from the Python engine, so they now check AURA against itself. Some names
  still say so, such as `test_walk_matches_build_27`, where "build 27" was the prototype's last version.
- Docstrings that name a JavaScript function, and `jsx.py`, which copies a few JavaScript habits
  (rounding, number formatting, JSON text) so that emails, audit entries and their hashes stayed the same
  through the port. Keep using `jsx.py` where a value ends up in an email, an audit entry or a hash, so
  existing audit trails still verify.
